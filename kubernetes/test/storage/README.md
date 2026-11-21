# OCI Block Volume CSI 스모크 테스트

OKE에서 `oci-bv` StorageClass로 볼륨을 동적 프로비저닝하고 Pod가 해당 볼륨에서 파일을 쓰고 읽을 수 있는지 확인한다.

## 배포

`kubernetes/test/storage` 디렉터리에서 실행한다. 대상 클러스터에 OCI Block Volume CSI 드라이버가 설치되어 있어야 한다. `kubectl get storageclass oci-bv`로 StorageClass가 등록되어 있는지 확인한다.

[csi-smoketest.yaml](csi-smoketest.yaml)은 `default` 네임스페이스에 50Gi `ReadWriteOnce` PVC와 이를 `/data`에 마운트하는 Pod를 만든다. Pod는 UID 1000으로 실행하며 볼륨의 `fsGroup`도 1000으로 지정한다.

```bash
kubectl apply -f csi-smoketest.yaml
```

## 검증

1. PVC의 `STATUS`가 `Bound`이고 `STORAGECLASS`가 `oci-bv`인지 확인한다.

   ```bash
   kubectl -n default get pvc csi-smoketest
   ```

2. Pod가 `Running`이고 `READY`가 `1/1`인지 확인한다.

   ```bash
   kubectl -n default get pod csi-smoketest
   ```

3. Pod가 마운트된 볼륨에 기록한 파일을 읽어 `csi-smoketest ok`가 출력되는지 확인한다.

   ```bash
   kubectl -n default exec csi-smoketest -- cat /data/hello
   ```

PVC나 Pod가 준비되지 않으면 `kubectl -n default describe pvc csi-smoketest`와 `kubectl -n default describe pod csi-smoketest`에서 이벤트를 확인한다.

## 정리

```bash
kubectl delete -f csi-smoketest.yaml
kubectl -n default get pvc csi-smoketest
```

PVC 조회 결과가 `NotFound`인지 확인한다. PVC에 연결됐던 PV가 남아 있으면 `kubectl get storageclass oci-bv`에서 `RECLAIMPOLICY`를 확인한다.
