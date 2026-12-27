# 설계 결정

지금 코드에 살아 있는 결정만 적는다. 결정마다 무엇을 정했는지와 그 이유를 한두 줄로 쓴다.
개발 중에 쓰다 버린 결정(실행 중 Pod 갱신 등)은 마지막 절에 따로 적는다.

## 경로 인식 (제어 평면)

- **ResourceSlice에는 식별 필드만 게시한다.** `streamId`, `ifName`, `direction`, `domainId`만
  장치 속성으로 내고 `vlanId`, `pcp`, `dst`는 내지 않는다. DRA 속성은 모두 selector로 고를 수
  있어서, CNC가 바꿀 수 있는 값을 내면 배치가 그 값에 묶인다. 그 값들은 TSNStream CR과
  체크포인트에만 둔다. (`pkg/resourceslice/publisher.go`, 테스트 `publisher_test.go`)
- **1 스트림 = 1 장치, 풀 이름 = 노드 이름.** 스트림이 게시된 노드만 claim을 할당받으므로
  기본 스케줄러의 DRA Filter가 경로 있는 노드로 배치를 한정한다. 경로가 없으면 Pending이다.
- **TSN NIC은 노드 라벨 `tsn.dra.net/capable-nics`로 선언하고, 라벨 변화를 따라간다.**
  드라이버가 라벨을 Node watch로 수준 기반(level-triggered) 처리해, 라벨이 바뀌면 TSNNic CR을
  만들거나 지우고 NIC 프로그램을 붙이거나 뗀다. `--capable-nics` 플래그/환경 변수가 라벨보다
  우선한다. 라벨을 지우면 그 NIC을 쓰던 실행 중 RX Pod는 끊긴다(노드를 비-TSN으로 바꾸는 것은
  drain을 전제로 한다). (`pkg/inventory/reconciler.go`)
- **CNC는 읽기만 한다.** 컨트롤러는 RESTCONF/SSE로 CNC 스트림을 구독해 TSNNic과 결합한
  TSNStream CR을 만든다. 경로 계산과 우선순위는 CNC의 권한으로 남긴다. (`pkg/cnc`, `pkg/controller`)
- **TSN 여유 시간 점수(tsn-scheduler)는 선택 구성이다.** 지연 값(`maxLatencyNs` 등)은
  ResourceSlice가 아니라 TSNStream CR에서 읽는다. 논문 실험(E1~E6)은 기본 스케줄러로 했다.

## 경로 준수 (데이터 경로)

- **데이터 경로는 Pod가 뜰 때만 프로그래밍하고, 실행 중인 Pod는 고치지 않는다.** 맵 항목과
  체크포인트는 NRI RunPodSandbox에서 쓰고, 데몬이 재시작하면 체크포인트로 다시 맞춘다
  (Synchronize). TSNStream이 바뀌어도 실행 중 Pod에는 반영하지 않고, Pod를 다시 만들 때 반영한다.
  데이터 경로가 고정되는 시점을 ResourceClaim 할당이 고정되는 시점과 맞추기 위해서다.
  (`cmd/kubeletplugin/main.go`, `pkg/nri/hooks.go`)
- **claim unprepare 때 그 Pod의 데이터 경로를 내린다.** 체크포인트 기록을 지우기 전에 맵 항목과
  링크를 지운다. NRI가 끊긴 동안 멈춘 sandbox에는 정지 훅이 오지 않을 수 있어, unprepare를 확실한
  해제 신호로 쓴다. 시작과 재연결 때는 멈춘 sandbox와 주인 없는 맵 항목도 정리한다.
  (`pkg/dra/driver.go`, `pkg/nri/sweep.go`)
- **NRI 연결이 끊기면 횟수 제한 없이 다시 연결한다.** 1 s부터 두 배씩, 최대 30 s 간격으로 재시도하고,
  재등록 때 runtime이 보내는 Synchronize로 상태를 다시 맞춘다. (`pkg/nri/hooks.go`)
- **일치하는 프레임만 Cilium 체인을 우회하고, 나머지는 Cilium이 처리한다.** TX는 Pod 쪽 veth의
  호스트 측 tcx ingress에서 `tx_flows`와 일치하는 프레임만 태깅해 NIC으로 redirect하고,
  불일치는 `TCX_NEXT`로 Cilium에 넘긴다. NIC egress 가드(`tsn_tx_guard`)는 표식
  (`TSN_TX_MARK`)이 붙은 프레임만 `TCX_PASS`로 Cilium의 VLAN 필터를 지나게 한다. RX는 NIC XDP에서
  `rx_flows`와 일치하는 프레임만 DNAT해 Pod로 redirect하고, 불일치는 태그를 벗기지 않은 채
  `XDP_PASS`로 넘긴다(불일치 프레임이 일반 트래픽과 구별되지 않아야 한다). (`bpf/tx.c`, `bpf/rx.c`)
- **TX를 호스트 측 veth ingress에서 잡는다.** 호스트 라우팅·netfilter·conntrack·Cilium보다 앞에서
  NIC으로 보내 TSN 흐름을 호스트 네임스페이스에서 격리한다. redirect는 `dev_queue_xmit`을 거치므로
  NIC의 qdisc(taprio 등)를 지난다.
- **PCP를 `skb->priority`에 복사해 qdisc가 분류하게 한다.** `skb->priority`는 커널 내부 값이라
  선로에 나가지 않고, NIC의 mqprio/taprio가 이 값으로 흐름을 트래픽 클래스에 넣는다. (`bpf/tx.c`)
- **수신 스트림은 엔드포인트만으로 식별하지 않는다.** `rx_flows` 키는 `tx_flows` 키와 같은 모양
  (송신자 IP + 엔드포인트 + 프로토콜)이고, 선로의 VID와 송신자 MAC이 스트림과 다르면 DNAT하지 않고
  Cilium에 넘긴다. 그래서 RX 스트림에는 송신자 IP가 반드시 있어야 하고, 없으면 항목을 쓰지 않는다.
  (`bpf/tsn_common.h`, `bpf/rx.c`, `pkg/nri/hooks.go`)
- **지연 측정용 맵(`tx_ts`, `rx_ts`)을 배포 빌드에 둔다.** 측정용 프레임(페이로드 앞의 magic)에만
  시각을 적고, 그 밖의 프레임은 맵과 일치한 TSN 프레임에서 magic 비교 한 번만 치른다. 그래서 배포한
  코드 그대로 측정한다. E5의 진입 시각(`tx_ts_in`)만은 `-DTSN_TS_IN` 측정 빌드에만 있다.
  (`bpf/tsn_common.h`, `bpf/tx.c`)

## 쓰다 버린 결정

- **실행 중 Pod 갱신(live-update).** TSNStream의 VLAN/PCP/목적지가 바뀌면 실행 중 Pod의 맵 항목을
  고치는 기능을 구현했다가 폐기했다. 지금은 Pod 재생성으로만 반영한다.
- **경로 이상 감지(Phase 4).** 명세만 있었고 구현하지 않았다. 관련 맵도 코드에 없다.
