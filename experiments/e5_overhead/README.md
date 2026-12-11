# E5 eBPF 오버헤드

경로 준수의 비용: TSN 경로(eBPF)가 노드 안에서 더하는 시간, 프로그램 실행 시간, CPU, 손실을 잰다.

## 절차
- alpha-w1의 Pod에서 `mock_vplc`를 돌린다. busy-wait 송신이고, 페이로드는 seq와 t0(CLOCK_TAI)다. 측정마다 10,000프레임, 속도는 100, 1,000, 10,000 프레임/초다.
- 경로:
  - tsn: 요구 Pod → 스트림 목적지.
  - cni: 같은 Pod → 스트림 아닌 목적지.
  - noprog: 요구 없는 Pod.
- 시각:
  - t1, t2: eBPF 맵(`tx_ts`)에서 읽는다.
  - t_nic: eno1 송신 탭(tcpdump 나노초)이다. 모두 한 노드의 시계다.
- 프로그램 실행 시간: `kernel.bpf_stats_enabled=1`일 때 bpftool의 run_time_ns/run_cnt.
- CPU: mpstat과 송신 프로세스의 sys 시간.
- 하드웨어 대조: 호스트 소켓으로 저속 송신하고, SO_TIMESTAMPING으로 소프트웨어·하드웨어(I210) 송신 시각과 탭 시각을 비교한다. 이때 PHC는 phc2sys로 맞춘다.
- 실행: `SSH_PASS=... RUNS=5 RUN=paper4 ./run.sh`

## 한정
- 최대 처리량 시험이 아니다. 제어 트래픽 속도 범위의 결과다.
- t_nic은 드라이버 직전의 패킷 탭 시각이다. 실제 전선 방출과의 차이는 하드웨어 대조로 따로 보고한다.
