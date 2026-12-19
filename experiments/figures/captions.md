# 그림 캡션 초안

## fig_e1_placement (E1)

DRA-TSN 요구 Pod는 100회 모두 스트림이 있는 노드(alpha-w1 53회, alpha-w2 47회)에 배치되었고, 스트림이 없는 alpha-w3에는 한 번도 배치되지 않았다. 장치 요구가 없는 Pod(no claim)는 스케줄러 점수가 정한 선호 노드를 따라 세 노드에 고르게 갔다(67/100회 스트림 노드). 구성마다 100회 배치했고 회차마다 선호 노드를 바꿨으며, 막대 위 숫자는 노드별 배치 횟수이다. 그림의 DRA-TSN은 DRA-TSN 요구 Pod, no claim은 장치 요구가 없는 Pod, with TSN path·without TSN path는 TSN 경로가 있는 노드·없는 노드, pods placed는 배치된 Pod 수이다.

## fig_e2_scale (E2)

배치 완료 시간은 노드 수에 선형으로 늘며, 기울기는 DRA-TSN 0.0538(스트림 10)·0.0672(스트림 100) ms/노드, no claim 0.0030–0.0037 ms/노드이다. 노드 1,000 이하에서는 고정 비용(선형 적합 절편 차이 76–79 ms)이 차이의 대부분이다. KWOK 클러스터에서 Pod 10개를 한꺼번에 만들어 칸마다 100회(노드 10은 240회) 반복했고, 점은 평균과 95% 신뢰구간, 선은 회차 전체에 대한 최소제곱 적합이다. 그림의 placement completion time은 배치 완료 시간, nodes in cluster는 클러스터 노드 수, streams는 총 장치(스트림) 수, no claim은 장치 요구가 없는 Pod이다.

## fig_e3_failover (E3)

노드를 멈춘 뒤 DRA-TSN Pod는 100회 모두 스트림 노드로 다시 배치되었고(태깅 100/100), 노드 라벨로 지정한 Pod(node label)는 50/100회만 스트림 노드로 갔다. 정지부터 새 Pod Ready까지 평균 41.31 s(DRA-TSN), 41.20 s(node label) 중 39.46 s는 Kubernetes 기본 설정(grace period 40 s)에 따른 이상 감지이고, 감지 뒤 구간은 DRA-TSN 1.85 s, node label 1.73 s로 차이는 주로 스케줄(DRA-TSN 123 ms, node label 45 ms)에 있다(단계별 시간은 표). 구성마다 100회 kubelet과 containerd를 정지했고, (b)의 시간은 100회 평균이다. node label은 노드 라벨과 nodeSelector로 TSN 노드를 지정한 Pod이다. 그림의 node with TSN path·node without TSN path는 TSN 경로가 있는 노드·없는 노드, re-placements는 재배치 횟수, detection은 이상 감지, after detection은 감지 뒤 구간(축출, 스케줄, 기동의 합), node label은 노드 라벨 지정 Pod이다.

## fig_e5_overhead (E5)

Pod → NIC 시간 p50의 차이(DRA-TSN − no eBPF)는 −1.62, −1.48, −1.24 µs(속도 100, 1,000, 10,000 프레임/초)로 DRA-TSN 스트림 경로가 더 짧았고, eBPF 태깅·전달 구간은 p50 0.19, 0.17, 0.16 µs였다. 속도·경로마다 220,000프레임(실행 22회, 실행마다 10,000프레임)을 한 노드의 시계로 쟀다. 막대는 p50, 가로 표시는 p99이다. no eBPF는 eBPF 프로그램이 붙지 않은 요구 없는 Pod이며, 가운데 막대는 요구 Pod가 스트림이 아닌 목적지로 보낸 경우다. (b)는 DRA-TSN 스트림 경로의 구간별 p50이고 막대 위 숫자는 eBPF 태깅·전달 구간이다. 그림의 no eBPF는 프로그램 없는 Pod, claimed pod, non-stream traffic은 요구 Pod의 스트림 아닌 트래픽(CNI 경로), DRA-TSN stream은 TSN 경로, pod → veth·eBPF tag + redirect·NIC hook → tap은 구간 t0→t1·t1→t2·t2→t_nic, NIC는 eno1 송신 탭이다.

## fig_e6_load (E6)

IT 부하 0%, 50%, 90%에서 OT 프레임은 하나도 할당 구간 밖으로 나가지 않았다(0% 0/50,000, 50% 0/50,000, 90% 0/100,000). 주기 10 ms, OT 구간 2.45 ms, 가드 밴드 50 µs의 taprio(소프트웨어 모드)에서 실행 5, 5, 10회, 실행마다 10,000프레임을 eno1 송신 캡처로 판정했다(막대 폭 50 µs). 가드 밴드 안 방출은 0% 4건, 50% 0건, 90% 0건이며 구간 안으로 센다. 그림의 allocated window는 OT 할당 구간, guard band는 가드 밴드, IT window는 IT 구간, emission phase는 주기 안 방출 위상, IT 0%·50%·90%는 IT 부하이며, 세로축은 막대마다의 프레임 수(로그 눈금)이다.
