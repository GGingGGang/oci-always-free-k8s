# external-dns

external-dns는 Gateway의 HTTPRoute·GRPCRoute에서 서비스 주소를 읽고, [records/](records/)의 DNSEndpoint에서 메일 서명용 CNAME을 읽어 Cloudflare에 반영한다.

## 설정

- [values.yaml](values.yaml)의 소스는 `gateway-httproute`, `gateway-grpcroute`, `crd`다. `--exclude-target-net=10.0.0.0/8`은 해당 CIDR을 DNS 대상에서 제외한다.
- `policy: sync`는 소스에서 빠진 소유 레코드를 정리한다. TXT 소유자 ID는 `oci-oke`다. `--txt-new-format-only`를 사용해 DKIM CNAME의 소유권 TXT는 `cname-<selector>._domainkey.ggang.cloud`에 쓴다. 컨트롤러는 기존 Gateway 레코드의 이전 형식 TXT도 읽는다.
- [Argo CD Application](../../platform/argocd/apps/external-dns.yaml)은 chart `1.16.1`과 도메인 필터 `domainFilters[0]=ggang.cloud`를 지정한다.

## 설치

[external-dns 네임스페이스](../namespaces/namespaces.yaml)와 [Gateway API CRD](../gateway-api/)를 먼저 적용한다. Cloudflare에서 `ggang.cloud` Zone에 `Zone: DNS: Edit`, `Zone: Zone: Read` 권한이 있는 API 토큰을 준비한다. [Cloudflare 연동 안내](https://kubernetes-sigs.github.io/external-dns/latest/docs/tutorials/cloudflare/)

```bash
kubectl create secret generic cloudflare-api-token -n external-dns \
  --from-literal=api-token='<your-cf-token>'
```

Secret을 생성한 뒤 Argo CD에서 external-dns Application을 동기화한다. Helm으로 수동 설치할 때는 이 디렉터리에서 실행한다.

```bash
helm repo add external-dns https://kubernetes-sigs.github.io/external-dns/
helm repo update
helm install external-dns external-dns/external-dns -n external-dns \
  --version 1.16.1 -f values.yaml --set "domainFilters[0]=ggang.cloud" --wait
```

## Email Delivery DKIM

[DKIM 레코드](records/email-delivery-dkim.yaml)의 `dnsName`과 `targets`는 [Email Delivery 모듈](../../../terraform/modules/email-delivery/README.md)의 출력에서 가져온다. 발신 도메인이나 키를 바꿀 때는 새 CNAME을 Git에 반영한다. Cloudflare 프록시는 DNS only로 설정한다.

`main`에 반영하고 `platform-root`가 [external-dns-records Application](../../platform/argocd/apps/external-dns-records.yaml)을 등록하면, Argo CD에서 아래 순서로 수동 동기화한다. 첫 번째 동기화로 차트에 포함된 DNSEndpoint CRD와 컨트롤러 권한을 적용한다. CLI core 모드는 현재 컨텍스트의 네임스페이스가 `cicd`인 경우를 기준으로 한다.

```bash
argocd app sync external-dns --core
kubectl wait --for=condition=Established crd/dnsendpoints.externaldns.k8s.io --timeout=120s
kubectl -n external-dns rollout status deployment/external-dns --timeout=180s
argocd app sync external-dns-records --core
```

아래 조회 결과를 매니페스트의 `targets[0]`과 비교한 뒤 OCI Email Domain의 DKIM 상태가 `Active`인지 확인한다.

```bash
name=$(kubectl -n external-dns get dnsendpoint email-delivery-dkim -o jsonpath='{.spec.endpoints[0].dnsName}')
dig @1.1.1.1 +short CNAME "$name"
```

## DNS 등록 확인

```bash
kubectl get pods -n external-dns
kubectl logs -n external-dns -l app.kubernetes.io/name=external-dns --tail=50
```

[dns-smoketest.yaml](dns-smoketest.yaml)은 `edns-test.ggang.cloud`의 DNS 등록을 확인하는 HTTPRoute다. [public-gateway](../istio/gateway.yaml)의 `status.addresses`에 공개 주소가 표시되면 이 디렉터리에서 Route를 적용한다. Route의 `status.parents`에서 연결 상태를 확인하고 DNS 응답을 Gateway 주소와 비교한다.

```bash
kubectl apply -f dns-smoketest.yaml
kubectl get httproute external-dns-smoketest -n external-dns -o yaml
kubectl get gateway public-gateway -n istio-system -o yaml
kubectl logs -n external-dns -l app.kubernetes.io/name=external-dns --tail=30
nslookup edns-test.ggang.cloud 1.1.1.1
```

![DNS 조회 예시](./images/DNS.png)

확인 후 테스트 Route를 삭제하고 external-dns가 소유한 레코드의 삭제를 로그에서 확인한다.

```bash
kubectl delete -f dns-smoketest.yaml
kubectl logs -n external-dns -l app.kubernetes.io/name=external-dns --tail=30
```

## 운영

- Cloudflare 토큰을 교체할 때는 `external-dns/cloudflare-api-token`의 `api-token` 값을 갱신한다. 컨테이너가 토큰을 환경 변수로 읽으므로 Deployment를 재시작하고 동기화 로그를 확인한다.

  ```bash
  kubectl rollout restart deployment/external-dns -n external-dns
  kubectl rollout status deployment/external-dns -n external-dns
  ```

- Zone을 추가할 때는 API 토큰의 관리 범위와 Application의 `domainFilters`를 수정하고 동기화한다.
- `txtOwnerId`를 변경하기 전에 기존 DNS 레코드와 TXT 소유권의 이관 방법을 확인한다.
