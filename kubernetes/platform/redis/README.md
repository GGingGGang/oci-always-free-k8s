# Redis 캐시

[redis.yaml](redis.yaml)은 `data` 네임스페이스에 Redis Deployment, ConfigMap, ClusterIP Service를 배포한다. 앱은 클러스터 DNS 주소 `redis.data.svc.cluster.local:6379`로 접속한다.

## 설치

[네임스페이스 매니페스트](../../infra/namespaces/namespaces.yaml)로 `data`를 준비한다. 이 네임스페이스에는 Pod Security Admission의 `baseline` 정책과 Istio ambient 라벨이 설정되어 있다.

[Argo CD의 `redis` Application](../argocd/apps/redis.yaml)은 이 디렉터리의 YAML을 읽는다. Application이 등록되면 수동으로 동기화한다.

```bash
argocd app sync redis
```

매니페스트를 직접 적용할 때는 `kubernetes/platform/redis` 디렉터리에서 실행한다.

```bash
kubectl apply -f redis.yaml
```

Deployment는 `docker.io/redis:8.6.4-alpine` 이미지를 사용한다. 이미지 태그를 바꿀 때 ARM64 지원 여부를 확인한다.

```bash
docker manifest inspect docker.io/redis:8.6.4-alpine | grep arm64
```

## 검증

Service와 Pod 상태를 확인한다. `PING`에는 `PONG`이 돌아오며 메모리 축출 정책은 `allkeys-lru`로 표시된다.

```bash
kubectl get pods,svc -n data -l app.kubernetes.io/name=redis
kubectl exec -n data deploy/redis -- redis-cli ping
kubectl exec -n data deploy/redis -- redis-cli config get maxmemory-policy
```

ztunnel에 Redis 워크로드가 등록되면 다음 출력에서 `HBONE`을 확인할 수 있다.

```bash
istioctl ztunnel-config workloads -n data | grep redis
```

## 운영 설정

- Redis는 복제본 1개로 실행한다. `/data`는 `emptyDir`를 사용하며 `save ""`와 `appendonly no`로 RDB·AOF 저장을 끈다. Redis 프로세스가 재시작하면 캐시가 비워진다.
- Redis의 `maxmemory`는 `256mb`이고, 한도에 도달하면 `allkeys-lru` 정책으로 키를 제거한다. 컨테이너 메모리 한도는 `384Mi`다. 캐시 한도를 올릴 때는 Redis 자체 메모리 사용량을 고려해 컨테이너 한도도 함께 점검한다.
- 프로세스는 UID/GID `999`로 실행한다. 루트 파일시스템은 읽기 전용이며 `fsGroup: 999`로 `/data`에 쓰기 권한을 부여한다. Linux capabilities를 모두 제거하고 seccomp `RuntimeDefault`를 사용한다.
- Redis는 비밀번호 없이 내부 Service로 응답한다. Istio ambient의 전송 보호와 호출자 접근 제어는 별도 설정이다.
