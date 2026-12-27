# experiments/ — 논문 평가 실험 (E0~E6)

실험마다 디렉터리 하나에 `run.sh`(수집 + `summarize.py`로 요약), `plot.py`(그림), `README.md`가 있다.
각 실험의 절차, 정한 값, 논문 실행의 명령과 재현 메모는 그 디렉터리의 `README.md`에, 클러스터 구성은 `E0_setup.md`에 있다.

| 실험 | 디렉터리 | 내용 | 환경 |
|---|---|---|---|
| E0 | `E0_setup.md` | 클러스터 재구성 결과(노드, NIC, 스트림, 완료 기준) | 실클러스터 |
| E1 | `e1_placement/` | 배치 정확성과 배치 시간, 요구 없음(baseline) 대 DRA-TSN 요구 | 실클러스터 |
| E2 | `e2_scale/` | 노드 수(10~5000)와 스트림 수에 따른 배치 시간, 오배치 | KWOK |
| E3 | `e3_failover/` | 노드 정지 뒤 재배치 대상과 걸린 시간, 라벨 대 DRA-TSN | 실클러스터 (노드 정지) |
| E4 | `e4_tagging/` | 흐름별 TX 태깅과 RX 전달, 위반 건수 | 실클러스터 (alpha-w1, alpha-w2) |
| E5 | `e5_overhead/` | eBPF 데이터 경로가 노드 안에서 더하는 시간, 프로그램 실행 시간, CPU | 실클러스터 (alpha-w1) |
| E6 | `e6_load/` | IT 부하 0/50/90%에서 OT 프레임의 taprio 게이트 구간 준수 | 실클러스터 (alpha-w1, taprio) |

## 환경

- 실클러스터: alpha-m1(제어), alpha-w1~w3. Kubernetes v1.34.3, containerd 2.1.3, Cilium, Intel I210 격리망. 상세는 `E0_setup.md`.
- KWOK: kwokctl, Kubernetes v1.34.3. alpha-m1에서 돈다(E2).
- python venv: `python3 -m venv .venv && .venv/bin/pip install matplotlib numpy scipy kubernetes`
- 공통 설정: `env.sh`(노드 이름·IP 등, 환경변수로 덮어씀), `lib.sh`(클러스터 헬퍼, 스트림 복원),
  `paperstats.py`(C1 상한, C2 실행 수 등 통계), `thesis_colors.py`(모든 그림의 색).
- 노드 ssh 계정과 비밀번호는 `SSH_USER`, `SSH_PASS` 환경변수로 넘긴다(`SSH_USER`를 안 주면 `env.sh`가 `$USER`를 쓴다). 파일에 적지 않는다.

## 통계 규칙 (`paperstats.py`)

- C1(성공/실패): 실패 수와 실패율의 단측 95% 상한(Clopper-Pearson; 실패 0이면 1 − 0.05^(1/n)).
- C2(시간): 평균의 95% 신뢰구간이 ±5% 안에 들도록 필요한 실행 수 n = ⌈(1.96·CV/0.05)²⌉. 실행 단위 값(E4~E6은 실행별 p50)의 CV로 계산한다. 부족하면 실행을 늘린다. E6은 계산만 하고 늘리지 않았다(위상 p50이 0 근처라 상대 정밀도가 목적과 무관하다).
- 예비 실행: 모든 실험은 본 실행 전에 작은 규모로 예비 실행해 절차를 확인했다. 예비 실행 결과는 논문 수치에 쓰지 않는다.

## 실행

실험 하나:
```bash
cd e1_placement
TRIALS=100 RUN=myrun ./run.sh                 # results/myrun/ 에 CSV와 summary.md
../.venv/bin/python plot.py results/myrun     # 그림
```
실험별 인자(TRIALS, RUNS, FRAMES, NODES_LIST 등)와 논문 실행의 실제 명령은 각 디렉터리의 README.md에 있다.

여러 실험을 이어서:
```bash
SSH_USER=... SSH_PASS=... EXPS="e1 e4" RUN=myrun ./run_all.sh
```
`run_all.sh`는 고른 실험의 `run.sh`와 `plot.py`(E2는 `regress.py`도)를 차례로 부른다.
EXPS 기본값은 없다. E3은 워커의 kubelet·containerd를 멈추고 E4~E6은 TSN 노드의 NIC 설정을 바꾸므로 실험을 직접 고른다.

## 결과 디렉터리 규칙

`<실험>/results/<RUN>/`에 원시 데이터(CSV), `summary.md`, 그림이 함께 남는다.

- `paper4`: 논문에 쓰는 결과. E2는 `paper4`, `paper4-n10`, `paper4-ext`를 합쳐 쓴다(뒤 디렉터리가 같은 칸을 대체).
  E5는 `paper5`(재실험)가 논문 수치다. E5 `paper4`는 패킷 탭 시각과 NIC 하드웨어 시각의 대조 근거로 남긴다.
- 논문에 쓰지 않은 실행(예비, 진단, 대체된 실행)은 지웠고 태그 `pre-prune-20261227`에 있다.
  대체 이유는 각 실험 README.md에 있다.
- pcap 등 큰 원시 파일은 커밋하지 않는다(`.gitignore`).

이전 그림용 실험은 정리했다. `kind/`, `fig_regime/`, `fig_mixed/`는 Isaac Sim 라이브 연동(isaac-sim/exts/dratsn.live)용으로 남긴 기록이며 2026-12 이후 유지하지 않는다. 논문 실험에는 쓰지 않는다(논문 실험은 모두 실제 클러스터에서 E0~E6으로 한다). `kind create cluster`는 ~/.kube/config의 현재 컨텍스트를 kind로 바꾸므로, 만든 뒤 alpha 컨텍스트로 되돌린다.
필요하면 태그 `pre-cleanup-20261214`에서 꺼낸다.
