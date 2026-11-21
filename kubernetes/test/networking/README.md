# NLB 스모크 테스트

OKE에서 OCI Network Load Balancer가 생성되고 TCP 80으로 들어온 HTTP 요청이 nginx Pod의 8080 포트까지 도달하는지 확인한다. [nlb-smoketest.yaml](nlb-smoketest.yaml)은 `default` 네임스페이스에 Deployment와 `LoadBalancer` Service를 만든다. Service의 OCI 어노테이션은 로드 밸런서 유형을 `nlb`, shape를 `flexible`로 지정한다.

## 배포

`kubernetes/test/networking` 디렉터리에서 실행한다. 먼저 `kubectl get nodes`로 대상 클러스터에 접근할 수 있는지 확인한다.

```bash
kubectl apply -f nlb-smoketest.yaml
```

## 검증

1. Pod가 `Running`이고 `READY`가 `1/1`인지 확인한다.

   ```bash
   kubectl -n default get pods -l app.kubernetes.io/name=nlb-smoketest
   ```

2. Service의 `EXTERNAL-IP`에 IP가 표시되면 `Ctrl+C`로 조회를 종료한다.

   ```bash
   kubectl -n default get svc nlb-smoketest -w
   ```

3. 할당된 IP로 요청해 HTTP `200 OK`와 nginx 기본 페이지가 반환되는지 확인한다.

   ```bash
   NLB_IP=$(kubectl -n default get svc nlb-smoketest -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
   curl -i "http://$NLB_IP/"
   ```

`EXTERNAL-IP`가 계속 `<pending>`이면 `kubectl -n default describe svc nlb-smoketest`의 이벤트를 확인한다. IP가 할당됐지만 응답을 받지 못하면 아래 명령으로 Service의 백엔드 주소와 Pod 로그를 확인한다.

```bash
kubectl -n default get endpointslices -l kubernetes.io/service-name=nlb-smoketest
kubectl -n default logs -l app.kubernetes.io/name=nlb-smoketest
```

## 정리

```bash
kubectl delete -f nlb-smoketest.yaml
```
