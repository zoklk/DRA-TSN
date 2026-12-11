# E6 IT 혼재 부하

경로 준수의 유지: 같은 NIC에 IT 부하가 걸려도 OT 프레임이 taprio의 할당 구간 안에서 나가는지 본다.

## 절차
- alpha-w1 eno1에 taprio를 건다(fig_tagging/run_taprio.sh 구성). 주기 10 ms이고, PCP 6을 [0, 2.5 ms)에 둔다.
- OT: 요구 Pod의 `mock_vplc`가 77 Hz로 10,000프레임을 보낸다.
- IT: 같은 노드의 요구 없는 Pod에서 iperf3 UDP로 alpha-w2(192.168.1.2)에 보낸다. 부하는 0, 50, 90%이고, 기준은 taprio 없이 실측한 링크 용량이다.
- eno1 송신 탭 시각의 주기 위상으로 할당 구간 안·밖을 판정한다.
- 실행: `SSH_PASS=... RUNS=5 RUN=paper4 ./run.sh`

## 한정
- 노드의 소프트웨어 큐잉(taprio 소프트웨어 모드)까지의 결과다. 종단 지연이 아니다.
- TSN 스위치가 없는 격리망이다.
