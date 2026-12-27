# docs/

- [`decisions.md`](decisions.md) — 지금 코드에 살아 있는 설계 결정과 그 이유.
- [`e2e_run_book.md`](e2e_run_book.md) — 데이터 경로를 tcpdump로 손으로 확인하는 런북
  (TX 태깅·SNAT, RX DNAT·VLAN strip). [`../tests/dataplane_e2e.sh`](../tests/dataplane_e2e.sh)의 수동판이다.

빌드·배포는 저장소 [`README.md`](../README.md), 스모크 테스트는 [`../tests/README.md`](../tests/README.md),
논문 실험(E0~E6)을 다시 돌리는 법은 [`../experiments/README.md`](../experiments/README.md)에 있다.
