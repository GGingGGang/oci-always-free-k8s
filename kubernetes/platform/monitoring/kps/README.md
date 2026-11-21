# Kube Prometheus Stack

`monitoring` 네임스페이스에서 Prometheus와 Alertmanager를 배포한다. Prometheus Operator는 수집과 알림 설정을 관리하고, kube-state-metrics와 node-exporter는 오브젝트와 노드 메트릭을 제공한다. Argo CD `kps` Application은 kube-prometheus-stack 차트 `75.0.0`을 사용한다.

## 설치

`monitoring` 네임스페이스를 준비한다. 저장소에 선언된 [네임스페이스 정책](../../../infra/namespaces/)은 Pod Security `baseline`을 적용한다. Prometheus가 기존 관측 PVC를 사용한다면 볼륨이 연결된 노드에 먼저 `storage.ggang.cloud/observability=true` 라벨을 지정한다. 신규 설치도 이 라벨을 가진 노드가 있어야 Prometheus를 배치할 수 있다.

첫 `kps` 동기화로 CRD를 설치한다. `alertmanagerconfigs.monitoring.coreos.com` CRD가 준비되면 `monitoring-resources`를 동기화해 AlertmanagerConfig를 적용하고, `kps`를 다시 동기화한다. Discord 알림에 필요한 Secret은 아래 절차로 먼저 준비한다.

```bash
argocd app sync platform-project
argocd app sync platform-root
argocd app sync kps
kubectl wait --for=condition=Established crd/alertmanagerconfigs.monitoring.coreos.com --timeout=180s
argocd app sync monitoring-resources
argocd app sync kps
```

## Discord 알림

[alertmanager-config.yaml](alertmanager-config.yaml)의 AlertmanagerConfig를 전역 설정으로 사용한다. Watchdog은 `null` 수신처로 보내고, 나머지는 억제 규칙과 Discord 라우팅을 적용한다. 웹훅 URL은 `monitoring`의 `discord-webhook` Secret에서 `webhook-url` 키로 참조한다.

Discord 채널에서 웹훅을 생성하고 해당 URL로 Secret을 준비한다.

```bash
kubectl -n monitoring create secret generic discord-webhook \
  --from-literal=webhook-url='<DISCORD_WEBHOOK_URL>'
```

동기화가 끝나면 Alertmanager 서비스에 연결한다.

```bash
kubectl -n monitoring port-forward svc/kps-kube-prometheus-stack-alertmanager 9093:9093
```

별도 터미널에서 테스트 알림을 보내고 Discord에서 수신을 확인한다.

```bash
curl -fsS -XPOST localhost:9093/api/v2/alerts -H 'Content-Type: application/json' -d '[{
  "labels": {"alertname": "WiringTest", "severity": "warning"},
  "annotations": {"summary": "receiver wiring smoke test"}
}]'
```

Discord 전달 실패는 `alertmanager_notifications_failed_total{integration="discord"}`에서 확인한다.

## 점검

```bash
kubectl -n monitoring get pods
kubectl -n monitoring get prometheus,alertmanager
kubectl -n monitoring get pvc
```

Prometheus의 `/targets`에서 스크랩 상태를 확인한다.

```bash
kubectl -n monitoring port-forward svc/kps-kube-prometheus-stack-prometheus 9090:9090
# http://localhost:9090/targets
```

node-exporter는 `hostNetwork: false`로 배포한다. Pod 생성이 거부되면 DaemonSet 이벤트에서 `monitoring` 네임스페이스의 PSA `baseline` 정책과 충돌하는 볼륨이나 권한을 확인한다. `kubectl top`에 필요한 `metrics.k8s.io` API는 [metrics-server](../../../infra/metrics-server/README.md)에서 제공한다.

## Prometheus 저장소

Prometheus는 `oci-bv` StorageClass의 `50Gi` RWO PVC를 사용한다. 보존 설정은 `15d`와 `45GiB`이며, Loki와 Tempo도 이 PVC를 사용한다. 노드 배치와 용량 조건은 [모니터링 개요](../README.md)에 정리돼 있다.

## Grafana

[Helm 값](values.yaml)은 `grafana.enabled: false`를 선언한다. [HTTPRoute 매니페스트](httproute.yaml)는 주석으로 구성돼 있다. 이전에 배포한 Grafana 리소스를 정리할 때는 Argo CD diff에서 제외된 객체를 확인하고, 실제 이름에 맞춰 대상을 선택한다.

```bash
argocd app diff kps --core
argocd app sync kps --prune --core \
  --resource apps:Deployment:grafana \
  --resource :Service:grafana \
  --resource monitoring.coreos.com:ServiceMonitor:grafana
kubectl -n monitoring get deploy,sts,svc -l app.kubernetes.io/name=grafana
```

Grafana를 다시 활성화하는 경우 values의 `grafana-admin-fixed` Secret 참조에 맞춰 `admin-user`, `admin-password` 키를 준비한다.

관련 설정은 [Helm 값](values.yaml)과 [Argo CD Application](../../argocd/apps/kps.yaml)에 있다.
