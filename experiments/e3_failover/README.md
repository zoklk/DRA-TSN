# E3 노드 정지 후 재배치

경로 인식·준수의 유지: TSN Pod가 올라간 노드가 멈추면, 다른 스트림 노드로 다시 배치되고 태깅이 유지되는지 본다.

## 절차
- 실제 클러스터. 두 구성의 Pod를 같은 노드 X(w1, w2를 번갈아)에 올린다.
  - dratsn: Deployment + ResourceClaimTemplate.
  - label: Deployment + nodeSelector `tsn.dra.net/capable=true`, 워커 3대.
- X에서 `systemctl stop kubelet containerd`를 실행하고 watch로 단계를 잰다: NotReady → 축출 → 스케줄 → 기동.
- dratsn의 대체 Pod로 20프레임을 보내 eno1에서 태깅을 확인한다. 그다음 X를 복구한다(서비스 시작). 복구 뒤 X의 tx_flows에서 이전 Pod 항목이 빠졌는지 회차마다 기록한다.
- 라벨 구성이 갈 노드는 filler Pod로 회차마다 바꾼다(스트림 노드 / alpha-w3).
- 실행: `SSH_USER=... SSH_PASS=... TRIALS=100 RUN=paper4 ./run.sh`. 그 뒤 `summarize.py`, `plot.py`.

## 한정
- 이상 감지 시간은 클러스터 설정(node-monitor-grace-period 40 s)이 정한다. Pod의 NoExecute 허용은 0 s로 했다.
- 결과 디렉터리: `results/paper4`(커밋 ab271b9, 데몬 재시작 없음). 수정 전 실행(`paper4-restart`)과 예비 실행은 태그 `pre-prune-20261227`에 있다.
- 재배치 실패, 태깅 실패, 정지 노드의 맵 항목 증가가 한 건이라도 나오면 실행을 멈춘다.
- 노드 정지는 kubelet과 containerd만 멈춘다. 네트워크와 전원은 그대로다.

## 재현 메모
- 사전 조건: mock-cnc를 alpha-m1로 옮겨 둔다(`../E0_setup.md`). 워커를 멈출 때 mock-cnc가 같이 끊기지 않게 하기 위해서다. mock-vplc 같은 다른 요구 Pod가 스트림 장치를 잡고 있으면 회차가 시작되지 않으므로 지운다.
- Pod는 netshoot, 요청 cpu 100m / 64Mi, Deployment replicas 1. 두 구성 모두 `node.kubernetes.io/unreachable`·`not-ready` NoExecute를 0 s만 허용한다(기본 300 s면 재배치 시간이 축출 대기로만 채워진다). kube-controller-manager 설정(node-monitor-grace-period 40s, node-monitor-period 5s)은 바꾸지 않는다.
- 두 구성을 X에 올리는 방법: 회차마다 두 Deployment에 X로의 선호 nodeAffinity(weight 100)를 넣는다. X는 alpha-w1, alpha-w2를 번갈아 고른다.
- 라벨 구성의 우연성 통제: 남은 두 노드 중 선호 노드 P를 두 회차마다 바꾸고, P가 아닌 쪽에 filler Pod(nodeName 고정, cpu 3, memory 8Gi)를 둔다. X·P 조합 4가지가 4회차마다 한 번씩 돈다.
- 시간 원점은 정지 명령 직전의 alpha-m1 단조 시계다. 정지 명령은 ssh로 보내므로 수백 ms의 전달 지연이 들어간다.
- 태깅 확인: 대체 Pod의 claim에 할당된 장치(TSNStream)에서 목적지(dst.ip:4840)를 읽고, UDP 20개를 보내는 동안 옮겨 간 노드의 eno1을 `tcpdump -e`로 캡처한다. 20개 모두 VLAN 200/PCP 6이면 성공.
- 복구: containerd, kubelet 시작 → 노드 Ready → 이전 Pod 정리 → 장치 4개 재게시 → X의 tx_flows 항목 수가 X에 남은 요구 Pod 수와 같아질 때까지 최대 180 s(`FLOW_WAIT`). 데몬은 재시작하지 않는다(NRI 재연결과 unprepare 때 데이터 경로 정리에 의존). 복구 소요 중앙값 103 s.
- `failover.csv`의 열: 단계 시각, `t_evicted`, `t_created`, `preferred`, `filler_node`, `device`, `tag_frames`, `stop_rc`, `recovered`, `recover_s`, `x_tx_flows_before`, `x_tx_flows_after`.
- 정지 대상 노드의 다른 워크로드는 containerd `KillMode=process`라 정지 중에도 돌고, 300 s 안에 복구되므로 축출되지 않는다.
- 결과: dratsn 100/100 스트림 노드, 태깅 100/100, label 50/100(P=alpha-w3이면 alpha-w3). 정지 → 기동 평균 dratsn 41.31 s, label 41.20 s이고 대부분 NotReady 감지(평균 39.46 s)다. 축출 → 스케줄 dratsn 0.123 s, label 0.045 s(DRA 할당 약 80 ms).
