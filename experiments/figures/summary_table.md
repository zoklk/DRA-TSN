# 4절 요약 표

make_figures.py가 results/paper4(E2는 paper4-n10, paper4-ext 포함)에서 계산해 만든다.

| | 경로 인식 | 경로 준수 |
|---|---|---|
| 충족 | 스트림 노드 배치 DRA-TSN 100/100, baseline 67/100 (E1) | 흐름 8개, 400,000프레임, 위반 0 (E4) |
| 비용 | 배치 시간 평균 차이 69.1 ms (E1); 노드당 기울기 DRA-TSN 0.0538–0.0672, baseline 0.0030–0.0037 ms/노드 (E2) | Pod→NIC p50 차이(DRA-TSN − baseline) −1.62 ~ −1.24 µs; tsn_tx 실행 시간 264–433 ns/호출 (E5) |
| 유지 | 스트림 노드 재배치 DRA-TSN 100/100, baseline(label) 50/100 (E3) | 부하별 구간 밖 프레임 0% 0/50,000, 50% 0/50,000, 90% 0/100,000 (E6) |
