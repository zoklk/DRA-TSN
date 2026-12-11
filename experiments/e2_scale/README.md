# E2 규모

경로 인식의 비용이 클러스터 규모에 따라 어떻게 늘어나는지 본다.

## 절차
- KWOK(kwokctl, Kubernetes v1.34.3)를 쓴다. 실제 apiserver, scheduler, controller-manager에 가짜 노드를 붙이고, ResourceSlice는 직접 만든다.
- 격자: 노드 10, 100, 250, 500, 1000, 2000, 5000대 × 총 장치(스트림) 10, 100개. TSN 노드 5대가 장치를 나눠 게시한다. 250·500·2000·5000은 회귀 분석을 위한 보강(`results/paper4-ext`).
- 회마다 Pod 10개를 동시에 만들고, 배치 완료 시간(첫 요청 → 마지막 배치)을 잰다(`scale.py`). 칸마다 100회 하되, 노드 10 칸은 C2 보강으로 240회.
- 배치 사이 간격은 2 s다(`procedures.md` E2의 원인 조사 참고).
- 실행: `RUN=paper4 ./run.sh`
  - 확장: `NODES_LIST="250 500 2000 5000" RUN=paper4-ext ./run.sh`
  - 칸을 대체해 요약·그림: `summarize.py results/paper4 results/paper4-n10 results/paper4-ext` (`plot.py`도 같은 인자)
  - 회귀: `regress.py results/paper4 results/paper4-n10 results/paper4-ext` → `results/paper4/regression.md`, `fig_e2_regression.png`
  - 진단: `diag.py`

## 한정
- 제어 평면만 검증한다. 데이터 평면(eBPF)은 없다.
- KWOK는 실제 클러스터 제어 노드(alpha-m1)와 같은 머신에서 돈다.
