# OpenBao

`data` 네임스페이스에서 시크릿을 관리하는 단일 Raft 서버다. OpenBao Helm 차트 0.28.5와 서버 이미지 2.6.0을 사용한다. OCI KMS 키와 워커 노드의 instance principal 권한으로 자동 봉인 해제한다. 서버와 저장소 준비 Job은 수동으로 배포한다.

## 공유 PVC 준비

OpenBao는 [NATS](../nats/)가 생성한 50Gi RWO PVC `data/nats-js-nats-0`의 `openbao` 디렉터리를 `/openbao/data`에 마운트한다. NATS는 같은 PVC의 `jetstream` 디렉터리를 사용한다. 필수 Pod affinity로 두 Pod를 같은 노드에 배치한다. 두 Pod 모두 `fsGroup: 1000`과 `fsGroupChangePolicy: OnRootMismatch`를 사용하므로 볼륨 루트의 그룹과 권한을 유지한다. 볼륨 전체의 여유 공간에는 두 서비스의 사용량이 모두 반영된다.

[NATS 배포](../nats/README.md#배포)를 먼저 완료한다. 기존 PVC를 쓰는 경우 NATS의 subPath 변경을 반영한 뒤 기존 스트림과 소비자 상태, 메시지 송수신을 확인한다. 아래 명령은 이 디렉터리에서 실행한다.

```bash
set -e
NATS_PV=$(kubectl get pvc -n data nats-js-nats-0 -o jsonpath='{.spec.volumeName}')
test -n "$NATS_PV"
kubectl patch pv "$NATS_PV" --type=merge -p '{"spec":{"persistentVolumeReclaimPolicy":"Retain"}}'
kubectl get pv "$NATS_PV"
kubectl apply -f storage-prepare.yaml
kubectl wait -n data --for=condition=complete job/openbao-storage-prepare --timeout=180s
kubectl logs -n data job/openbao-storage-prepare
kubectl delete job -n data openbao-storage-prepare
```

[준비 Job](storage-prepare.yaml)은 NATS와 같은 노드에서 실행된다. `jetstream` 디렉터리가 있으면 `openbao` 디렉터리를 만들고 소유권과 권한을 `100:1000:700`으로 설정한다. 이미 있는 디렉터리의 소유권이나 권한이 다르면 실패한다. Job이 실패하면 로그로 원인을 확인하고, 원인을 해결한 뒤 실패한 Job을 삭제하고 다시 실행한다.

`Retain` 정책은 PVC 삭제 시 PV와 OCI 볼륨을 보존한다. NATS를 제거하거나 PVC를 정리하기 전에 OpenBao의 사용 여부와 별도 백업을 확인한다.

## 설치

[Terraform](../../../terraform/)이 만든 KMS 키와 워커의 IAM 접근 권한이 필요하다. Terraform 출력을 [values.yaml](values.yaml)의 KMS 설정에 반영해 설치한다.

```bash
set -e
KEY_ID=$(terraform -chdir=../../../terraform output -raw kms_unseal_key_id)
CRYPTO=$(terraform -chdir=../../../terraform output -raw kms_crypto_endpoint)
MGMT=$(terraform -chdir=../../../terraform output -raw kms_management_endpoint)

sed -e "s|<your-kms-key-ocid>|${KEY_ID}|" \
    -e "s|<your-kms-crypto-endpoint>|${CRYPTO}|" \
    -e "s|<your-kms-management-endpoint>|${MGMT}|" values.yaml > values.local.yaml

helm repo add openbao https://openbao.github.io/openbao-helm
helm upgrade --install openbao openbao/openbao -n data --version 0.28.5 -f values.local.yaml
kubectl exec -n data openbao-0 -- bao status
```

새 설치에서 `Initialized=false`를 확인한 뒤 빈 저장소를 처음 사용하는 경우에만 초기화한다. 이전 설치의 데이터를 이관하는 경우 원본을 보존하고 Raft 스냅샷으로 복구를 준비한다.

```bash
set -e
BACKUP_DIR="$HOME/.local/share/openbao-bootstrap"
umask 077
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
test ! -e "$BACKUP_DIR/bootstrap.json"
set -C
kubectl exec -n data openbao-0 -- bao operator init -format=json > "$BACKUP_DIR/bootstrap.json"
set +C
chmod 600 "$BACKUP_DIR/bootstrap.json"
```

초기화 결과에는 복구 키와 초기 root 토큰이 들어 있다. Git과 동기화 폴더 밖에 접근을 제한해 보관한다. 자동 봉인 해제와 스냅샷 복구에 필요한 KMS 키와 IAM 권한도 유지한다.

## 확인

```bash
kubectl get pods -n data -o wide
kubectl exec -n data openbao-0 -- bao status
kubectl exec -n data openbao-0 -- stat -c '%u:%g:%a' /openbao/data
```

`Initialized=true`, `Sealed=false`, 저장소 `raft`, seal 유형 `ocikms`를 확인한다. OpenBao와 NATS는 같은 노드에 있어야 한다. 볼륨 보존을 시험할 때는 인증된 시험 값을 기록하고 공유 PVC를 그대로 둔 채 OpenBao Pod를 교체한다. 재시작 뒤 클러스터 ID, 시험 값, 자동 봉인 해제 상태를 확인한다. 데이터 이관이나 서버 설정 변경 시에는 StatefulSet의 갱신 전략과 실제 Pod 교체 여부를 확인한다.

클러스터 내부 API 주소는 `http://openbao.data.svc.cluster.local:8200`이다. OpenBao 리스너의 TLS가 꺼져 있으므로 Istio ambient에서 실제 호출 경로에 mTLS가 적용되는지 확인한다. Agent Injector와 `server.authDelegator`는 비활성화돼 있다.

## 백업

권한이 있는 CLI에서 Raft 스냅샷을 생성한다. 스냅샷에는 OpenBao 데이터만 들어 있으므로 JetStream 데이터는 별도로 보존한다.

```bash
bao operator raft snapshot save openbao.snap
```

스냅샷을 공유 PVC 밖에 보관하고 복구를 검증한다.

## 메일 시크릿 접근

KV v2 마운트 `secret`의 `auth/mail`에 `SMTP_URL`과 `AUTH_MAIL_ENCRYPTION_KEY`를 보관한다. 암호화 키는 32바이트를 Base64로 인코딩한 값이며 대기 메일 복호화에 사용한다. SMTP 자격 증명을 교체할 때는 `bao kv patch`로 해당 필드만 갱신한다.

인증된 관리 CLI에서 새 설치의 Kubernetes 인증을 구성한다. 서버는 Pod에 마운트된 ServiceAccount 토큰과 CA로 TokenReview를 수행한다.

```bash
bao auth enable kubernetes
bao write auth/kubernetes/config kubernetes_host=https://kubernetes.default.svc:443
bao policy write auth-mail auth-mail.hcl
bao write auth/kubernetes/role/auth-mail \
  bound_service_account_names=auth-mail-reader bound_service_account_namespaces=auth \
  audience=openbao token_policies=auth-mail token_ttl=10m token_max_ttl=15m
```

[읽기 정책](auth-mail.hcl)은 KV v2의 `secret/data/auth/mail`에만 적용된다. [ESO](../../infra/external-secrets/README.md)가 Kubernetes 인증으로 발급받은 토큰을 사용한다.
