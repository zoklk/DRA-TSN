# E2 규모

경로 인식의 비용이 클러스터 규모에 따라 어떻게 늘어나는지 본다.

## 절차
- KWOK(kwokctl, Kubernetes v1.34.3)를 쓴다. 실제 apiserver, scheduler, controller-manager에 가짜 노드를 붙이고, ResourceSlice는 직접 만든다.
- 격자: 노드 10, 100, 250, 500, 1000, 2000, 5000대 × 총 장치(스트림) 10, 100개. TSN 노드 5대가 장치를 나눠 게시한다. 250·500·2000·5000은 회귀 분석을 위한 보강(`results/paper4-ext`).
- 회마다 Pod 10개를 동시에 만들고, 배치 완료 시간(첫 요청 → 마지막 배치)을 잰다(`scale.py`). 칸마다 100회 하되, 노드 10 칸은 C2 보강으로 240회.
- 배치 사이 간격은 2 s다(`TRIAL_GAP_S`, 아래 재현 메모).
- 실행: `RUN=paper4 ./run.sh`
  - 확장: `NODES_LIST="250 500 2000 5000" RUN=paper4-ext ./run.sh`
  - 칸을 대체해 요약·그림: `summarize.py results/paper4 results/paper4-n10 results/paper4-ext` (`plot.py`도 같은 인자)
  - 회귀: `regress.py results/paper4 results/paper4-n10 results/paper4-ext` → `results/paper4/regression.md`, `fig_e2_regression.png`
  - 노드 10 칸(C2 보강, 새 KWOK 클러스터): `NODES_LIST=10 REPEATS=240 RUN=paper4-n10 ./run.sh`

## 한정
- 제어 평면만 검증한다. 데이터 평면(eBPF)은 없다.
- KWOK는 실제 클러스터 제어 노드(alpha-m1)와 같은 머신에서 돈다.

## 재현 메모
- TSN 노드 5대 고정, 노드당 스트림 2개(장치 10) / 20개(장치 100), 요구 Pod 10개 고정(`TSN_NODES`, `CLAIM_PODS`).
- 칸마다 ResourceSlice를 지우고 새 pool generation으로 다시 만든다. 노드는 10 → 100 → 1000으로 늘려 가며 같은 KWOK 클러스터를 쓴다.
- 회마다 두 구성(baseline: 요구 없는 Pod 10개, dratsn: 요구 Pod 10개)을 실행하고, 홀수 회는 baseline 먼저, 짝수 회는 dratsn 먼저.
- Pod 10개의 생성 요청은 스레드 10개로 동시에 보낸다. 순차로 만들면 배치 완료 시간 대부분이 클라이언트 생성 지연이라 스케줄러 차이가 묻힌다.
- 용량 초과 확인(요구 Pod 하나를 더 만들어 5 s 동안 Pending인지)은 장치 10 칸의 첫 회에만 한다.
- 간격 2 s의 이유: 0.5 s로 하면 직전 dratsn 배치의 Pod·ResourceClaim 삭제 처리가 다음 배치와 겹쳐 dratsn 시간이 약 150 ms와 350~500 ms 두 무리로 갈린다(간격 1.5 s에서 느린 무리 7%, 3 s에서 0%). DRA-TSN 배치 자체의 성질이 아니라 측정 절차의 산물이다.
- 노드 10 칸은 `paper4`에서 baseline CV가 C2(25%)를 넘어(산발 이상치) `paper4-n10`(240회)으로 대체한다. `paper4/scale.csv`의 노드 10 원래 데이터는 그대로 둔다.
- 결과: 모든 칸 dratsn 오배치 0. 회귀(`results/paper4/regression.md`) dratsn 선형 기울기 0.0538 ms/노드(장치 10), 0.0672(장치 100), baseline 0.003~0.004.
- Pod별 배치 시간의 회별 평균(보조 지표)은 baseline 3칸(2000/100, 5000/10, 5000/100)에서 CV 26.3~27.7%로 C2를 넘는다. 실행을 늘리지 않았다.
