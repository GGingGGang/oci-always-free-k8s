# NATS JetStream

`data` 네임스페이스에서 앱 이벤트를 전달하는 단일 NATS 서버다. JetStream은 메시지를 파일에 저장하고, 소비자는 durable consumer와 명시적 ACK로 메시지를 재처리할 수 있다. 스트림과 소비자는 이 배포에서 생성하지 않으므로 각 앱의 배포·기동 절차에서 준비한다. 스트림별 `max_bytes`를 지정하면 한 스트림이 서버 전체 저장 한도를 소진하는 일을 막을 수 있다.

## 배포

[네임스페이스 구성](../../infra/namespaces/)의 `data` 네임스페이스와 `oci-bv` StorageClass를 준비한다. 파일 저장소에 50Gi PVC가 필요하다. 메트릭 수집에는 PodMonitor CRD와 [kube-prometheus-stack](../monitoring/kps/)이 필요하다. 차트가 생성하는 PodMonitor에는 `release: kps` 라벨을 붙인다.

[Argo CD Application](../argocd/apps/nats.yaml)은 Helm 차트 `nats/nats` 2.14.2와 이 디렉터리의 [values.yaml](values.yaml)을 읽는다. 변경을 반영하려면 `nats` Application을 수동 동기화한다. 서버 이미지는 `docker.io/library/nats:2.14.2-alpine`이다.

앱에서는 `nats://nats.data.svc.cluster.local:4222`로 접속한다. 현재 NATS 계정·사용자 인증 설정은 없다. 접근을 제한해야 하는 환경에서는 NATS 인증이나 Istio 접근 정책을 구성한다.

## JetStream 저장소

파일 저장소는 `data/nats-js-nats-0` PVC를 사용한다. 서버 전체 파일 저장 한도는 45Gi이며 메모리 저장소는 비활성화돼 있다. 같은 PVC를 사용하는 [OpenBao](../openbao/)의 사용량을 포함해 볼륨 전체의 여유 공간을 확인한다.

NATS 컨테이너는 PVC의 `jetstream` 디렉터리를 `/data/jetstream`에 마운트해 기존 파일 경로를 보존한다. 컨테이너 패치는 세 번째 볼륨 마운트의 이름이 `nats-js`인지 검사한 뒤 변경한다. 차트를 업그레이드할 때 매니페스트를 렌더링해 저장 경로와 PVC 연결을 확인한다.

NATS와 OpenBao는 필수 Pod affinity로 같은 노드에 배치된다. 두 Pod는 `fsGroup: 1000`과 `fsGroupChangePolicy: OnRootMismatch`를 사용한다. 공유 PV는 `Retain`으로 설정한다. PVC 정리나 볼륨 권한 변경 전에는 두 서비스의 사용 여부와 백업을 확인한다. OpenBao용 디렉터리 생성과 PV의 `Retain` 설정은 [공유 PVC 준비 절차](../openbao/README.md#공유-pvc-준비)를 따른다.

## 확인

```bash
kubectl get pod,svc,pvc -n data -l app.kubernetes.io/name=nats
kubectl exec -n data nats-0 -c nats -- wget -qO- localhost:8222/jsz
```

배포나 Pod 재시작 뒤 기존 스트림과 durable consumer의 처리 위치가 유지되는지 확인하고, 앱에서 메시지 송수신을 시험한다. JetStream 상태는 임시 CLI Pod로 조회할 수 있다.

```bash
kubectl -n data run natsbox --rm -it --restart=Never \
  --image=docker.io/natsio/nats-box:0.19.7 -- \
  nats -s nats://nats:4222 server report jetstream
```
