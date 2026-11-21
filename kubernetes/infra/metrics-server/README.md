# Metrics Server

`kubectl top`과 CPU·메모리 기준 HPA에 필요한 `metrics.k8s.io` API를 제공한다.

[values.yaml](values.yaml)은 복제본 1개, CPU 요청 25m, 메모리 요청 100Mi와 한도 200Mi를 지정한다. `--kubelet-insecure-tls`를 설정해 kubelet에 HTTPS로 연결할 때 서버 인증서 검증을 생략한다.

## 설치

[Argo CD Application](../../platform/argocd/apps/metrics-server.yaml)은 차트 `3.13.1`을 `kube-system`에 배포한다. 수동 설치 시 저장소 루트에서 실행한다.

```bash
helm repo add metrics-server https://kubernetes-sigs.github.io/metrics-server/
helm repo update

helm upgrade --install metrics-server metrics-server/metrics-server \
  -n kube-system --version 3.13.1 -f kubernetes/infra/metrics-server/values.yaml --wait
```

## 검증

```bash
kubectl get deploy metrics-server -n kube-system
kubectl get apiservice v1beta1.metrics.k8s.io
kubectl top nodes
kubectl top pods -A
```

Deployment가 준비됐고 APIService의 `AVAILABLE`이 `True`인지 확인한다. 첫 수집이 끝나면 `kubectl top`에 CPU와 메모리 사용량이 표시된다. 수집이 계속 실패하면 APIService 상태와 Metrics Server 로그를 확인한다.

```bash
kubectl describe apiservice v1beta1.metrics.k8s.io
kubectl logs -n kube-system deployment/metrics-server --tail=100
```
