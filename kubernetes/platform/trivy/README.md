# Trivy Server

취약점 DB를 `cicd`의 Trivy Server 하나에서 관리한다. [Jenkins 공통 에이전트](../jenkins/README.md#trivy-서버-연결)는 서버 모드로 이미지를 스캔한다. 서버와 인증 Secret을 먼저 준비한 뒤 Jenkins 설정을 동기화하고 첫 빌드는 `svc-web`으로 검증한다.

## 구성

| 항목 | 설정 |
| --- | --- |
| 이미지 | `docker.io/aquasec/trivy:0.72.0`, 기존 Jenkins 클라이언트와 같은 버전 |
| 서버 | `Deployment/trivy-server`, 1 replica, `Recreate` |
| 주소 | `http://trivy-server.cicd.svc.cluster.local:4954` |
| 캐시와 임시 파일 | `/tmp`에 디스크 기반 `emptyDir` 하나를 마운트하고 캐시를 `/tmp/trivy`에 저장한다. 합산 상한은 5Gi다. |
| 자원 요청 | CPU 100m, 메모리 512Mi, ephemeral-storage 3Gi |
| 자원 상한 | CPU 1, 메모리 1Gi, ephemeral-storage 6Gi |
| 인증 | `cicd/trivy-server-auth` Secret의 `token` 키를 `TRIVY_TOKEN`으로 전달 |
| 통신 | Istio ambient, 서버에 한정한 STRICT mTLS와 빌드 ServiceAccount 허용 정책 |
| 상태 검사 | `/healthz`, 초기 다운로드 대기 최대 약 20분 |

`Recreate`는 업데이트 중 서버 두 개가 동시에 DB를 내려받는 상황을 줄인다. 교체 중에는 서비스가 중단되며, 새 Pod는 DB를 다시 받는다. 같은 Pod 안에서 컨테이너만 재시작하면 `emptyDir`는 유지된다. 별도 PVC와 공유 hostPath는 사용하지 않는다.

Trivy는 [DB를 갱신할 때](https://github.com/aquasecurity/trivy/blob/v0.72.0/pkg/rpc/server/listen.go#L177-L208) 기존 DB를 사용하면서 새 DB를 임시 디렉터리에 받는다. [압축된 파일도 임시 공간에 저장](https://github.com/aquasecurity/trivy/blob/v0.72.0/pkg/oci/artifact.go#L175-L196)하므로 캐시와 임시 파일을 같은 볼륨에서 관리한다. 5Gi는 초기 설정이다. 첫 다운로드와 첫 백그라운드 갱신 시의 최대 사용량을 확인해 조정한다.

배포 전에 스케줄링 가능한 노드별로 퇴거 기준을 넘는 여유 공간을 확인한다. DB 갱신과 이미지 빌드가 겹칠 때의 증가량을 고려해 필요하면 기존 캐시를 정리한다. `emptyDir`와 ephemeral-storage 제한이 노드의 물리적 여유 공간을 보장하지는 않는다.

## 배포 전 준비

`cicd`, `build` 네임스페이스와 기존 Istio ambient 구성이 필요하다. [Jenkins RBAC](../jenkins/rbac.yaml)의 `build/kaniko-builder` ServiceAccount를 클라이언트 식별자로 사용한다.

토큰은 Git에 저장하지 않는다. 비밀 저장소에서 생성·보관한 충분히 긴 무작위 토큰을 아래 입력에 사용한다. 두 네임스페이스에 같은 토큰을 등록하며, `build`의 Secret은 후속 시험 스캔과 클라이언트 전환에서 사용한다. 이미 등록된 Secret이 있으면 기존 값과 관리 주체를 확인한 뒤 교체 여부를 정한다.

```bash
(
  set -euo pipefail
  set +x
  read -rsp 'Trivy shared token: ' TRIVY_SHARED_TOKEN
  printf '\n'
  test -n "$TRIVY_SHARED_TOKEN"
  for namespace in cicd build; do
    printf '%s' "$TRIVY_SHARED_TOKEN" |
      kubectl -n "$namespace" create secret generic trivy-server-auth \
        --from-file=token=/dev/stdin
  done
)
```

토큰이 없거나 빈 값이면 서버를 시작하지 않는다. 토큰 변경 후에는 서버 Pod와 해당 토큰을 환경변수로 읽는 클라이언트 Pod를 교체해야 한다.

## 검토와 배포

저장소 루트에서 아래 두 명령으로 렌더링과 API 검증만 수행할 수 있다. Dry-run은 Pod를 실행하거나 DB를 다운로드하지 않는다.

```bash
kubectl kustomize kubernetes/platform/trivy
kubectl apply --dry-run=server -k kubernetes/platform/trivy
```

[trivy Application](../argocd/apps/trivy.yaml)은 저장소의 이 경로를 읽고 수동으로 동기화한다. 파일이 원격 저장소에 반영되고 Application이 등록된 뒤 변경 사항을 검토하고 적용한다.

```bash
argocd app diff trivy --core
argocd app sync trivy --core
```

Argo CD 등록 전 수동 적용이 필요한 경우 같은 리소스를 다음 명령으로 적용한다.

```bash
kubectl apply -k kubernetes/platform/trivy
```

적용 후 서버 상태와 DB 초기 다운로드 결과를 확인한다.

```bash
kubectl -n cicd rollout status deployment/trivy-server --timeout=1500s
kubectl -n cicd get pods -l app.kubernetes.io/name=trivy-server -o wide
kubectl -n cicd get endpointslices -l kubernetes.io/service-name=trivy-server
kubectl -n cicd logs deployment/trivy-server -c trivy --tail=100
```

## Jenkins 연결 단계

`build` 네임스페이스에서 [공통 kaniko 템플릿](../jenkins/values.yaml)이 에이전트 Pod에 `istio.io/dataplane-mode: ambient` 라벨과 `kaniko-builder` ServiceAccount를 지정한다. 별도 시험 Pod에도 두 설정을 동일하게 적용한다. 서버는 STRICT mTLS와 [접근 정책](security.yaml)을 사용하며 기본 trust domain은 `cluster.local`이다.

클라이언트는 `TRIVY_SERVER`와 `build/trivy-server-auth`에서 주입된 `TRIVY_TOKEN`을 사용한다. 레지스트리 인증은 기존 빌드 Pod의 설정을 사용한다. 시험 Pod에서 같은 web 이미지를 정상 토큰으로 스캔한 뒤, 토큰 없이 요청했을 때 `invalid token`으로 거부되는지 확인한다.

`/healthz`와 `/version`은 Trivy에서 토큰을 요구하지 않는 상태 조회 경로이므로, 이 경로의 성공만으로 토큰 인증을 검증하지 않는다. 실제 이미지 스캔 요청으로 확인한다. 서버 정책은 다른 Pod의 접근을 제한하며 kubelet 상태 검사는 ambient의 probe 처리 경로를 사용한다.

공유 라이브러리의 기존 JSON·HTML 리포트와 수정 가능한 CRITICAL 차단 기준을 확인하고, 서버 오류 시 Sign·Bump가 실행되지 않는지 검증한다. 클라이언트는 이미지 분석을 계속 수행한다. Java DB 등 추가 캐시와 노드별 디스크 절감량은 별도로 기록한다.

## 근거

확인일: 2026-12-17. Trivy 문서는 0.72 버전이며, 실제 배포 환경의 상태 검사는 적용 후 수행한다.

- [Trivy Client/Server](https://trivy.dev/docs/v0.72/guide/references/modes/client-server/): 서버 DB 관리, 클라이언트 역할, 토큰 인증과 상태 조회 경로.
- [Trivy Server CLI](https://trivy.dev/docs/v0.72/guide/references/configuration/cli/trivy_server/): 수신 주소·캐시·타임아웃 옵션.
- [Istio workload 등록](https://istio.io/latest/docs/ambient/usage/add-workloads/): Pod 단위 ambient 라벨과 외부 평문 연결의 제한.
- [Istio L4 정책](https://istio.io/latest/docs/ambient/usage/l4-policy/): mTLS와 워크로드 접근 제어.
- [Istio 상태 검사 처리](https://istio.io/latest/docs/ambient/usage/networkpolicy/): kubelet probe 트래픽의 처리 방식.
