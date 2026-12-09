# E1 배치 결과 (paper4)

- 실행 일시: 2026-12-09T10:26:31+00:00
- 커밋: 2e9d629, 컨텍스트: kubernetes-admin@alpha.nexus.local, Kubernetes v1.34.3
- 노드(이름:커널:런타임): alpha-m1:6.8.0-149-generic:containerd://2.1.3 alpha-w1:6.8.0-149-generic:containerd://2.1.3 alpha-w2:6.8.0-149-generic:containerd://2.1.3 alpha-w3:6.8.0-149-generic:containerd://2.1.3
- 스트림이 있는 노드: alpha-w1, alpha-w2. TSN 노드: alpha-w1 alpha-w2 alpha-w3
- 반복: 구성마다 100회, 두 구성을 회차마다 번갈아 실행, 회차 간격 1 s
- 시작 상태 회전: 회차 i의 선호 노드 P = [alpha-w1 alpha-w2 alpha-w3] 중 (i−1) mod 3번째. P를 뺀 노드마다 filler Pod 1개 (nodeName 고정, 요청 cpu 3, memory 8Gi). 두 구성이 같은 상태를 본다.
- 배치 시간: Pod 생성 요청 직전부터 watch가 spec.nodeName이 채워진 Pod를 전달한 시점까지 (API 클라이언트, 단조 시계).

## 노드별 배치 횟수

| 구성 | alpha-w1 | alpha-w2 | alpha-w3 | 스트림 노드 비율 |
|---|---|---|---|---|
| baseline | 34 | 33 | 33 | 67/100 (67.0%) |
| dratsn | 53 | 47 | 0 | 100/100 (100.0%) |

## 선호 노드별 배치 (행: 구성 / 선호 노드)

| 구성 | 선호 노드 | alpha-w1 | alpha-w2 | alpha-w3 |
|---|---|---|---|---|
| baseline | alpha-w1 | 34 | 0 | 0 |
| baseline | alpha-w2 | 0 | 33 | 0 |
| baseline | alpha-w3 | 0 | 0 | 33 |
| dratsn | alpha-w1 | 34 | 0 | 0 |
| dratsn | alpha-w2 | 0 | 33 | 0 |
| dratsn | alpha-w3 | 19 | 14 | 0 |

## 배치 정확성 (dratsn)

| 시행 | 스트림 노드에 배치 | 실패 | 실패율의 95% 상한 (Clopper-Pearson, 한쪽) |
|---|---|---|---|
| 100 | 100 | 0 | 2.95% |

## 배치 시간 (ms)

| 구성 | n | 평균 | 표준편차 | CV | 평균의 95% CI | p50 | p90 | 최소 | 최대 |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 100 | 32.8 | 5.5 | 16.8% | [31.7, 33.9] | 33.6 | 37.4 | 17.9 | 57.5 |
| dratsn | 100 | 101.9 | 10.0 | 9.8% | [99.9, 103.9] | 104.0 | 111.8 | 66.1 | 127.2 |

## C2 점검 (CV 25% 이하이면 100회로 평균 ±5%)

- baseline: CV 16.8% → 필요 횟수 44 (충족)
- dratsn: CV 9.8% → 필요 횟수 15 (충족)

- 평균 차이 (dratsn − baseline): 69.1 ms

## 실패하거나 제외한 회차

- 없음
