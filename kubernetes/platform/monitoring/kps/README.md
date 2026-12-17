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

### 한국어 알림 관리

[번역 사전](alertmanager-ko.yaml)에 규칙 이름별 제목과 설명, 첫 확인 항목을 둔다. `description`에 하나의 문장이나 심각도별 문장을 쓸 수 있다. 예를 들어 `NodeFilesystemAlmostOutOfSpace`의 warning은 여유 공간 5% 미만, critical은 3% 미만이다. `JenkinsBuildFailed`는 공유 라이브러리가 직접 전송하므로 차트와 별도로 검사한다.

[생성기](discord_alerts.py)가 [표시 형식](discord.tmpl)과 번역 사전을 읽어 [AlertmanagerConfig](alertmanager-config.yaml)의 생성 표시 사이에 Discord 제목과 본문을 작성한다. 변경 시 이 두 필드를 직접 편집하지 않는다. Argo CD의 [monitoring-resources](../../argocd/apps/monitoring-resources.yaml)는 완성된 YAML만 읽는다. 운영 중에는 번역 API나 별도 컨테이너가 필요 없다.

- 단일 알림은 심각도, 네임스페이스 또는 빌드 이름, 증상을 제목에 표시한다. 본문에는 대상, 확인 항목, 규칙 이름, 시각을 넣는다. 시간은 Discord 사용자의 현지 시각으로 표시한다.
- 묶음은 긴급 발생, 나머지 발생, 종료 순서로 최대 6건을 표시한다. 3건 이하는 공식 운영 가이드 링크가 있으면 첨부한다. 종료는 알림이 끝났다는 의미다. 빌드 성공을 보장하지 않는다.
- 사전에 없는 알림은 `summary_ko`, `summary`, `description` 순서로 사용한다. 긴 문구는 표시 길이를 제한한다. 신뢰하는 운영 가이드 경로만 링크로 만든다.

#### Jenkins 빌드 실패 알림

`jenkins-shared-library`가 `JenkinsBuildFailed`를 전송할 때 제공한 `annotations.failed_stage`와 `annotations.error_log`를 발생 알림에 표시한다. 오류는 공유 라이브러리가 선별한 문구와 종료 코드로 제한한다. 단계가 없는 기존 알림에는 한국어 기본 설명을 사용한다. 전체 로그는 Jenkins에서 확인한다.

발생 알림이 포함된 묶음이 3건 이하이고 `annotations.description`이 `https://jenkins.ggang.cloud/job/services/job/svc-…/job/…/빌드번호/` 형식일 때만 Jenkins 콘솔 링크를 붙인다. 10분 뒤 만료된 알림에는 실패 상세나 링크를 다시 표시하지 않는다. 표시 형식만 바꿀 때는 `monitoring-resources`만 동기화한다. 새 단계와 오류 정보는 변경된 공유 라이브러리로 실행한 빌드부터 확인할 수 있다.

Trivy가 `Image Scan`에서 빌드를 차단하면 `trivy_critical_count`로 CRITICAL 건수를 표시한다. 3건 이하 묶음에는 대표 식별자와 패키지(`trivy_example_1`부터 `trivy_example_3`까지)를 함께 표시한다. `trivy_report=true`일 때만 검증된 빌드 URL에 `artifact/trivy-report.html`을 붙인다. 리포트는 Jenkins 접근 권한으로 열며 Discord에 파일을 복제하지 않는다. 실행 오류나 종료 알림에는 취약점 건수를 표시하지 않는다.

#### 템플릿 생성과 검증

이 디렉터리에서 Python 3.10 이상, PyYAML, Helm과 운영 버전에 맞춘 [amtool](https://github.com/prometheus/alertmanager/releases/tag/v0.28.1)을 사용한다. 명령은 [Argo CD에 지정한 차트](../../argocd/apps/kps.yaml)와 values를 렌더링한다. 내려받은 차트가 있으면 각 명령에 `--chart /path/to/kube-prometheus-stack-75.0.0.tgz`를 추가할 수 있다.

```bash
python3 -m pip install PyYAML==6.0.2
python3 -B discord_alerts.py --check
# 누락된 번역과 변경된 임계값을 검토한 뒤 실행한다.
python3 -B discord_alerts.py --write
python3 -B discord_alerts.py --check
python3 -B test_discord_alerts.py
git diff -- alertmanager-config.yaml
```

[CI](../../../../.github/workflows/discord-alerts.yml)는 관련 파일이 바뀌면 누락된 이름과 심각도, 규칙 조건 변경 및 생성 결과 차이를 검사하고 [합성 입력](test_discord_alerts.py)으로 메시지를 렌더링한다. 웹훅을 호출하지 않는다. 반영할 때 사전, 템플릿, 생성 결과를 같은 변경에 포함하고 `monitoring-resources`의 diff를 확인한다. 규칙 자체나 웹훅 참조는 이 절차에서 변경하지 않는다.

### 수신처 연결과 실제 전송 테스트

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
