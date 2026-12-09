# E1 배치 결과 (paper4)

- 실행 일시: 2026-12-09T08:42:55+00:00
- 커밋: 2a577d1, 컨텍스트: kubernetes-admin@alpha.nexus.local, Kubernetes v1.34.3
- 노드(이름:커널:런타임): alpha-m1:6.8.0-149-generic:containerd://2.1.3 alpha-w1:6.8.0-149-generic:containerd://2.1.3 alpha-w2:6.8.0-149-generic:containerd://2.1.3 alpha-w3:6.8.0-149-generic:containerd://2.1.3
- 스트림이 있는 노드: alpha-w1, alpha-w2. TSN 노드: alpha-w1 alpha-w2 alpha-w3
- 반복: 구성마다 100회, 두 구성을 회차마다 번갈아 실행, 회차 간격 1 s
- 배치 시간: Pod 생성 요청 직전부터 watch가 spec.nodeName이 채워진 Pod를 전달한 시점까지 (API 클라이언트, 단조 시계).

## 노드별 배치 횟수

| 구성 | alpha-w1 | alpha-w2 | alpha-w3 | 스트림 노드 비율 |
|---|---|---|---|---|
| baseline | 100 | 0 | 0 | 100/100 (100.0%) |
| dratsn | 100 | 0 | 0 | 100/100 (100.0%) |

## 배치 정확성 (dratsn)

| 시행 | 스트림 노드에 배치 | 실패 | 실패율의 95% 상한 (Clopper-Pearson, 한쪽) |
|---|---|---|---|
| 100 | 100 | 0 | 2.95% |

## 배치 시간 (ms)

| 구성 | n | 평균 | 표준편차 | CV | 평균의 95% CI | p50 | p90 | 최소 | 최대 |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 100 | 34.1 | 5.9 | 17.4% | [32.9, 35.3] | 34.0 | 38.6 | 20.2 | 61.6 |
| dratsn | 100 | 100.2 | 12.5 | 12.5% | [97.7, 102.7] | 103.2 | 112.7 | 65.4 | 123.4 |

## C2 점검 (CV 25% 이하이면 100회로 평균 ±5%)

- baseline: CV 17.4% → 필요 횟수 47 (충족)
- dratsn: CV 12.5% → 필요 횟수 24 (충족)

- 평균 차이 (dratsn − baseline): 66.1 ms

## 실패하거나 제외한 회차

- 없음
