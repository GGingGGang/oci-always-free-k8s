# 플랫폼

플랫폼 계층은 Argo CD와 Jenkins로 빌드·배포를 연결하고, 앱에 Redis 캐시와 NATS JetStream을 제공한다. OpenBao는 시크릿을 관리하고, 모니터링 구성은 메트릭·로그·트레이스를 수집한다. Kyverno는 지정된 앱 이미지의 서명을 검증한다.

## 구성

| 구성 | 네임스페이스 | 역할 |
| --- | --- | --- |
| [Argo CD](argocd/README.md) | `cicd` | 플랫폼과 앱의 GitOps 동기화 |
| [Jenkins](jenkins/README.md) | `cicd`, `build` | 컨트롤러, Kubernetes 빌드 에이전트, 공유 파이프라인 라이브러리 |
| [Trivy Server](trivy/README.md) | `cicd` | 취약점 DB를 한 서버에서 관리하고 빌드 클라이언트의 중복 다운로드를 줄이는 스캔 서버 |
| [Redis](redis/README.md) | `data` | 앱 캐시 |
| [NATS](nats/README.md) | `data` | 앱 이벤트 전달과 JetStream 메시지 저장 |
| [OpenBao](openbao/README.md) | `data` | Raft 시크릿 저장소와 OCI KMS 자동 봉인 해제 |
| [모니터링](monitoring/README.md) | `monitoring` | Kube Prometheus Stack, [한국어 Discord 알림](monitoring/kps/README.md#한국어-알림-관리), [Jenkins 빌드 실패 알림](monitoring/kps/README.md#jenkins-빌드-실패-알림), Loki, Tempo, Alloy |
| [Kyverno](kyverno/README.md) | `kyverno` | 지정된 네임스페이스에서 Pod 생성 시 GHCR 이미지의 Cosign 서명 검증 |

## 부트스트랩과 동기화

[인프라 구성](../infra/README.md)에 따라 [네임스페이스와 Pod Security 라벨](../infra/namespaces/README.md)을 준비한 뒤 [Argo CD 부트스트랩](argocd/README.md)을 진행한다.

`platform-root`는 [Application 정의](argocd/apps/)를 자동 동기화한다. `platform-project`와 `app-layer-root`도 자동 동기화하며, 플랫폼 워크로드 Application은 수동으로 동기화한다. OpenBao는 Helm과 저장소 준비 Job으로 별도 배포한다.

Jenkins는 JCasC에 등록된 `jenkins-shared-library`에서 파이프라인을 불러온다. Argo CD의 `app-layer-root`는 `k8s-gitops` 저장소에서 `argocd/project.yaml`과 `argocd/root.yaml`을 읽는다. 빌드·배포 설정과 확인 절차는 [Jenkins](jenkins/README.md)와 [Argo CD](argocd/README.md)에 있다.

## 구성 간 의존성

- **Jenkins**는 `cicd`와 `build`의 RBAC 및 Secret을 준비한 뒤 배포한다. 공개 웹훅 경로 `ci-hook.ggang.cloud/github-webhook/`는 Gateway API, Istio `public-gateway`의 `https-wildcard` 리스너, 와일드카드 TLS 인증서와 DNS 구성을 사용한다. Argo CD와 Jenkins 관리자 UI의 공개 경로는 매니페스트에서 주석 처리되어 있다. [Jenkins 웹훅 설정](jenkins/README.md)
- **Trivy Server**는 `cicd`와 `build`에 동일한 인증 토큰을 준비하고 노드 디스크 여유와 Istio ambient 구성을 확인한 뒤 배포한다. [서버](trivy/README.md)가 Ready가 되면 [Jenkins 공통 에이전트](jenkins/README.md#trivy-서버-연결)를 동기화한다. 새 빌드 Pod는 `build/kaniko-builder` 계정과 ambient 라벨로 서버에 연결한다.
- **모니터링**은 Kube Prometheus Stack의 CRD와 Prometheus PVC를 먼저 준비한다. Loki와 Tempo의 공유 PVC 경로를 준비해 각각 동기화한 뒤 두 저장소가 준비되면 Alloy를 동기화한다. [모니터링 초기 동기화 순서](monitoring/README.md#초기-동기화-순서)
- **NATS와 OpenBao**는 `data`의 `nats-js-nats-0` PVC를 공유한다. NATS의 PodMonitor에 필요한 CRD를 먼저 준비하고, NATS Pod와 PVC가 준비되면 OpenBao용 저장 경로를 준비한다. OpenBao 설치에는 OCI KMS 키와 워커 노드의 instance principal 권한도 필요하다. [NATS 배포](nats/README.md), [OpenBao 설치](openbao/README.md)
- **Kyverno** 서명 검증 정책은 Kyverno 차트와 CRD를 먼저 동기화한 뒤 적용한다. [Kyverno 설치](kyverno/README.md)
