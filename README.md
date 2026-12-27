# DRA-TSN

가상 PLC의 결정론적 통신을 위해, CNC가 계산한 **TSN 경로를 Kubernetes 표준 자원 모델로
편입**하고 그 배치 결정을 **eBPF로 프레임 수준에서 집행**하는 프레임워크.

**문제.** 제어를 가상화하면 결박은 사라지지 않고 하드웨어에서 **배치 위치**로 옮겨간다.
TSN 경로는 CNC가 특정 스위치 포트와 특정 노드 NIC을 잇도록 사전 계산·배포하므로,
현장 장치와 결정론적으로 통신할 수 있는 Pod는 그 경로가 닿아 있는 노드의 Pod뿐이다.
그러나 K8s 스케줄러에게 그 경로는 보이지 않는다. CPU와 메모리만 보고 배치하며, 경로가
없는 노드에 vPLC가 착지하면 성능 저하가 아니라 **제어 주기 마감 위반**이 된다.

**해법은 두 요구사항으로 나뉜다.**

- **경로 인식** — CNC가 배포한 스트림을 DRA의 ResourceSlice 장치로 게시한다
  (1 스트림 = 1 장치). 스케줄러 교체 없이, 표준 Filter가 경로 보유 노드로 배치를
  한정한다. 틀리게 놓느니 Pending으로 둔다.
- **경로 준수** — 배치된 Pod의 트래픽 중 **사전에 선언된 스트림과 일치하는 흐름만**
  eBPF가 VLAN/PCP 태깅하여 보호 경로로 내보낸다(TX). 수신은 노드 endpoint를 Pod로
  DNAT·redirect하여 kube-proxy와 conntrack을 우회한다(RX). 나머지 트래픽은 기존 CNI가
  그대로 처리한다.

eBPF는 트래픽을 관측해 스트림을 **추론**하는 수단이 아니라, 제어 평면이 선언한 스트림을
**집행**하는 수단이다. 경로의 계산과 우선순위는 CNC의 권한으로 남는다. 이 프레임워크는
이미 깔린 경로 집합 위에서 **워크로드의 위치를 정하는 문제**를 푼다.

---

## 아키텍처 (4 컴포넌트)

```
[OT] Actuator/Sensor ──┐
                       ├── TSN Switch (CNC가 GCL 배포)
[OT] Sensor    ────────┘
                       │  ↑ 정적 TSN 경로
[Control plane]        │      TSN Controller (Deployment, leader-elected singleton)
                       │        ├ CNC Client   — RESTCONF(RFC 8040) SSE 구독 (read-only)
                       │        └ Stream Mapper — TSNNic × CNC topology join → TSNStream CR
                       │            ▲ TSNNic CR        │ TSNStream CR (watch)
[Edge Node]            │            │                  ▼
  └ DRA Plugin (DaemonSet, hostNetwork/privileged)
      ├ NIC Discovery         — TSN-capable NIC → TSNNic CR
      ├ ResourceSlice Publisher — 자기 노드 stream → device 게시 (1 stream = 1 device)
      ├ NodePrepareResources  — claim 할당 → pod→stream config를 BoltDB checkpoint 저장
      ├ NRI Plugin            — pod 기동 시 bpf map insert + veth XDP attach + env 주입
      └ eBPF
          ├ TX (host-side veth TCX HEAD ingress) — map-hit→(SNAT)+L2 rebuild+VLAN/PCP 태깅+skb mark+bpf_redirect(NIC), miss→TCX_NEXT(cilium)
          ├ TX guard (물리 NIC TCX HEAD egress)  — skb mark=TSN_TX_MARK→TCX_PASS(cilium VLAN 필터 우회), else→TCX_NEXT
          ├ RX (물리 NIC XDP ingress)            — VLAN 태그 필수(untagged→PASS)→strip+map-hit→DNAT+devmap redirect, miss→XDP_PASS
          └ veth dummy XDP (pod eth0)            — RX redirect 착지 활성화
```

격리 모델: **스트림 단위 선택 우회 + host-ns 격리.** vPLC는 일반 cilium Pod, bpf map-match 패킷만
전용 평면을 탄다 (map miss = cilium 정상 경로). TX는 pod egress를 host-side veth ingress에서 잡아
host 라우팅/netfilter/conntrack/cilium *前*에 NIC으로 직접 redirect → TSN flow를 host ns에서 격리.
redirect는 skb 경로(`dev_queue_xmit`)라 NIC qdisc(taprio/etf) 통과 = SW 시분할 셰이핑 호환.
cilium 무침습(agent 코드/config/restart 미변경).

---

## 디렉터리 구조 / 컴포넌트 구현 위치

```
DRA-TSN/
├── api/v1alpha1/               # CRD 타입 (Phase 1)
│   ├── groupversion_info.go    #   group tsn.dra.net/v1alpha1, scheme 등록
│   ├── tsnnic_types.go         #   TSNNic   (노드 TSN-capable NIC 인벤토리)
│   ├── tsnstream_types.go      #   TSNStream (CNC stream × NIC join 결과, TX/RX)
│   └── zz_generated.deepcopy.go#   deepcopy (수기 작성, controller-gen 불요)
│
├── cmd/
│   ├── controller/main.go      # TSN Controller (Deployment) — manager + leader election + Mapper
│   ├── kubeletplugin/main.go   # DRA Plugin (DaemonSet) — manager + DRA helper + NIC discovery
│   │                           #   + ResourceSlice republisher + eBPF loader + NRI 배선
│   └── mock-cnc/main.go        # mock CNC — RESTCONF GET + SSE on-change + admin API
│
├── pkg/
│   ├── cnc/                    # Phase 1: CNC observer
│   │   ├── types.go            #   Stream/Endpoint/Event 데이터 모델
│   │   └── client.go           #   CNCClient 인터페이스 + HTTP/SSE mock 구현
│   ├── controller/mapper.go    # Phase 1: Stream Mapper — join + 풀싱크 reconcile
│   ├── inventory/              # Phase 2: NIC discovery (라벨 기반)
│   │   ├── discovery.go        #   Discover/ParseCapableNics → TSNNic spec
│   │   └── reconciler.go       #   NodeReconciler: capable-nics 라벨 watch → TSNNic GC/게시 + NIC (de)attach (라벨 변화를 따라감)
│   ├── resourceslice/publisher.go # Phase 2: TSNStream → ResourceSlice device 변환
│   ├── dra/driver.go           # Phase 2: NodePrepare/Unprepare → checkpoint 기록, unprepare 때 데이터 경로 해제
│   ├── checkpoint/store.go     # Phase 2/3: BoltDB pod→stream 체크포인트 (claim 인덱스 포함)
│   ├── nri/                    # Phase 3: NRI hooks
│   │   ├── hooks.go            #   RunPodSandbox(map insert+veth XDP)/CreateContainer(AddEnv)/
│   │   │                       #   StopPod/RemovePod(cleanup)/Synchronize(재시작 복구), 끊기면 재연결
│   │   │                       #   bind 시점만 프로그래밍, 실행 중 Pod는 안 고침 (할당 고정과 맞춤)
│   │   ├── sweep.go            #   멈춘 sandbox의 데이터 경로 해제 + 주인 없는 맵 항목·링크 정리
│   │   └── netns.go            #   pod netns 진입 → pod IP/MAC + host-veth ifindex 추출
│   └── ebpf/                   # Phase 3: eBPF 로더
│       ├── gen.go              #   //go:generate bpf2go (tx/rx/veth)
│       ├── loader.go           #   load + pin + AttachNIC(RX XDP) + AttachVethTCX(TX) + AttachVethXDP(veth dummy)
│       ├── maps_types.go       #   map key/value Go struct (C 레이아웃 일치) + 생성자
│       └── maps_ops.go         #   PutTX/DelTX/PutRX/DelRX/PutDevmap (NRI가 사용)
│
├── bpf/                        # Phase 3: eBPF C 소스
│   ├── tsn_common.h            #   map struct + TCX 리턴코드 정의 (Go와 byte 단위 일치)
│   ├── tx.c                    #   host-veth TCX HEAD ingress: lookup→(SNAT)→L2 rebuild→vlan_push→bpf_redirect(NIC) / miss→TCX_NEXT
│   ├── rx.c                    #   XDP ingress: (vlan strip)→lookup→DNAT(incremental csum)→redirect_map / miss→XDP_PASS
│   ├── veth_dummy.c            #   XDP_PASS (redirect 착지용)
│   └── headers/vmlinux.h       #   BTF 덤프 (make vmlinux)
│
├── deployments/
│   ├── crds/{tsnnic,tsnstream}.yaml
│   ├── deviceclass.yaml        # DeviceClass tsn.dra.net
│   ├── controller.yaml         # Controller Deployment + RBAC
│   ├── daemonset.yaml          # DRA+NRI DaemonSet (전 노드, privileged/hostNetwork, bpffs/nri/kubelet 마운트)
│   ├── mock-cnc.yaml           # mock CNC Deployment + Service
│   ├── registry.yaml           # 루프용 in-cluster registry:2 (NodePort 30500)
│   ├── registry-certs.yaml     # 각 노드 containerd certs.d insecure 드롭인 DaemonSet
│   ├── tsn-scheduler.yaml      # (선택) 두 번째 스케줄러 — 논문 실험에는 배포하지 않음
│   ├── examples/               # 예시 ResourceClaimTemplate + vPLC Pod (vplc-tx, vplc-tx-scheduled,
│   │                           #   vplc-baseline, mock-vplc)
│   └── Dockerfile.{controller,mock-cnc,kubeletplugin,tsn-scheduler}
│
├── tests/                      # 스모크 테스트 — tests/README.md
│   ├── lib.sh                  # 공통 헬퍼 (PASS/FAIL/SKIP, wait_for, 술어)
│   ├── run_all.sh              # 전 phase 실행
│   ├── smoke_phase{1,2,3,5}_*.sh # phase별 스모크
│   ├── dataplane_e2e.sh        # TX/RX 데이터 경로 종단 확인
│   ├── rx_dnat_test.sh         # RX DNAT 확인
│   └── loop.sh                 # build→push→deploy→scenario→test 루프 드라이버
│
├── scheduler/                  # Phase 5 (선택 구성): 두 번째 스케줄러 (별도 Go 모듈). E1~E6에는 쓰지 않았고 kind 데모가 쓴다
│   ├── cmd/tsn-scheduler/      #   upstream kube-scheduler + 플러그인 등록
│   └── pkg/tsnslack/plugin.go  #   TSNSlackScore (802.1Qcc max−accumulated)
│
├── experiments/                # 논문 평가 실험 — experiments/README.md (실험당 run.sh → results/ → plot.py)
│   ├── E0_setup.md             #   클러스터 재구성 결과 (노드, NIC, 스트림)
│   ├── e1_placement/           #   E1 배치 정확성과 배치 시간
│   ├── e2_scale/               #   E2 노드 수에 따른 배치 시간 (KWOK)
│   ├── e3_failover/            #   E3 노드 정지 뒤 재배치
│   ├── e4_tagging/             #   E4 흐름별 TX 태깅과 RX 전달
│   ├── e5_overhead/            #   E5 eBPF 데이터 경로의 시간·CPU 비용
│   ├── e6_load/                #   E6 IT 부하에서 taprio 게이트 구간 준수
│   ├── figures/                #   논문 그림과 요약 표 (make_figures.py)
│   ├── kind/, fig_regime/, fig_mixed/ # Digital Shadow용 kind 클러스터와 장애 시나리오 (논문 실험 아님)
│   └── env.sh, lib.sh, run_all.sh, paperstats.py, thesis_colors.py
│
├── docs/                       # 설계 결정(decisions.md) + 데이터 경로 수동 확인 런북(e2e_run_book.md) — docs/README.md
├── isaac-sim/                  # Digital Shadow — kind 클러스터 상태를 Isaac Sim 씬에 그림 — isaac-sim/README.md
│
├── Makefile                    # build/generate(bpf2go)/vmlinux/image/push (+ *-scheduler)
└── go.mod                      # module tsn.dra.net/dratsn
```

---

## 설계 결정

지금 코드에 살아 있는 결정과 그 이유는 [`docs/decisions.md`](docs/decisions.md)에 모았다.
결정마다 한두 줄이고, 개발 중에 폐기한 결정(실행 중 Pod 갱신 등)도 따로 적었다.

---

## 데이터 스키마

각 컴포넌트가 실제로 주고받는 데이터 형상. 진실원천은 CNC stream → TSNStream → (ResourceSlice |
BoltDB checkpoint → bpf map | env)로 흐른다.

### CRD — `TSNNic` (DRA 게시 / Controller 소비)

`spec` ([`api/v1alpha1/tsnnic_types.go`](api/v1alpha1/tsnnic_types.go)):

| 필드 | 타입 | 의미 |
|---|---|---|
| `nodeName` | string | NIC 호스트 노드 |
| `ifName` | string | 커널 인터페이스명 (eno5 등) |
| `pciAddress` | string | PCI 주소 (opt) |
| `macAddress` | string | NIC MAC (opt) |
| `hostIP` | string | NIC에 바인드된 host IP = **RX 수신 endpoint** (opt) |
| `tsnCapable` | bool | TSN 판별 결과 |
| `features` | []string | 지원 기능 (taprio, hw-vlan-insert, ptp) |

### CRD — `TSNStream` (Controller 게시 / DRA 소비)

`spec` ([`api/v1alpha1/tsnstream_types.go`](api/v1alpha1/tsnstream_types.go)) — CNC stream × NIC join 결과:

| 필드 | 타입 | 의미 | 분류 |
|---|---|---|---|
| `streamId` | string | **개별** CNC stream 식별자 (예: `s-tx`) | identity |
| `nodeName` / `ifName` | string | join된 NIC | identity |
| `direction` | enum `TX`\|`RX` | 방향 | identity |
| `domainId` | string | TSN **도메인/셀 그룹** (예: `cell-A`, 802.1Qcc TSN domain) — streamId와 별개, **1 domain : N streams** | identity |
| `dst` | {`ip`,`port`,`mac?`} | TX=외부 listener / RX=노드 NIC endpoint | data-plane |
| `vlanId` | int (0–4094) | 802.1Q VLAN | data-plane |
| `pcp` | int (0–7) | 802.1p 우선도 | data-plane |
| `talker`/`listener` | {ip,mac} | endpoint 정보 (opt) | — |

> identity = ResourceClaim selector가 쓰는 불변 필드. data-plane은 pod **bind 시점에만** 적용되고
> 런타임 변경은 실행 중 Pod에 반영하지 않는다 — 변경은 pod 재생성으로 반영.

### ResourceSlice device attribute (도메인 = `tsn.dra.net`)

1 stream = 1 device, pool = 노드명 ([`pkg/resourceslice/publisher.go`](pkg/resourceslice/publisher.go)).
CEL selector는 `device.attributes['tsn.dra.net'].<key>`로 읽음:

`streamId`(str), `ifName`(str), `direction`(str), `domainId`(str).

> **identity 필드만 발행**. DRA attribute는 전부 selectable이라, data-plane 필드
> (vlanId/pcp/dst)를 노출하면 selector가 가변값(CNC가 바꿀 수 있음)에 배치를 묶어 flap을 부른다 →
> 안 내보내 불변식을 구조로 강제한다. 그 값들은 TSNStream CR(SSOT)·checkpoint에 있다.

### ResourceClaim selector (사용자 작성)

```yaml
devices:
  requests:
    - name: tx
      exactly:
        deviceClassName: tsn.dra.net
        selectors:
          - cel:
              expression: >-
                device.attributes['tsn.dra.net'].domainId == 'cell-A' &&
                device.attributes['tsn.dra.net'].direction == 'TX'
```

> selector는 **identity 필드만** 사용 (예시: domainId + direction). data-plane 필드(vlan/pcp/dst)는
> 안 씀. 예시 전체: [`deployments/examples/mock-vplc.yaml`](deployments/examples/mock-vplc.yaml).

### Pod env — `TSN_STREAMS` (NRI AddEnv 주입)

pod에 bind된 모든 stream의 JSON 배열. vlan/pcp는 미노출(eBPF 투명 태깅):

```json
[{"id":"s-tx","dir":"TX","dst":"10.0.0.5:5000"},{"id":"s-rx","dir":"RX","port":6000}]
```

### BoltDB checkpoint (pod→stream SoT)

[`pkg/checkpoint/store.go`](pkg/checkpoint/store.go). bucket 2개:

- `pods`: key = pod UID → `PodRecord`
  ```
  PodRecord { podUid, namespace, name, streams[]StreamConfig,
              podIp, podMac, hostVethIfindex,   # NRI가 pod 기동 시 채움 (teardown/재시작 복구용)
              updatedAt }
  StreamConfig { streamId, direction(TX|RX), ifName, vlanId, pcp,
                 dstIp, dstPort, dstMac }
  ```
- `claims`: key = claim UID → `[]podUID` (DRA Unprepare용)

### bpf map 스키마 ([`bpf/tsn_common.h`](bpf/tsn_common.h) — Go 미러 [`pkg/ebpf/maps_types.go`](pkg/ebpf/maps_types.go))

pin 경로 `/sys/fs/bpf/tsn/<map>`. IP/port = network-order 바이트, vlan/ifindex = native uint,
padding 제로화(HASH raw 바이트 비교).

| map | type | key | value |
|---|---|---|---|
| `tx_flows` | HASH | `{src_ip(pod), dst_ip, dst_port, proto, _pad}` (4-tuple, src_port 제외) | `{snat_src_ip, nic_ifindex, vlan_id, pcp, flags, dst_mac[6], src_mac[6]}` |
| `rx_flows` | HASH | `{src_ip(talker), orig_dst_ip(노드), dst_port, proto, _pad}` (tx_flows 키와 같은 모양) | `{pod_ip, veth_ifindex, pod_port, expected_vid, pod_mac[6], talker_mac[6]}` |
| `xdp_devmap` | DEVMAP | `veth_ifindex` | 동일 veth ifindex (redirect 메커니즘) |
| `tx_ts` | ARRAY | probe seq | `{t1, t2}` (지연 측정, TAI ns) |
| `rx_ts` | ARRAY | probe seq | `{t3}` (지연 측정, TAI ns) |

상수: `TX_FLAG_SNAT=0x1`(value.flags bit0), `TSN_TX_MARK=0xDA75`(egress 가드 표식),
TCX 리턴 `TCX_NEXT=-1`(다음 프로그램) / `TCX_PASS=0`(체인 종료=우회).

---

## 빌드

```bash
# 의존: go(GOTOOLCHAIN=auto로 1.25 자동), clang, bpf2go, docker, kubectl
make generate      # bpf2go (tx/rx/veth) → pkg/ebpf/*_bpfel.{go,o}
make build         # bin/controller, bin/mock-cnc, bin/kubeletplugin
make test          # go test ./...
make vmlinux       # bpf/headers/vmlinux.h 재생성 (실행 중 커널의 BTF)
REGISTRY=<registry> TAG=<tag> make image push   # 이미지 3개

# (선택) tsn-scheduler — 별도 Go 모듈
make build-scheduler test-scheduler image-scheduler push-scheduler
```

`pkg/ebpf/*_bpfel.o`는 커밋되어 있어 clang 없이도 `make build`가 된다. `make generate`로 다시 만들면
컴파일러 버전에 따라 바이트가 달라질 수 있다(커밋된 `rx_bpfel.o`, `tx_bpfel.o`는 clang 18.1.3으로 다시 만든 것과
레지스터 배정이 다르다).

## 배포

전제 클러스터: Kubernetes 1.34(DRA `resource.k8s.io/v1`), containerd 2.x(NRI 켬), Cilium(XDP 가속 끔 —
eno1의 XDP 훅을 `tsn_rx`가 쓴다), TSN NIC이 있는 워커. 논문 실험 클러스터의 값은
[`experiments/E0_setup.md`](experiments/E0_setup.md).

[`tests/loop.sh`](tests/loop.sh)가 빌드부터 스모크까지 한 번에 한다.

```bash
cd tests
./loop.sh all        # build → push → deploy → scenario(mock CNC 스트림 + 예시 claim) → test
./loop.sh redeploy   # 코드 수정 후 재빌드 + 롤아웃
./loop.sh clearpins  # bpf 맵 struct를 바꾼 뒤 노드의 pin 제거
```

`deploy`가 하는 일(손으로 할 때의 순서):
1. `kubectl apply -f deployments/crds/ -f deployments/deviceclass.yaml`
2. (클러스터 안 registry를 쓸 때) `kubectl apply -f deployments/registry.yaml -f deployments/registry-certs.yaml`
3. TSN 노드 선언: `kubectl label node <node> tsn.dra.net/capable-nics=<iface>`
4. `deployments/{mock-cnc,controller,daemonset}.yaml`의 `REGISTRY`, `:TAG`를 바꿔 apply

환경 변수: `REG`, `TAG`, `TSN_NODE`, `TSN_IFACE`, `RX_ENDPOINT_IP`, `NS` — [`tests/loop.sh`](tests/loop.sh),
[`tests/lib.sh`](tests/lib.sh). 워크로드 예시는 [`deployments/examples/`](deployments/examples/)
(`vplc-tx.yaml`: TX claim 하나, `mock-vplc.yaml`: 스트림 4개, `vplc-baseline.yaml`: claim 없는 비교용,
`vplc-tx-scheduled.yaml`: tsn-scheduler로 배치).

## 테스트

스모크 테스트와 데이터 경로 종단 확인은 [`tests/README.md`](tests/README.md), 손으로 tcpdump로 보는 절차는
[`docs/e2e_run_book.md`](docs/e2e_run_book.md).

```bash
cd tests
PHASES="1 2" ./run_all.sh                                   # 제어 평면
NODE=alpha-w1 TSN_IFACE=eno1 ./smoke_phase3_dataplane.sh    # 데이터 경로 (노드의 bpftool)
```

## 논문 실험 (E0~E6)을 다시 돌리기

[`experiments/README.md`](experiments/README.md)가 입구다. 거기에 실험 목록, venv, 공통 설정, 통계 규칙(C1, C2),
결과 디렉터리 규칙이 있고, 실험마다 디렉터리의 `README.md`에 절차, 논문 실행의 명령, 재현 메모가 있다.
클러스터 구성은 [`experiments/E0_setup.md`](experiments/E0_setup.md).

```bash
cd experiments
python3 -m venv .venv && .venv/bin/pip install matplotlib numpy scipy kubernetes
cd e1_placement && TRIALS=100 RUN=myrun ./run.sh && ../.venv/bin/python plot.py results/myrun
cd ../figures && ../.venv/bin/python make_figures.py      # 논문 그림 + summary_table.md
```

## 결과 위치

- 실험마다 `experiments/<실험>/results/paper4/`(E2는 `paper4-n10`, `paper4-ext`도, E5는 `paper5/`)에 CSV,
  `summary.md`, 그림이 있다. E5 `paper4/`는 패킷 탭과 NIC 하드웨어 시각의 대조 근거로 남겼다.
- 논문 그림과 요약 표: [`experiments/figures/`](experiments/figures/) (`fig_e*.{pdf,png}`,
  [`summary_table.md`](experiments/figures/summary_table.md), `table_e3_stages.md`, `captions.md`).
- pcap 등 큰 원시 파일은 커밋하지 않았다.

| | 경로 인식 | 경로 준수 |
|---|---|---|
| 충족 | 스트림 노드 배치 DRA-TSN 100/100, baseline 67/100 (E1) | 흐름 8개, 400,000프레임, 위반 0 (E4) |
| 비용 | 배치 시간 평균 차이 69.1 ms (E1); 노드당 기울기 DRA-TSN 0.0538–0.0672, baseline 0.0030–0.0037 ms/노드 (E2) | 태깅 시간 p50 차이(DRA-TSN − CNI) −1.47 ~ −1.10 µs; 프레임당 eBPF 실행 시간 DRA-TSN 350–579 ns, CNI 1,683–2,818 ns (E5) |
| 유지 | 스트림 노드 재배치 DRA-TSN 100/100, baseline(label) 50/100 (E3) | 부하별 구간 밖 프레임 0% 0/50,000, 50% 0/50,000, 90% 0/100,000 (E6) |

## Digital Shadow

`experiments/kind`의 kind 클러스터 2개(DRA-TSN, vanilla)에서 `experiments/fig_regime`·`fig_mixed`의 노드 장애
시나리오를 돌리고, `live_serve.py`가 클러스터 상태를 HTTP로 내보내면 Isaac Sim 확장
`isaac-sim/exts/dratsn.live`가 공장 씬에 그린다. 입구는 [`isaac-sim/README.md`](isaac-sim/README.md).
kind에서는 드라이버를 `-dataplane=false`로 돌리므로 eBPF 데이터 경로는 없다.

## 상태와 한계

실험(E0~E6, E5 재실험)은 2026-12에 끝났다. 저장소는 그 시점의 기록이다.

- **구현.** Phase 1~3(CNC 관측·TSNStream, DRA 게시·할당, NRI·eBPF 데이터 경로). Phase 4(경로 이상 감지)는
  **구현하지 않음**. Phase 5(tsn-scheduler)는 선택 구성이다. 논문 실험은 기본 스케줄러로 했고 실제
  클러스터에 배포하지 않았다. kind 데모(`experiments/kind/deploy.sh`)는 배포한다.
- **2026-12-14 수정 두 건** (E3에서 발견, [`experiments/e3_failover`](experiments/e3_failover/README.md)):
  - NRI 재연결(3b3a828): containerd와의 NRI 연결이 끊기면 횟수 제한 없이 1 s~30 s 지수 백오프로 다시 연결하고,
    재등록 때 Synchronize로 상태를 다시 맞춘다. 이전에는 재연결을 포기해 데몬 재시작이 필요했다.
  - unprepare 때 데이터 경로 정리(59d8833, ab271b9): claim unprepare 때 체크포인트 기록을 지우기 전에 그 Pod의
    맵 항목과 링크를 지운다. 시작·재연결 때 멈춘 sandbox와 주인 없는 맵 항목도 정리한다.
- **한계.**
  - TSN 스위치 없이 격리망(I210, 1 Gbit/s)에서 검증했다. taprio는 소프트웨어 모드다.
  - mock CNC는 스트림을 메모리에만 둔다. Pod가 재시작되면 스트림을 다시 넣어야 한다.
  - 실행 중 Pod에는 TSNStream 변경을 반영하지 않는다(Pod 재생성으로 반영).
  - TSN 스트림 프레임에는 Cilium의 정책, conntrack, 관측이 적용되지 않는다(Cilium 체인을 우회).
  - 맵 struct를 바꾸면 노드별 pin을 손으로 지워야 한다(`loop.sh clearpins`). 라벨을 지우면 그 NIC을 쓰는
    실행 중 RX Pod는 끊긴다(노드를 비-TSN으로 바꾸는 것은 drain을 전제로 한다).

## 참고한 레퍼런스 구현

| 패턴 | 출처 | 차용 위치 |
|---|---|---|
| 스캐폴드 베이스 (kubeletplugin, DRA helper, PrepareResourceClaims) | `dra-example-driver` (K8s SIG) | `cmd/kubeletplugin`, `pkg/dra` |
| `kubeletplugin.Start`/`Helper.PublishResources`/`DriverResources` | `dra-example-driver` `cmd/.../driver.go`, `state.go` | `pkg/resourceslice`, `cmd/kubeletplugin` |
| NRI stub hooks (`stub.New`, RunPodSandbox/CreateContainer 패턴) | `dranet` `pkg/driver/nri_hooks.go`, `driver.go` | `pkg/nri/hooks.go` |
| eBPF TCX/XDP attach·detach, `/sys/fs/bpf` pin | `dranet` `pkg/driver/ebpf.go` | `pkg/ebpf/loader.go` |
| NIC 인벤토리 (netlink/sysfs) | `dranet` `pkg/inventory/db.go` | `pkg/inventory/discovery.go` (라벨 기반으로 축약) |
| BoltDB 체크포인트 | `dranet` `pkg/driver/pod_device_config_bolt.go` | `pkg/checkpoint/store.go` |

`dranet`, `dra-example-driver`는 수정하지 않고 패턴만 가져왔다. `bpf/tx.c`의 TX VLAN 태깅은 저자의 이전 eBPF
실습 코드에서 시작해 4-tuple 키, SNAT 토글, RX 경로를 새로 썼다.
