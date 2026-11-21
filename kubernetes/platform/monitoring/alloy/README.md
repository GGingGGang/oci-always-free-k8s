# Alloy

Alloy는 `app`, `web`, `auth`, `core`, `batch`, `notify` 네임스페이스의 컨테이너 stdout/stderr를 Kubernetes API로 읽어 Loki에 보낸다. 앱의 OTLP 트레이스는 Tempo로 전달한다. `monitoring`에 Deployment 1개(복제본 1개)를 배포하며, Argo CD의 `alloy` Application에서 Helm 차트 `1.13.1`을 지정한다.

## 전제 조건

- 대상 네임스페이스와 `monitoring`을 준비한다.
- Alloy에서 Kubernetes API, `loki.monitoring.svc.cluster.local:3100`, `tempo.monitoring.svc.cluster.local:4317`로 연결할 수 있어야 한다.

## 설치

Git 변경을 반영한 뒤 `platform-project`의 차트 저장소 허용과 `platform-root`의 `alloy` Application 등록을 확인한다. [Loki](../loki/README.md)와 [Tempo](../tempo/README.md)의 StatefulSet이 준비되면 `alloy`를 수동 동기화한다.

```bash
argocd app sync platform-project
argocd app sync platform-root
kubectl -n monitoring rollout status statefulset/loki --timeout=180s
kubectl -n monitoring rollout status statefulset/tempo --timeout=300s
argocd app diff alloy
argocd app sync alloy
kubectl -n monitoring rollout status deployment/alloy --timeout=180s
```

`rbac.namespaces`는 로그 검색 범위와 네임스페이스별 Role·RoleBinding을 함께 지정한다. 목록에서 네임스페이스를 제거할 때는 해당 Role과 RoleBinding의 삭제 대상을 확인한 뒤 Argo CD에서 선택해 prune한다.

## 검증

Helm 명령은 저장소 루트에서 실행한다.

```bash
helm pull alloy --repo https://grafana.github.io/helm-charts \
  --version 1.13.1 --destination /tmp
helm lint /tmp/alloy-1.13.1.tgz \
  -f kubernetes/platform/monitoring/alloy/values.yaml
helm template alloy alloy --repo https://grafana.github.io/helm-charts \
  --version 1.13.1 --namespace monitoring \
  -f kubernetes/platform/monitoring/alloy/values.yaml > /tmp/alloy.yaml

for ns in app web auth core batch notify; do
  kubectl auth can-i list pods -n "$ns" --as=system:serviceaccount:monitoring:alloy
  kubectl auth can-i get pods/log -n "$ns" --as=system:serviceaccount:monitoring:alloy
done
# 아래 두 항목은 no가 정상이다.
kubectl auth can-i get secrets -n app --as=system:serviceaccount:monitoring:alloy
kubectl auth can-i get pods/log -n data --as=system:serviceaccount:monitoring:alloy
kubectl -n monitoring logs deployment/alloy --tail=100
kubectl -n monitoring top pod -l app.kubernetes.io/instance=alloy --containers
kubectl -n monitoring top pod -l app.kubernetes.io/instance=loki --containers
kubectl -n monitoring port-forward svc/loki 3100:3100
```

별도 터미널에서 최근 실제 앱 로그를 조회하고 해당 Pod의 `kubectl logs`와 비교한다. 대상 Pod가 없거나 새 로그가 없으면 빈 결과만으로 수집 실패를 판단하지 않는다.

```bash
curl -fsSG http://127.0.0.1:3100/loki/api/v1/query_range \
  --data-urlencode 'query={cluster="oci-always-free-k8s",namespace=~"app|web|auth|core|batch|notify"}' \
  --data-urlencode 'since=15m' --data-urlencode 'limit=20'
```

앱 배포 전후에 Alloy와 Loki의 메모리, OOM·재시작, 전송 오류(403/429/5xx), 노드 CPU와 공유 PVC 사용량을 비교한다.

## 수집 설정

- 각 네임스페이스의 Role은 Pod `get/list/watch`와 `pods/log`의 `get`을 허용한다.
- CPU 요청은 `100m`, 메모리 요청과 제한은 각각 `256Mi`, `512Mi`다.
- 로그에는 `namespace`, `pod`, `container`, `service_name`, `cluster` 라벨을 붙인다. `service_name`은 `app.kubernetes.io/name` 라벨을 사용하며, 값이 없으면 컨테이너 이름을 사용한다.
- Deployment는 `Recreate` 전략을 사용한다. 설정을 변경하면 차트의 ConfigMap 체크섬에 따라 Pod를 교체한다.

## 트레이스 전달

OTLP 트레이스는 `4317`(gRPC), `4318`(HTTP)에서 받아 메모리 제한기(`384MiB`, 스파이크 `96MiB`)와 배치 처리기(최대 512 span)를 거쳐 Tempo에 보낸다. 메모리 큐 크기는 128이고 소비자는 2개다. `rbac.namespaces`의 적용 범위는 Kubernetes 로그 검색과 조회 권한이다. 앱 계측 예시와 합성 트레이스 검증 절차는 [Tempo 안내](../tempo/README.md)에 있다.

## 수집 중지

Deployment를 0으로 축소하면 로그 수집과 트레이스 전달이 함께 중지된다. 재개할 때는 `alloy`를 수동 동기화한다.

```bash
kubectl -n monitoring scale deployment/alloy --replicas=0
```

관련 설정은 [Alloy values.yaml](values.yaml)과 [Argo CD Application](../../argocd/apps/alloy.yaml)에 있다.
