# E1 배치

경로 인식의 충족과 비용: TSN 요구를 선언한 Pod가 스트림이 있는 노드에만 배치되는지, 그 대가로 배치가 얼마나 늦어지는지.

## 절차
- 실제 클러스터(alpha). 스트림 노드 alpha-w1, alpha-w2. 스트림 없는 TSN 노드 alpha-w3.
- 구성 두 가지를 회차마다 번갈아 실행, 구성마다 100회.
  - baseline: 요구 없는 Pod.
  - dratsn: ResourceClaimTemplate(CEL `domainId=='cell-A' && direction=='TX'`).
- 시작 상태 회전: 회차 i의 선호 노드 P를 w1→w2→w3로 돌린다. P를 뺀 노드마다 filler Pod(요청 cpu 3, mem 8Gi)를 둔다.
- 배치 시간: Pod 생성 요청 직전부터, watch가 spec.nodeName이 채워진 Pod를 전달한 시점까지(`place.py`).
- 실행: `TRIALS=100 RUN=paper4 ./run.sh`. 그림은 `../.venv/bin/python plot.py results/paper4`.

## 한정
- 배치 시간은 API 클라이언트 관측값이다. API 요청 왕복과 watch 전달 지연이 포함된다.
- 스케줄러는 기본 프로파일이다. 결과는 기본 점수 플러그인에 대한 것이다.

## 재현 메모
- Pod는 busybox, 자원 요청 없음. 회차 사이 간격 1 s(`run.env`의 `trial_gap_s`).
- filler Pod는 `spec.nodeName`으로 고정해 스케줄러를 거치지 않는다(busybox sleep, cpu 3 / memory 8Gi; 노드 allocatable cpu 7.4 / memory 약 30 GiB). 같은 회차의 두 구성은 같은 시작 상태를 본다. CSV의 `preferred` 열이 P다. 실행이 끝나면 filler를 지운다.
- 판정: dratsn Pod가 스트림 노드(alpha-w1, alpha-w2)에 배치되면 성공.
- 시작 상태를 돌리지 않으면 기본 점수(LeastAllocated)가 현재 부하에서 alpha-w1을 근소하게 높게 쳐, 요구 없는 Pod도 매번 alpha-w1(스트림 노드)에 간다. 그래서 두 구성의 차이가 드러나지 않는다. 회전은 이를 막기 위한 것이다.
- `results/paper4`: 노드별 baseline w1 34 / w2 33 / w3 33, dratsn w1 53 / w2 47 / w3 0. 배치 시간 평균 baseline 32.8 ms(CV 16.8%), dratsn 101.9 ms(CV 9.8%).
