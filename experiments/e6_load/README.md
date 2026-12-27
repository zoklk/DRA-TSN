# E6 IT 혼재 부하

경로 준수의 유지: 같은 NIC에 IT 부하가 걸려도 OT 프레임이 taprio의 할당 구간 안에서 나가는지 본다.

## 절차
- alpha-w1 eno1에 taprio(소프트웨어 모드)를 건다. 주기 10 ms, 스케줄 3구간:
  1. tc1(PCP 6)만 열림 [0, 2.45 ms)
  2. 모든 게이트 닫힘 [2.45, 2.5 ms): 가드 밴드 G = 50 µs (`GUARD_NS`)
  3. tc0(일반)만 열림 [2.5, 10 ms)
- G의 근거: E5 하드웨어 대조에서 패킷 탭 → NIC 실제 송신의 최댓값 37.65 µs. G는 고정값이며 결과를 보고 바꾸지 않는다.
  적용된 스케줄은 `tc qdisc show` 출력으로 `results/<RUN>/raw/qdisc.txt`에 남기고, 3구간이 아니면 실행을 멈춘다.
- OT: 요구 Pod의 `mock_vplc`가 77 Hz로 실행당 10,000프레임을 보낸다.
- IT: 같은 노드의 요구 없는 Pod에서 iperf3 UDP(1400 B)로 alpha-w2(192.168.1.2)에 보낸다. 부하는 0, 50, 90%이고, 기준은 시작 때 taprio 없이 실측한 링크 용량이다.
- 판정: eno1 송신 탭 시각의 주기 위상. 위상 < 2.5 ms이면 할당 구간 안. 위상이 [2.45, 2.5 ms)이면 가드 밴드 안 방출로 따로 센다(`taprio_load.csv`의 `in_guard`).
- 결론은 이탈 건수와 이탈률의 95% 상한으로 낸다. C2(실행별 p50의 CV)는 계산해 적기만 하고 실행 수를 늘리지 않는다.
- 실행: `SSH_USER=... SSH_PASS=... RUNS=5 RUN=paper4 ./run.sh`, 한 부하만 추가: `SSH_USER=... SSH_PASS=... LOADS=90 FIRST_RUN=6 RUNS=5 CAPACITY_MBPS=<값> RUN=paper4 ./run.sh`

## 결과 디렉터리
- `results/paper4`: 가드 밴드 스케줄, 논문 사용.
- 가드 밴드 없는 이전 실행(`paper4-noguard`)과 예비 실행은 태그 `pre-prune-20261227`에 있다.

## 한정
- 노드의 소프트웨어 큐잉(taprio 소프트웨어 모드)까지의 결과다. 종단 지연이 아니다.
- 판정 지점(패킷 탭)은 실제 선로 송신보다 앞선다(E5: 탭 → NIC 송신 p50 14.7 µs, 최대 37.65 µs).
- TSN 스위치가 없는 격리망이다.

## 재현 메모
- taprio 명령(`run.sh`): `map 0 0 0 0 0 0 1 0 0 0 0 0 0 0 0 0`, `queues 3@0 1@3`, `clockid CLOCK_TAI`, `sched-entry S 2 2450000 sched-entry S 0 50000 sched-entry S 1 7500000`, `flags 0x0`. base-time은 노드 CLOCK_TAI 기준 3 s 뒤의 주기 경계. 종료 trap이 root qdisc를 지워 기본값(mq)으로 되돌린다.
- iperf3 서버는 alpha-w2의 hostNetwork Pod(192.168.1.2:5201), 클라이언트는 alpha-w1의 요구 없는 Pod(netshoot). 노드 호스트에는 iperf3가 없다.
- OT 77 Hz(12.99 ms)는 주기 10 ms와 맞지 않아 송신 위상이 주기 전체를 훑는다.
- BE 게이트가 주기의 75%만 열리므로 90% 부하는 BE 용량(약 700 Mbit/s)을 넘어 송신 측이 포화한다. '포화 상태에서도 OT가 구간을 지키는가'를 보는 조건이다.
- 논문 실행(`results/paper4`, 용량 940.6 Mbit/s): 0% 5회, 50% 5회, 90% 10회. 90%의 run6~10은 `LOADS=90 FIRST_RUN=6 RUNS=5 CAPACITY_MBPS=940.6`으로 이어 붙였다(`run.env`의 `next_*`). 결과는 구간 밖 0% 0/50,000, 50% 0/50,000, 90% 0/100,000, 가드 밴드 안 방출 0% run3에서 4건. 실패한 시도 1건은 `excluded.txt`.
