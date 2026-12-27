# E4 태깅과 수신

경로 준수의 충족: 스트림 흐름만 태깅·전달되고 나머지는 일반 경로로 가는지 프레임 단위로 센다.

## 절차
- alpha-w1. `run_once.sh`를 한 실행으로 하고, 흐름마다 10,000프레임을 보낸다. 5회 실행한다.
- TX: 요구 Pod가 :4840(OT)과 :9999(IT)를 번갈아 보내고, eno1 송신을 캡처한다. 요구 없는 Pod도 같은 송신으로 비교한다.
- RX: 주입 노드(alpha-w2)에서 VLAN 100 프레임을 보낸다. 송신자는 등록된 OT와 모르는 IT를 번갈아 쓴다. 캡처 지점은 eno1, XDP, Pod.
- 실행: `SSH_USER=... SSH_PASS=... RUNS=5 FRAMES=10000 RUN=paper4 ./run.sh`

## 한정
- TX 송신 간격은 셸 루프(약 10 ms)다. 처리량 시험이 아니다.

## 재현 메모
- 캡처 시간 `CAP_SECS` = FRAMES×2×15 ms + 40 s.
- 실행마다 `parse.sh`가 pcap을 tshark로 읽어 프레임을 분류한다. 실행당 원시 파일(pcap, `rx_ts.json` 약 10 MB)은 커밋하지 않는다. 커밋하는 것은 `packets.csv`, `summary.csv`, `rx_latency.csv`다.
- 정확성 지표는 위반 수와 Clopper-Pearson 95% 상한(5회 합계). C2는 RX XDP→Pod 지연의 실행별 p50 CV로 본다.
- 결과: 8개 흐름 모두 50,000프레임 중 위반 0, TX 누락 0(상한 0.0060%). RX OT XDP→Pod p50 6.2 µs, p99 21.5 µs.
