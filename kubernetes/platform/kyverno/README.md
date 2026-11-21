# Kyverno

Kyverno는 `verify-images: "true"` 라벨이 붙은 네임스페이스에서 Pod를 생성할 때 `ghcr.io/ggingggang/svc-*` 이미지의 Cosign 서명을 검증한다. [네임스페이스 매니페스트](../../infra/namespaces/namespaces.yaml)에서 이 라벨을 설정한 곳은 `core`, `batch`, `auth`, `notify`, `web`이다.

## 설치

Argo CD는 [Kyverno Helm 차트](../argocd/apps/kyverno.yaml)와 [서명 검증 정책](../argocd/apps/kyverno-policies.yaml)을 별도 Application으로 관리한다.

1. `kubernetes/platform/kyverno` 디렉터리에서 네임스페이스 매니페스트를 적용한다.

   ```bash
   kubectl apply -f ../../infra/namespaces/namespaces.yaml
   ```

2. [정책](policies/verify-image-signature.yaml)의 `publicKeys`가 이미지 서명에 사용한 키의 공개키와 일치하는지 확인한다. 키가 바뀌었으면 정책을 수정해 Git에 반영한다.
3. GHCR의 서명을 조회할 수 있도록 `kyverno` 네임스페이스에 `ghcr-pull` Secret을 준비한다. `auth`에 이미 해당 Secret이 있다면 다음 명령으로 처음 생성할 수 있다.

   ```bash
   kubectl create secret generic ghcr-pull -n kyverno \
     --type=kubernetes.io/dockerconfigjson \
     --from-literal=.dockerconfigjson="$(kubectl get secret ghcr-pull -n auth -o jsonpath='{.data.\.dockerconfigjson}' | base64 -d)"
   ```

4. 루트 Application에 자식 Application이 등록되면 `cicd`의 Argo CD에 CLI로 로그인한다. 차트(wave 6)를 먼저 수동으로 동기화하고 이어서 정책(wave 7)을 동기화한다.

   ```bash
   argocd app sync kyverno
   argocd app sync kyverno-policies
   ```

## 검증

admission 및 reports 컨트롤러 Pod가 실행 중이고 `verify-svc-image-signature` 정책의 `READY`가 `True`인지 확인한다.

```bash
kubectl get pods -n kyverno
kubectl get clusterpolicy verify-svc-image-signature
```

예를 들어 `auth`에서 검증 대상 이미지로 새 Pod가 생성된 뒤 정책 보고서를 조회한다.

```bash
kubectl get policyreport -n auth
kubectl describe policyreport -n auth | grep -B2 -A6 verify-svc-image-signature
```

## 정책과 운영

- `Enforce` 모드에서는 대상 이미지에 서명이 없거나 검증에 실패하면 admission 요청을 거부한다. `background: false`로 기존 리소스의 백그라운드 검사를 끈다.
- 정책은 공개키로 Cosign 서명을 검증한다. `rekor.ignoreTlog: true`로 Rekor 조회를 건너뛰고 `mutateDigest: false`와 `verifyDigest: false`로 배포의 이미지 태그 참조를 허용한다.
- [차트 설정](values.yaml)은 admission 컨트롤러를 복제본 1개로 실행하고 reports 컨트롤러를 활성화한다. Background 및 cleanup 컨트롤러는 비활성화한다.
- 네임스페이스에 `verify-images: "true"`를 추가하기 전에 그곳에서 배포하는 대상 이미지의 서명을 확인한다.
- 서명 키를 교체할 때 정책의 `publicKeys`도 갱신하고 배포할 이미지가 활성 공개키로 검증되는지 확인한다. GHCR 자격 증명을 교체할 때는 `kyverno`의 `ghcr-pull`도 갱신한다.
