> Digital Shadow(졸업논문 5.5절)의 코드로 남긴다. 2026-12 이후 유지하지 않는다.
> 결과 데이터는 저장소에 없다(코드만 남겼다).
> 필요한 환경: docker와 kind가 도는 호스트(클러스터 2개), Isaac Sim이 도는 GPU 노드.

# kind — Digital Shadow용 클러스터 (하드웨어 불필요)

DRA-TSN 제어 평면 전체(mock-cnc → controller → TSNNic → ResourceSlice → 스케줄링)를
kind 클러스터에서 돌린다. TSN NIC이 없으므로 드라이버는 `-dataplane=false`로 eBPF·NRI를 끈다.
[`../fig_regime`](../fig_regime/README.md)과 [`../fig_mixed`](../fig_mixed/README.md)의
장애 시나리오가 이 클러스터 위에서 돌고, 그 상태를 Isaac Sim 확장
[`isaac-sim/exts/dratsn.live`](../../isaac-sim/exts/dratsn.live/README.md)가 씬에 그린다.
논문 실험(E1~E6)과는 별개다.

**전제**: docker, kind (https://kind.sigs.k8s.io), go(이미지 빌드).
멀티노드 join이 실패하면 `sudo sysctl -w fs.inotify.max_user_instances=1024
fs.inotify.max_user_watches=1048576`.

**실행**:
```bash
./create-cluster.sh      # 1 control-plane + 6 workers: TSN 3 + 일반 3 (kind-config.yaml)
./deploy.sh              # build → kind load → 배포(-dataplane=false) → 스트림 push
./deploy-gpu.sh          # 두 번째 DRA 드라이버 gpu.example.com — fig_mixed가 요구
kind delete cluster --name dratsn
```

두 번째 클러스터(비교군 vanilla)는 `KIND_CLUSTER=vanilla`로 같은 세 스크립트를 돌린다.
`deploy.sh`, `deploy-gpu.sh`는 클러스터마다 `~/.kube/kind-<이름>.kubeconfig`를 써서 공유
current-context를 쓰지 않는다. `kind create cluster`는 current-context를 kind로 바꾸므로, 실제
클러스터와 같은 머신이면 만든 뒤 원래 컨텍스트로 되돌린다. `fig_mixed`는 `deploy-gpu.sh`를 반드시 요구한다(없으면 preflight에서 멈춘다).

감지 상수는 `kind-config.yaml`이 조여 둔다(KCM grace 8s + kubelet lease 8s → 감지 약 8 s,
kube 기본값은 약 44 s). 감지는 두 비교군에 공통인 상수라 비교 대상이 아니다.
