# OCI Email Delivery

`terraform/terraform.tfvars`에 직접 관리하는 도메인의 발신 주소를 지정한다. 모듈은 주소의 도메인으로 Email Domain을 만들고, OCI가 생성한 DKIM 키와 해당 주소 하나를 승인 발신자로 등록한다. 발신자와 SMTP 엔드포인트는 Terraform의 `region`을 따른다. [OCI 승인 발신자 안내](https://docs.oracle.com/en-us/iaas/Content/Email/Reference/gettingstarted_topic-Create_an_approved_sender.htm)

```hcl
email_sender_address = "no-reply@example.com"
```

## 적용과 DNS 등록

1. `terraform/`에서 기존 백엔드 설정으로 `terraform init -backend-config=backend.local.hcl`을 실행한다. `terraform plan`에서 발신 도메인, DKIM, 승인 발신 주소를 확인한 뒤 변경을 적용한다.
2. `terraform output -json email_delivery`의 `dkim_cname.name`과 `dkim_cname.target`을 [DKIM 레코드](../../../kubernetes/infra/external-dns/records/email-delivery-dkim.yaml)의 `dnsName`과 `targets[0]`에 반영한다. DNS 이름은 소문자로 쓰고 끝의 점은 뺀다. [ExternalDNS 동기화 순서](../../../kubernetes/infra/external-dns/README.md#email-delivery-dkim)에 따라 적용하면 ExternalDNS가 Cloudflare에 DNS only CNAME을 등록한다.
3. OCI 콘솔의 해당 리전에서 Email Domain의 DKIM 서명 상태가 활성인지 확인한다. [OCI DKIM 설정 안내](https://docs.oracle.com/en-us/iaas/Content/Email/Tasks/managing_dkim-setup_email_domain_with_dkim.htm)

## svc-auth 연결

`SMTP_FROM`에는 출력의 `sender`를 사용한다. 발송 권한이 있는 IAM 사용자의 SMTP 자격증명을 별도로 발급하고, 출력의 `smtp_endpoint`와 조합해 `auth` 네임스페이스의 Secret에 `SMTP_URL`로 저장한다. 포트 587에서 STARTTLS를 사용한다. 앱 배포에는 `AUTH_MAIL_ENCRYPTION_KEY`와 `WEB_APP_URL`도 필요하다. [OCI SMTP 설정 안내](https://docs.oracle.com/en-us/iaas/Content/Email/Reference/gettingstarted.htm)
