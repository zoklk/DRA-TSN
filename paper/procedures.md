# DRA-TSN 실험 수행 기록

> 논문에 쓰지 않은 실행(예비, 진단, 대체된 실행)의 결과 디렉터리는 저장소에서 지웠고 태그 `pre-prune-20261227`에 있다.

`paper/experiments.md`의 명세를 실제로 어떻게 실행했는지 적는 문서이다. 명세에서 "착수 때 정한다"고 한 값, 명세와 달라진 점과 그 이유, 실행 중 생긴 일을 실험마다 남긴다. 논문의 실험 방법 서술은 이 문서를 근거로 한다.

각 절의 형식
- 결정: 정한 값과 이유. 결정한 날짜와 누가 정했는지(사용자 / Claude).
- 명세와 다른 점: 있으면 이유와 함께.
- 실행: 일시, 커밋, 결과 디렉터리.
- 특이 사항: 실패, 제외, 재실행한 회차.

## 공통

| 항목 | 값 | 결정 |
|---|---|---|
| 실제 클러스터 | alpha-m1(제어), alpha-w1, alpha-w2, alpha-w3. Kubernetes v1.34.3, containerd 2.1.3, 커널 6.8.0-149-generic, Ubuntu 24.04.3, CNI Cilium | 2026-12-09 확인 |
| kubectl 컨텍스트 | `kubernetes-admin@alpha.nexus.local` (`~/.kube/config`, 기본 컨텍스트로 전환). kind 클러스터 dratsn, vanilla와 그 kubeconfig는 삭제 | 2026-12-09 사용자 지시, Claude 수행 |
| SSH | 워커 관리망 192.168.110.12~14, 사용자 netai, 비밀번호 인증(`SSH_PASS` 환경변수로 전달, 비밀번호는 저장소와 문서에 적지 않는다) | 2026-12-09 사용자 |
| 워커 NIC | 세 워커 모두 같은 구성. 격리망 eno1 = Intel I210(igb), 1 Gbit/s, PHC 있음. 관리망 eno2(I350) | 2026-12-09 확인 |
| 격리망 주소 | alpha-w1 192.168.1.1, alpha-w2 192.168.1.2, alpha-w3 192.168.1.3, 액추에이터 192.168.1.11, 192.168.1.12. 서로 ping 됨 | 2026-12-09 확인 |
| 예비 실행 | 모든 실험은 본 실행 전에 작은 규모로 예비 실행해 절차와 측정값의 유효성을 확인한다. 예비 실행 결과는 논문 수치에 쓰지 않고 이 문서에 요약만 남긴다 | 2026-12-09 사용자 |
| 기한 | 실제 클러스터 실험은 2026-12-13까지. 실험 하나 1~2시간까지 허용 | 2026-12-09 사용자 |
| 기존 실험 | `fig_*` 결과는 쓰지 않는다. 스크립트만 새 디렉터리(`e1_placement` 등)로 가져와 고친다 | 2026-12-09 사용자 |

## E0. 클러스터 재구성

결정
- TSN 노드: alpha-w1, alpha-w2, alpha-w3 (3대 모두). 2026-12-09 사용자.
- 스트림 끝점: alpha-w1, alpha-w2. alpha-w3에는 스트림 없음. 2026-12-09 사용자.

착수 전 상태(2026-12-09)
- `TSNNic`은 `alpha-w1-eno1` 하나. ResourceSlice는 alpha-w1에만 있다.
- `env.sh`의 `INJECT_NODE`가 alpha-w2이다. alpha-w2가 스트림 끝점이 되면 수신 프레임 주입 노드를 다시 정해야 할 수 있다.
- alpha-w1의 eno1에는 VLAN 하위 인터페이스 eno1.100, eno1.200이 있다. alpha-w2, alpha-w3에는 없다.
- 격리망 물리 연결: 세 워커의 eno1 모두 링크 올라옴, 서로와 액추에이터 2대에 ping 됨.

수행 (Claude 결정 포함)
- 라벨: alpha-w2, alpha-w3에 alpha-w1과 같은 두 라벨(`tsn.dra.net/capable-nics=eno1`, `tsn.dra.net/capable=true`). `capable=true`는 드라이버가 붙이지 않는 수동 라벨이며 E3 라벨 구성에서 쓴다.
- 스트림: alpha-w1의 기존 4개와 같은 형태로 alpha-w2에 4개를 넣었다(ID 접미사 `-w2`, RX listener 192.168.1.2, accumulatedLatency 0으로 alpha-w1과 같게). 같은 도메인 cell-A, 같은 액추에이터 2대.
- VLAN 하위 인터페이스: alpha-w1에만 있는 eno1.100, eno1.200은 alpha-w2, alpha-w3에 만들지 않았다. 송신 태깅이 이것 없이 동작함을 확인했다. 수신 경로에서 차이가 나면 E4에서 다시 본다.
- 확인: 노드 지정 테스트 Pod 3개(w1, w2 Running / w3 Pending), w1·w2의 송신 태깅 tcpdump, 스모크 phase 1, 2, 3(w1, w2), 5. 테스트 Pod와 ResourceClaimTemplate은 확인 후 삭제.

명세와 다른 점: 없음.

특이 사항
- alpha-w2의 RX 스트림은 CNC 변경 알림 직후가 아니라 약 25초 뒤 컨트롤러 주기 재조정에서 만들어졌다(TX는 즉시). 결과에 영향 없음.
- mock CNC는 스트림을 메모리에만 둔다. 실험 스크립트는 시작 때 두 노드 모두에 `ensure_streams`를 부른다.

실행: 2026-12-09 완료. 결과는 `experiments/E0_setup.md`.

## E1. 배치

수행 (Claude 결정)
- 디렉터리 `experiments/e1_placement` (`fig_placement/run.sh`에서 가져옴). 구성: baseline(요구 없는 Pod), dratsn(ResourceClaimTemplate, CEL `domainId=='cell-A' && direction=='TX'`). Pod는 busybox, 자원 요청 없음.
- 판정: dratsn Pod가 스트림이 있는 노드 집합(alpha-w1, alpha-w2)에 배치되면 성공.
- 배치 시간 측정 방식 변경: 기존 `kubectl wait`(분해능 약 100 ms, kubectl 기동 시간 포함) 대신 Python API 클라이언트(`place.py`)로 Pod 생성 요청 직전부터 watch가 spec.nodeName을 전달한 시점까지 단조 시계로 잰다. 이유: C2 기준(CV 25% 이하)을 맞출 정밀도가 필요.
- 두 구성을 회차마다 번갈아 실행(baseline i, dratsn i, ...), 회차 간격 1 s. 이유: 시간에 따른 클러스터 상태 변화가 두 구성에 같게 걸리도록.
- 실험 Python 환경: `experiments/.venv` (numpy, scipy, matplotlib, kubernetes 클라이언트). 통계는 `experiments/paperstats.py`.

예비 실행 (2026-12-09, 구성마다 5회, `results/pilot`, 논문 미사용)
- 절차 정상. baseline도 5/5 alpha-w1에 배치됨. baseline CV 36.5%(5회 기준).

1차 본 실행 (2026-12-09 08:43~, 구성마다 100회, 현재 `results/paper4-norotate`, 논문 미사용)
- dratsn 100/100 스트림 노드. 그러나 두 구성 모두 100회 전부 alpha-w1에 배치됐다. 원인: 기본 스케줄러(기본 프로파일)의 점수가 현재 부하에서 alpha-w1이 근소하게 높다(LeastAllocated 추정 w1 77.4, w2 77.3, w3 71.7). 요구 없는 Pod가 스트림 노드에 간 것이 우연이라 두 구성의 차이가 드러나지 않았다.
- 사용자 결정(2026-12-09): 시작 상태를 회차마다 돌리는 방식(A안)으로 다시 실행.

시작 상태 회전 (Claude 결정, 사용자 A안 승인)
- 회차 i의 선호 노드 P = [alpha-w1, alpha-w2, alpha-w3] 중 (i−1) mod 3번째. 회차 시작 전 P를 뺀 두 노드에 filler Pod 1개씩(spec.nodeName 고정으로 스케줄러를 거치지 않음, busybox sleep, 요청 cpu 3 / memory 8Gi). 노드 allocatable은 cpu 7.4 / memory 약 30 GiB. 기본 점수(LeastAllocated)가 P를 고르게 된다.
- 같은 회차의 두 구성은 같은 상태를 본다. CSV에 `preferred` 열 추가. filler는 실행이 끝나면 지운다.
- 의미: 스케줄러가 어느 노드가 덜 바쁜지 미리 정해져 있지 않은 상황. 요구 없는 Pod는 P를 따르고, 요구 Pod는 P가 스트림 없는 노드여도 스트림 노드로 가야 한다.

예비 실행 2 (회전, 6회, `results/pilot2`, 논문 미사용)
- baseline이 P를 그대로 따름(w1/w2/w3 각 2), dratsn은 P=w3일 때 w1로. 판정 스크립트가 열 추가 뒤 열 번호를 잘못 읽어 오배치 2로 오보한 것을 고침(실제 0).

본 실행: 2026-12-09 10:26~, 구성마다 100회, 시작 상태 회전, `results/paper4`.
- 노드별: baseline w1 34 / w2 33 / w3 33(스트림 노드 67%), dratsn w1 53 / w2 47 / w3 0.
- 선호 노드별: baseline은 300회 중 300회 P에 배치. dratsn은 P=w1·w2이면 P, P=w3이면 w1 19 / w2 14.
- dratsn 100/100 스트림 노드, 실패율 95% 상한 2.95%.
- 배치 시간 평균 baseline 32.8 ms(CV 16.8%), dratsn 101.9 ms(CV 9.8%), 차이 69.1 ms. C2 충족. 1차 실행과 차이 3 ms 이내.

## E2. 규모

결정
- 노드 10, 100, 1000대 × 각 100회. 2026-12-09 사용자.
- 장치 = ResourceSlice에 게시되는 TSN 스트림(NIC 수가 아님).
- 장치 수 조건: 노드 수 {10, 100, 1000} × 총 장치(스트림) 수 {10, 100}의 격자, 칸마다 100회. TSN 노드 5대 고정, 노드당 스트림 2개 / 20개, 요구 Pod 10개 고정. 2026-12-09 사용자 승인.
- E1이 끝난 뒤 순차로 실행(사용자 지시). KWOK는 실제 클러스터의 제어 노드 alpha-m1에서 돈다.

수행 (Claude 결정)
- 디렉터리 `experiments/e2_scale` (`fig_scale/run.sh`에서 가져옴). KWOK(kwokctl v0.7.0, Kubernetes v1.34.3)로 실제 apiserver, scheduler, controller-manager에 가짜 노드를 붙인다. ResourceSlice는 직접 만든다.
- 칸마다 슬라이스를 지우고 새 pool generation으로 다시 만든다. 노드는 10 → 100 → 1000으로 늘려 가며 같은 클러스터를 쓴다.
- 회마다 두 구성(baseline: 요구 없는 Pod 10개, dratsn: 요구 Pod 10개)을 실행하고, 홀수 회는 baseline 먼저, 짝수 회는 dratsn 먼저.
- 시간 측정 방식 변경: 기존 kubectl 0.1 s 폴링 대신 Python API 클라이언트(`scale.py`). Pod 10개의 생성 요청을 스레드 10개로 동시에 보내고, watch로 배치 이벤트를 받는다. 배치 완료 시간(첫 요청 → 마지막 배치)과 Pod별 배치 시간(자기 요청 → 자기 배치)의 회별 평균·최댓값을 함께 기록한다. 이유: 예비 실행 1차에서 순차 생성으로 하니 배치 완료 시간 약 200 ms 대부분이 클라이언트 생성 지연이라 스케줄러 차이가 묻혔다.
- 용량 초과 확인(요구 Pod 하나를 더 만들어 5 s 동안 Pending인지)은 요구 Pod 수와 장치 수가 같은 칸(장치 10)의 첫 회에만 한다. 장치 100 칸은 용량이 남아 해당 없음.
- 정확성: dratsn 회마다 Pod 10개가 모두 TSN 노드 5대 안에 배치되면 성공.

예비 실행 (2026-12-09, 노드 10·100 × 장치 10·100, 칸마다 3회, `results/pilot`, 논문 미사용)
- 1차(순차 생성): 위 이유로 측정 방식 변경. 2차(동시 생성): dratsn 오배치 0, 용량 초과 Pod Pending, Pod별 배치 시간 baseline 약 50 ms / dratsn 약 120 ms. 칸마다 첫 회가 느린 경향(워밍업). 제외하지 않는다.

1차 본 실행: 2026-12-09 08:52~, 격자 6칸 × 100회, 현재 `results/paper4-gap05`, 커밋 5082f71 기준, 배치 사이 간격 0.5 s.
- 정확성: 모든 칸 dratsn 100/100(오배치 Pod 0), 실패율 95% 상한 2.95%. 장치 10 칸에서 용량 초과 Pod는 Pending.
- 배치 완료 시간 평균: baseline 77~88 ms, dratsn 280~313 ms. 노드 10 → 1000에서 dratsn 평균 증가 약 13 ms(장치 10) / 31 ms(장치 100). 장치 10 → 100 차이는 노드 10·100에서 3 ms 이내, 노드 1000에서 20 ms.

1차 본 실행의 문제 (결과는 `results/paper4-gap05`로 옮김, 논문 미사용)
- C2 미충족: dratsn 배치 완료 시간 CV 33~48%. 분포가 약 150 ms와 약 350~500 ms의 두 무리로 갈림.
- 사용자 결정(2026-12-09): p50/p90과 무리 비율로 보고하고 원인을 조사(A안).

원인 조사 (2026-12-09, KWOK 노드 10 · 장치 10, 논문 미사용, `results/diag`, 진단 스크립트 `diag.py`)
- 1차 데이터를 회차 순서로 나누면: 짝수 회(dratsn 먼저, 즉 직전 배치도 dratsn) p50 398 ms, 느린 무리 99%. 홀수 회(직전 배치 baseline) p50 166 ms, 느린 무리 6%.
- 순서를 고정해 다시 잼(각 20회): baseline→dratsn 163 ms, dratsn→baseline 161 ms, dratsn만 연속 362 ms, dratsn→dratsn 457 / 328 ms.
- dratsn만 연속으로 배치 사이 간격만 바꿈(각 15회): 0.5 s → 느린 무리 95%, 1.5 s → 7%, 3 s → 0%(p50 161 ms).
- 스케줄러 로그(-v=4)에 용량 초과 Pod 외에 배치 실패·재시도 없음. Pod별 단계(간격 0.5 s): 생성 요청 → ResourceClaim 생성 p50 44 ms, → 할당 p50 60 ms, → 배치 p50 19 ms.
- 결론: 느린 무리는 직전 dratsn 배치의 Pod·ResourceClaim 삭제 처리가 다음 배치와 겹친 측정 절차의 산물이다. 1차 실행은 정리 확인 뒤 0.5 s만 쉬었고, 사이에 baseline 배치가 끼면 그만큼 간격이 생겨 빨랐다. DRA-TSN 배치 자체의 성질이 아니다.

조치 (Claude 결정)
- 배치 사이 간격을 2 s로 늘려 다시 실행(`run.sh` 기본값 `TRIAL_GAP_S=2`, run.env에 기록). 나머지 절차는 같다.
- 예비 실행(노드 10 · 장치 10, 10회, `results/pilot-gap2`, 논문 미사용): dratsn CV 9~11%, 두 무리 없음.

본 실행 2: 2026-12-09 10:42~, 격자 6칸 × 100회, 간격 2 s, `results/paper4`.
- dratsn CV 10~17%로 두 무리 사라짐. baseline 노드 10 두 칸만 CV 27% / 37%로 C2 미충족. 원인은 산발 이상치(100회 중 2~4회 200~300 ms, 1회차 포함). 구조적 현상 아님.
- C2 보강 (Claude 결정, 명세 C2 규칙): 노드 10 두 칸을 새 KWOK 클러스터에서 240회로 따로 실행(`results/paper4-n10`, 11:36~). 요약과 그림에서는 노드 10 칸을 이 실행으로 대체하고(`summarize.py`/`plot.py`의 추가 인자), 노드 100·1000 칸은 본 실행 2를 쓴다. 노드 10 칸 원래 100회 데이터는 `paper4/scale.csv`에 그대로 둔다.
- 최종(`results/paper4/summary.md`):
  - 정확성: 모든 칸 dratsn 오배치 0. 실패율 95% 상한 노드 10 칸 1.24%(240회), 나머지 2.95%. 장치 10 칸 용량 초과 Pod Pending.
  - 배치 완료 시간 평균(Pod 10개): baseline 76~86 ms, dratsn 노드 10 160 / 160 ms, 노드 100 159 / 163 ms, 노드 1000 211 / 222 ms(장치 10 / 100).
  - 노드 10 → 1000에서 dratsn 증가 약 51 ms(장치 10) / 62 ms(장치 100), baseline 증가 약 9 ms. 장치 10 → 100 차이는 노드 10·100에서 4 ms 이내, 노드 1000에서 11 ms.
  - C2: 모든 칸 충족(CV 10~23%).

노드 수 확장과 회귀 분석 (2026-12-11, 사용자가 허용한 세부 조율: 노드 수 추가, 회귀분석 보강)
- 실제 클러스터 실험(E3~E6)이 끝난 뒤 실행(KWOK이 alpha-m1에서 돌아 겹치지 않게 함).
- 예비 실행(노드 5000, 장치 10/100, 3회, `results/pilot-ext`, 논문 미사용): 오배치 0, 용량 초과 Pod Pending, 2분 20초.
- 본 실행 3: 2026-12-11 19:17~, 노드 250/500/2000/5000 × 장치 10/100 × 100회, 간격 2 s, `results/paper4-ext`. 나머지 설정은 본 실행 2와 같다.
- 요약·그림·회귀는 paper4 + paper4-n10 + paper4-ext를 합친다(뒤 실행의 칸이 앞의 같은 칸을 대체; `regress.py`도 같은 규칙으로 고침). 노드 수 7단계(10/100/250/500/1000/2000/5000).
- 정확성: 새 8칸 모두 dratsn 오배치 0(상한 2.95%), 장치 10 칸 용량 초과 Pod Pending.
- 배치 완료 시간 평균 dratsn(장치 10 / 100): 250 171 / 167, 500 182 / 183, 2000 273 / 284, 5000 425 / 494 ms. baseline 78~96 ms.
- 회귀(`regress.py`, 회차 전부, `results/paper4/regression.md`):
  - dratsn 선형 기울기 0.0538 ms/노드 [0.0526, 0.0550](장치 10, R² 0.905), 0.0672 [0.0660, 0.0685](장치 100, R² 0.933). 로그 모형보다 선형이 훨씬 잘 맞음(ΔAIC −1364, −1680).
  - 형태 y = a + b·N^k: dratsn k 0.97 [0.92, 1.02](장치 10), 1.07 [1.03, 1.12](장치 100). 선형이며, 장치 100에서는 선형보다 약간 가파르다.
  - baseline 기울기 0.003~0.004 ms/노드, k 0.3~0.4(완만).
  - 노드 3단계일 때(지난 보고) 증가 형태를 판정하지 못했던 것을 7단계로 판정: dratsn 배치 시간은 노드 수에 선형으로 증가하고, 그 기울기는 baseline의 약 15~20배.
- C2: 배치 완료 시간은 모든 칸 충족(dratsn CV 7~12%, baseline 13~24%). 보조 지표인 Pod별 배치 시간의 회별 평균에서 baseline 3칸(2000/100, 5000/10, 5000/100)이 CV 26.3~27.7%로 미충족(필요 107~118회). 명세(2절: 100회 뒤 CV 25% 초과 시 사용자 확인 뒤 추가)에 따라 추가하지 않고 보고한다.

## E3. 노드 정지 후 재배치

결정
- 노드 정지 방법: kubelet과 containerd 정지. 복구는 두 서비스 재시작. 2026-12-09 사용자.
- 이상 감지·축출 대기 시간, 회차 간 대기, 두 구성을 같은 노드에 올리는 방법, 태깅 확인 방법: 초기 의도에 맞게 Claude가 정하고 여기에 적는다. 2026-12-09 사용자 위임.
- 2026-12-11 사용자: E1~E6을 자율로 이어서 진행. 명세 범위 안의 세부 조율만 허용, 범위 밖 변경은 하지 않고 기록.

사전 조치 (2026-12-11, Claude 결정)
- mock-cnc Deployment를 alpha-w2에서 제어 노드 alpha-m1로 옮김(nodeSelector kubernetes.io/hostname=alpha-m1, control-plane 허용 추가). 코드 변경 없음. 이유: w2를 정지할 때마다 mock-cnc의 서비스 엔드포인트가 빠져 tsn-controller의 CNC 동기화가 끊기는 것을 막기 위해. 옮기면서 메모리의 스트림이 사라져 `ensure_streams`로 w1·w2의 8개 스트림을 다시 등록(슬라이스 w1 4, w2 4 확인). 원래 매니페스트는 세션 임시 디렉터리에 보관.
- 정지 대상 w1·w2에는 다른 워크로드(gikview, monitoring, kagent, coredns 1개씩)가 있다. containerd는 `KillMode=process`라 정지 중에도 컨테이너는 계속 돌고, 이들 Pod는 기본 축출 대기 300 s 안에 노드가 복구되므로 축출되지 않는다(서비스 엔드포인트만 잠시 빠짐). coredns는 w1·w2에 하나씩이라 항상 하나가 남는다.

수행 (Claude 결정)
- 디렉터리 `experiments/e3_failover` (새로 만듦). `fig_mixed/watch_fault.py`의 단계 분해 개념(감지 → 축출 → 스케줄 → 기동)을 가져오되, kind·GPU·선점 부분은 빼고 폴링 대신 API watch로 다시 썼다(`failover.py`).
- 구성: dratsn(Deployment replicas 1, ResourceClaimTemplate CEL `domainId=='cell-A' && direction=='TX'`), label(Deployment replicas 1, nodeSelector `tsn.dra.net/capable=true`, 워커 3대 모두 라벨). Pod는 netshoot, 요청 cpu 100m / 64Mi.
- 두 구성을 같은 노드에 올리는 방법: 회차마다 두 Deployment에 정지할 노드 X로의 선호 nodeAffinity(weight 100)를 넣어 X에 올린 뒤 정지. X는 회차마다 alpha-w1, alpha-w2를 번갈아 고른다(DRA 구성은 스트림 노드에서만 출발할 수 있으므로).
- 라벨 구성이 갈 노드의 우연성 통제: 남은 두 노드(다른 스트림 노드 S, alpha-w3) 중 선호 노드 P를 두 회차마다 바꾸고, P가 아닌 쪽에 filler Pod(nodeName 고정, cpu 3, memory 8Gi)를 둔다. E1의 시작 상태 회전과 같은 방식. X·P 조합 4가지가 4회차마다 한 번씩 돈다.
- 이상 감지·축출: 클러스터의 kube-controller-manager 설정(node-monitor-grace-period 40s, node-monitor-period 5s)을 바꾸지 않는다. 두 구성의 Pod는 `node.kubernetes.io/unreachable`·`not-ready` NoExecute를 0 s만 허용해, 노드가 NotReady로 표시되자마자 축출된다. 이유: 기본 300 s를 기다리면 재배치 시간이 축출 대기로만 채워져 시스템 간 차이가 묻힌다.
- 시간 측정: 정지 명령 직전(관측 머신 alpha-m1의 단조 시계)부터 watch가 전달한 시점까지. NotReady(노드 Ready 조건이 True가 아님), 축출(이전 Pod에 deletionTimestamp), 생성(대체 Pod 등장), 스케줄(spec.nodeName), 기동(Ready). 정지 명령은 ssh로 보내므로 수백 ms의 전달 지연이 정지 시점에 포함된다.
- 태깅 확인(DRA 구성, 매 회차): 대체 Pod의 claim에 할당된 장치(=TSNStream)에서 목적지(dst.ip:4840)를 읽고, Pod가 UDP 20개를 보내는 동안 옮겨 간 노드의 eno1 송신을 `tcpdump -e`로 캡처. 20개 모두 VLAN 200/PCP 6이면 yes.
- 복구: containerd, kubelet 시작 → 노드 Ready → 해당 노드 dratsn 데몬 Pod 재시작(아래 특이 사항) → 이전 Pod 정리 → 장치 4개 재게시 확인 → 다음 회차.
- 산출 `failover.csv`: 명세 열 + t_evicted, t_created, preferred, filler_node, device, tag_frames, stop_rc, recovered, recover_s, x_tx_flows_after.

예비 실행 1 (2026-12-11, 4회, `results/pilot1-nri`, 논문 미사용)
- 재배치·시간 측정은 정상(정지 → 기동 약 38~45 s). 태깅 확인이 1회차만 yes, 2~4회차 "0/20"(프레임은 캡처됐으나 태그 없음).
- 원인: dratsn의 NRI 플러그인이 containerd 연결이 끊기면 1초 간격 10회 재시도 후 영구 포기한다(`pkg/nri/hooks.go` Run, 로그 "NRI plugin gave up after 10 attempts"). containerd를 40 s 넘게 멈추면 그 노드의 플러그인이 다시 붙지 않아, 이후 그 노드에 올라오는 요구 Pod의 eBPF 맵(tx_flows)이 채워지지 않는다. 프레임은 일반 CNI 경로(호스트 SNAT, 태그 없음)로 나간다. 2회차부터는 직전 회차에서 정지됐던 노드로 재배치되므로 실패했다.

특이 사항 (당시 범위 밖이라 기록만 함, 2026-12-14 해결: 아래 "수정과 재실행")
- F-E3-1 NRI 재연결 포기 — **해결**(3b3a828): 재시도 횟수 제한을 없애고 1 s~30 s 지수 백오프로 계속 재연결, 재연결 때마다 runtime의 Synchronize로 다시 맞춘다. 당시 기록: 위 원인. 코드 수정(`pkg/`)은 사용자 확인 없이 하지 않는다. 실험 절차에서는 복구 단계에 "해당 노드 dratsn 데몬 Pod 재시작"을 넣어 우회했다(운영자 조치에 해당). 논문의 "유지" 주장은 이 조치를 전제로 한다는 것을 한정으로 적어야 한다. 수정 방향(참고): 재시도 횟수 제한을 없애고 지수 백오프로 계속 재연결.
- F-E3-2 맵 항목 잔류 — **해결**(59d8833, ab271b9): claim unprepare 때 그 Pod의 맵 항목·링크를 지우고, 시작·재연결 때 멈춘 sandbox와 주인 없는 항목을 정리한다. 확인된 원인은 추정과 달랐다(아래). 당시 기록: 노드가 멈춘 동안 삭제된 Pod의 tx_flows 항목이 복구 뒤에도 남는다. 데몬 재시작 후 NRI Synchronize도 지우지 못한다(체크포인트 기록이 kubelet 복구 때 claim unprepare로 먼저 지워지는 것으로 추정). 회차마다 정지 노드에 1개씩 쌓인다(`x_tx_flows_after` 열). 맵 크기 1024라 실험에는 지장 없음. 같은 Pod IP를 나중에 다른 Pod가 받아 같은 목적지로 보내면 그 Pod의 프레임이 태깅될 수 있다(잠재적 정책 누수). 수정하지 않고 기록.

예비 실행 2 (우회 적용, 4회, `results/pilot2`, 논문 미사용)
- 4/4 스트림 노드, 4/4 태깅 yes. 라벨 구성은 P가 스트림 노드일 때 스트림 노드, P=w3일 때 w3. 정지 → 기동 약 38~41 s, 그중 NotReady 감지가 약 37 s. 회차당 약 53 s.

본 실행(수정 전, 데몬 재시작 우회 포함): 2026-12-11 08:27~09:58, 100회. 원래 `results/paper4`였고 2026-12-14 재실행 때 `results/paper4-restart`로 옮겼다(논문 미사용). 실패·제외 회차 없음, 복구 실패 0.
- 재배치 대상: dratsn 100/100 스트림 노드(w1 50, w2 50; 실패율 95% 상한 2.95%), 태깅 100/100 yes(상한 2.95%). label은 P가 스트림 노드일 때 50/50 스트림 노드, P=w3일 때 50/50 w3 → 스트림 노드 50/100.
- 정지 → 기동(Ready): dratsn 평균 39.56 s(95% CI 39.01~40.12, p50 39.06, p90 43.47), label 39.42 s. 거의 전부가 NotReady 감지(평균 37.67 s, node-monitor-grace-period 40 s에 해당).
- 구간 차이: 축출 → 스케줄이 dratsn 0.128 s, label 0.046 s(DRA 할당 약 80 ms 추가). 스케줄 → 기동 1.47 s / 1.41 s.
- NotReady → 축출 최대 10.2 s 한 회(나머지 p90 0.32 s). taint 관리자 지연으로 보이며 두 구성 같은 회차라 구성 차이 아님. 제외하지 않음.
- C2: 기동 시간 CV 7.1%(dratsn), 7.0%(label) → 필요 8회, 충족.
- F-E3-2 확인: 정지 노드의 tx_flows 항목이 4에서 91까지 늘었다. 실험 뒤에도 w1/w2 맵에 잔류 항목이 남은 채로 E4 이후를 진행한다(E3 태깅이 100% 유지되어 이후 실험의 태깅에 영향 없다고 판단).

### 수정과 재실행 (2026-12-14, 사용자 결정)

사용자 결정: 이 작업에 한해 `pkg/`, `cmd/` 수정 허용, `bpf/`는 수정하지 않는다. F-E3-1, F-E3-2를 코드로 고치고 데몬 재시작 우회 없이 E3을 다시 실행한다.

수정 (문제당 커밋 하나, F-E3-2는 수동 확인에서 부족이 드러나 커밋 하나를 더함)
- 3b3a828 F-E3-1 (`pkg/nri/hooks.go` +47/−10): Run이 재시도 횟수 제한 없이 1 s부터 두 배씩, 최대 30 s 간격으로 재연결한다. 연결이 끊기면 "NRI connection lost; reconnecting", 실패마다 시도 횟수와 다음 간격, 성공하면 "NRI reconnected after N failed attempt(s)"를 남긴다. 재등록 때 runtime이 Synchronize를 보내므로 상태를 다시 맞춘다.
- 59d8833 F-E3-2 (`pkg/nri/hooks.go` +32/−3, `pkg/nri/sweep.go` 131줄 신규, `pkg/ebpf/loader.go` +21, `pkg/ebpf/maps_ops.go` +29, 테스트 `pkg/nri/sweep_test.go` 54줄): Synchronize에서 netns가 없어진(멈춘) sandbox를 살아 있는 Pod로 보지 않고 데이터 플레인만 내린다(체크포인트는 unprepare를 위해 둔다). 이어서 tx_flows, rx_flows 전체와 고정된 tcx/veth 링크를 체크포인트의 살아 있는 Pod와 비교해, 주인 IP가 지금 실행 중인 Pod에 없고 모든 실행 Pod의 IP를 알 때만 지운다. 판단 근거가 불확실하면(IP가 실행 중 Pod 것이거나 IP 모르는 Pod가 있음) 로그만 남긴다. xdp_devmap은 ifindex 키라 Pod와 대응이 불확실해 건드리지 않았다.
- ab271b9 F-E3-2 보강 (`pkg/dra/driver.go` +9, `pkg/nri/hooks.go` +13, `cmd/kubeletplugin/main.go` +4): claim unprepare 때 체크포인트 기록을 지우기 전에 그 Pod의 맵 항목과 링크를 내린다.
- 테스트 제외 합계 약 270줄로 지시의 "약 200줄"을 넘었다(59d8833 시점에 사용자에게 보고, 진행 승인). `bpf/` 변경 없음.

F-E3-2의 확인된 원인 (추정과 다름)
- 추정은 "체크포인트 기록이 unprepare로 먼저 지워져 Synchronize가 못 지움"이었다. 2026-12-11 E3 100회차(w2)의 로그로 확인한 실제 순서: NRI가 끊긴 동안 kubelet이 삭제된 Pod의 sandbox를 멈춤(정지 훅 놓침) → 데몬 재시작 뒤 Synchronize가 runtime이 나열한 멈춘 sandbox를 살아 있는 Pod로 보고 항목을 다시 씀 → 약 57 s 뒤 unprepare가 체크포인트 기록을 지움 → 이어진 RemovePodSandbox 훅은 기록이 없어 아무것도 지우지 못함.
- 추가로, 59d8833만 배포한 상태의 수동 확인에서 누수가 계속됐다. containerd v2.1.3의 NRI 어댑터는 sandbox 상태를 메모리에만 두고(RunPodSandbox 때만 기록) 재시작 뒤 동기화에서 복원하지 않아, 재시작 전부터 있던 sandbox에는 StopPodSandbox/RemovePodSandbox 훅을 아예 보내지 않는다. 그래서 claim unprepare를 확실한 해제 신호로 쓰도록 ab271b9를 더했다(사용자 승인).

배포
- 이미지 `192.168.110.11:30500/dratsn-driver:ab271b9`(`:dev`와 같은 다이제스트). DaemonSet Pod 4개(w1, w2, w3, m1) 모두 이 이미지로 기동 확인.
- 59d8833 배포 때 시작 정리가 기존 잔류분을 지웠다: w1 tx_flows 41개, tcx 링크 53개, w2 tx_flows 91개, tcx 링크 101개. 당시 살아 있던 mock-vplc의 항목(TX 2, RX 2, 링크 1/1)은 남았다.

수동 확인 (w2, ab271b9)
- kubelet, containerd 70 s 정지 후 시작, 드라이버 Pod 재시작 없음(재시작 횟수 0). 정지 중 요구 Pod fix-a가 +44 s에 축출됨.
- 로그: "NRI reconnected after 7 failed attempt(s)", Synchronize가 fix-a의 멈춘 sandbox를 감지해 데이터 플레인을 내림, unprepare에서 "released data plane of pod …". 복구 뒤 w2 tx_flows 0.
- 새 요구 Pod fix-b: 20/20 프레임 VLAN 200/PCP 6(목적지 192.168.1.11:4840, SNAT 192.168.1.2). fix-b 삭제 뒤 w2 tx_flows 0.
- 사고: 첫 수동 확인 스크립트가 fix-a의 삭제 표시를 기다리다 멈춰(Pod가 바로 사라져 조건이 오지 않음) w2가 약 10분(21:25:40~21:35:41 UTC) 정지됐다. 그 사이 w2의 Pod 약 11개가 축출·재생성됐고 모두 Running으로 돌아왔다. 대기를 70 s 상한, "사라짐 또는 삭제 표시"로 고쳐 다시 확인했다.

회귀 확인
- `tests/` 스모크: phase 1 6 pass, phase 2 6 pass, phase 3 w1 5 pass 1 skip, w2 3 pass 3 skip(w2에 TX Pod 없음), phase 5 1 skip(tsn-scheduler 없음). 실패 0.
- E4 예비(`e4_tagging/results/pilot-fix`, 1회 × 200프레임, 논문 미사용): 8개 흐름 모두 위반 0, 누락 0. RX OT Pod 도달 200/200.
- E4~E6은 다시 실행하지 않는다. 태깅·수신 경로(`bpf/`)는 바뀌지 않았고, 바뀐 것은 NRI 재연결과 Pod 해제·정리 시점뿐이다. 위 스모크와 E4 예비가 이를 뒷받침한다.

E3 절차 변경 (`failover.py`)
- 복구 단계에서 "해당 노드 dratsn 데몬 Pod 재시작"을 뺐다. 나머지 절차·설정은 그대로.
- 복구 뒤 X의 tx_flows 항목 수가 X에 남은 요구 Pod 수와 같아질 때까지 최대 180 s(`FLOW_WAIT`) 기다린 뒤 기록. 회차마다 정지 전 항목 수(`x_tx_flows_before`)도 기록.
- 중단 규칙: 재배치 실패(dratsn Pod가 스트림 노드가 아님), 태깅 실패, 맵 항목 증가(복구 뒤 항목 수 > X의 요구 Pod 수)가 하나라도 나오면 그 회차에서 멈춘다. 예비 실행 뒤 처음 규칙(after > before − 1)이 너무 느슨해(직전 회차 항목이 남아 before가 2인 경우) 지금 규칙으로 바꿨다. 예비 결과(after 모두 0)는 새 규칙도 만족한다.
- 이전 본 실행을 `results/paper4-restart`로 옮긴 이유: 데몬 재시작 우회가 들어간 결과라, 우회 없는 재실행을 `paper4`에 두고 논문은 그것을 쓴다.
- mock-vplc 삭제: E4 예비가 w1에 mock-vplc를 다시 띄워 w1 장치 4개를 모두 잡고 있어 첫 E3 예비가 "pods did not settle on alpha-w1"로 실패했다. 원래 E3도 mock-vplc 없이 돌았으므로 지우고 다시 실행했다(실패한 예비 디렉터리는 저장소 밖으로 옮김). E4~E6의 run.sh는 필요하면 다시 띄운다.

예비 실행 (수정 후, 4회, `results/pilot-fix`, 논문 미사용)
- 4/4 스트림 노드, 4/4 태깅 yes(20/20). 정지 → 기동 약 44~47 s. 복구 소요 63~123 s. x_tx_flows_after 4회 모두 0(before 1, 1, 2, 1).

본 실행 (수정 후, 데몬 재시작 없음): 2026-12-13 22:12 ~ 2026-12-14 01:02 UTC, 100회, 커밋 ab271b9, `results/paper4`. 중단·실패·제외 회차 없음, 복구 실패 0.
- 재배치 대상: dratsn 100/100 스트림 노드(w1 50, w2 50; 실패율 95% 상한 2.95%), 태깅 100/100 yes(상한 2.95%). label은 P가 스트림 노드일 때 50/50 스트림 노드, P=w3일 때 50/50 w3 → 50/100.
- 정지 → 기동(Ready): dratsn 평균 41.31 s(95% CI 40.37~42.25, p50 41.98, p90 47.42), label 41.20 s. 대부분 NotReady 감지(평균 39.46 s).
- 구간: 축출 → 스케줄 dratsn 0.123 s, label 0.045 s(DRA 할당 약 80 ms). 스케줄 → 기동 1.41 s / 1.38 s. NotReady → 축출 최대 10.1 s 한 회(이전 실행과 같은 양상, 두 구성 같은 회차).
- C2: CV 11.4%(두 구성) → 필요 21/20회, 충족.
- 맵 항목: x_tx_flows_after 200행(두 구성) 모두 0. x_tx_flows_before는 1(108행) 또는 2(92행). 2는 직전에 다른 노드에서 옮겨 온 dratsn Pod의 항목이 X에 아직 있는 경우로, 복구 뒤에는 남지 않는다. 증가 없음.
- 복구 소요 중앙값 103 s(이전 실행 49 s). 데몬 재시작 대신 kubelet의 claim unprepare(시작 뒤 약 60 s)와 맵 정리를 기다리기 때문.
- 이전 실행(paper4-restart)과 비교: 재배치·태깅 결과 같음. 정지 → 기동 평균 39.56 → 41.31 s는 NotReady 감지 시점 차이(37.67 → 39.46 s)이고 DRA 경로 구간(축출 → 기동)은 비슷하다.

그림 (b) 수정(2026-12-23, 지시서 8.4, 재실험 없음, `results/paper4/failover.csv`)
- 가로축을 한 번 끊음: 0~1 s와 39~41.5 s, 끊은 자리는 축과 막대 양쪽에 물결선. 막대 두 개(DRA-TSN, node label)에 감지·축출·스케줄·기동 네 구간(100회 평균)을 쌓고 값을 적음(감지 39.5 s, 축출·스케줄은 막대 밖). (a)는 그대로.
- `table_e3_stages.md`에 단계별 중위수, P95, P99 열을 더함.

## E4. 태깅과 수신

결정
- 한 실행은 fig_tagging/run.sh를 복사한 `e4_tagging/run_once.sh`(PHASE 이름, 캡처 시간 CAP_SECS = FRAMES×2×15 ms + 40 s만 바꿈). `run.sh`가 RUNS번 반복하고 실행마다 parse.sh로 프레임을 분류한다. fig_tagging 디렉터리는 고치지 않는다.
- 프레임 수: 흐름마다 실행당 10,000프레임, 5회(2절 C2). 정확성 지표는 위반 수와 Clopper-Pearson 상한(5회 합계), C2는 RX XDP→Pod 지연의 실행별 p50 CV로 본다.
- 실행당 원시 파일(pcap, rx_ts.json 약 10 MB)은 커밋하지 않는다(packets.csv, summary.csv, rx_latency.csv만).

예비 실행(2026-12-11 09:57, 1회 × 200프레임, `results/pilot`, 논문 미사용)
- 8개 흐름 모두 위반 0, 누락 0. RX OT XDP→Pod p50 6.3 µs. 실행당 약 4분.

본 실행: 2026-12-11 10:01~12:00, 5회 × 10,000프레임, `results/paper4`. 실패·제외 실행 없음.
- 8개 흐름 모두 50,000프레임 중 위반 0, TX 누락 0 → 위반율 95% 상한 0.0060%.
- RX OT XDP(t3)→Pod 도착: p50 6.2 µs, p99 21.5 µs, p99.9 26.0 µs, 최대 121 µs. 실행별 p50 CV 4.3% → C2 필요 3회, 5회로 충족.

## E5. eBPF 오버헤드

결정
- 타임스탬프: 하드웨어와 소프트웨어 중 이 NIC에서 가능한 것으로 정확한 쪽을 쓴다. 2026-12-09 사용자.
- 확인(2026-12-09): alpha-w1 eno1(I210)의 `ethtool -T`에 hardware-transmit, PHC 0 있음. I210은 송신 하드웨어 타임스탬프를 한 번에 한 프레임만 처리한다.
- 방식(2026-12-09 사용자 승인): 본 측정은 소프트웨어 시각(NIC 송신 탭, 나노초)으로 하고 Pod 시각(CLOCK_TAI)과 시간축을 맞춘다(TAI−UTC 오프셋 보정). 2026-12-11 확인: alpha-w1의 CLOCK_TAI − CLOCK_REALTIME은 약 0(−1153 ns, tai_offset 미설정)이라 37 s로 고정하지 않고 실행마다 재서 초 단위로 반올림해 적용한다(run.env의 tai_off). 낮은 속도에서 하드웨어 송신 시각(PHC를 phc2sys로 시스템 시계에 맞춤)으로 같은 프레임을 재서 소프트웨어 시각과의 차이를 확인한다.
- 순서: 예비 실행(작은 프레임 수)으로 시간축 정렬과 하드웨어 대조를 먼저 확인한 뒤 본 실행.

세부 결정(2026-12-11, 자율 진행 범위)
- 송신기: mock_vplc(examples/mock-vplc 소스 복사, 정적 빌드, 바이너리는 커밋하지 않음). busy-wait 주기, 페이로드 magic|seq|t0, Pod 할당 코어에 고정.
- 경로 3개: tsn(요구 Pod mock-vplc → 스트림 목적지 192.168.1.11:4840), cni(같은 Pod → :9999, 프로그램은 돌지만 매칭 안 됨), noprog(요구 없는 Pod vplc-baseline → :4840). 두 Pod 모두 Guaranteed cpu 2, alpha-w1.
- 시각: t0 Pod CLOCK_TAI, t1(tsn_tx, veth tcx ingress), t2(tsn_tx_guard, eno1 tcx egress)는 tx_ts 맵을 측정 뒤 덤프, t_nic은 eno1 tcpdump 나노초 탭.
- 속도 100/1000/10000 프레임/초, 측정마다 10,000프레임, 실행 5회(실행 안에서 속도·경로 번갈아). 실행별 p50 CV로 C2 판정.
- 프로그램 실행 시간: kernel.bpf_stats_enabled=1(측정 동안만, 끝나면 원래 값으로 복구), bpftool run_time_ns/run_cnt 증분.
- 하드웨어 대조: hwstamp_ctl -t 1로 eno1 송신 HW 타임스탬프를 잠시 켜고 phc2sys로 PHC를 CLOCK_REALTIME에 맞춘 뒤(40 s), 호스트 소켓(hwcheck.py, SO_TIMESTAMPING)으로 100 Hz 프레임을 보내 HW, 드라이버 SW, 패킷 탭 시각을 비교. 끝나면 hwstamp 설정을 원래 값(tx 0, rx 0)으로 되돌리고 phc2sys를 멈춘다.
- CPU: 송신 프로세스 sys 시간은 주기 대기 중 시계 호출이 대부분이라 경로별 비용을 가르지 못한다(예비 실행에서 세 경로가 같음). 경로별 CPU 비용은 프로그램 실행 시간(ns/호출)으로 보고, sys 시간·mpstat는 참고로만 둔다.

예비 실행(2026-12-11 12:07, 1회 × 1,000프레임, 속도 100/1000, HW 대조 300프레임, `results/pilot`, 논문 미사용)
- 손실 0, tsn 경로 t1·t2 1000/1000 기록. 시간축 정렬 정상(모든 구간 양수).
- Pod → NIC p50: tsn 4.6/3.8 µs, cni 6.4/5.3 µs, noprog 6.3/5.1 µs(100/1000 fps). tsn이 더 빠른 것은 tsn_tx가 호스트 라우팅을 거치지 않고 eno1로 bpf_redirect하기 때문(bpf/tx.c 설계).
- tsn_tx 417/281 ns/호출(매칭·태깅), cni에서 126/93 ns(매칭 실패), guard 65~139 ns.
- HW 대조: NIC HW − 패킷 탭 p50 14.6 µs, HW − 드라이버 SW 7.3 µs. phc2sys 잔차 |최대| 432 ns.

본 실행: 2026-12-11 12:20~14:45, `results/paper4`. 측정마다 10,000프레임, 실패·제외 실행 없음.
- 실행 수: 먼저 5회. C2 미충족 2칸(cni@1000 Pod→NIC: run4만 분포 전체가 약 +3 µs 이동해 CV 22% → 필요 76; tsn@10000 t2→탭: 필요 10). 명세대로 실행을 늘려 15회(run6~20) 추가 → cni@1000 필요 22 → 2회(run21~22) 추가. 최종 22회, 가장 큰 필요 실행 수 21로 충족. run4는 이탈값이지만 제외하지 않음(원인 미확인, 같은 실행의 다른 경로·속도는 정상).
- 손실: 모든 칸 220,000프레임 중 0(상한 0.0014%), tsn 경로 t1·t2 기록 누락 0.
- Pod → NIC p50/p99/p99.9(µs): tsn 4.69/16.2/20.3(100 fps), 3.76/8.4/12.0(1000), 3.42/4.6/7.3(10000). noprog 6.31/22.1/27.2, 5.23/10.8/15.0, 4.67/5.9/8.4. cni는 noprog와 거의 같음(+0.07~0.13 µs). TSN 경로가 p50 1.25~1.62 µs 빠름(호스트 라우팅 우회).
- TSN 경로 구간 p50(1000 fps): Pod→veth 약 2.9 µs, 태깅·redirect(t1→t2) 약 0.2 µs, NIC 훅→탭 약 0.7~0.8 µs.
- 프로그램 실행 시간(ns/호출, 100/1000/10000 fps): tsn_tx 매칭·태깅 433/297/264, 매칭 실패(cni) 126/91/81; guard 98~145(tsn), 54~93(그 외). 속도가 높을수록 짧음(캐시 상태로 추정).
- tsn@10000의 t2→탭 p50은 실행에 따라 0.69 µs 또는 0.81~0.82 µs 두 값으로 갈린다(이봉). 기록만 함.
- HW 대조(2000프레임): NIC HW − 패킷 탭 p50 14.7 µs, HW − 드라이버 SW 7.3 µs(sd 0.87), phc2sys 잔차 |최대| 64 ns. 패킷 탭 시각은 HW 송신 시각보다 일정하게 앞서며(큐·DMA), 경로 비교는 같은 탭 지점끼리의 차이라 이 오프셋이 상쇄된다.
- 프레임별 원시 파일 overhead.csv.gz(30 MB)는 커밋하지 않고 실행 머신에만 둔다(segments.csv에 실행별 통계).

### E5 재실험 (paper5)

결정
- t_in 기록 방식(2026-12-21 사용자 승인): 명세는 `tx_ts_sample`에 t_in 필드를 더하라고 했으나, 같은 seq를 키로 쓰는 별도 고정 맵 `tx_ts_in`(ARRAY, u64)을 측정 빌드에만 둔다. `tx_ts`는 bpffs에 고정된 맵이라 값 크기가 바뀌면 빌드를 바꿀 때마다 4노드의 `tx_ts` 고정과 eno1 가드 링크를 지워야 하고(그 사이 TSN 프레임이 Cilium에서 버려짐), 별도 맵이면 `tsn_common.h`와 `tx_ts`가 그대로다. 측정값(t_in)은 같다.
- 측정 빌드: `-DTSN_TS_IN`(커밋 af2d29c `bpf/tx.c`). tsn_tx 진입 직후 `bpf_ktime_get_tai_ns()`를 읽고, UDP 헤더까지 확인한 뒤 흐름 조회 전에 프로브 프레임이면 `tx_ts_in[seq]`에 쓴다(매칭·비매칭 모두). 플래그 없는 빌드는 HEAD 이전 소스, 커밋된 `pkg/ebpf/tx_bpfel.o`와 명령어 바이트가 같다(objdump 해시 688b72d8…). 그래서 배포 빌드 = 기존 `:dev` 이미지(sha256:39429519…).
- 측정 빌드 이미지: `experiments/e5_overhead/build_meas.sh`가 임시 worktree에서 bpf2go(-DTSN_TS_IN) → 빌드 → push. `192.168.110.11:30500/dratsn-driver:e5meas-af2d29c`. 2026-12-21 07:12 `kubectl set image ds/dratsn`으로 4노드에 롤링 배포. 가드·RX 링크는 고정돼 있어 그대로 유지, 이때 요구 Pod 없음.
- noprog의 t_in: 측정 전용 프로그램 `e5_tin`(`experiments/e5_overhead/tin/tin_probe.c`)을 `tinload`(cilium/ebpf, `tinload/`)로 vplc-baseline의 호스트 veth TCX HEAD ingress에 붙인다. 진입 시각을 `tx_ts_in`(측정 빌드의 고정 맵으로 교체)에 쓰고 항상 `TCX_NEXT`. run.sh(MODE=A)가 측정 전에 붙이고 종료 시 뗀다. veth는 Pod eth0의 iflink로 찾는다(Cilium에서 `ip route get`은 lxc가 아닌 장치를 줄 수 있음).
- 오래된 seq 슬롯: cni·noprog 측정은 tsn 측정이 쓴 seq 슬롯을 다시 쓰므로, dump_ts.py가 필드마다 이번 측정의 첫 t0보다 이른 값을 버린다. cni·noprog의 t1·t2는 쓰지 않는다.
- 모드: A(측정 빌드, bpf_stats 0, mpstat 없음, 프레임별 시각), B(배포 빌드, bpf_stats 1, mpstat·송신 프로세스 시간·bpftool 증분), COST(측정 빌드에서 B와 같은 측정, 1,000 fps). run.sh가 mock-vplc veth의 tsn_tx가 모드에 맞는 빌드인지(`tx_ts_in` 참조 여부) 확인한다. 측정 B의 측정 구간은 bpftool 읽기 앞뒤 노드 CLOCK_MONOTONIC의 중점 사이.
- 스크립트: run.sh, e5.py, summarize.py는 paper5용으로 고쳤다. paper4는 커밋 bf9ac19의 버전으로 돌렸다.

예비 실행(2026-12-21 07:15, MODE=A, 1회 × 1,000프레임, 8개 속도, `results/pilot5`, 논문 미사용)
- 모든 경로·속도에서 손실 0, 캡처 커널 드롭 0, t_in·t1·t2 누락 0, 시각 순서 위반 0. 측정 뒤 e5_tin 분리, bpf_stats_enabled 0 확인.
- 20,000과 50,000 fps: 실제 송신 속도 19,999.7~19,999.9, 49,999.8~50,000.2(목표의 ±0.001%), 손실·드롭·누락 0 → 명세의 조건을 만족해 본 측정에 넣는다.
- 태깅 시간 p50: tsn 1.04~1.44 µs, noprog 2.12~3.01 µs, cni − noprog +0.04~+0.12 µs. tsn 구간 p50: t_in→t1 0.20~0.25, t1→t2 0.13~0.15, t2→t_nic 0.69~1.01 µs.
- Pod→NIC p50은 paper4와 −3.1~+3.6% 차이.

본 측정(2026-12-21, `results/paper5`, 실패·제외 실행 없음)
- 측정 A: 07:19~08:27, 측정 빌드, 8개 속도 × 3경로, 측정마다 10,000프레임. 먼저 5회 → C2에서 tsn@5000 태깅 시간 CV 5.9%로 필요 6 → 전 조건 1회(run6) 추가, 6회에서 최대 필요 실행 수 5로 충족. 손실·캡처 드롭·t_in/t1/t2 누락·시각 순서 위반 모두 0(조건마다 60,000프레임).
- 계측 비용(COST): 08:28, 측정 빌드, 1,000 fps, tsn·cni 5회, bpf_stats 1. tsn_tx ns/호출 tsn 350(배포 292, +58), cni 157(배포 100, +57). 측정 A의 tsn·cni 태깅 시간에는 이 약 58 ns가 들어 있다(t_in을 읽은 뒤 맵에 쓰는 시간). noprog의 e5_tin 비용은 재지 않았다(측정 A는 bpf_stats 0).
- 배포 빌드 복구: 08:30 mock-vplc 삭제 → `kubectl set image ... dratsn-driver:dev` → 4노드 모두 sha256:39429519… 확인 → 4노드의 `/sys/fs/bpf/tsn/tx_ts_in` 고정 삭제(남은 tx_ts_in 맵 0개). 측정 B는 run.sh가 mock-vplc를 다시 만든 뒤 진행(buildcheck: deploy).
- 측정 B: 08:33~09:22, 배포 빌드, 5회, bpf_stats 1(끝나고 0으로 복구 확인). 손실·드롭 0. tsn_tx_guard 호출 − 측정 프레임 = 0~+16(100 fps가 가장 큼, 측정 구간이 길어 다른 eno1 송신이 섞임).
- 코어 점유율의 분모(판단): 명세의 "측정 구간"(bpftool 두 읽기 사이)은 송신 전후의 kubectl exec 기동과 GRACE 1 s를 포함해, 50,000 fps에서는 송신 0.2 s에 측정 구간 약 1.6 s가 되어 점유율이 약 8배 낮게 나온다. summary.md 6절에 두 값을 모두 적고, 그림 (b)는 송신 구간(첫 t0 ~ 마지막 t0) 기준 값을 쓴다.
- 그림 (b)의 세로축은 로그 눈금(점유율이 속도에 비례해 0.0008~1.7%로 세 자릿수 이상 걸침).

Cilium 경로와의 차이 원인 진단(2026-12-21 09:25 UTC, 측정 B 뒤, 논문 수치 아님)
- 사용자 질문: Cilium도 BPF masquerade로 호스트 라우팅을 건너뛰는데 왜 차이가 나는가. 확인: w1 Cilium 1.18.6 `Routing: Tunnel [vxlan], Host: BPF`, `Masquerading: BPF`, `Attach Mode: TCX`. CNI 경로 프레임도 eno1에서 src 192.168.1.1로 SNAT되어 나간다. 즉 두 경로 모두 호스트 IP 스택을 거치지 않는다. paper4 절에 적은 "호스트 라우팅 우회 때문"은 정확한 설명이 아니다.
- bpf_stats를 잠시 켜고 1,000 fps × 10,000프레임을 경로마다 한 번 보내 veth·eno1의 모든 tc 프로그램 실행 시간을 쟀다(ns/호출): noprog: cil_from_container 1,248 + tsn_tx_guard 60 + cil_to_netdev 673 = 1,981; cni: tsn_tx 98 + cil_from_container 1,218 + guard 61 + cil_to_netdev 626 = 2,003; tsn: tsn_tx 284 + guard 99 = 383(cil_to_netdev는 가드의 TCX_PASS로 돌지 않음).
- 해석: 차이는 eBPF 프로그램이 하는 일의 양이다. Cilium의 from-container는 서비스(KPR) 조회, ipcache·정책 조회, conntrack, FIB 조회 뒤 bpf_redirect_neigh를 하고, NIC egress의 cil_to_netdev가 BPF masquerade(NAT 맵 조회·갱신, 체크섬 수정)를 한다. tsn_tx는 해시 조회 한 번, 고정 SNAT, L2 재작성, VLAN 태그 뒤 bpf_redirect이고 가드가 cil_to_netdev를 건너뛴다. 프로그램 시간 차이 약 1.6 µs(bpf_stats 켠 상태)는 측정 A의 태깅 시간 p50 차이 1.29 µs(1,000 fps)와 크기가 맞는다. 대가로 TSN 스트림 프레임에는 Cilium의 정책, conntrack, 관측이 적용되지 않는다.

### E5 추가: 측정 C와 P95 (지시서 8절, 2026-12-23)

8.1 측정 C(Cilium 프로그램을 포함한 CPU)
- 2026-12-23 16:31~17:21 UTC, `results/paper5`(run_c.env, meta_c.csv, progs_c.csv), 배포 빌드(`:dev`, sha256:39429519…, buildcheck: deploy, 재배포 없음), bpf_stats 1(측정 동안만, 끝나고 0 확인), 5회 × 8개 속도 × 3경로, 측정마다 10,000프레임. 손실·캡처 드롭 0. 실패·제외 실행 없음.
- 방법: run.sh `MODE=C`. 노드 스크립트 `node/bpfstats_all.py`가 송신 전후에 두 Pod의 호스트 쪽 veth tcx ingress와 eno1 tcx egress에 붙은 프로그램을 `bpftool net show`로 id·순서까지 읽고, `bpftool prog show`로 호출 수가 0보다 큰 모든 프로그램의 run_cnt/run_time_ns를 읽는다. 측정마다 증분이 있는 프로그램을 progs_c.csv에 한 행씩 둔다.
- 읽은 훅의 프로그램(w1): 요구 Pod veth = tsn_tx(0번), cil_from_container(1번); 요구 없는 Pod veth = cil_from_container; eno1 egress = tsn_tx_guard(0번), cil_to_netdev(1번). eno1에는 그 밖에 XDP tsn_rx와 tcx ingress cil_from_netdev가 있으나 송신 경로가 아니다.
- '프레임이 지남'은 호출 수 ≥ 측정 프레임의 절반으로 골랐고, 결과가 설계와 같다: tsn = tsn_tx + tsn_tx_guard(cil_from_container는 조건당 4~20회만, cil_to_netdev는 0회 → 가드의 TCX_PASS로 돌지 않음 확인), cni = tsn_tx + cil_from_container + tsn_tx_guard + cil_to_netdev, noprog = cil_from_container + tsn_tx_guard + cil_to_netdev. eno1 프로그램의 호출 − 프레임은 0~+14.
- 그 밖의 tc 프로그램: 읽은 훅 밖에서 프레임 수만큼 돈 sched_cls 프로그램은 없다(summary 11.3). 대신 Cilium의 cgroup 소켓 훅 `cil_sock4_sendmsg`(cgroup_sock_addr, tc 아님)가 세 경로 모두 sendto마다 돈다(203~374 ns/호출). tc가 아니고 세 경로에 같으므로 합계에 넣지 않고 11.3에 적었다.
- 결과(프레임당 ns, 100 → 50,000 fps): tsn 579 → 350, noprog 2,818 → 1,683, cni 3,022 → 1,762. 점유율(송신 구간 기준) tsn 0.0058 → 1.75%, noprog 0.028 → 8.41%.
- 튀는 실행: cni@2000 run1에서 cil_to_netdev가 1,587 ns/호출(다른 실행 약 625 ns)이라 이 조건의 95% 신뢰구간이 넓다(2,156 [1,528, 2,785]). 원인은 확인하지 않았고 제외하지 않는다. 그림에는 cni를 그리지 않는다.
- 코어 점유율의 분모는 송신 구간으로 통일했다(측정 B의 summary 6절도 송신 구간 값을 주 값, 측정 구간 값을 참고 열로 바꿈).
- Cilium 버전: 4노드(alpha-m1, w1~w3) agent 모두 1.18.6(95896696), DaemonSet 이미지 `quay.io/cilium/cilium:v1.18.6`. 원고 표 1의 1.19.2는 틀렸다.

8.2 그림 (b) 교체
- (b) = 프레임 하나가 지나는 eBPF 프로그램 실행 시간(ns, 일반 축), 가로축 프레임 속도(로그). 선: DRA-TSN 스트림(tsn 경로 합계), CNI(noprog 경로 합계). 점유율은 `summary_table.md`에 속도별 표로 둔다.

8.3 P95와 신뢰구간(재측정 없음, 원시 파일에서 재계산)
- summary 표 1·3·4에 p95 열. 표 1에 실행별 p50 6개의 평균과 95% 신뢰구간(t, 자유도 5). 표 2에 tsn − noprog(그리고 cni − noprog)의 실행별 차이 6개로 같은 구간. tsn − noprog 구간은 8개 속도 모두 0을 포함하지 않는다(예: 1,000 fps −1.285 [−1.308, −1.263] µs).

그림 오차 막대(2026-12-23 사용자 지시)
- fig_e5 (a): p50 점에 실행별 p50 6개로 낸 95% 신뢰구간. 점은 합친 분포의 p50이고 막대는 실행별 평균 ± 반폭. 가장 긴 막대 1.14 pt < 표식 3.5 pt → 막대를 표식 아래에 그려 가려지며, 캡션에 적었다.
- fig_e5 (b): 측정 C의 실행별 프레임당 값 5개로 낸 95% 신뢰구간(실행마다 같은 프로그램 집합의 ns/호출 합). 가장 긴 막대 3.30 pt < 표식 → 캡션에 적었다. 실행별 값은 `cpu_c_runs.csv`.
- fig_e2: 이미 규모·구성별 회차 값으로 낸 평균의 95% 신뢰구간(t) 오차 막대가 있어 그림은 그대로이고, 캡션에 이를 명시했다.

## E6. IT 혼재 부하

결정
- 부하 생성: iperf3. 2026-12-09 사용자.
- 링크 용량: 1 Gbit/s로 보고, 착수 때 부하 없이 실측해 50%, 90%의 기준으로 삼는다. 2026-12-09 사용자.
- 확인(2026-12-09): 노드 호스트에는 iperf3가 설치돼 있지 않다. iperf3는 Pod 이미지로 돌린다(송신: alpha-w1의 Pod, 수신: 격리망의 다른 노드). 격리망 목적지로 가는 Pod 트래픽은 호스트 라우팅으로 eno1을 지난다.

세부 결정(2026-12-11, 자율 진행 범위)
- taprio: fig_tagging/run_taprio.sh 구성 그대로(소프트웨어 모드, 주기 10 ms, tc1(PCP 6) [0, 2.5 ms), tc0 [2.5, 10 ms), queues 3@0 1@3, CLOCK_TAI). 실험 끝에 root qdisc를 지워 기본값으로 되돌린다(trap).
- OT: 요구 Pod mock-vplc의 mock_vplc(E5와 같은 바이너리)가 77 Hz로 스트림 목적지 :4840에 송신. 주기(10 ms)와 맞지 않아 송신 위상이 주기 전체를 고르게 훑는다. 부하·실행마다 10,000프레임.
- IT: 같은 노드의 요구 없는 Pod(netshoot)에서 iperf3 UDP 1400 B → alpha-w2 hostNetwork iperf3 서버(192.168.1.2:5201). 부하 0/50/90%는 taprio 없이 잰 용량의 비율.
- 판정: eno1 송신 탭 시각(qdisc 뒤, 나노초)의 base-time 기준 위상 < 2.5 ms이면 구간 안. TAI−REALTIME은 실행 때 재서 적용(0 s).
- 한정: BE 게이트가 주기의 75%만 열리므로 90% 부하(844 Mbit/s)는 BE 용량(약 700 Mbit/s)을 넘어 송신 측이 포화한다. 이는 '포화 상태에서도 OT가 구간을 지키는가'를 보는 조건으로 둔다.

예비 실행(2026-12-11 14:47, 1회 × 1,000프레임, `results/pilot`, 논문 미사용)
- 용량 938.0 Mbit/s(수신 기준). 부하 0/50/90% 모두 OT 1000/1000 구간 안, VLAN 200/PCP 6 1000/1000. 위상 최대 2498.7/2419.5/2435.2 µs(게이트 2500 µs).
- IT 실제 송신: 50% 469.0 Mbit/s(수신 432.9, 손실 7.7%), 90% 목표 844.2 → 송신 704.4 Mbit/s(포화).

본 실행(가드 밴드 없음): 2026-12-11 15:00~, 부하마다 실행당 10,000프레임. 결과는 처음 `results/paper4`에 두었다가 2026-12-14 `results/paper4-noguard`로 옮겼다(논문 미사용, 아래 가드 밴드 재실험 참고).
- 용량 재측정 937.1 Mbit/s(본 실행 시작 때). 추가 실행은 같은 값(CAPACITY_MBPS=937.1)으로 부하를 건다.
- 처음 5회: C2 필요 실행 수 0% 5, 50% 34, 90% 852. 50%·90%를 run6~34(29회) 추가 → 50% CV 14.2%, 필요 31로 충족. 90% CV 65.2%, 필요 653.
- 90%의 실행별 위상 p50은 약 10, 19~26, 40~46 µs 세 무리로 갈린다(게이트가 열릴 때 진행 중이던 BE 프레임이 있는지 등 실행마다 다른 위상 관계로 추정). 값이 0 근처라 상대 CV가 크다. 명세(C2, 2절)대로 실행을 653회까지 늘린다: 90%만 run35~653(619회, 실행당 약 145 s, 약 25시간). 2026-12-11 17:50 시작.
- 중단(2026-12-11 19:10, 사용자 결정): 90%를 68회까지 마친 뒤 멈췄다. 34회 뒤 필요 653, 68회 뒤에도 621로 CV(63.5%)가 줄지 않았다. 이유: 위상 p50이 0 근처(10~46 µs)이고 실행마다 세 무리로 갈려 상대 정밀도 ±5%가 E6의 목적(구간 준수)과 무관하다. 구간 준수는 이탈 건수와 상한(관측 프레임 수로 결정)으로 보고한다. C2 지표를 바꾸는 것은 명세 변경이라 하지 않았다.
- 중단 정리: 진행 중이던 run69는 집계하지 않았다(부분 raw 파일은 결과 디렉터리에서 치움). 종료 trap이 taprio를 기본 qdisc(mq)로 되돌리고 iperf Pod를 지웠다. 남은 w1 tcpdump와 Pod 안 mock_vplc는 손으로 SIGINT로 멈췄다.
- 최종: 0% 5회, 50% 34회, 90% 68회. 구간 밖 0/50,000(상한 0.0060%), 13/340,000(0.0061%), 43/680,000(0.0082%). 태그 VLAN 200/PCP 6은 모든 프레임. 이탈은 모두 게이트 닫힘 뒤 2 µs 이내(최대 +1,659 ns)이고, 이탈이 있는 실행은 50% 3/34, 90% 7/68로 소수 실행에 몰린다(실행별 표는 summary.md). 원인은 확인하지 않았다.
- 구간 밖 프레임(34회 시점): 0% 0/50,000, 50% 13/340,000(그중 11건이 run10), 90% 2/340,000. 모두 게이트 닫힘(2.5 ms) 뒤 1 µs 이내(+38~+962 ns). (최종 수치는 아래) 판정 지점은 qdisc 뒤 패킷 탭이며, E5 HW 대조에서 탭 → NIC 실제 송신이 p50 14.7 µs이므로 탭 시각이 게이트 안이어도 선로 위 송신은 더 늦다. 소프트웨어 taprio의 한정으로 기록하고, 이탈 프레임은 제외하지 않는다.

### 가드 밴드 재실험 (2026-12-14, 사용자 결정)

배경과 결정
- 가드 밴드 없는 실행(`results/paper4-noguard`)에서 OT 이탈이 50% 13/340,000, 90% 43/680,000 나왔고 전부 구간 끝 뒤 2 µs 이내였다. 사용자 결정으로 taprio 스케줄에 가드 밴드를 넣어 다시 재고, 논문에는 이 결과만 쓴다.
- 스케줄 3구간(주기 10 ms 그대로): tc1(PCP 6)만 열림 [0, 2.45 ms) → 모든 게이트 닫힘 [2.45, 2.5 ms)(G = 50 µs) → tc0만 열림 [2.5, 10 ms). taprio 명령: `sched-entry S 2 2450000 sched-entry S 0 50000 sched-entry S 1 7500000`, 나머지(map, queues 3@0 1@3, CLOCK_TAI, flags 0x0)는 같다.
- G = 50 µs의 근거: E5 HW 대조에서 패킷 탭 → NIC 실제 송신 최댓값 37.65 µs. 고정값이며 결과를 보고 바꾸지 않는다.
- 판정은 기존과 같다(위상 < 2.5 ms이면 구간 안). 위상이 [2.45, 2.5 ms)인 프레임을 가드 밴드 안 방출로 따로 센다(`in_guard` 열).
- 실행 수: 0% 5회, 50% 5회, 90% 12회 지정. C2는 계산만 하고 실행 수를 늘리지 않는다. 결론은 이탈 건수와 상한. 전체 60분 이내.
- 그 밖의 설정(OT 77 Hz, iperf3 UDP 1400 B, 실행당 10,000프레임, 판정 지점)은 같다. bpf/, pkg/, cmd/는 건드리지 않았다.
- 스크립트 변경: `run.sh`(GUARD_NS, 3구간 스케줄, `tc qdisc show` 전체를 raw/qdisc.txt에 남기고 3구간이 아니면 멈춤), `parse.py`(in_guard 열), `summarize.py`(스케줄 설명, 가드 밴드 열, C2 계산만), `plot.py`(가드 밴드 표시).

예비 실행(2026-12-14 18:50, 부하마다 1회 × 1,000프레임, `results/pilot-guard`, 논문 미사용)
- `tc qdisc show`에서 3구간 확인: gatemask 0x2 interval 2450000, gatemask 0 interval 50000, gatemask 0x1 interval 7500000.
- 용량 937.0 Mbit/s. 세 부하 모두 이탈 0, 가드 밴드 안 0, 태그 전부. 99초.
- 시간: 측정 1회 약 145 s(OT 130 s + 준비)라 지정 횟수 22측정이면 예비 포함 약 59분으로 한도에 걸린다. 90%를 12회 → 10회로 줄였다.

본 실행: 2026-12-14 18:51~19:40, `results/paper4`. 용량 재측정 940.6 Mbit/s(50% 470.3, 90% 846.5 Mbit/s 목표). 예비 포함 전체 약 53분.
- 실행 수: 0% 5회, 50% 5회, 90% 10회(지정 12회에서 시간 한도로 축소).
- 실패한 시도 1건: 90% run6~10을 이어 부른 두 번째 호출이 측정 전에 멈췄다. 앞 호출의 종료 trap이 iperf Pod를 대기 없이 지운 직후라 e6-iperf-client가 Ready가 되지 않았다. 측정은 없었다. Pod 삭제를 확인하고 같은 설정으로 다시 실행했다. `run.sh`는 시작 때 이전 iperf Pod의 삭제를 기다리도록 고쳤다.
- 결과: 구간 밖 0% 0/50,000(상한 0.0060%), 50% 0/50,000(0.0060%), 90% 0/100,000(0.0030%). 태그 VLAN 200/PCP 6 전부. 멈추는 조건(이탈 1건 이상)에 해당하지 않음.
- 가드 밴드 안 방출: 0% run3에서 4건(위상 2450.4~2452.6 µs, 가드 시작 뒤 0.4~2.6 µs), 50%·90% 0건. 가드 밴드 없는 실행에서 이탈이 구간 끝 뒤 2 µs 이내였던 것과 같은 크기다(게이트가 닫히기 직전에 큐에서 나온 프레임이 조금 뒤 탭을 지남).
- C2(계산만): 0% 필요 5, 50% 41, 90% 948. 늘리지 않음.
- 정리 확인: w1 qdisc 기본값(mq), iperf Pod·tcpdump·iperf3·mock_vplc 없음.
