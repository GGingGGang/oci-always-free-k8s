# 모니터링

메트릭 수집과 알림, 애플리케이션 로그, 분산 트레이스를 `monitoring` 네임스페이스에서 관리한다.

| 구성 | 역할 | Argo CD Application |
| --- | --- | --- |
| [Kube Prometheus Stack](kps/README.md) | Prometheus 메트릭 수집, [한국어 Discord 알림](kps/README.md#한국어-알림-관리), [Jenkins 실패 단계와 Trivy 리포트](kps/README.md#jenkins-빌드-실패-알림) | `kps`, `monitoring-resources`, `monitoring-httproute` |
| [Loki](loki/README.md) | 로그 저장과 LogQL 조회 API | `loki` |
| [Tempo](tempo/README.md) | 트레이스 저장과 조회 API | `tempo` |
| [Alloy](alloy/README.md) | Kubernetes API 로그 수집과 OTLP 트레이스 전달 | `alloy` |

Alloy는 `app`, `web`, `auth`, `core`, `batch`, `notify` 네임스페이스의 stdout/stderr를 읽어 Loki로 보낸다. 앱이 보내는 OTLP 트레이스는 `4317`(gRPC) 또는 `4318`(HTTP)에서 받아 Tempo로 전달한다.

## 초기 동기화 순서

`platform-root`는 [Application 정의](../argocd/apps/)를 자동 동기화한다. 위 표의 각 Application은 수동으로 동기화하며, 다음 단계로 넘어가기 전에 해당 워크로드의 준비 상태를 확인한다.

1. [KPS 설치 절차](kps/README.md)에 따라 `kps`를 동기화해 CRD를 준비한다. Discord 웹훅 Secret을 준비하고 `monitoring-resources`를 동기화해 AlertmanagerConfig를 적용한 뒤 `kps`를 다시 동기화한다. 웹훅 Secret의 생성 절차는 KPS 문서를 참고한다.
2. [Loki](loki/README.md)와 [Tempo](tempo/README.md)의 저장 경로 준비 Job을 각각 실행한 뒤 두 Application을 동기화한다.
3. Loki와 Tempo의 StatefulSet이 준비되면 [Alloy](alloy/README.md)를 동기화하고 로그 조회와 트레이스 전송을 점검한다.

## 공유 저장소

Prometheus의 `oci-bv` 50Gi RWO PVC를 세 워크로드가 공유한다. Prometheus는 `prometheus-db/`, Loki는 `loki/`, Tempo는 `tempo/`를 사용한다. 볼륨이 연결된 노드 한 곳에 `storage.ggang.cloud/observability=true` 라벨을 지정해 세 워크로드를 함께 배치한다.

Prometheus는 `15d`와 `45GiB`, Loki는 `72h`, Tempo는 `24h`를 보존 설정으로 사용한다. 세 워크로드는 파일시스템 여유 공간을 함께 사용하므로 PVC 전체 사용량을 확인한다.
