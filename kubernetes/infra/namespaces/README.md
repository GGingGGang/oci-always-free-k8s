# 네임스페이스

[네임스페이스 매니페스트](./namespaces.yaml)에서 배포 경계와 Pod Security Admission(PSA), Istio ambient, 이미지 서명 검증에 사용할 라벨을 관리한다.

OKE 클러스터에 접근할 수 있는 상태에서 저장소 루트에서 실행한다.

```bash
kubectl apply -f kubernetes/infra/namespaces/namespaces.yaml
```

부트스트랩 이후에는 Argo CD의 [`namespaces` Application](../../platform/argocd/apps/namespaces.yaml)이 같은 경로를 관리한다. 네임스페이스 추가나 라벨 변경은 매니페스트에 반영한다.

## 네임스페이스별 설정

| 네임스페이스 | 용도 | PSA `enforce` | PSA `warn` | Ambient | `verify-images` |
| --- | --- | --- | --- | --- | --- |
| `istio-system` | Istio 구성요소와 Gateway | — | — | — | — |
| `cert-manager` | cert-manager | — | — | — | — |
| `external-dns` | external-dns | — | — | — | — |
| `cicd` | Argo CD, Jenkins | `baseline` | `restricted` | 사용 | — |
| `build` | Kaniko 빌드 Pod | `privileged` | — | — | — |
| `monitoring` | kube-prometheus-stack, Loki, Tempo, Alloy | `baseline` | `restricted` | — | — |
| `vault` | 이전 OpenBao 네임스페이스 | `baseline` | `restricted` | 사용 | — |
| `tailscale` | Tailscale 서브넷 라우터 | `baseline` | `restricted` | — | — |
| `app` | 데모 워크로드 | `restricted` | `restricted` | 사용 | — |
| `core`, `batch`, `auth`, `notify`, `web` | 서비스 워크로드 | `restricted` | `restricted` | 사용 | `"true"` |
| `data` | Redis, NATS, OpenBao | `baseline` | `restricted` | 사용 | — |
| `kyverno` | Kyverno 정책 엔진 | `baseline` | `restricted` | — | — |

대시는 매니페스트에 해당 라벨이 없음을 뜻한다. 명시한 PSA 버전은 모두 `latest`다.

Jenkins 컨트롤러는 `cicd`에 두고 Kaniko 빌드 Pod는 `build`에 배치해 서로 다른 PSA 정책을 적용한다. [Jenkins RBAC 매니페스트](../../platform/jenkins/rbac.yaml)

## 서비스 네임스페이스 추가

`external-secrets`는 PSA `restricted`와 Istio ambient를 적용해 ESO가 메시 안에서 OpenBao에 접속하도록 한다.

기존 서비스 네임스페이스와 같은 정책을 적용할 경우 PSA `enforce`와 `warn`을 `restricted`로 설정하고 `istio.io/dataplane-mode: ambient`를 지정한다.

이미지 서명 검증 대상이면 `verify-images: "true"`를 추가한다. Kyverno의 `verify-svc-image-signature` 정책은 이 라벨이 있는 네임스페이스에서 `ghcr.io/ggingggang/svc-*` 이미지의 서명을 검사한다. 라벨을 적용하기 전에 배포할 이미지의 서명을 확인한다. [Kyverno 정책 매니페스트](../../platform/kyverno/policies/verify-image-signature.yaml)

## 적용 확인

```bash
kubectl get ns -L pod-security.kubernetes.io/enforce,pod-security.kubernetes.io/warn,istio.io/dataplane-mode,verify-images
istioctl ztunnel-config workloads
```

Ambient를 사용하는 Pod는 ztunnel 워크로드 목록의 프로토콜 열에서 `HBONE`을 확인한다. PSA `enforce` 정책으로 Deployment의 Pod 생성이 거부되면 해당 네임스페이스의 이벤트나 ReplicaSet에서 `FailedCreate` 메시지를 확인한다.
