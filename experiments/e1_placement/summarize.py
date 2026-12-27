#!/usr/bin/env python3
"""E1 summary.md from results/<RUN>/placement.csv + run.env (statistics: ../paperstats.py)."""
import csv, os, sys
from collections import Counter
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from paperstats import fail_upper95, time_stats, fmt_time_row, TIME_HDR

run = sys.argv[1]
env = dict(l.strip().split("=", 1) for l in open(os.path.join(run, "run.env")) if "=" in l)
stream = env["stream_nodes"].split()
rows = list(csv.DictReader(open(os.path.join(run, "placement.csv"))))
arms = ["baseline", "dratsn"]
nodes = sorted({r["node"] for r in rows} | set(env["tsn_nodes"].split()))

L = [f"# E1 배치 결과 ({os.path.basename(run)})", "",
     f"- 실행 일시: {env['date']}", f"- 커밋: {env['commit']}, 컨텍스트: {env['context']}, Kubernetes {env['k8s']}",
     f"- 노드(이름:커널:런타임): {env['workers']}",
     f"- 스트림이 있는 노드: {', '.join(stream)}. TSN 노드: {env['tsn_nodes']}",
     f"- 반복: 구성마다 {env['trials']}회, 두 구성을 회차마다 번갈아 실행, 회차 간격 {env['trial_gap_s']} s",
     (f"- 시작 상태 회전: 회차 i의 선호 노드 P = [{env['filler_nodes']}] 중 (i−1) mod 3번째. P를 뺀 노드마다 filler Pod 1개 "
      f"(nodeName 고정, 요청 cpu {env['filler_cpu']}, memory {env['filler_mem']}). 두 구성이 같은 상태를 본다."
      if env.get("filler_nodes") else "- 시작 상태 회전: 없음"),
     "- 배치 시간: Pod 생성 요청 직전부터 watch가 spec.nodeName이 채워진 Pod를 전달한 시점까지 (API 클라이언트, 단조 시계).", ""]

L += ["## 노드별 배치 횟수", "", "| 구성 | " + " | ".join(nodes) + " | 스트림 노드 비율 |",
      "|---" * (len(nodes) + 2) + "|"]
for a in arms:
    c = Counter(r["node"] for r in rows if r["arm"] == a)
    n = sum(c.values()); on = sum(c[x] for x in stream)
    L.append(f"| {a} | " + " | ".join(str(c.get(x, 0)) for x in nodes) + f" | {on}/{n} ({100*on/n:.1f}%) |")

if rows and rows[0].get("preferred"):
    L += ["", "## 선호 노드별 배치 (행: 구성 / 선호 노드)", "", "| 구성 | 선호 노드 | " + " | ".join(nodes) + " |",
          "|---" * (len(nodes) + 2) + "|"]
    for a in arms:
        for pnode in env["filler_nodes"].split():
            c = Counter(r["node"] for r in rows if r["arm"] == a and r["preferred"] == pnode)
            L.append(f"| {a} | {pnode} | " + " | ".join(str(c.get(x, 0)) for x in nodes) + " |")

d = [r for r in rows if r["arm"] == "dratsn"]
n = len(d); bad = sum(1 for r in d if r["node"] not in stream)
L += ["", "## 배치 정확성 (dratsn)", "",
      "| 시행 | 스트림 노드에 배치 | 실패 | 실패율의 95% 상한 (Clopper-Pearson, 한쪽) |", "|---|---|---|---|",
      f"| {n} | {n-bad} | {bad} | {100*fail_upper95(n, bad):.2f}% |"]

L += ["", "## 배치 시간 (ms)", "", TIME_HDR]
st = {}
for a in arms:
    xs = [float(r["sched_ms"]) for r in rows if r["arm"] == a and r["node"] != "UNSCHEDULED"]
    st[a] = time_stats(xs)
    L.append(fmt_time_row(a, st[a]))
L += ["", "## C2 점검 (CV 25% 이하이면 100회로 평균 ±5%)", ""]
for a in arms:
    s = st[a]
    ok = s["cv"] <= 0.25
    L.append(f"- {a}: CV {100*s['cv']:.1f}% → 필요 횟수 {s['n_required']} "
             + ("(충족)" if ok or s["n_required"] <= s["n"] else "(**미충족: 추가 시행 필요, 사용자 확인**)"))
diff = st["dratsn"]["mean"] - st["baseline"]["mean"]
L += ["", f"- 평균 차이 (dratsn − baseline): {diff:.1f} ms", "",
      "## 실패하거나 제외한 회차", ""]
uns = [r for r in rows if r["node"] == "UNSCHEDULED"]
L.append("- 없음" if not uns else "\n".join(f"- {r['arm']} {r['trial']}: 60 s 안에 배치되지 않음" for r in uns))
open(os.path.join(run, "summary.md"), "w").write("\n".join(L) + "\n")
print("\n".join(L))
