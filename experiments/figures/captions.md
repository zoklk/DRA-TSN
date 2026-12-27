# 그림 캡션 초안

## fig_e1_placement (E1)

DRA-TSN 요구 Pod는 100회 모두 스트림이 있는 노드(alpha-w1 53회, alpha-w2 47회)에 배치되었고, 스트림이 없는 alpha-w3에는 한 번도 배치되지 않았다. 장치 요구가 없는 Pod(no claim)는 스케줄러 점수가 정한 선호 노드를 따라 세 노드에 고르게 갔다(67/100회 스트림 노드). 구성마다 100회 배치했고 회차마다 선호 노드를 바꿨으며, 막대 위 숫자는 노드별 배치 횟수이다. 그림의 DRA-TSN은 DRA-TSN 요구 Pod, no claim은 장치 요구가 없는 Pod, with TSN path·without TSN path는 TSN 경로가 있는 노드·없는 노드, pods placed는 배치된 Pod 수이다.

## fig_e2_scale (E2)

배치 완료 시간은 노드 수에 선형으로 늘며, 기울기는 DRA-TSN 0.0538(스트림 10)·0.0672(스트림 100) ms/노드, no claim 0.0030–0.0037 ms/노드이다. 노드 1,000 이하에서는 고정 비용(선형 적합 절편 차이 76–79 ms)이 차이의 대부분이다. KWOK 클러스터에서 Pod 10개를 한꺼번에 만들어 칸마다 100회(노드 10은 240회) 반복했고, 속 빈 표식은 평균, 오차 막대는 평균의 95% 신뢰구간(회차 단위 값, t 분포)이며, 노드 수가 적은 칸에서는 구간이 좁아 막대가 표식 크기와 비슷하다. 선은 회차 전체에 대한 최소제곱 적합이다. 그림의 placement completion time은 배치 완료 시간, nodes in cluster는 클러스터 노드 수, streams는 총 장치(스트림) 수, no claim은 장치 요구가 없는 Pod이다.

## fig_e3_failover (E3)

노드를 멈춘 뒤 DRA-TSN Pod는 100회 모두 스트림 노드로 다시 배치되었고(태깅 100/100), 노드 라벨로 지정한 Pod(node label)는 50/100회만 스트림 노드로 갔다. 정지부터 새 Pod Ready까지 평균 41.31 s(DRA-TSN), 41.20 s(node label) 중 39.46 s는 Kubernetes 기본 설정(grace period 40 s)에 따른 이상 감지이고, 감지 뒤 구간은 DRA-TSN 1.85 s, node label 1.73 s로 차이는 주로 스케줄(DRA-TSN 123 ms, node label 45 ms)에 있다(단계별 시간은 표). 구성마다 100회 kubelet과 containerd를 정지했다. (b)의 막대는 단계마다 100회 평균을 쌓은 것이며, 가로축은 물결선 자리에서 한 번 끊었으므로 감지 구간의 길이는 막대로 읽지 않고 적힌 값으로 읽는다. 막대 끝에서 이어지는 수염은 감지 평균(39.46 s)에 회차별 감지 이후 시간(NotReady → Ready)의 P95를 더한 위치까지, × 표식은 P99를 더한 위치이다(감지 이후 시간 P95 DRA-TSN 2.23 s, node label 2.14 s; P99 2.40 s, 2.37 s). node label은 노드 라벨과 nodeSelector로 TSN 노드를 지정한 Pod이다. 그림의 node with TSN path·node without TSN path는 TSN 경로가 있는 노드·없는 노드, re-placements는 재배치 횟수, time from node stop은 정지 명령부터의 시간, detection은 이상 감지(정지 → NotReady), eviction은 축출(NotReady → 삭제 표시), scheduling은 스케줄(삭제 표시 → 배치), start는 기동(배치 → Ready), P95·P99는 감지 이후 시간의 95·99번째 백분위수이다.

## fig_e5_overhead (E5)

호스트 측 veth에서 NIC까지의 시간(호스트 쪽 veth tcx ingress 진입 → NIC 송신 탭) p50은 DRA-TSN 스트림 1.01–1.43 µs, CNI 2.12–2.89 µs로, 속도 100–50,000 프레임/초 전체에서 DRA-TSN 스트림이 1.10–1.47 µs 짧았다. 프레임이 지나는 eBPF 프로그램의 코어 점유율은 송신 속도에 비례해 DRA-TSN 스트림 0.0058%(100 프레임/초)에서 1.75%(50,000 프레임/초), CNI 0.0282%에서 8.41%였다. (a)는 속도·경로마다 60,000프레임(실행 6회, 실행마다 10,000프레임)을 한 노드의 시계로 잰 p50(실선)과 p99(점선)이며, 경로는 표식 모양과 색으로 구분한다. p50의 오차 막대는 실행별 p50 6개로 낸 95% 신뢰구간(t 분포)으로, 모든 점에서 표식보다 짧다. (b)는 bpf_stats로 잰 프로그램 실행 시간을 프레임이 지나는 프로그램(송신 Pod의 호스트 쪽 veth tcx ingress, eno1 tcx egress; CNI는 Cilium의 cil_from_container, cil_to_netdev 포함)에 대해 더하고 송신 구간(첫 프레임 ~ 마지막 프레임)으로 나눈 값으로, 실행 5회 합계이며 두 축 모두 균등(선형) 눈금이다. 오차 막대는 실행별 점유율 5개로 낸 95% 신뢰구간(t 분포)이다. CNI는 eBPF 프로그램을 붙이지 않은 요구 없는 Pod의 경로이다. 그림의 time from veth to NIC은 호스트 측 veth에서 NIC까지의 시간, DRA-TSN stream은 TSN 경로, CNI는 Cilium 경로, CPU core usage는 eBPF 프로그램의 코어 점유율, frames/s는 초당 프레임 수이다.

## fig_e6_load (E6)

IT 부하 0%, 50%, 90%에서 OT 프레임은 하나도 할당 구간 밖으로 나가지 않았다(0% 0/50,000, 50% 0/50,000, 90% 0/100,000). 주기 10 ms, OT 구간 2.45 ms, 가드 밴드 50 µs의 taprio(소프트웨어 모드)에서 실행 5, 5, 10회, 실행마다 10,000프레임을 eno1 송신 캡처로 판정했다(막대 폭 50 µs). 가드 밴드 안 방출은 0% 4건, 50% 0건, 90% 0건이며 구간 안으로 센다. 그림의 allocated window는 OT 할당 구간, guard band는 가드 밴드, IT window는 IT 구간, emission phase는 주기 안 방출 위상, IT 0%·50%·90%는 IT 부하이며, 세로축은 막대마다의 프레임 수(로그 눈금)이다.
