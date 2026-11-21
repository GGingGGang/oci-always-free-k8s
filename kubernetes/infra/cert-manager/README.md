# cert-manager

cert-manager는 Cloudflare DNS-01 검증으로 Let's Encrypt 인증서를 발급하고 갱신한다. [certificate.yaml](certificate.yaml)은 `ggang.cloud`와 `*.ggang.cloud`를 한 인증서에 담는다. [public-gateway](../istio/gateway.yaml)의 HTTPS 리스너 두 개가 `istio-system/public-wildcard-tls` Secret을 사용한다. HTTP 리다이렉트는 [http-redirect.yaml](../istio/http-redirect.yaml)에 선언되어 있다.

## 설정

- [cluster-issuer.yaml](cluster-issuer.yaml)은 `letsencrypt-staging`과 `letsencrypt-prod`를 선언한다. 두 발급자는 `cert-manager/cloudflare-api-token` Secret의 `api-token` 키를 참조한다. Certificate는 `letsencrypt-prod`를 사용한다.
- Certificate는 ECDSA P-256 개인 키를 사용하며 `rotationPolicy: Always`로 재발급 시 키를 교체한다. `duration: 2160h`를 요청하고 `renewBefore: 360h`로 만료 15일 전에 갱신을 시작하도록 설정한다.
- [values.yaml](values.yaml)은 cert-manager CRD와 Gateway API 지원을 활성화한다. DNS-01 자체 확인에는 `1.1.1.1:53`과 `8.8.8.8:53`을 사용한다. Prometheus 메트릭은 비활성화되어 있다.

## 설치

[네임스페이스](../namespaces/namespaces.yaml)와 [Gateway API CRD](../gateway-api/)를 먼저 적용한다. Cloudflare에서 `ggang.cloud` Zone에 `Zone: DNS: Edit`, `Zone: Zone: Read` 권한이 있는 cert-manager용 API 토큰을 준비한다. [Cloudflare DNS-01 안내](https://cert-manager.io/docs/configuration/acme/dns01/cloudflare/)

```bash
kubectl create secret generic cloudflare-api-token -n cert-manager \
  --from-literal=api-token='<your-cf-token>'
```

Argo CD에서는 [cert-manager](../../platform/argocd/apps/cert-manager.yaml)를 동기화하고, 컨트롤러와 웹훅이 준비되면 [cert-manager-resources](../../platform/argocd/apps/cert-manager-resources.yaml)를 동기화한다. 두 Application의 sync wave는 각각 `1`과 `3`이다.

Helm으로 수동 설치할 때는 이 디렉터리에서 실행한다. [Helm 설치 안내](https://cert-manager.io/docs/installation/helm/)

```bash
helm repo add jetstack https://charts.jetstack.io
helm repo update
helm install cert-manager jetstack/cert-manager -n cert-manager \
  --version v1.18.6 -f values.yaml --wait
kubectl apply -f cluster-issuer.yaml
kubectl apply -f certificate.yaml
```

## 발급 확인

```bash
kubectl get pods -n cert-manager
kubectl get clusterissuer
kubectl describe certificate public-wildcard -n istio-system
```

Certificate의 `Ready`가 `True`이면 인증서의 발급자, 유효기간, 도메인을 확인한다.

```bash
kubectl get secret public-wildcard-tls -n istio-system -o jsonpath='{.data.tls\.crt}' \
  | base64 -d | openssl x509 -noout -subject -issuer -dates -ext subjectAltName
```

발급이 진행되지 않으면 이벤트와 컨트롤러 로그를 확인한다.

```bash
kubectl describe certificaterequest -n istio-system
kubectl describe order -n istio-system
kubectl describe challenge -n istio-system
kubectl logs -n cert-manager -l app.kubernetes.io/component=controller --tail=100
```

## 운영

- staging에서 발급을 확인할 때는 별도 Certificate에 `letsencrypt-staging` 발급자와 별도 Secret 이름을 지정한다. [Let's Encrypt 발급 제한](https://letsencrypt.org/docs/rate-limits/)
- Cloudflare 토큰을 교체할 때는 `cert-manager/cloudflare-api-token`의 `api-token` 값을 갱신하고 다음 Challenge 상태를 확인한다.
- `crds.keep: true`는 Helm 제거 시 cert-manager CRD를 보존한다. chart를 올리기 전에 대상 버전의 절차를 확인한다. [업그레이드 안내](https://cert-manager.io/docs/installation/upgrade/)
- [Gateway API 사용 안내](https://cert-manager.io/docs/usage/gateway/)
