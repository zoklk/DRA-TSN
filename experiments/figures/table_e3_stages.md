# E3 단계별 시간 (s, 평균)

e3_failover/results/paper4, 구성마다 100회. 각 단계는 이전 단계부터의 시간, 합계는 정지 명령부터 새 Pod Ready까지. 이상 감지는 Kubernetes 기본 설정(node-monitor-grace-period 40s)에 따른다. baseline = 노드 라벨 + nodeSelector.

| 단계 | DRA-TSN | baseline |
|---|---|---|
| 이상 감지 (정지 → NotReady) | 39.462 | 39.462 |
| 축출 (NotReady → 삭제 표시) | 0.316 | 0.313 |
| 스케줄 (삭제 표시 → 배치) | 0.123 | 0.045 |
| 기동 (배치 → Ready) | 1.413 | 1.377 |
| 합계 (정지 → Ready) | 41.31 | 41.20 |
