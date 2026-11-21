# Tempo

Tempo는 Alloy가 전송한 트레이스를 저장하고 조회 API를 제공한다. Helm 차트는 `3.2.1`, Tempo 이미지는 `3.1.1`이다. `monitoring`에서 단일 인스턴스로 실행하며 기존 Prometheus PVC의 `tempo/`를 마운트한다.

## 전제 조건

- [공유 PVC 및 노드 배치 조건](../README.md)을 확인한다. 준비 Job은 `prometheus-db/` 경로와 PVC 최상위 GID 2000, 권한 `2770`~`2777`을 검사한다.
- 앱에서 트레이스를 보내려면 OpenTelemetry SDK 또는 자동 계측을 초기화하고 Alloy의 OTLP 주소를 지정한다.

## 설치

저장소 루트에서 실행한다. 준비 Job은 PVC 최상위에 `tempo/`를 만들고 UID 10001, GID 2000, 권한 `2770`을 설정한다. 기존 경로가 있으면 쓰기 전에 소유권과 권한을 검사한다.

```bash
kubectl -n monitoring get pvc
kubectl get nodes -l storage.ggang.cloud/observability=true
kubectl create -f kubernetes/platform/monitoring/tempo/prepare-storage.yaml
kubectl -n monitoring wait --for=condition=Complete job/tempo-storage-check --timeout=180s
kubectl -n monitoring logs job/tempo-storage-check -c prepare
kubectl -n monitoring logs job/tempo-storage-check -c check
```

Git 변경을 반영하고 `platform-root`에 `tempo` Application이 등록됐는지 확인한다. `tempo`를 수동 동기화한다. Tempo와 Loki가 준비되면 [Alloy 설치 절차](../alloy/README.md)를 따른다.

```bash
argocd app get tempo
argocd app diff tempo
argocd app sync tempo
kubectl -n monitoring rollout status statefulset/tempo --timeout=300s
```

다음은 앱 배포 설정에 둘 OTLP/HTTP 환경 변수 예시다. 샘플링 예시의 비율은 10%이며, 서비스 간에 trace context를 전달하면 같은 분산 트레이스로 연결된다.

```bash
OTEL_SERVICE_NAME='<service-name>'
OTEL_TRACES_EXPORTER=otlp
OTEL_EXPORTER_OTLP_TRACES_PROTOCOL=http/protobuf
OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://alloy.monitoring.svc.cluster.local:4318/v1/traces
OTEL_TRACES_SAMPLER=parentbased_traceidratio
OTEL_TRACES_SAMPLER_ARG=0.1
```

OTLP/gRPC를 사용하면 `alloy.monitoring.svc.cluster.local:4317`로 연결한다.

## 검증

```bash
helm pull tempo --repo https://grafana-community.github.io/helm-charts --version 3.2.1 --destination /tmp
helm lint /tmp/tempo-3.2.1.tgz -f kubernetes/platform/monitoring/tempo/values.yaml
helm template tempo /tmp/tempo-3.2.1.tgz --namespace monitoring \
  -f kubernetes/platform/monitoring/tempo/values.yaml > /tmp/tempo.yaml
kubectl -n monitoring get pods -o wide
kubectl -n monitoring top pod -l app.kubernetes.io/instance=tempo --containers
kubectl -n monitoring logs tempo-0 --tail=100
```

각각 별도 터미널에서 수신 경로와 조회 API를 연결한다.

```bash
kubectl -n monitoring port-forward svc/alloy 4318:4318
```

```bash
kubectl -n monitoring port-forward svc/tempo 3200:3200
```

다른 터미널에서 합성 span을 보내고 같은 trace ID가 조회되는지 확인한다. Python 표준 라이브러리만 사용한다.

```bash
curl -fsS http://127.0.0.1:3200/ready
python3 - <<'PY'
import json
import secrets
import time
import urllib.error
import urllib.request

trace_id = secrets.token_hex(16)
now = time.time_ns()
payload = {"resourceSpans": [{
    "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "tempo-smoke"}}]},
    "scopeSpans": [{"scope": {"name": "tempo-smoke"}, "spans": [{
        "traceId": trace_id, "spanId": secrets.token_hex(8), "name": "storage-check",
        "kind": 1, "startTimeUnixNano": str(now), "endTimeUnixNano": str(now + 1000000)
    }]}]
}]}
request = urllib.request.Request("http://127.0.0.1:4318/v1/traces",
    data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
with urllib.request.urlopen(request, timeout=10) as response:
    result = json.load(response)
assert not result.get("partialSuccess"), result
url = "http://127.0.0.1:3200/api/traces/" + trace_id
print("Trace ID:", trace_id, flush=True)
for attempt in range(30):
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            assert response.read(), "Empty trace response"
        print("PASS:", url)
        break
    except urllib.error.HTTPError as error:
        if error.code != 404 or attempt == 29:
            raise
        time.sleep(2)
PY
```

저장소에 기록된 트레이스의 재조회도 확인할 수 있다. 트레이스가 저장소에 기록된 뒤 Tempo를 재시작하고 port-forward를 다시 연결한다.

```bash
kubectl -n monitoring rollout restart statefulset/tempo
kubectl -n monitoring rollout status statefulset/tempo --timeout=300s
# port-forward를 다시 연결한 뒤 실행한다.
curl -fsS 'http://127.0.0.1:3200/api/traces/<trace-id>'
```

Grafana를 별도로 연결하는 경우 클러스터 내 Tempo 데이터 소스 URL은 `http://tempo.monitoring.svc.cluster.local:3200`이다.

## 저장 및 조회 설정

- Tempo는 로컬 백엔드를 사용한다. 트레이스 블록은 `/var/tempo/traces`, WAL은 `/var/tempo/wal`에 저장하며, 두 경로는 PVC의 `tempo/`에 속한다.
- 트레이스 보존 기간은 `24h`다. CPU 요청은 `250m`, 메모리 요청은 `512Mi`, 메모리 제한은 `2Gi`, Go 메모리 목표는 `1536MiB`다.
- 동시 쿼리는 2개, 검색 작업은 4개로 제한한다. `metricsGenerator`와 `tempoQuery`는 비활성화한다.

관련 설정은 [Helm 값](values.yaml), [저장소 준비 Job](prepare-storage.yaml), [Argo CD Application](../../argocd/apps/tempo.yaml)에 있다.
