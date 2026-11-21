# Gateway API CRD

Gateway API v1.5.0 Standard 채널 CRD를 설치한다. [Istio Gateway](../istio/README.md), [cert-manager](../cert-manager/README.md), [external-dns](../external-dns/README.md)를 구성하기 전에 적용한다.

## 설치

```bash
kubectl apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.5.0/standard-install.yaml
```

## 검증

```bash
kubectl get crd gatewayclasses.gateway.networking.k8s.io gateways.gateway.networking.k8s.io \
  httproutes.gateway.networking.k8s.io grpcroutes.gateway.networking.k8s.io \
  tlsroutes.gateway.networking.k8s.io backendtlspolicies.gateway.networking.k8s.io \
  referencegrants.gateway.networking.k8s.io listenersets.gateway.networking.k8s.io \
  -o custom-columns='NAME:.metadata.name,VERSION:.metadata.annotations.gateway\.networking\.k8s\.io/bundle-version'
```

CRD 8개의 `VERSION`이 모두 `v1.5.0`인지 확인한다.

## 업그레이드

대상 릴리스의 변경 사항과 Istio 호환 범위를 확인한 뒤 Standard 채널 매니페스트를 `--server-side`로 적용한다. CRD를 삭제하면 그 CRD에 속한 리소스도 삭제된다. [Gateway API v1.5.0 릴리스](https://github.com/kubernetes-sigs/gateway-api/releases/tag/v1.5.0)
