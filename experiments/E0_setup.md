# E0. 클러스터 재구성 결과

실행: 2026-12-09 08:30~08:40 (KST 기준 노드 시각), 저장소 커밋 5fcc7f2 기준.

## 환경

| 항목 | 값 |
|---|---|
| 클러스터 | alpha-m1(제어), alpha-w1, alpha-w2, alpha-w3 |
| Kubernetes / 런타임 | v1.34.3 / containerd 2.1.3 |
| 커널 / OS | 6.8.0-149-generic / Ubuntu 24.04.3 |
| CNI | Cilium v1.18.6 (Routing: Tunnel vxlan, Host routing: BPF, Masquerading: BPF, Attach Mode: TCX) |
| DRA-TSN 이미지 | `dratsn-driver:dev`, `dratsn-controller:dev`, mock-cnc (192.168.110.11:30500) |
| tsn-scheduler | 배포되어 있지 않음 (기본 스케줄러만 사용) |
| kubectl 컨텍스트 | `kubernetes-admin@alpha.nexus.local` (alpha-m1에서 실행) |
| 관리망 / SSH | 워커 192.168.110.12~14(eno2, I350), 사용자 netai, 비밀번호 인증. 비밀번호는 `SSH_PASS` 환경변수로만 넘긴다 |
| 격리망 | eno1(I210) 192.168.1.1~3, 액추에이터 arm-1 192.168.1.11, arm-2 192.168.1.12. 주소는 각 노드 netplan에 있다 |
| Cilium XDP 가속 | 끔(`cilium-config`의 `bpf-lb-acceleration: disabled`). eno1의 XDP 훅을 DRA-TSN의 `tsn_rx`가 쓰기 위한 전제 |
| alpha-w1 커널 인자 | `isolcpus=2,3,4 nohz_full=2,3 rcu_nocbs=2,3,4 irqaffinity=0,1 intel_idle.max_cstate=1 processor.max_cstate=1` (`/etc/default/grub`의 `GRUB_CMDLINE_LINUX`). alpha-w2, alpha-w3에는 없다. 실험 결과에 미친 영향은 따로 재지 않았다 |
| mock-cnc 위치 | alpha-m1 (E3에서 워커를 멈춰도 CNC가 끊기지 않게). 저장소의 `deployments/mock-cnc.yaml`에는 없는 설정이라 배포 뒤 아래 명령으로 옮긴다 |

## 노드별 NIC, 라벨, 스트림

| 노드 | 격리망 NIC | MAC | 격리망 IP | 노드 라벨 | 스트림 (mock CNC) | ResourceSlice 장치 |
|---|---|---|---|---|---|---|
| alpha-w1 | eno1, Intel I210 (igb), 1G | 0c:c4:7a:9f:f1:a8 | 192.168.1.1 | `tsn.dra.net/capable-nics=eno1`, `tsn.dra.net/capable=true` | s-tx, s-tx2 (TX), s-rx, s-rx2 (RX) | 4 |
| alpha-w2 | eno1, Intel I210 (igb), 1G | 0c:c4:7a:97:e8:3a | 192.168.1.2 | 같음 | s-tx-w2, s-tx2-w2 (TX), s-rx-w2, s-rx2-w2 (RX) | 4 |
| alpha-w3 | eno1, Intel I210 (igb), 1G | 0c:c4:7a:9f:f4:5a | 192.168.1.3 | 같음 | 없음 | 없음 (ResourceSlice 없음) |

스트림 정의(두 노드 공통, 도메인 cell-A, maxLatency 1 ms, accumulatedLatency 0)
- TX: talker = 노드 eno1 MAC, listener = 액추에이터 arm-1(192.168.1.11) / arm-2(192.168.1.12), 포트 4840, VLAN 200, PCP 6.
- RX: talker = arm-1 / arm-2, listener = 노드 eno1 IP, 포트 4840 / 4841, VLAN 100, PCP 5.
- alpha-w2의 스트림은 `experiments/lib.sh`의 `ensure_streams alpha-w2 eno1 -w2 192.168.1.2 0`으로 넣었다.

## 완료 기준 확인

| 기준 | 결과 |
|---|---|
| `TSNNic` 3개 | alpha-w1-eno1, alpha-w2-eno1, alpha-w3-eno1 |
| 스트림이 있는 2대에만 장치 게시 | alpha-w1 4개, alpha-w2 4개, alpha-w3 0개 |
| eBPF 부착 | 세 노드 eno1 모두 XDP(tsn_rx) + tcx egress tsn_tx_guard |
| 스모크 테스트 | phase 1: 6 pass. phase 2: 4 pass, 1 skip(테스트 Pod 없음). phase 3 (alpha-w1, alpha-w2 각각): 5 pass, 1 skip(수동 항목). phase 5: skip(tsn-scheduler 미배포). fail 0 |
| 노드별 배치 | 요구를 선언한 Pod를 노드 지정으로 하나씩 배치: alpha-w1, alpha-w2 Running, alpha-w3 Pending("cannot allocate all claims") |
| 태깅 | alpha-w1, alpha-w2의 Pod에서 192.168.1.11:4840으로 보낸 UDP가 eno1에서 VLAN 200, PCP 6, 출발 MAC = 노드 NIC로 나감 (tcpdump) |

mock-cnc를 alpha-m1로 옮기는 명령(옮기면 메모리의 스트림이 사라지므로 이어서 `ensure_streams`를 부른다):
```bash
kubectl -n kube-system patch deploy mock-cnc --type merge -p '{"spec":{"template":{"spec":{
  "nodeSelector":{"kubernetes.io/hostname":"alpha-m1"},
  "tolerations":[{"key":"node-role.kubernetes.io/control-plane","operator":"Exists","effect":"NoSchedule"}]}}}}'
```

## 유의 사항

- mock CNC는 스트림을 메모리에만 둔다. mock-cnc Pod가 재시작되면 스트림이 사라지므로, 실험 스크립트는 시작할 때 alpha-w1과 alpha-w2 양쪽에 `ensure_streams`를 부른다.
- alpha-w2의 RX 스트림 2개는 CNC 변경 알림 직후가 아니라 컨트롤러의 다음 주기 재조정(약 25초 뒤)에 TSNStream으로 만들어졌다. TX 스트림은 즉시 만들어졌다. 실험 결과에는 영향이 없지만(실험은 게시 완료 후 시작) 기록해 둔다.
- 노드 라벨 `tsn.dra.net/capable=true`는 드라이버가 붙이지 않는다. 손으로 붙였고, E3의 라벨 구성이 이 라벨을 쓴다.
- alpha-w1의 eno1에는 VLAN 하위 인터페이스 eno1.100, eno1.200이 있다(alpha-w1의 netplan `vlans:`에 영구 설정). alpha-w2, alpha-w3에는 만들지 않았다. 송신 태깅과 스모크 테스트는 이것 없이 통과했다. 수신 경로(E4)에서 차이가 나면 다시 본다.
- `experiments/env.sh`에 `TSN_NODE2`, `TSN_NODE3`, `*_HOSTIP`, `STREAM_NODES`, `TSN_NODES_ALL`, `TSN_NODE2_STREAM_SFX`를 더했다. 기존 변수의 뜻은 바꾸지 않았다.
