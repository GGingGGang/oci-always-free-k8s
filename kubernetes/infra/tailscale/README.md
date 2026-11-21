# Tailscale 서브넷 라우터

[tailscale-router](deployment.yaml)는 tailnet에 `oke-vcn-router`로 등록되는 단일 Pod다. OCI VCN 대역 `10.0.0.0/16`과 Kubernetes Service 대역 `10.96.0.0/16`을 광고한다. 접속 기기는 tailnet 정책에서 허용된 주소로 접속할 수 있다. [Tailscale 서브넷 라우터](https://tailscale.com/kb/1019/subnets)

## 설정

- [deployment.yaml](deployment.yaml)은 `tailscale/tailscale:v1.92.4`를 userspace 모드에서 실행한다. Pod는 비루트 계정을 사용하며 `TS_ACCEPT_DNS=false`로 tailnet DNS 설정을 받지 않는다. [Kubernetes에서 Tailscale 사용](https://tailscale.com/kb/1185/kubernetes), [userspace 라우팅](https://tailscale.com/docs/reference/kernel-vs-userspace-routers)
- 노드 상태는 `tailscale/tailscale-state` Secret에 저장한다. [rbac.yaml](rbac.yaml)은 `tailscale` 서비스 계정에 네임스페이스 내 Secret 생성 권한과 `tailscale-state`의 조회·갱신·패치 권한을 부여한다.

## 설치

[네임스페이스 매니페스트](../namespaces/namespaces.yaml)의 `tailscale` 네임스페이스를 먼저 적용한다. 아래 명령은 이 디렉터리에서 실행한다.

### tailnet 정책과 인증 키

Tailscale 관리 콘솔의 Access Controls에서 기존 정책에 아래 설정을 병합한다. 접속할 사용자나 기기가 대상 주소와 포트에 접근할 수 있도록 액세스 규칙도 확인한다. [태그 설정](https://tailscale.com/kb/1068/tags), [서브넷 라우트와 접근 규칙](https://tailscale.com/kb/1019/subnets)

```json
{
  "tagOwners": {
    "tag:k8s-router": ["autogroup:admin"]
  },
  "autoApprovers": {
    "routes": {
      "10.0.0.0/16": ["tag:k8s-router"],
      "10.96.0.0/16": ["tag:k8s-router"]
    }
  }
}
```

인증 키를 발급할 때 Deployment의 `--advertise-tags`에 지정된 `tag:k8s-router`를 선택한다. 같은 키로 재등록해야 하면 재사용 설정과 유효기간을 확인한다.

### 매니페스트 적용

```bash
kubectl create secret generic tailscale-auth -n tailscale \
  --from-literal=authkey='<your-tskey-auth>'
kubectl apply -f rbac.yaml
kubectl apply -f deployment.yaml
```

관리 콘솔의 Machines에서 `oke-vcn-router` 등록과 두 CIDR의 승인 상태를 확인한다.

## 접속 확인

```bash
kubectl get pods -n tailscale
kubectl logs -n tailscale deploy/tailscale-router --tail=30
```

접속 기기에서 Tailscale에 로그인하고 서브넷 라우트 수락을 확인한다. Linux에서는 `tailscale set --accept-routes=true`로 설정한다. 아래 명령의 서비스 IP는 대상 ClusterIP로 바꾼다.

```bash
tailscale status
tailscale ping oke-vcn-router
nc -vz "$(terraform -chdir=../../../terraform output -raw heatwave_ip)" 3306
curl -I 'http://<argocd-server-cluster-ip>'
```

OKE API의 사설 엔드포인트는 별도 kubeconfig 파일로 연결을 확인한다. Terraform 출력과 사용하는 OCI 리전을 지정한다.

```bash
oci ce cluster create-kubeconfig \
  --cluster-id "$(terraform -chdir=../../../terraform output -raw oke_cluster_id)" \
  --file ~/.kube/oke-private \
  --region '<your-region>' \
  --token-version 2.0.0 \
  --kube-endpoint PRIVATE_ENDPOINT
kubectl --kubeconfig ~/.kube/oke-private get namespaces
```

## 운영

- 연결 경로는 `tailscale ping oke-vcn-router`와 `tailscale netcheck`로 확인한다. ping 결과에 `via DERP`가 표시되면 릴레이를 경유하고 있다. [연결 성능 점검](https://tailscale.com/docs/reference/troubleshooting/poor-performance-tailnet)
- 노드를 새로 등록할 때는 `tailscale-auth`의 `authkey`와 `tag:k8s-router` 태그를 확인한다. 키를 교체한 뒤 Pod에 적용할 때는 `kubectl rollout restart deployment/tailscale-router -n tailscale`을 실행한다.
