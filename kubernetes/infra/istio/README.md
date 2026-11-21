# Istio Ambient

Istio 1.29.3을 Ambient 모드로 설치한다. [네임스페이스 매니페스트](../namespaces/namespaces.yaml)의 `istio.io/dataplane-mode: ambient` 라벨로 메시에 참여할 워크로드의 네임스페이스를 지정한다.

[Gateway 매니페스트](gateway.yaml)는 OCI Network Load Balancer(NLB)를 요청하고 소스 IP 보존을 설정한다.

| 리스너 | 포트 | 호스트 | 동작 |
|---|---:|---|---|
| `http` | 80 | 전체 | HTTPS로 308 리다이렉트 |
| `https-apex` | 443 | `ggang.cloud` | TLS 종료 |
| `https-wildcard` | 443 | `*.ggang.cloud` | TLS 종료 |

두 HTTPS 리스너는 apex와 와일드카드 도메인을 포함하는 인증서의 `public-wildcard-tls` Secret을 참조한다. 모든 리스너는 다른 네임스페이스의 경로 연결을 허용한다. [리다이렉트 HTTPRoute](http-redirect.yaml)는 `http` 리스너에 연결하며 308 응답으로 요청 메서드를 유지한다.

## 설치

[Gateway API CRD](../gateway-api/README.md)를 설치하고 [`istio-system`](../namespaces/namespaces.yaml) 네임스페이스를 생성한다. Gateway를 적용하기 전에 [cert-manager](../cert-manager/README.md)의 `istio-system/public-wildcard` Certificate가 `Ready=True`인지 확인한다.

[Argo CD Application](../../platform/argocd/apps/)은 아래와 같은 차트 버전, values 파일과 Gateway 매니페스트를 사용한다. 수동 설치 시 이 디렉터리에서 실행한다.

```bash
helm repo add istio https://istio-release.storage.googleapis.com/charts
helm repo update

helm install istio-base istio/base   -n istio-system --version 1.29.3 -f base.values.yaml    --wait
helm install istiod     istio/istiod -n istio-system --version 1.29.3 -f istiod.values.yaml  --wait
helm install istio-cni  istio/cni    -n istio-system --version 1.29.3 -f cni.values.yaml     --wait
helm install ztunnel    istio/ztunnel -n istio-system --version 1.29.3 -f ztunnel.values.yaml --wait

kubectl apply -f gateway.yaml -f http-redirect.yaml
```

## 검증

```bash
kubectl get pods -n istio-system
kubectl get gatewayclass istio
kubectl get gateway public-gateway -n istio-system
kubectl get deployment,svc -n istio-system -l gateway.networking.k8s.io/gateway-name=public-gateway
kubectl describe httproute http-to-https-redirect -n istio-system
```

Gateway의 `PROGRAMMED`가 `True`이고 주소가 할당됐는지, 리다이렉트 경로의 `Accepted`가 `True`인지 확인한다. NLB IP에 접근할 수 있는 환경에서 아래 명령을 실행한다.

```bash
GATEWAY_IP=$(kubectl get gateway public-gateway -n istio-system -o jsonpath='{.status.addresses[0].value}')

curl -sSI --resolve "ggang.cloud:80:${GATEWAY_IP}" http://ggang.cloud/
curl -sSI --resolve "ggang.cloud:443:${GATEWAY_IP}" https://ggang.cloud/
curl -sSI --resolve "test.ggang.cloud:443:${GATEWAY_IP}" https://test.ggang.cloud/
```

HTTP 응답에서 `308`과 `Location: https://ggang.cloud/`를 확인한다. 두 HTTPS 호스트는 인증서 검증을 통과해야 한다. 연결된 HTTPS 경로가 없으면 `404`가 반환될 수 있다.
