# OCI Kubernetes (Always Free)

Terraform으로 OCI에 OKE 클러스터와 네트워크, MySQL을 만들고, Kubernetes 매니페스트와 Helm 차트로 그 위에 플랫폼을 구성한다.

## 구성

| 경로 | 이곳에서 관리하는 구성 |
| --- | --- |
| [Terraform](terraform/README.md) | VCN과 서브넷, OKE Basic 클러스터와 ARM 워커 2대, HeatWave MySQL, KMS·IAM, Object Storage, 선택적 Email Delivery |
| [Kubernetes](kubernetes/README.md) | Istio Gateway와 TLS·DNS, Argo CD와 Jenkins, 데이터·시크릿·관측 서비스, [한국어 Discord 알림](kubernetes/platform/monitoring/kps/README.md#한국어-알림-관리)과 [빌드 오류 확인](kubernetes/platform/monitoring/kps/README.md#jenkins-빌드-실패-알림) |
| [운영 스크립트](scripts/README.md) | HeatWave에 서비스별 DB와 사용자를 만들고 Kubernetes Secret을 등록하거나, 기존 사용자에게 스키마 권한을 추가하는 도구 |

OKE의 공개 API 엔드포인트, 서비스 인입용 NLB, 비공개 워커, MySQL은 각각 다른 서브넷을 사용한다. 서비스 요청은 NLB에서 Istio Gateway로 들어오고, 관리자는 OKE API에 접속한다.

```mermaid
flowchart LR
    User[서비스 요청] --> NLB[OCI Network Load Balancer]
    NLB --> Gateway[Istio Gateway]
    Gateway -->|HTTPRoute| Jenkins[Jenkins webhook]
    Admin[kubectl] --> API[OKE API]
```

## 설치 순서

1. [Terraform 안내](terraform/README.md)에 따라 state 버킷과 OCI 인증을 준비하고 인프라를 생성한다. 이어서 `oke_cluster_id` 출력으로 kubeconfig를 생성하고 `kubectl get nodes`로 두 워커가 준비됐는지 확인한다.
2. [클러스터 기반 구성](kubernetes/infra/README.md)에 따라 네임스페이스, Gateway API, Istio, DNS와 TLS를 설정한다.
3. [플랫폼 안내](kubernetes/platform/README.md)에 따라 Argo CD를 부트스트랩하고 각 서비스를 설치한다. 플랫폼 Application 정의는 이 저장소에서 관리하고, 애플리케이션 배포 진입점은 [app-layer.yaml](kubernetes/platform/argocd/apps/app-layer.yaml)이 가리키는 `k8s-gitops` 저장소에 둔다.

[Trivy Server](kubernetes/platform/trivy/README.md)가 취약점 DB를 관리한다. [Jenkins 공통 빌드 에이전트](kubernetes/platform/jenkins/README.md#trivy-서버-연결)는 서버에 스캔을 요청하고 임시 캐시를 컨테이너에 둔다.

기본 도메인 `ggang.cloud`를 바꿀 때는 저장소 루트에서 `bash init.sh <새-도메인>`을 실행한다. 스크립트가 표시하는 파일 목록을 확인하고 치환한 뒤 `git diff`로 결과를 검토한다.

## 검증

GitHub Actions는 [Terraform 형식·구성 검사](.github/workflows/terraform-ci.yml)와 [Kubernetes YAML 린트](.github/workflows/yaml-lint.yml)를 실행한다. 클러스터에서 네트워크·스토리지·DB 연결을 확인하는 절차는 [Kubernetes 점검 안내](kubernetes/README.md)에 있다.
