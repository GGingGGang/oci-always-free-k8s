# Kubernetes

이 디렉터리의 매니페스트와 Helm values는 OKE 클러스터의 네트워크, 플랫폼 서비스와 수동 점검용 리소스를 정의한다.

## 설치와 배포

| 작업 | 진입점 |
| --- | --- |
| 클러스터 기반 구성 | [infra](infra/README.md)에서 네임스페이스와 접근 정책, Istio, DNS, TLS를 구성한다. |
| 플랫폼 서비스 설치 | [platform](platform/README.md)에서 CI/CD, 데이터 저장소, 관측과 이미지 검증에 필요한 컴포넌트를 선택하고 의존 순서를 확인한다. |
| 알림 문구 관리 | [Discord 한국어 알림](platform/monitoring/kps/README.md#한국어-알림-관리)에서 번역 사전, [Jenkins 오류 표시](platform/monitoring/kps/README.md#jenkins-빌드-실패-알림), 차트 변경 검증 방법을 확인한다. |
| 취약점 DB 중복 저장 개선 | [Trivy Server와 인증 Secret](platform/trivy/README.md)을 준비한 뒤 [Jenkins 공통 에이전트](platform/jenkins/README.md#trivy-서버-연결)에서 서버 연결과 캐시 경로를 검증한다. |
| GitOps 부트스트랩 | [Argo CD](platform/argocd/README.md)에서 AppProject와 루트 Application을 등록한다. |

`platform-root`는 [이 저장소의 Application 정의](platform/argocd/apps)를 자동으로 동기화한다. 개별 플랫폼 워크로드는 각 Application을 수동으로 동기화해 배포한다. Gateway API CRD와 Tailscale은 기반 구성 문서에서, OpenBao는 플랫폼 문서에서 수동 설치 절차를 안내한다. 애플리케이션 배포는 [app-layer.yaml](platform/argocd/apps/app-layer.yaml)에서 외부 `k8s-gitops` 저장소의 `argocd` 경로로 연결한다.

## 클러스터 점검

각 테스트 문서에는 리소스를 생성하고 결과를 확인한 뒤 정리하는 절차가 있다.

| 확인할 항목 | 테스트 |
| --- | --- |
| 외부 요청이 OCI NLB를 거쳐 Pod까지 도달하는지 | [네트워크](test/networking/README.md) |
| Pod가 OCI Block Volume을 마운트하고 파일을 읽고 쓰는지 | [스토리지](test/storage/README.md) |
| Pod에서 HeatWave MySQL에 TLS로 접속해 쿼리를 실행할 수 있는지 | [데이터베이스](test/database/README.md) |
