#!/usr/bin/env python3
"""E2 summary.md from results/<RUN>/scale.csv + run.env (statistics: ../paperstats.py)."""
import csv, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from paperstats import fail_upper95, time_stats, fmt_time_row, TIME_HDR

run = sys.argv[1]
env = dict(l.strip().split("=", 1) for l in open(os.path.join(run, "run.env")) if "=" in l)
rows = list(csv.DictReader(open(os.path.join(run, "scale.csv"))))
# Optional extra runs (argv[2:]): their cells replace the same cells of the main run
# (used when C2 needs more repeats for a cell; see README.md).
EXTRA = sys.argv[2:]
for ex in EXTRA:
    xr = list(csv.DictReader(open(os.path.join(ex, "scale.csv"))))
    xc = {(r["nodes"], r["devices"]) for r in xr}
    rows = [r for r in rows if (r["nodes"], r["devices"]) not in xc] + xr
cells = sorted({(int(r["nodes"]), int(r["devices"])) for r in rows})
arms = ["baseline", "dratsn"]
L = [f"# E2 규모 결과 ({os.path.basename(run)})", "",
     f"- 실행 일시: {env['date']}", f"- 호스트: {env['host']} (실제 클러스터의 제어 노드와 같은 머신, CPU {env['cpus']}개), 커널 {env['kernel']}",
     f"- {env['kwokctl']}, Kubernetes {env['kube_version']} (KWOK: 실제 apiserver, scheduler, controller-manager + 가짜 노드)",
     f"- 커밋: {env['commit']}",
     f"- 격자: 노드 {env['nodes_list']} × 총 장치(스트림) {env['devices_list']}. 칸마다 {env['repeats']}회, 회마다 두 구성(홀수 회 baseline 먼저, 짝수 회 dratsn 먼저).",
     f"- TSN 노드 {env['tsn_nodes']}대가 장치를 나눠 게시(노드당 장치 = 총 장치 / {env['tsn_nodes']}). 회마다 Pod {env['claim_pods']}개를 한꺼번에 만든다. 배치 사이 간격 {env.get('trial_gap_s', '0.5')} s.",
     "- 회마다 Pod 생성 요청을 동시에(스레드 10개) 보낸다.",
     *([f"- 다음 실행의 칸이 위 실행의 같은 칸을 대체한다(C2 보강): " + ", ".join(
         f"{os.path.basename(ex)} (노드 {e['nodes_list']}, 칸마다 {e['repeats']}회, {e['date']})"
         for ex in EXTRA for e in [dict(l.strip().split('=', 1) for l in open(os.path.join(ex, 'run.env')) if '=' in l)])]
       if EXTRA else []),
     "- 배치 완료 시간(makespan): 첫 Pod 생성 요청 직전부터 마지막 Pod의 spec.nodeName이 watch로 전달된 시점까지 (API 클라이언트, 단조 시계).",
     "- Pod별 배치 시간: Pod마다 자기 생성 요청부터 배치 이벤트까지. 회마다 평균을 내고, 그 회별 평균의 통계를 아래에 함께 낸다.", ""]

L += ["## 배치 정확성 (dratsn)", "",
      "| 노드 | 장치 | 시행 | 모든 Pod가 TSN 노드에 배치된 시행 | 실패 | 실패율의 95% 상한 | 오배치 Pod | 용량 초과 Pod Pending |",
      "|---|---|---|---|---|---|---|---|"]
for N, D in cells:
    d = [r for r in rows if r["arm"] == "dratsn" and int(r["nodes"]) == N and int(r["devices"]) == D]
    bad = sum(1 for r in d if r["mispl"] != "0" or r["makespan_ms"] == "")
    mis = sum(int(r["mispl"]) for r in d)
    of = ",".join(sorted({r["overflow_pending"] for r in d if r["overflow_pending"] != "NA"})) or "해당 없음"
    L.append(f"| {N} | {D} | {len(d)} | {len(d)-bad} | {bad} | {100*fail_upper95(len(d), bad):.2f}% | {mis} | {of} |")

L += ["", "## 배치 완료 시간 (ms)", "", TIME_HDR.replace("| 구성 |", "| 노드 / 장치 / 구성 |")]
st = {}
for N, D in cells:
    for a in arms:
        xs = [float(r["makespan_ms"]) for r in rows if r["arm"] == a and int(r["nodes"]) == N
              and int(r["devices"]) == D and r["makespan_ms"]]
        st[(N, D, a)] = time_stats(xs)
        L.append(fmt_time_row(f"{N} / {D} / {a}", st[(N, D, a)]))
L += ["", "## Pod별 배치 시간의 회별 평균 (ms)", "", TIME_HDR.replace("| 구성 |", "| 노드 / 장치 / 구성 |")]
for N, D in cells:
    for a in arms:
        xs = [float(r["pod_mean_ms"]) for r in rows if r["arm"] == a and int(r["nodes"]) == N
              and int(r["devices"]) == D and r["pod_mean_ms"]]
        st[(N, D, a, "pod")] = time_stats(xs)
        L.append(fmt_time_row(f"{N} / {D} / {a}", st[(N, D, a, "pod")]))

L += ["", "## 요구 유무의 차이 (dratsn − baseline, 평균)", "", "| 노드 | 장치 | 차이 (ms) | 비율 |", "|---|---|---|---|"]
for N, D in cells:
    b, d = st[(N, D, "baseline")]["mean"], st[(N, D, "dratsn")]["mean"]
    L.append(f"| {N} | {D} | {d-b:.1f} | ×{d/b:.2f} |")

L += ["", "## C2 점검 (CV 25% 이하이면 100회로 평균 ±5%)", ""]
over = [(k, s) for k, s in st.items() if s["cv"] > 0.25]  # makespan and per-pod
L.append("- 모든 칸 충족" if not over else "\n".join(
    f"- {' / '.join(map(str, k))}: CV {100*s['cv']:.1f}% → 필요 횟수 {s['n_required']} (**미충족, 사용자 확인**)" for k, s in over))
L += ["", "## 실패하거나 제외한 회차", ""]
to = [r for r in rows if r["makespan_ms"] == ""]
L.append("- 없음" if not to else "\n".join(f"- {r['nodes']}/{r['devices']}/{r['arm']} 회 {r['repeat']}: 120 s 안에 모두 배치되지 않음" for r in to))
open(os.path.join(run, "summary.md"), "w").write("\n".join(L) + "\n")
print("\n".join(L))
