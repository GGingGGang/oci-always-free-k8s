# Loki

Loki는 Alloy가 보낸 로그를 저장하고 LogQL 조회 API를 제공한다. `monitoring`에 단일 인스턴스로 배포하며, 기존 Prometheus PVC의 `loki/`를 마운트한다. Argo CD의 `loki` Application은 Helm 차트 `18.15.1`을 사용한다.

## 1. 전제 조건

- 기존 Prometheus PVC가 `Bound`이고 데이터 경로가 `prometheus-db/`여야 한다. 새 PVC를 만들지 않는다.
- `storage.ggang.cloud/observability=true` 라벨은 현재 볼륨이 연결된 노드 한 개에만 지정한다. Prometheus와 Loki가 같은 라벨로 배치된다.
- PVC 최상위 GID는 2000, 권한은 2770~2777이어야 한다. 다른 경우 아래 준비 Job은 변경 없이 중단한다.

## 2. 설치

저장소 루트에서 실행한다. 먼저 실행 중인 Prometheus의 노드와 PVC에 연결된 PV를 확인한다.

```bash
PROM_POD=prometheus-kps-kube-prometheus-stack-prometheus-0
PROM_PVC=prometheus-kps-kube-prometheus-stack-prometheus-db-prometheus-kps-kube-prometheus-stack-prometheus-0
OBS_NODE=$(kubectl -n monitoring get pod "$PROM_POD" -o jsonpath='{.spec.nodeName}')
PROM_PV=$(kubectl -n monitoring get pvc "$PROM_PVC" -o jsonpath='{.spec.volumeName}')

kubectl get nodes -l storage.ggang.cloud/observability=true
kubectl get pv "$PROM_PV"
```

노드 목록에 다른 노드가 있으면 라벨을 추가하기 전에 배치를 확인한다.

```bash
kubectl label node "$OBS_NODE" storage.ggang.cloud/observability=true --overwrite

kubectl create -f kubernetes/platform/monitoring/loki/prepare-storage.yaml
kubectl -n monitoring wait --for=condition=Complete job/loki-storage-check --timeout=180s
kubectl -n monitoring logs job/loki-storage-check -c prepare
kubectl -n monitoring logs job/loki-storage-check -c check
```

준비 Job은 PVC 최상위에 `loki/`를 만들고 UID 10001, GID 2000, 권한 `2770`을 설정한다. 경로가 이미 있으면 소유권과 권한을 검사한다. `check` 컨테이너는 이 경로의 쓰기 권한과 디스크 여유 공간을 확인한다.

기존 경로 재사용을 검증하려면 Job을 재생성한 뒤 `Existing storage marker preserved` 로그를 확인한다.

```bash
kubectl -n monitoring delete job loki-storage-check
kubectl create -f kubernetes/platform/monitoring/loki/prepare-storage.yaml
kubectl -n monitoring wait --for=condition=Complete job/loki-storage-check --timeout=180s
kubectl -n monitoring logs job/loki-storage-check -c check
```

Git 변경을 반영하고 `platform-root`에 `loki` Application이 등록됐는지 확인한다. [KPS 설치 절차](../kps/README.md)에 따라 `kps`를 동기화하고 Prometheus가 준비되면 `loki`를 수동 동기화한다.

```bash
kubectl -n monitoring rollout status statefulset/prometheus-kps-kube-prometheus-stack-prometheus --timeout=300s
argocd app diff loki
argocd app sync loki
```

## 3. 검증

```bash
kubectl -n monitoring rollout status statefulset/loki --timeout=180s
kubectl -n monitoring get pods -o wide
kubectl -n monitoring top pod -l app.kubernetes.io/instance=loki --containers
kubectl -n monitoring port-forward svc/loki 3100:3100
```

별도 터미널에서 소량의 로그를 저장·조회한다.

```bash
curl -fsS http://127.0.0.1:3100/ready
printf '{"streams":[{"stream":{"job":"loki-smoke"},"values":[["%s","loki storage check"]]}]}' "$(date +%s%N)" \
  | curl -fsS -H 'Content-Type: application/json' --data-binary @- http://127.0.0.1:3100/loki/api/v1/push
curl -fsSG http://127.0.0.1:3100/loki/api/v1/query_range \
  --data-urlencode 'query={job="loki-smoke"}' --data-urlencode 'limit=10'
```

Loki만 재시작한 뒤 Ready와 같은 로그의 재조회를 확인한다. port-forward 연결이 끊어졌으면 다시 연결한다.

```bash
kubectl -n monitoring rollout restart statefulset/loki
kubectl -n monitoring rollout status statefulset/loki --timeout=180s
kubectl -n monitoring top pod -l app.kubernetes.io/instance=loki --containers
```

현재 메모리(MiB)를 확인하는 PromQL:

```promql
sum by (pod) (
  container_memory_working_set_bytes{
    namespace="monitoring", pod=~"loki-[0-9]+", container!="", container!="POD"
  }
) / 1024 / 1024
```

로그를 수집하고 조회하는 동안 메모리, OOM·재시작 횟수, 노드 여유 공간을 확인한다.

## 4. 저장 설정

- TSDB 스키마 v13과 파일시스템 백엔드를 사용한다. WAL, 청크, 인덱스와 캐시, compactor 상태는 PVC의 `loki/`에 연결된 `/var/loki-persistent` 아래에 둔다.
- 복제본은 1개이며 보존 기간은 `72h`다. Loki API는 클러스터 내부 서비스로 제공하며 `auth_enabled: false`를 적용한다. CPU 요청은 `250m`, 메모리 요청은 `512Mi`, 메모리 제한은 `1Gi`다. `ingestion_rate_mb: 1`, `ingestion_burst_size_mb: 2`를 적용하고 조회 병렬성을 2로 제한한다.
- 준비 Job은 완료 1시간 후 정리된다. `loki/`에는 점검용 마커가 남는다. PVC 용량과 노드 배치 조건은 [모니터링 개요](../README.md)에 정리돼 있다.

관련 설정은 [Helm 값](values.yaml), [저장소 준비 Job](prepare-storage.yaml), [Argo CD Application](../../argocd/apps/loki.yaml)에 있다.
