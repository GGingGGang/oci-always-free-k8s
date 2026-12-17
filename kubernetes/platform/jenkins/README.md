# Jenkins

Jenkins 컨트롤러는 `cicd`에서 실행하며 Kaniko 빌드 에이전트는 `build`에 Pod로 생성한다. Helm 값, Jenkins Configuration as Code(JCasC), 빌드 Pod 템플릿은 [values.yaml](values.yaml)에 있다. 컨트롤러의 실행기 수는 `numExecutors: 0`으로 설정하고, Kubernetes 에이전트 수는 `containerCap: 2`로 제한한다.

## 사전 준비

- [네임스페이스 매니페스트](../../infra/namespaces/namespaces.yaml)의 `cicd`(Pod Security `baseline`)와 `build`(`privileged`)를 준비한다.
- [Trivy Server](../trivy/README.md)를 배포하고 서버 Pod가 Ready인지 확인한다. 인증 Secret이 없으면 새 빌드 에이전트의 Trivy 컨테이너가 시작되지 않는다.
- 공개 웹훅에는 Gateway API와 [Istio Gateway](../../infra/istio/gateway.yaml)의 `public-gateway` 및 `https-wildcard` 리스너가 필요하다. 와일드카드 인증서와 DNS 구성은 [cert-manager](../../infra/cert-manager/)와 [external-dns](../../infra/external-dns/)를 따른다.
- 아래 Secret을 해당 네임스페이스에 생성한다.

| 네임스페이스 | Secret | 필요한 데이터와 용도 |
| --- | --- | --- |
| `cicd` | `jenkins-admin-fixed` | `jenkins-admin-user`, `jenkins-admin-password`. Helm 차트의 관리자 자격 증명 |
| `cicd` | `jenkins-git-pat` | `token`. 컨트롤러 환경변수 `GIT_PAT`로 주입해 JCasC의 `github-token`에 연결 |
| `build` | `ghcr-push` | `kubernetes.io/dockerconfigjson` 타입. Kaniko, Trivy, cosign에 GHCR 인증 설정 제공 |
| `build` | `ghcr-pull` | `kubernetes.io/dockerconfigjson` 타입. 에이전트 Pod의 `imagePullSecrets`에서 참조 |
| `build` | `trivy-server-auth` | `token`. `cicd`의 같은 이름의 Secret과 값을 맞춘다. [토큰 준비](../trivy/README.md#배포-전-준비) |
| `build` | `cosign-key` | `cosign.key`, `password`. 개인 키는 `/cosign/key/cosign.key`에 마운트하고 암호는 `COSIGN_PASSWORD`로 주입 |

자격 증명이 환경변수에 준비되어 있고, 서명에 사용할 개인 키 파일이 현재 디렉터리에 있으면 다음 명령으로 Secret을 생성할 수 있다. GHCR 푸시 자격에는 패키지 읽기·쓰기 권한을, 풀 자격에는 패키지 읽기 권한을 부여한다. GitHub PAT는 `GH_ORG` 아래에서 Jenkins가 탐색할 저장소에 접근할 수 있어야 한다.

```bash
kubectl -n cicd create secret generic jenkins-admin-fixed \
  --from-literal=jenkins-admin-user=admin \
  --from-literal=jenkins-admin-password="$JENKINS_ADMIN_PASSWORD"
kubectl -n cicd create secret generic jenkins-git-pat --from-literal=token="$GIT_PAT"
kubectl -n build create secret docker-registry ghcr-push --docker-server=ghcr.io \
  --docker-username="$GHCR_USER" --docker-password="$GHCR_PUSH_TOKEN"
kubectl -n build create secret docker-registry ghcr-pull --docker-server=ghcr.io \
  --docker-username="$GHCR_USER" --docker-password="$GHCR_PULL_TOKEN"
kubectl -n build create secret generic cosign-key \
  --from-file=cosign.key --from-literal=password="$COSIGN_PASSWORD"
```

## 설치

Argo CD는 [jenkins-rbac](../argocd/apps/jenkins-rbac.yaml), [jenkins](../argocd/apps/jenkins.yaml), [jenkins-httproute](../argocd/apps/jenkins-httproute.yaml) Application으로 각각 RBAC, Helm 차트, 웹훅 라우트를 관리한다. Application이 등록된 환경에서는 아래 순서로 동기화한다.

```bash
argocd app sync jenkins-rbac
argocd app sync jenkins
argocd app sync jenkins-httproute
```

수동 설치 명령은 `kubernetes/platform/jenkins`에서 실행한다. Helm 차트 버전은 Argo CD Application의 `targetRevision`과 맞춘다.

```bash
kubectl apply -f rbac.yaml
helm repo add jenkins https://charts.jenkins.io
helm repo update
helm upgrade --install jenkins jenkins/jenkins -n cicd --version 5.10.3 -f values.yaml --wait
kubectl apply -f httproute.yaml
```

## 컨트롤러와 작업 설정

`persistence.enabled: false`로 Jenkins 홈에 `emptyDir`를 사용한다. Pod를 교체하면 설정은 JCasC에서 다시 적용되고 빌드 기록, 작업 공간, UI에서만 수정한 설정은 사라진다. Pod가 교체되기 전에 보존할 데이터를 백업한다. `controller.initializeOnce: true`는 같은 Pod의 Jenkins 홈에 완료 표식이 있으면 초기화를 건너뛰도록 설정한다.

JCasC는 `GH_ORG`를 전역 환경변수로 등록하고 `github-token` 자격 증명으로 GitHub의 `svc-.*` 저장소를 탐색하는 `services` 폴더를 만든다. 각 브랜치에서 저장소 루트의 `Jenkinsfile`을 사용한다. 폴더 생성 직후 스캔을 큐에 넣고 이후 `15m` 간격의 주기 스캔을 설정한다. 공유 라이브러리 `shared`의 기본 브랜치는 `main`이다. 사용하는 Jenkinsfile에서 `@Library('shared') _`를 선언한다.

## 빌드 에이전트

[rbac.yaml](rbac.yaml)은 컨트롤러의 `cicd/jenkins` ServiceAccount에 두 네임스페이스의 에이전트 Pod 관리와 이벤트 감시 권한을 준다. `cicd`에서는 Secret과 ConfigMap도 읽을 수 있다. `build`에서는 Pod 생성 권한으로 해당 네임스페이스의 Secret을 마운트하는 Pod를 만들 수 있다. 빌드 Pod는 `build/kaniko-builder`를 사용하며 서비스 계정 토큰 자동 마운트를 끈다.

`agent.podTemplates.kaniko`에는 Jenkins 연결용 `jnlp`와 `kaniko`, `trivy`, `cosign` 컨테이너가 있다. [cosign 이미지 Dockerfile](cosign-image/Dockerfile)은 cosign v2 바이너리를 Alpine에 복사한다. Jenkins에는 HTML Publisher 플러그인이 설치되며 `controller.javaOpts`는 게시한 HTML에 인라인 스타일과 스크립트를 허용한다.

### Trivy 서버 연결

공통 `kaniko` 템플릿을 상속하는 새 에이전트 Pod에는 `istio.io/dataplane-mode: ambient` 라벨을 붙인다. [Trivy 접근 정책](../trivy/security.yaml)은 `build/kaniko-builder`에서 오는 포트 4954 요청을 허용한다. ambient는 Pod 전체에 적용되므로 첫 빌드에서 Jenkins 연결과 레지스트리 접근도 확인한다.

Trivy 컨테이너만 `TRIVY_SERVER=http://trivy-server.cicd.svc.cluster.local:4954`와 `TRIVY_TOKEN`을 받는다. 토큰은 `build/trivy-server-auth`의 `token` 키를 참조한다. `TRIVY_CACHE_ROOT`를 설정하지 않아 공유 라이브러리가 잡별 경로를 만들지 않는다. 클라이언트 캐시는 컨테이너의 `/tmp/trivy`를 사용한다. 기존 노드의 `/var/lib/trivy-cache`는 마운트하거나 삭제하지 않는다.

동기화 전에 `argocd app diff jenkins`로 컨트롤러 Pod 템플릿 변경 여부를 확인한다. 동기화 후 새로 생성된 에이전트의 이름을 `BUILD_POD`에 지정하고 이미지 스캔을 마친 뒤 Pod가 종료되기 전에 확인한다. 아래 명령은 토큰 값을 출력하지 않는다.

```bash
kubectl -n build get pods -o wide
kubectl -n build get pod "$BUILD_POD" -L istio.io/dataplane-mode
kubectl -n build exec "$BUILD_POD" -c trivy -- sh -ec '
  test "$TRIVY_SERVER" = http://trivy-server.cicd.svc.cluster.local:4954
  test -n "$TRIVY_TOKEN"
  test -z "${TRIVY_CACHE_ROOT:-}"
  test "$TRIVY_CACHE_DIR" = /tmp/trivy
  test ! -e "$TRIVY_CACHE_DIR/db/trivy.db"
'
```

먼저 `svc-web`으로 JSON·HTML 리포트와 후속 단계를 확인한다. 서버 접속 실패나 인증 거부 시에는 스캔 단계에서 실패하고 Sign과 Bump가 실행되지 않아야 한다. Java 이미지의 추가 캐시 사용량은 별도로 측정한다.

## 접근과 상태 확인

[httproute.yaml](httproute.yaml)의 `jenkins-webhook`은 `https://ci-hook.ggang.cloud/github-webhook/` 경로 접두사를 `cicd/jenkins:8080`으로 전달한다. 관리자 UI의 공개 라우트는 주석으로 보관하며 [Tailscale](../../infra/tailscale/README.md)을 통해 Jenkins Service의 ClusterIP와 8080 포트로 접속한다.

```bash
kubectl -n cicd rollout status statefulset/jenkins --timeout=300s
kubectl -n cicd get svc jenkins
kubectl -n cicd describe httproute jenkins-webhook
kubectl -n cicd logs jenkins-0 -c jenkins --tail=100
```

HTTPRoute의 `Accepted`와 `ResolvedRefs`가 `True`인지 확인한다. 연결에 실패하면 Gateway의 리스너 이름과 `allowedRoutes`, 백엔드 Service를 확인한다. Jenkins UI에서는 시스템 메시지와 `services` 폴더를 확인한다. JCasC 적용이 실패하면 컨트롤러 로그에서 YAML 구문과 설정 키 중복을 확인한다. 차트가 생성하는 실행기 수, Jenkins URL, 관리자 이메일은 `controller` 아래의 차트 값에서 변경한다.

빌드 Pod가 시작하지 않으면 Pod 이벤트에서 스케줄링, Pod Security, 이미지 풀 오류를 확인한다. 컨트롤러가 Pod 생성 권한 오류를 보고하면 `build/jenkins-builder` RoleBinding을 확인한다.

```bash
kubectl -n build get pods
kubectl -n build describe pod "$BUILD_POD"
kubectl -n build logs "$BUILD_POD" -c kaniko
kubectl -n build get secret ghcr-push ghcr-pull cosign-key trivy-server-auth
```

## 버전 변경

| 대상 | 편집 위치 |
| --- | --- |
| Jenkins Helm 차트 `5.10.3` | [jenkins Application](../argocd/apps/jenkins.yaml)의 Helm 소스 `targetRevision` |
| 컨트롤러 이미지 `2.580.2-jdk21` | `values.yaml`의 `controller.image.tag` |
| 플러그인 | `values.yaml`의 `controller.installPlugins`, `controller.installLatestPlugins: false` |
| 에이전트 이미지 `3395.v6e5377b_0fb_3c-1-jdk21` | `values.yaml`의 `agent.image.tag`와 Kaniko Pod 템플릿의 `jnlp.image` |

컨트롤러 버전을 바꿀 때는 해당 버전에서 플러그인 의존성을 해석한 뒤 전체 버전 목록을 고정한다. 아래 예시의 `plugins.txt`에는 `controller.installPlugins`에 반영할 전체 목록을 한 줄에 `name:version` 하나씩 기록한다. 차트나 컨트롤러를 바꾼 경우 명령의 버전 인수도 함께 바꾼다.

```bash
jenkins-plugin-cli --jenkins-version 2.580.2 \
  --plugin-file plugins.txt --latest false --no-download --list
helm pull jenkins/jenkins --version 5.10.3 --destination /tmp
helm lint /tmp/jenkins-5.10.3.tgz -f values.yaml
helm template jenkins jenkins/jenkins --version 5.10.3 \
  -n cicd -f values.yaml > /tmp/jenkins-rendered.yaml
```

동기화 후 컨트롤러의 롤아웃과 `init` 컨테이너 로그를 확인한다.
