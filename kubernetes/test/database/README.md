# HeatWave MySQL 연결 스모크 테스트

OKE Pod에서 HeatWave MySQL의 사설 주소로 연결해 TLS와 계정 인증을 확인한다. [db-smoketest.yaml](db-smoketest.yaml)은 `default` 네임스페이스에서 MySQL 클라이언트를 실행해 서버 정보, 조회 가능한 데이터베이스, 접속 계정의 권한을 출력한다.

## 배포

저장소 루트에서 Bash로 실행한다. `kubectl get nodes`로 대상 OKE 클러스터에 접근할 수 있는지 확인한다. DB는 Terraform으로 배포되어 있어야 하며, 배포에 사용한 관리자 계정과 비밀번호가 필요하다. 다음 출력에서 사설 주소와 포트를 확인한다. 테스트 매니페스트는 포트 `3306`을 사용한다.

```bash
terraform -chdir=terraform output -raw heatwave_ip
terraform -chdir=terraform output -raw heatwave_port
```

Secret에는 관리자 계정 이름과 Terraform에 입력한 `db_admin_password` 값을 사용한다. 아래 명령의 `admin`은 [DB 모듈의 기본값](../../../terraform/modules/database/variables.tf)이다. 배포 시 계정 이름을 바꿨다면 해당 값으로 바꾼다.

```bash
read -r -s -p "db_admin_password: " DB_PASSWORD
printf '\n'

kubectl -n default create secret generic db-smoketest-creds \
  --from-literal=username=admin \
  --from-literal=password="$DB_PASSWORD"

unset DB_PASSWORD
```

Terraform 출력의 사설 주소를 매니페스트에 넣어 Pod를 배포한다.

```bash
HEATWAVE_IP=$(terraform -chdir=terraform output -raw heatwave_ip)

sed "s|<heatwave-private-ip>|$HEATWAVE_IP|" \
  kubernetes/test/database/db-smoketest.yaml \
  | kubectl apply -f -
```

## 검증

```bash
kubectl -n default get pod db-smoketest
kubectl -n default logs db-smoketest
```

로그에서 `TCP + handshake + auth + TLS`와 `schema + privileges` 두 검사가 각각 `=== exit=0 ===`으로 끝나는지 확인한다. 첫 번째 검사는 `--ssl-mode=REQUIRED`로 접속해 서버 정보와 인증된 계정을 조회한다. 두 번째 검사는 같은 연결 설정으로 `SHOW DATABASES`와 `SHOW GRANTS FOR CURRENT_USER()`를 실행한다.

연결이 시간 초과되면 [Terraform 네트워크 설정](../../../terraform/modules/networking/main.tf)의 워커 서브넷 egress와 DB 서브넷의 TCP 3306 ingress를 확인한다. 인증 오류가 나면 배포에 사용한 자격 증명으로 Secret을 다시 생성한다. Pod가 시작되지 않으면 `kubectl -n default describe pod db-smoketest`에서 이벤트를 확인한다.

Pod가 실행 중일 때 MySQL 세션을 직접 열어 `\s`로 SSL cipher를 확인할 수 있다.

```bash
kubectl -n default exec -it db-smoketest -- sh -c \
  'mysql -h "$DB_HOST" -P "$DB_PORT" -u "$DB_USER" --ssl-mode=REQUIRED'
```

## 정리

```bash
kubectl -n default delete pod db-smoketest
kubectl -n default delete secret db-smoketest-creds
```
