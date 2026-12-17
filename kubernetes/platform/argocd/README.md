# Argo CD

Argo CD는 `cicd` 네임스페이스에 Helm으로 설치한다. 설치 뒤에는 `platform-root`가 이 저장소의 플랫폼 Application을 관리하고, 그중 `argocd` Application이 Argo CD 자체의 리소스를 동기화한다.

## 설치

`kubernetes/platform/argocd` 디렉터리에서 실행한다. `cicd` 네임스페이스가 없으면 [네임스페이스 매니페스트](../../infra/namespaces/namespaces.yaml)를 먼저 적용한다. Helm 릴리스 이름, 차트 버전, values는 [`argocd` Application](apps/argocd.yaml)과 맞춘다.

```bash
helm repo add argo https://argoproj.github.io/argo-helm
helm repo update
helm install argocd argo/argo-cd -n cicd --version 7.7.23 -f values.yaml --wait

kubectl -n cicd get pods -l app.kubernetes.io/part-of=argocd
kubectl -n cicd get svc argocd-server
```

[`values.yaml`](values.yaml)은 서버를 HTTP로 실행하고 `ClusterIP` 서비스로 노출한다. Dex, 알림, Redis HA는 비활성 상태이며, reconciliation 설정은 `180s`다.

## 관리자 비밀번호와 접속

관리자 비밀번호를 지정하거나 교체하려면 bcrypt 해시를 Git 밖에서 생성해 `argocd-secret`에 반영한다. 비밀번호 변경 시 `admin.passwordMtime`도 갱신한다.

```bash
read -rsp 'Argo CD admin password: ' ARGOCD_ADMIN_PASSWORD
printf '\n'
BCRYPT=$(argocd account bcrypt --password "$ARGOCD_ADMIN_PASSWORD")
unset ARGOCD_ADMIN_PASSWORD

kubectl -n cicd patch secret argocd-secret \
  -p "{\"stringData\":{\"admin.password\":\"${BCRYPT:?bcrypt hash required}\",\"admin.passwordMtime\":\"$(date -u +%FT%TZ)\"}}"
```

변경한 비밀번호로 로그인한 뒤 초기 비밀번호 Secret을 삭제한다.

```bash
kubectl -n cicd delete secret argocd-initial-admin-secret --ignore-not-found
```

tailnet에서 서비스 IP에 접근할 수 있으면 브라우저에서 `http://<argocd-server ClusterIP>`로 접속한다. 서비스 IP에 직접 접근할 수 없는 경우 아래 명령을 실행하고 `http://localhost:8080`으로 접속한다.

```bash
kubectl -n cicd port-forward svc/argocd-server 8080:80
```

CLI core 모드를 사용하려면 현재 kubeconfig 컨텍스트의 네임스페이스를 `cicd`로 설정한다.

```bash
kubectl config set-context --current --namespace=cicd
argocd app list --core
```

[`httproute.yaml`](httproute.yaml)은 주석 처리되어 있다. 공개 경로를 사용하려면 `istio-system/public-gateway`의 `https-wildcard` 리스너와 TLS 인증서를 확인하고, 경로의 주석을 해제해 `main`에 반영한 뒤 [`argocd-httproute` Application](apps/argocd-httproute.yaml)을 수동으로 동기화한다. 경로는 `argocd.ggang.cloud`의 요청을 `argocd-server:80`으로 전달한다.

## GitOps 부트스트랩

Argo CD 설치가 끝나면 [`project.yaml`](project.yaml)과 [`root.yaml`](root.yaml)을 순서대로 적용한다.

```bash
kubectl apply -f project.yaml
kubectl apply -f root.yaml
argocd app get platform-root --core
argocd app list --core
```

| Application | 관리 대상 | 동기화 |
| --- | --- | --- |
| `platform-root` | 이 저장소 `main` 브랜치의 [`apps/`](apps/)에 있는 Application | 자동 |
| `platform-project` | 이 저장소의 `project.yaml`에 정의된 `platform` AppProject | 자동 |
| `app-layer-root` | `k8s-gitops`의 `main` 브랜치에 있는 `argocd/project.yaml`과 `argocd/root.yaml` | 자동 |
| 그 외 플랫폼 Application | 각 Application에 선언된 차트 또는 매니페스트 | 수동 |

자동 동기화 Application 세 개는 `prune`과 `selfHeal`을 생략한다. `apps/`에서 자식 매니페스트를 삭제하면 해당 Application 오브젝트를 수동으로 정리한다.

[`app-layer-root`](apps/app-layer.yaml)는 `platform` AppProject에서 실행되며, `k8s-gitops`의 앱 프로젝트와 루트 Application을 배포한다. 이후 앱 레이어 Application의 정의와 동기화 정책은 `k8s-gitops`에서 관리한다.

## 플랫폼 Application 동기화

Helm 소스를 쓰는 Application은 각각의 `targetRevision`에 차트 버전을 고정하고, 이 저장소의 values 파일을 [`argocd` Application](apps/argocd.yaml)처럼 `$values`로 참조한다. 기존 릴리스를 편입할 때는 Application 이름을 Helm 릴리스 이름에 맞추고, 설치된 차트 버전과 values를 Application의 설정과 비교한다.

각 Application을 동기화하기 전에 변경 사항을 검토한다. 예를 들어 cert-manager는 다음과 같이 동기화한다.

```bash
argocd app diff cert-manager --core
argocd app sync cert-manager --core
```

플랫폼 워크로드 Application은 대부분 Sync를 실행할 때 `ServerSideApply=true`로 리소스를 적용한다. [`kyverno-policies` Application](apps/kyverno-policies.yaml)은 `syncPolicy`를 생략해 기본 적용 방식을 사용한다. [`trivy` Application](apps/trivy.yaml)은 [서버 인증 Secret과 디스크 준비](../trivy/README.md)를 마친 뒤 수동 동기화한다.

`argocd` 자체를 동기화할 때는 `argocd-secret`의 diff와 필드 소유권을 확인하고, 동기화 후 관리자 로그인을 검증한다.

### Sync wave

`platform-root`는 다음 순서로 자식 Application 오브젝트를 적용한다. 새 클러스터에서 자식을 수동 동기화할 때는 필요한 리소스가 준비됐는지 확인한다. 예를 들어 `cert-manager-resources`에는 cert-manager CRD가, `kyverno-policies`에는 Kyverno CRD가 먼저 필요하다.

| Wave | Application |
| --- | --- |
| 0 | `platform-project`, `namespaces` |
| 1 | `cert-manager`, `istio-base` |
| 2 | `external-dns`, `external-secrets`, `metrics-server`, `istiod`, `istio-cni`, `ztunnel` |
| 3 | `cert-manager-resources`, `external-dns-records`, `kps`, `jenkins-rbac` |
| 4 | `istio-gateway`, `jenkins`, `argocd`, `monitoring-resources`, `loki`, `tempo`, `trivy` |
| 5 | `jenkins-httproute`, `argocd-httproute`, `monitoring-httproute`, `app-layer-root`, `alloy` |
| 6 | `redis`, `nats`, `kyverno` |
| 7 | `kyverno-policies` |
