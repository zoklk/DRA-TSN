#!/usr/bin/env python3
"""E3 summary.md from results/<RUN>/failover.csv + run.env (paper/experiments.md 2절, E3)."""
import csv, os, sys
from collections import Counter
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from paperstats import fail_upper95, time_stats, fmt_time_row, TIME_HDR

run = sys.argv[1]
env = dict(l.strip().split("=", 1) for l in open(os.path.join(run, "run.env")) if "=" in l)
rows = list(csv.DictReader(open(os.path.join(run, "failover.csv"))))
arms = ["dratsn", "label"]
nodes = env["tsn_nodes"].split()
f = lambda r, k: float(r[k]) / 1000 if r[k] not in ("", None) else None

L = [f"# E3 노드 정지 후 재배치 결과 ({os.path.basename(run)})", "",
     f"- 실행 일시: {env['date']}", f"- 커밋: {env['commit']}, 컨텍스트: {env['context']}, Kubernetes {env['k8s']}",
     f"- 노드(이름:커널:런타임): {env['workers']}",
     f"- 스트림이 있는 노드: {env['stream_nodes']}. 라벨 tsn.dra.net/capable=true: {env['tsn_nodes']}",
     f"- 반복: {env['trials']}회 요청, 기록 {len(rows)//2}회. 회차마다 두 구성의 Pod(각 Deployment replicas 1)를 같은 노드 X에 두고 X의 kubelet과 containerd를 정지.",
     "- X는 회차마다 alpha-w1, alpha-w2를 번갈아 고른다(Pod가 스트림 노드에서 출발).",
     f"- 이상 감지: kube-controller-manager node-monitor-grace-period {env['node_monitor_grace_period']}, node-monitor-period {env['node_monitor_period']} (클러스터 기본 설정, 바꾸지 않음).",
     f"- 축출: 두 구성의 Pod 모두 node.kubernetes.io/unreachable·not-ready NoExecute 허용 {env['toleration_seconds']} s.",
     f"- 시작 상태: 라벨 구성이 갈 노드를 스케줄러 점수로 정해 두지 않도록, 남은 두 노드(다른 스트림 노드, alpha-w3) 중 하나에 filler Pod(cpu {env['filler_cpu']}, memory {env['filler_mem']})를 두고 회차마다 바꾼다(선호 노드 P 열).",
     f"- 태깅 확인(DRA 구성, 매 회차): 재배치된 Pod가 자기 스트림의 수신자:4840으로 UDP {env['tag_frames']}개를 보내고, 옮겨 간 노드 eno1 송신 캡처에서 모든 프레임이 VLAN 200/PCP 6이면 yes.",
     "- 시간: 정지 명령 직전(t_fault, 관측 머신 alpha-m1의 단조 시계)부터 watch가 각 사건을 전달한 시점까지. NotReady = 노드 Ready 조건이 True가 아니게 됨, 스케줄 = 새 Pod에 spec.nodeName, 기동 = 새 Pod Ready.",
     ("- 복구: containerd, kubelet 시작 → 노드 Ready → 해당 노드 dratsn 데몬 Pod 재시작(NRI 재연결 우회, procedures.md E3) → 이전 Pod 정리 → 장치 재게시 확인."
      if not any(r.get("x_tx_flows_before") for r in rows) else
      "- 복구: containerd, kubelet 시작 → 노드 Ready → 이전 Pod 정리 → 장치 재게시 확인 → X의 tx_flows에서 이전 dratsn Pod 항목이 빠질 때까지 대기(최대 180 s) 후 항목 수 기록. 데몬 Pod 재시작 없음(F-E3-1, F-E3-2 수정 뒤)."), ""]

L += ["## 재배치 대상 노드", "", "| 구성 | " + " | ".join(nodes) + " | 실패(시간 초과) | 스트림 노드로 재배치 |", "|---" * (len(nodes) + 3) + "|"]
for a in arms:
    rs = [r for r in rows if r["arm"] == a]
    c = Counter(r["to_node"] for r in rs)
    on = sum(1 for r in rs if r["to_has_stream"] == "yes")
    L.append(f"| {a} | " + " | ".join(str(c.get(n, 0)) for n in nodes) + f" | {c.get('', 0)} | {on}/{len(rs)} ({100*on/max(1,len(rs)):.1f}%) |")

L += ["", "## 선호 노드별 재배치 (라벨 구성의 우연성 확인)", "", "| 구성 | 선호 노드 P | 스트림 노드 | 스트림 없는 노드 |", "|---|---|---|---|"]
for a in arms:
    for kind in ("stream", "nostream"):
        rs = [r for r in rows if r["arm"] == a and ((r["preferred"] in env["stream_nodes"].split()) == (kind == "stream"))]
        on = sum(1 for r in rs if r["to_has_stream"] == "yes")
        L.append(f"| {a} | {'스트림 노드' if kind == 'stream' else 'alpha-w3'} | {on} | {len(rs) - on} |")

d = [r for r in rows if r["arm"] == "dratsn"]
n = len(d); bad = sum(1 for r in d if r["to_has_stream"] != "yes")
tag_ok = sum(1 for r in d if r["tagged"] == "yes")
L += ["", "## 정확성 (dratsn)", "",
      "| 항목 | 시행 | 성공 | 실패 | 실패율의 95% 상한 |", "|---|---|---|---|---|",
      f"| 스트림 노드로 재배치 | {n} | {n-bad} | {bad} | {100*fail_upper95(n, bad):.2f}% |",
      f"| 재배치 후 태깅 (모든 프레임 VLAN/PCP) | {n} | {tag_ok} | {n-tag_ok} | {100*fail_upper95(n, n-tag_ok):.2f}% |"]
lb = [r for r in rows if r["arm"] == "label"]
lb_on = sum(1 for r in lb if r["to_has_stream"] == "yes")
L += [f"", f"- 라벨 구성: 스트림 노드로 간 회차 {lb_on}/{len(lb)}. 스트림 없는 노드로 간 회차는 TSN 경로가 없다(라벨은 스트림을 모른다)."]

L += ["", "## 재배치 시간 (s, 정지 명령부터)", "", TIME_HDR.replace("구성", "구성 / 단계")]
st = {}
for a in arms:
    rs = [r for r in rows if r["arm"] == a and r["t_running"]]
    for key, lab in (("t_notready", "NotReady 감지"), ("t_evicted", "축출(삭제 표시)"),
                     ("t_scheduled", "스케줄"), ("t_running", "기동(Ready)")):
        xs = [f(r, key) for r in rs if f(r, key) is not None]
        if xs:
            st[(a, key)] = time_stats(xs)
            L.append(fmt_time_row(f"{a} / {lab}", st[(a, key)], nd=2))
L += ["", "## 단계별 소요 (s, 이전 단계부터)", "", TIME_HDR.replace("구성", "구성 / 구간")]
for a in arms:
    rs = [r for r in rows if r["arm"] == a and r["t_running"]]
    for k0, k1, lab in (("t_fault", "t_notready", "정지 → NotReady"), ("t_notready", "t_evicted", "NotReady → 축출"),
                        ("t_evicted", "t_scheduled", "축출 → 스케줄"), ("t_scheduled", "t_running", "스케줄 → 기동")):
        xs = []
        for r in rs:
            a0 = 0.0 if k0 == "t_fault" else f(r, k0)
            a1 = f(r, k1)
            if a0 is not None and a1 is not None:
                xs.append(a1 - a0)
        if xs:
            L.append(fmt_time_row(f"{a} / {lab}", time_stats(xs), nd=3))

L += ["", "## C2 점검 (재배치 완료 시간, CV 25% 이하이면 100회로 평균 ±5%)", ""]
for a in arms:
    s = st.get((a, "t_running"))
    if s:
        ok = s["cv"] <= 0.25 or s["n_required"] <= s["n"]
        L.append(f"- {a}: CV {100*s['cv']:.1f}% → 필요 횟수 {s['n_required']} " + ("(충족)" if ok else "(**미충족, 사용자 확인**)"))

fl = [r["x_tx_flows_after"] for r in d if r.get("x_tx_flows_after") not in ("", None)]
fixed = any(r.get("x_tx_flows_before") for r in d)
L += ["", "## 복구와 잔류 상태", "",
      f"- 복구 실패 회차: {sum(1 for r in d if r['recovered'] != 'yes')}",
      f"- 복구 소요(정지 명령부터 복구 확인까지) 중앙값: {sorted(float(r['recover_s']) for r in d)[len(d)//2]:.0f} s" if d else "",
      (f"- 복구 뒤 정지 노드의 tx_flows 항목 수(그 노드에 TSN Pod가 없는 상태): 처음 {fl[0] if fl else '-'}, 마지막 {fl[-1] if fl else '-'}. "
       "노드가 멈춘 동안 삭제된 Pod의 맵 항목이 정리되지 않고 남는다(procedures.md E3 특이 사항)." if not fixed else
       f"- 맵 항목이 남은 회차(복구 뒤 정지 노드 tx_flows > 0; 복구 뒤 X에는 요구 Pod가 없다): {sum(1 for r in d if r['x_tx_flows_after'] in ('', None) or int(r['x_tx_flows_after']) > 0)}"), ""]
if fixed:
    L += ["### 회차별 정지 노드 tx_flows 항목 수", "",
          "정지 전 = 두 구성의 Pod가 X에 있을 때(dratsn Pod 항목 1개, 직전 회차 Pod의 항목이 아직 남아 있으면 2), "
          "복구 뒤 = 이전 Pod 정리 뒤(X에 요구 Pod 없음, 0이어야 한다).", "",
          "| 회차 | X | 정지 전 | 복구 뒤 (x_tx_flows_after) |", "|---|---|---|---|"]
    L += [f"| {r['trial']} | {r['from_node']} | {r['x_tx_flows_before']} | {r['x_tx_flows_after']} |" for r in d]
    L.append("")
L += ["## 실패하거나 제외한 회차", ""]
bad_rows = [r for r in rows if not r["t_running"]] + [r for r in d if r["tagged"] != "yes"]
L.append("- 없음" if not bad_rows else "\n".join(
    f"- {r['arm']} {r['trial']}: to={r['to_node'] or '-'} tagged={r['tagged']} ({r['tag_frames']})" for r in bad_rows))
open(os.path.join(run, "summary.md"), "w").write("\n".join(L) + "\n")
print("\n".join(L))
