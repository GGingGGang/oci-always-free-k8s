# External Secrets Operator

ESO는 `external-secrets` 네임스페이스에서 실행되며 `auth`의 SecretStore와 ExternalSecret을 처리한다. OpenBao와 컨트롤러 네임스페이스는 Istio ambient 메시를 사용한다.

1. `namespaces`와 `platform-project`에서 네임스페이스와 차트 소스를 반영한다.
2. Argo CD에서 [external-secrets](../../platform/argocd/apps/external-secrets.yaml)를 동기화한다. 차트는 CRD, 컨트롤러, OpenBao의 TokenReview 권한을 생성한다.
3. [OpenBao 인증과 정책](../../platform/openbao/README.md#메일-시크릿-접근)을 준비하고 앱 저장소의 `manifests/auth`를 동기화한다.

```bash
kubectl -n external-secrets rollout status deploy/external-secrets
kubectl -n auth wait --for=condition=Ready secretstore/openbao externalsecret/auth-mail --timeout=180s
```

컨트롤러의 TokenRequest 권한은 앱 매니페스트의 `auth-mail-reader`로 제한한다. [차트 설정](values.yaml)
