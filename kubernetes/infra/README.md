# Kubernetes 기반 인프라

OKE에 네임스페이스와 Pod 보안 정책을 준비하고, Istio Ambient 메시와 공개 Gateway를 구성한다. cert-manager는 Gateway의 TLS 인증서를 발급하고 external-dns는 Route의 호스트 이름을 Cloudflare DNS에 등록한다.

## 설치 순서

OKE 클러스터에 접속한 상태에서 시작한다. 세부 명령과 확인 방법은 각 설치 문서를 따른다.

1. [네임스페이스](namespaces/README.md)를 적용한다. 매니페스트에 Pod Security Admission(PSA), Ambient 메시 참여, 이미지 서명 검증에 사용할 라벨을 지정한다.
2. [Gateway API CRD](gateway-api/README.md)의 v1.5.0 Standard 매니페스트를 적용한다.
3. [Istio Ambient](istio/README.md)의 Helm 차트 네 개를 `istio-base`, `istiod`, `istio-cni`, `ztunnel` 순으로 설치한다.
4. [cert-manager](cert-manager/README.md)를 설치하고 ClusterIssuer와 Certificate를 적용한다. Cloudflare DNS-01 검증이 끝나 `istio-system/public-wildcard` Certificate가 `Ready=True`가 되면 다음 단계로 진행한다.
5. [공개 Gateway와 HTTP 리다이렉트](istio/README.md#설치)를 적용한다. Gateway는 OCI Network Load Balancer를 요청하고 HTTPS 리스너에 `istio-system/public-wildcard-tls` Secret을 사용한다.
6. [external-dns](external-dns/README.md)를 설치하고 Gateway에 연결된 HTTPRoute 또는 GRPCRoute의 호스트 이름이 Cloudflare DNS에 등록되는지 확인한다. 메일 발신 도메인은 [DKIM 레코드 동기화 절차](external-dns/README.md#email-delivery-dkim)를 따른다.

cert-manager와 external-dns는 각각의 네임스페이스에 만든 `cloudflare-api-token` Secret의 `api-token` 키를 참조한다. 토큰 준비와 Secret 생성은 각 설치 문서에서 안내한다.

## 별도 구성

[External Secrets Operator](external-secrets/README.md)는 OpenBao의 메일 자격 증명을 `auth` 네임스페이스에 동기화한다.

| 문서 | 역할 |
| --- | --- |
| [Metrics Server](metrics-server/README.md) | `kube-system`에서 리소스 메트릭 API를 제공한다. `kubectl top`과 HPA에서 사용한다. |
| [Tailscale 서브넷 라우터](tailscale/README.md) | `tailscale` 네임스페이스에 라우터를 수동으로 적용하고 tailnet에서 OKE에 사설로 접근한다. |
| [RBAC](rbac/README.md) | 각 컴포넌트가 사용하는 ServiceAccount와 권한 범위를 확인한다. |

## Argo CD로 관리

부트스트랩 후에는 [Argo CD 설치 및 동기화 안내](../platform/argocd/README.md)에 따라 네임스페이스, Istio, cert-manager, external-dns, Metrics Server Application을 동기화한다. Helm으로 수동 설치할 때는 [Application 매니페스트](../platform/argocd/apps/)에 지정한 차트 버전과 values를 사용한다. Gateway API CRD와 Tailscale은 각 설치 문서의 수동 적용 절차에 따라 관리한다.
