# DRA-TSN 실험 수행 기록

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

본 실행: 2026-12-09 08:43~, 구성마다 100회, `results/paper4`. 커밋 2a577d1 기준 클러스터.
- dratsn 100/100 스트림 노드, 실패율 95% 상한 2.95%. 배치 시간 평균 100.2 ms(CV 12.5%) vs baseline 34.1 ms(CV 17.4%), 차이 66.1 ms. C2 충족.

특이 사항 (사용자 확인 필요)
- 두 구성 모두 100회 전부 alpha-w1에 배치됐다. dratsn도 alpha-w2를 한 번도 쓰지 않았다.
- 원인: 기본 스케줄러(기본 프로파일)의 자원 점수가 현재 부하 상태에서 alpha-w1이 근소하게 높다(LeastAllocated 추정 w1 77.4, w2 77.3, w3 71.7). 자원 요청이 같은 Pod는 매번 같은 노드로 간다.
- 영향: 측정은 유효하나, 요구 없는 Pod가 스트림 노드에 간 것이 우연(자원 점수)이라 두 구성의 배치 차이가 그림에 드러나지 않는다. 설계 보완 여부를 사용자에게 묻는다.

## E2. 규모

결정
- 노드 10, 100, 1000대 × 각 100회. 2026-12-09 사용자.
- 장치 = ResourceSlice에 게시되는 TSN 스트림(NIC 수가 아님).
- 장치 수 조건: 노드 수 {10, 100, 1000} × 총 장치(스트림) 수 {10, 100}의 격자, 칸마다 100회. TSN 노드 5대 고정, 노드당 스트림 2개 / 20개, 요구 Pod 10개 고정. 2026-12-09 사용자 승인.

실행: (미착수)

## E3. 노드 정지 후 재배치

결정
- 노드 정지 방법: kubelet과 containerd 정지. 복구는 두 서비스 재시작. 2026-12-09 사용자.
- 이상 감지·축출 대기 시간, 회차 간 대기, 두 구성을 같은 노드에 올리는 방법, 태깅 확인 방법: 초기 의도에 맞게 Claude가 정하고 여기에 적는다. 2026-12-09 사용자 위임.

실행: (미착수)

## E4. 태깅과 수신

실행: (미착수)

## E5. eBPF 오버헤드

결정
- 타임스탬프: 하드웨어와 소프트웨어 중 이 NIC에서 가능한 것으로 정확한 쪽을 쓴다. 2026-12-09 사용자.
- 확인(2026-12-09): alpha-w1 eno1(I210)의 `ethtool -T`에 hardware-transmit, PHC 0 있음. I210은 송신 하드웨어 타임스탬프를 한 번에 한 프레임만 처리한다.
- 방식(2026-12-09 사용자 승인): 본 측정은 소프트웨어 시각(NIC 송신 탭, 나노초)으로 하고 Pod 시각(CLOCK_TAI)과 시간축을 맞춘다(TAI−UTC 오프셋 보정). 낮은 속도에서 하드웨어 송신 시각(PHC를 phc2sys로 시스템 시계에 맞춤)으로 같은 프레임을 재서 소프트웨어 시각과의 차이를 확인한다.
- 순서: 예비 실행(작은 프레임 수)으로 시간축 정렬과 하드웨어 대조를 먼저 확인한 뒤 본 실행.

실행: (미착수)

## E6. IT 혼재 부하

결정
- 부하 생성: iperf3. 2026-12-09 사용자.
- 링크 용량: 1 Gbit/s로 보고, 착수 때 부하 없이 실측해 50%, 90%의 기준으로 삼는다. 2026-12-09 사용자.
- 확인(2026-12-09): 노드 호스트에는 iperf3가 설치돼 있지 않다. iperf3는 Pod 이미지로 돌린다(송신: alpha-w1의 Pod, 수신: 격리망의 다른 노드). 격리망 목적지로 가는 Pod 트래픽은 호스트 라우팅으로 eno1을 지난다.

실행: (미착수)
