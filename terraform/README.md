# Terraform

OCI에 OKE Basic Cluster와 ARM 워커 노드 풀을 구성한다. Terraform은 클러스터용 VCN과 서브넷, HeatWave MySQL, OpenBao 자동 언실용 KMS 키와 IAM 정책, Object Storage 버킷도 관리한다.

## 준비

- Terraform 1.12.0 이상
- OCI CLI와 `~/.oci/config`의 `DEFAULT` 프로필
- OCI API 키 파일, fingerprint, tenancy와 사용자 OCID, 리소스를 생성할 compartment OCID
- 워커에 등록할 SSH 공개키, MySQL 관리자 비밀번호, OKE API 접근을 허용할 CIDR
- 검증에 사용할 `kubectl`

배포할 계정과 리전의 무료 리소스 조건은 [Oracle Always Free 안내](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)에서 확인한다.

## 설치

아래 명령은 `terraform/` 디렉터리에서 실행한다. OCI Provider 인증은 `terraform.tfvars`에 입력한다. OCI CLI와 state 백엔드는 `~/.oci/config`의 `DEFAULT` 프로필을 사용한다.

### 1. 입력값 설정

```bash
cp terraform.tfvars.example terraform.tfvars
```

| 입력값 | 설정 |
| --- | --- |
| `tenancy_ocid`, `user_ocid`, `fingerprint`, `private_key_path`, `region` | OCI Provider 인증과 대상 리전. 예제의 키 경로는 `./secrets/oci-api-key.pem`이다. |
| `compartment_ocid` | OCI 리소스를 배치할 compartment |
| `ssh_authorized_keys` | 워커 노드에 등록할 SSH 공개키 내용 |
| `db_admin_password` | HeatWave MySQL 관리자 비밀번호 |
| `allowed_cidr` | OKE API 접근을 허용할 CIDR. 단일 IPv4 주소는 `/32`로 지정한다. |
| `kubernetes_version` | OKE 클러스터와 노드 풀의 Kubernetes 버전. 기본값은 `v1.34.2`다. |
| `object_storage_buckets` | 생성할 애플리케이션 버킷 목록. 기본값은 `["bao-snapshots"]`다. |
| `email_sender_address` | 회원가입 메일 등에 사용할 발신 주소. 기본값은 `null`이며 주소를 지정하면 해당 리전에 Email Delivery 리소스를 생성한다. |

`terraform.tfvars`, `*.local.*`, `*.pem`, `*.ppk`, `*.pub`는 Git 추적 제외 패턴에 포함된다. `db_admin_password`는 Terraform 출력에서 마스킹되며 state에 기록된다.

### 2. OCI Object Storage 백엔드 설정

Terraform은 `oci` 백엔드에 state를 저장한다. `terraform init` 전에 state 버킷을 생성한다. 백엔드 인증 프로필에는 state 객체 읽기·쓰기 권한이 필요하다. 버킷 버저닝을 활성화하면 이전 state 버전을 보관할 수 있다.

```bash
oci os bucket create --name tfstate \
  --compartment-id '<compartment-ocid>' --versioning Enabled

cp backend.hcl.example backend.local.hcl
oci os ns get
```

`backend.local.hcl`에 조회한 `namespace`와 버킷의 `region`을 입력한다. 예제는 버킷 `tfstate`, state 키 `oci-always-free-k8s/terraform.tfstate`, 인증 방식 `APIKey`를 사용한다.

### 3. 적용

적용 전에 대상 리전에서 지원하는 Kubernetes 버전과 노드 풀 이미지 옵션을 확인한다.

```bash
oci ce cluster-options get --cluster-option-id all
oci ce node-pool-options get --node-pool-option-id all
```

```bash
terraform init -backend-config=backend.local.hcl
terraform plan
terraform apply
```

기존 로컬 state를 이관하려면 `terraform init -backend-config=backend.local.hcl -migrate-state`로 초기화한다. 이관 후 `terraform plan`에 예상하지 않은 변경이 없는지 확인하고, 로컬 `terraform.tfstate*` 사본을 민감 정보로 관리한다.

### 4. kubeconfig 생성 및 확인

```bash
oci ce cluster create-kubeconfig \
  --cluster-id "$(terraform output -raw oke_cluster_id)" \
  --file ~/.kube/config \
  --region '<your-region>' \
  --token-version 2.0.0

terraform output
kubectl get nodes -o wide
kubectl get svc -A
```

`<your-region>`에는 클러스터를 생성한 리전을 입력한다. `kubectl get nodes`에서 워커 노드 2개가 `Ready`인지 확인한다.

## 모듈과 네트워크

| 모듈 | 관리 리소스 |
| --- | --- |
| `networking` | VCN `10.0.0.0/16`, 서브넷 4개, 라우트 테이블, Security List, Internet Gateway, NAT Gateway, Service Gateway |
| `oke` | OKE Basic Cluster, 공인 API 엔드포인트, A1.Flex 워커 노드 풀 |
| `database` | DB 서브넷의 HeatWave MySQL `MySQL.Free` 인스턴스. 데이터 스토리지 설정은 50 GB다. |
| `kms` | `DEFAULT` Vault와 OpenBao 자동 언실용 소프트웨어 보호 AES-256 키 |
| `iam` | OKE API용 NSG, tenancy의 `dg-oke-workers` Dynamic Group, KMS 키 사용 정책 |
| `object-storage` | 입력 목록의 애플리케이션 버킷. 버킷은 Standard 티어에 비공개로 생성하며 버저닝을 비활성화한다. |
| [`email-delivery`](modules/email-delivery/README.md) | 발신 도메인, DKIM 키, 승인 발신 주소. Cloudflare DNS 등록과 SMTP 연결은 모듈 안내를 따른다. |

`oke`는 `networking`의 서브넷과 `iam`의 NSG를 사용한다. `database`는 `networking`의 DB 서브넷을 사용한다. `iam`은 VCN과 `kms`의 언실 키 OCID를 참조한다. Dynamic Group은 대상 compartment의 인스턴스를 매칭하며, 정책은 인스턴스 신원에 해당 언실 키 하나를 대상으로 `use keys` 권한을 부여한다.

`object_storage_buckets = []`로 설정하면 애플리케이션 버킷 생성 없이 namespace와 S3 호환 엔드포인트를 조회할 수 있다. S3 호환 자격 증명이 필요한 소비처에는 OCI에서 별도로 발급한 Customer Secret Key를 설정한다.

| 서브넷 | CIDR | 유형 | 용도 |
| --- | --- | --- | --- |
| `subnet-oke-api` | `10.0.0.0/28` | 공개 | OKE API 엔드포인트 |
| `subnet-public` | `10.0.1.0/28` | 공개 | OCI Load Balancer |
| `subnet-workers` | `10.0.102.0/24` | 비공개 | OKE 워커 노드 |
| `subnet-db` | `10.0.201.0/28` | 비공개 | HeatWave MySQL |

- OKE는 Flannel Overlay를 사용한다. Pod CIDR은 `10.244.0.0/16`, Service CIDR은 `10.96.0.0/16`이다.
- 노드 풀은 `VM.Standard.A1.Flex` 2대를 배치한다. 각 노드에 2 OCPU와 12 GB 메모리를 할당한다. A1.Flex용 Oracle Linux 8 aarch64 이미지 조회 결과에서 가장 최근에 생성된 이미지를 선택한다. [노드 초기화 스크립트](./modules/oke/scripts/node_pool_init.sh)는 루트 파일시스템을 확장하고 인스턴스 메타데이터에서 받은 OKE 초기화 스크립트를 실행한다.
- 워커 서브넷의 인터넷 송신은 NAT Gateway를 거친다. Service Gateway는 이름이 `All `로 시작하는 리전의 서비스 목록 항목을 사용한다.
- OKE API 서브넷의 Security List는 워커 서브넷에서 오는 TCP 6443과 12250을 허용한다. OKE API에 연결한 NSG는 `allowed_cidr`에서 오는 TCP 6443, 80, 443을 허용한다. 공개 Load Balancer 서브넷의 Security List는 모든 IPv4 주소에서 오는 TCP 80과 443을 허용한다.
- DB 서브넷의 Security List는 워커 서브넷에서 오는 TCP 3306과 VCN으로 향하는 TCP 송신을 허용한다.

## 출력

| 출력 이름 | 용도 |
| --- | --- |
| `vcn_id`, `subnet_oke_api_id`, `subnet_pub_id`, `subnet_workers_id`, `subnet_db_id` | VCN과 서브넷 OCID |
| `oke_cluster_id`, `oke_cluster_endpoint`, `oke_node_pool_id` | kubeconfig 생성에 사용할 클러스터 OCID, 공인 API 엔드포인트, 노드 풀 OCID |
| `nsg_public_id` | OKE API에 연결한 NSG의 OCID |
| `heatwave_ip`, `heatwave_port` | HeatWave MySQL의 비공개 접속 주소와 포트 |
| `kms_unseal_key_id`, `kms_crypto_endpoint`, `kms_management_endpoint` | OpenBao 자동 언실용 KMS 키 OCID와 엔드포인트 |
| `object_storage_namespace`, `object_storage_s3_endpoint`, `object_storage_buckets` | Object Storage namespace, S3 호환 엔드포인트, 생성한 애플리케이션 버킷 목록 |
| `email_delivery` | Email Delivery 사용 시 승인 발신 주소, 리전 SMTP 엔드포인트, DKIM CNAME의 이름과 대상 |

S3 호환 엔드포인트 형식은 `https://<namespace>.compat.objectstorage.<region>.oraclecloud.com`이다.

## 설정 변경과 삭제

- `allowed_cidr`를 변경한 뒤 `terraform apply`로 OKE API의 NSG 규칙을 갱신한다.
- 워커와 DB는 [루트 모듈](./main.tf)이 조회한 첫 번째 Availability Domain(AD)을 사용한다. `Out of host capacity` 오류가 발생해 다른 AD에 배치하려면 `local.availability_domain`에서 AD 선택을 변경한다.
- MySQL 관리자 비밀번호를 변경할 때는 `terraform.tfvars`의 `db_admin_password`를 갱신하고 `terraform plan`에서 변경 내용을 확인한 뒤 적용한다.
- `terraform destroy`는 관리 리소스를 의존 관계의 역순으로 삭제한다. DB는 삭제 보호가 꺼져 있고, 자동 백업을 삭제하며, 최종 백업을 생성하지 않도록 설정되어 있다.

## CI

[Terraform CI](../.github/workflows/terraform-ci.yml)는 `terraform/**` 또는 워크플로 파일이 변경된 main 브랜치 push와 pull request에서 실행된다. 검사 명령은 `terraform fmt -check -recursive -diff`, `terraform init -backend=false`, `terraform validate`다.
