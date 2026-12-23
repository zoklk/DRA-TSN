# E5 eBPF 오버헤드

경로 준수의 비용: TSN 경로(eBPF)가 노드 안에서 더하는 시간, 프로그램 실행 시간, 코어 점유율, 손실을 잰다.
논문 수치는 `results/paper5`(재실험)이다. `results/paper4`는 첫 실행으로 지우지 않고 둔다(커밋 bf9ac19의 스크립트).

## 절차 (paper5)
- alpha-w1의 Pod에서 `mock_vplc`를 돌린다. busy-wait 송신이고, 페이로드는 seq와 t0(CLOCK_TAI)다. 측정마다 10,000프레임, 속도는 100, 500, 1,000, 2,000, 5,000, 10,000, 20,000, 50,000 프레임/초다.
- 경로:
  - tsn: 요구 Pod → 스트림 목적지.
  - cni: 같은 Pod → 스트림 아닌 목적지.
  - noprog: 요구 없는 Pod(비교 기준, CNI).
- 태깅 시간 = t_in → t_nic.
  - t_in: 호스트 쪽 veth tcx ingress 진입. tsn·cni는 측정 빌드(`-DTSN_TS_IN`)의 tsn_tx가 진입 직후 읽어 `tx_ts_in` 맵에 쓴다. noprog는 측정 전용 프로그램 `e5_tin`(`tin/`)을 같은 훅의 맨 앞에 `tinload`(`tinload/`)로 붙여 같은 맵에 쓴다.
  - t1, t2: `tx_ts` 맵(tsn_tx의 redirect 직전, eno1 egress의 tsn_tx_guard).
  - t_nic: eno1 송신 탭(tcpdump 나노초). 모두 한 노드의 시계다.
- 측정은 두 벌이다.
  - A(시간): 측정 빌드, `kernel.bpf_stats_enabled=0`, 프레임별 시각.
  - B(CPU): 배포 빌드, bpf_stats 1(측정 동안만), bpftool의 run_time_ns/run_cnt 증분과 측정 구간, mpstat, 송신 프로세스 시간.
  - COST: 측정 빌드에서 B와 같은 측정을 해 계측 자체의 비용을 본다.
  - C: 배포 빌드, bpf_stats 1. 두 Pod의 veth tcx ingress와 eno1 egress에 붙은 프로그램을 id로 읽고, 실행된 모든 프로그램의 증분을 `progs_c.csv`에 둔다(Cilium 포함). summary 11절, `cpu_c.csv`, `cpu_c_runs.csv`.
- run.sh는 mock-vplc veth의 tsn_tx가 모드에 맞는 빌드인지 확인한다.
- 측정 빌드 이미지: `./build_meas.sh`(임시 worktree에서 bpf2go `-DTSN_TS_IN` → 빌드 → push). `kubectl set image ds/dratsn -n kube-system driver=<이미지>`로 올리고, 끝나면 `:dev`로 되돌린 뒤 노드의 `/sys/fs/bpf/tsn/tx_ts_in` 고정을 지운다. 요구 Pod는 빌드를 바꿀 때마다 다시 만든다(veth 링크가 Pod 단위로 고정됨).
- 실행:
  - `SSH_PASS=... MODE=A RUNS=5 RATES="100 500 1000 2000 5000 10000 20000 50000" RUN=paper5 SKIP_HW=1 ./run.sh`
  - `MODE=COST RUNS=5 RATES=1000 PATHS="tsn cni"`
  - (배포 빌드로 복구 후) `MODE=B RUNS=5`
  - `MODE=C RUNS=5 RATES="100 500 1000 2000 5000 10000 20000 50000" SKIP_SUMMARY=1`
  - 요약은 `summarize.py results/paper5`로 만든다.

## 한정
- 최대 처리량 시험이 아니다. 제어 트래픽 속도 범위의 결과다.
- t_nic은 드라이버 직전의 패킷 탭 시각이다. 실제 전선 방출과의 차이는 paper4의 하드웨어 대조(탭 → NIC HW p50 14.7 µs)로 따로 보고했다.
- 측정 A의 tsn·cni 태깅 시간에는 t_in 계측 자체의 비용(약 58 ns, COST)이 들어 있다.
- 코어 점유율은 eBPF 프로그램의 실행 시간만이다. 송신 스택, softirq, Cilium 프로그램의 시간은 들어 있지 않다.
