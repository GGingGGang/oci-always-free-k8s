# RBAC

ServiceAccount와 권한 매니페스트는 해당 컴포넌트의 디렉터리에서 관리한다. Jenkins를 설치할 때는 `jenkins-rbac`를 먼저 동기화해 ServiceAccount와 권한을 준비한 뒤 `jenkins`를 동기화한다. [Jenkins RBAC Application](../../platform/argocd/apps/jenkins-rbac.yaml) · [Jenkins Application](../../platform/argocd/apps/jenkins.yaml)

## 선언된 권한

| 컴포넌트와 ServiceAccount | 범위와 권한 | 설정 |
| --- | --- | --- |
| ExternalDNS `external-dns/external-dns` | `crd` 소스를 활성화하면 차트의 ClusterRole이 `dnsendpoints`에 `get`, `list`, `watch`, `dnsendpoints/status`에 `*`를 부여한다. | [ExternalDNS Helm 값](../external-dns/values.yaml) |
| Jenkins `cicd/jenkins` | `cicd`의 `jenkins-agent` Role. `pods`, `pods/exec`, `pods/log`에 `create`, `delete`, `get`, `list`, `patch`, `update`, `watch`. ConfigMap과 Secret에 `get`, `list`, `watch`. Event에 `watch`. | [Jenkins RBAC](../../platform/jenkins/rbac.yaml) |
| Jenkins `cicd/jenkins` | `build`의 `jenkins-builder` Role. `pods`, `pods/exec`, `pods/log`에 `create`, `delete`, `get`, `list`, `patch`, `update`, `watch`. Event에 `watch`. | [Jenkins RBAC](../../platform/jenkins/rbac.yaml) |
| Kaniko `build/kaniko-builder` | 빌드 Pod의 ServiceAccount. 토큰 자동 마운트를 끈다. | [Jenkins RBAC](../../platform/jenkins/rbac.yaml) |
| Tailscale `tailscale/tailscale` | `tailscale`의 `tailscale-state` Role. 네임스페이스 내 Secret에 `create`, `tailscale-state` Secret에 `get`, `update`, `patch`. | [Tailscale RBAC](../tailscale/rbac.yaml) |
| Alloy `monitoring/alloy` | `app`, `web`, `auth`, `core`, `batch`, `notify`에서 Pod에 `get`, `list`, `watch`, `pods/log`에 `get`. | [Alloy Helm 값](../../platform/monitoring/alloy/values.yaml) |
| Loki | Helm에서 RBAC 범위를 네임스페이스로 설정하며 Pod와 ServiceAccount에서 토큰 자동 마운트를 끈다. | [Loki Helm 값](../../platform/monitoring/loki/values.yaml) |
| OpenBao `data/openbao` | Kubernetes 인증을 위해 `tokenreviews`에 `create` 권한을 부여한다. | [ESO Helm 값](../external-secrets/values.yaml) |
| ESO `external-secrets/external-secrets` | `auth`에서 Secret과 동기화 리소스를 관리하고 앱의 RoleBinding으로 `auth-mail-reader` 토큰을 요청한다. | [ESO 구성](../external-secrets/README.md) |

## 권한 확인

```bash
kubectl get rolebinding,clusterrolebinding -A
kubectl auth can-i create pods --as=system:serviceaccount:cicd:jenkins -n cicd
kubectl auth can-i create pods --as=system:serviceaccount:cicd:jenkins -n build
kubectl auth can-i --list --as=system:serviceaccount:cicd:jenkins -n build
kubectl get clusterrolebinding -o json | jq '.items[] | select(.roleRef.name == "cluster-admin") | {name: .metadata.name, subjects: .subjects}'
```

`--as`로 ServiceAccount의 권한을 확인하려면 명령을 실행하는 계정에 impersonation 권한이 있어야 한다. 마지막 명령은 `cluster-admin`에 대한 직접 바인딩을 찾는다. 다른 Role을 통한 권한은 해당 계정의 유효 권한을 확인한다.

## 권한 변경

- 단일 네임스페이스의 리소스는 Role과 RoleBinding으로 권한을 부여한다. 여러 네임스페이스에서 같은 규칙을 재사용할 때는 ClusterRole을 만들고 필요한 각 네임스페이스에서 RoleBinding으로 연결한다. Node 같은 클러스터 범위 리소스에는 ClusterRole과 ClusterRoleBinding을 사용한다.
- Role과 바인딩에는 `jenkins-agent`처럼 컴포넌트와 용도가 드러나는 이름을 사용한다. ServiceAccount에는 담당하는 리소스와 동작만 부여한다.
- Secret 권한은 필요한 동작으로 좁히고 이름을 알면 `resourceNames`로 범위를 제한한다. `list`와 `watch`를 이름으로 제한하면 클라이언트도 `metadata.name` 필드 셀렉터를 보내야 한다. 일반적인 Pod의 볼륨이나 환경 변수로 Secret을 주입하는 데 Pod의 ServiceAccount에 Secret 읽기 권한을 부여할 필요는 없다.
- 커스텀 리소스는 해당 API 그룹과 리소스 이름을 선언하고 리소스의 범위에 맞는 Role 또는 ClusterRole을 사용한다.
- Kubernetes API를 호출하지 않는 Pod는 Pod 또는 ServiceAccount에 `automountServiceAccountToken: false`를 설정한다.
- 기존 바인딩을 교체할 때는 새 Role과 바인딩을 적용하고 API 호출과 워크로드 동작을 검증한 뒤 이전 바인딩을 제거한다.
