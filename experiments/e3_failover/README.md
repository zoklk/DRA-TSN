# E3 노드 정지 후 재배치

경로 인식·준수의 유지: TSN Pod가 올라간 노드가 멈추면, 다른 스트림 노드로 다시 배치되고 태깅이 유지되는지 본다.

## 절차
- 실제 클러스터. 두 구성의 Pod를 같은 노드 X(w1, w2를 번갈아)에 올린다.
  - dratsn: Deployment + ResourceClaimTemplate.
  - label: Deployment + nodeSelector `tsn.dra.net/capable=true`, 워커 3대.
- X에서 `systemctl stop kubelet containerd`를 실행하고 watch로 단계를 잰다: NotReady → 축출 → 스케줄 → 기동.
- dratsn의 대체 Pod로 20프레임을 보내 eno1에서 태깅을 확인한다. 그다음 X를 복구한다(서비스 시작, dratsn 데몬 Pod 재시작).
- 라벨 구성이 갈 노드는 filler Pod로 회차마다 바꾼다(스트림 노드 / alpha-w3).
- 실행: `SSH_PASS=... TRIALS=100 RUN=paper4 ./run.sh`. 그 뒤 `summarize.py`, `plot.py`.

## 한정
- 이상 감지 시간은 클러스터 설정(node-monitor-grace-period 40 s)이 정한다. Pod의 NoExecute 허용은 0 s로 했다.
- 복구 절차에 dratsn 데몬 재시작이 들어 있다. NRI 플러그인이 containerd가 오래 끊기면 다시 붙지 않기 때문이다(`procedures.md` E3, F-E3-1).
- 노드 정지는 kubelet과 containerd만 멈춘다. 네트워크와 전원은 그대로다.
