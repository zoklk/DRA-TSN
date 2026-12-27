#!/usr/bin/env python3
"""E6 summary.md from results/<RUN>/{taprio_load.csv, runs.csv, run.env}."""
import csv, os, sys
from collections import defaultdict
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from paperstats import fail_upper95, required_n

run = sys.argv[1]
env = dict(l.strip().split("=", 1) for l in open(os.path.join(run, "run.env")) if "=" in l and not l.startswith("next_"))
rows = list(csv.DictReader(open(os.path.join(run, "taprio_load.csv"))))
rr = list(csv.DictReader(open(os.path.join(run, "runs.csv"))))
loads = env["loads"].split()
gate_us = int(env["tsn_gate_ns"]) / 1000
guard_ns = int(env.get("guard_ns", "0"))
has_guard = "in_guard" in (rows[0] if rows else {})
q = lambda a, p: float(np.percentile(a, p))

L = [f"# E6 IT 혼재 부하 결과 ({os.path.basename(run)})", "",
     f"- 실행 일시: {env['date']}", f"- 커밋: {env['commit']}, 컨텍스트: {env['context']}, 노드 {env['node']} (커널 {env['kernel']})",
     (f"- taprio(소프트웨어 모드, 주기 {int(env['cycle_ns'])/1e6:g} ms, CLOCK_TAI, base-time {env['base_ns']}, TAI−REALTIME {env['tai_off_ns']} ns). 스케줄 3구간: "
      f"tc1(PCP 6)만 열림 [0, {(gate_us - guard_ns/1000)/1000:g} ms) → 모든 게이트 닫힘(가드 밴드 G = {guard_ns/1000:g} µs) [{(gate_us - guard_ns/1000)/1000:g}, {gate_us/1000:g} ms) → tc0(일반)만 열림 [{gate_us/1000:g}, {int(env['cycle_ns'])/1e6:g} ms). "
      "G의 근거: E5 HW 대조에서 패킷 탭 → NIC 실제 송신 최댓값 37.65 µs. G는 고정값이며 결과를 보고 바꾸지 않는다. 적용된 스케줄은 raw/qdisc.txt."
      if guard_ns else
      f"- taprio(소프트웨어 모드, fig_tagging/run_taprio.sh 구성 그대로): 주기 {int(env['cycle_ns'])/1e6:g} ms, "
      f"tc1(PCP 6) 게이트 [0, {gate_us/1000:g} ms), tc0(일반) [{gate_us/1000:g}, {int(env['cycle_ns'])/1e6:g} ms). base-time {env['base_ns']} (CLOCK_TAI), TAI−REALTIME {env['tai_off_ns']} ns."),
     f"- OT: 요구 Pod(mock-vplc)의 mock_vplc가 스트림 수신자 192.168.1.11:4840으로 {env['ot_rate_hz']} Hz(주기와 맞지 않아 위상이 주기 전체를 훑음), 한 실행 {env['count']}프레임.",
     f"- IT: 같은 노드의 요구 없는 Pod에서 iperf3 UDP(길이 {env['iperf_len']} B) → {env['iperf_server']}. 부하 = 링크 용량 실측값 {env['capacity_mbps']} Mbit/s의 {', '.join(l + '%' for l in loads)}.",
     "- 방출 시점: eno1 송신 캡처(qdisc 뒤 패킷 탭, 나노초)의 시각을 base-time 기준 주기로 나눈 나머지(위상). 위상 < 할당 구간 길이(2.5 ms)이면 구간 안. 가드 밴드 안 방출 = 위상이 [2.5 ms − G, 2.5 ms)인 프레임(구간 안으로 세되 따로 센다).",
     "- 실행 수: " + ", ".join(f"{l}% {len({r['run'] for r in rr if r['load'] == l})}회" for l in loads)
     + " (처음 5회는 세 부하를 한 실행 안에서 번갈아, 추가 실행은 해당 부하만). "
     + ("실행 수는 사용자 지정(0% 5, 50% 5, 90% 12회)이며, 전체 60분 한도 때문에 90%를 10회로 줄였다. C2로 늘리지 않는다."
        if guard_ns else "정한 근거는 아래 C2 점검."),
     "- 한정: 노드의 소프트웨어 큐잉까지의 결과이며 종단 지연이 아니다. 판정 지점(패킷 탭)은 실제 선로 송신보다 앞선다(E5 HW 대조: 탭 → NIC 송신 p50 14.7 µs).", ""]

L += ["## 부하별 할당 구간 준수 (전체 실행 합계)", "",
      "| 부하 | 보낸 OT | NIC에서 관측 | 구간 안 | 구간 밖 | 이탈률 95% 상한 | 가드 밴드 안 방출 | 캡처 손실(커널) | 태그 VLAN 200/PCP 6 |", "|---|---|---|---|---|---|---|---|---|"]
for l in loads:
    rs = [r for r in rows if r["load"] == l]
    sent = sum(int(x["sent"]) for x in rr if x["load"] == l)
    inw = sum(1 for r in rs if r["in_window"] == "1")
    drop = sum(int(x["cap_dropped"] or 0) for x in rr if x["load"] == l)
    tag = sum(1 for r in rs if r["vlan"] == "200" and r["pcp"] == "6")
    ing = str(sum(1 for r in rs if r.get("in_guard") == "1")) if has_guard else "-"
    L.append(f"| {l}% | {sent} | {len(rs)} | {inw} | {len(rs)-inw} | {100*fail_upper95(len(rs), len(rs)-inw):.4f}% | {ing} | {drop} | {tag}/{len(rs)} |")

L += ["", "## 주기 안 방출 위상 (µs, 0 = 게이트 열림)", "",
      "| 부하 | n | 평균 | 표준편차 | p50 | p99 | p99.9 | 최소 | 최대 |", "|---|---|---|---|---|---|---|---|---|"]
per = defaultdict(dict)
for l in loads:
    a = np.array([int(r["phase_ns"]) / 1000 for r in rows if r["load"] == l])
    if a.size:
        L.append(f"| {l}% | {a.size} | {a.mean():.1f} | {a.std(ddof=1):.1f} | {q(a,50):.1f} | {q(a,99):.1f} | {q(a,99.9):.1f} | {a.min():.1f} | {a.max():.1f} |")
    for k in sorted({r["run"] for r in rows if r["load"] == l}, key=int):
        b = np.array([int(r["phase_ns"]) / 1000 for r in rows if r["load"] == l and r["run"] == k])
        per[l][k] = b

L += ["", "## 실행별", "", "| 부하 | 실행 | n | 구간 밖 | 가드 밴드 안 | p50 | p99 | p99.9 | 최대 | IT 목표 | IT 송신 | IT 수신 | IT 손실 |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
for l in loads:
    for k, b in per[l].items():
        x = next((x for x in rr if x["load"] == l and x["run"] == k), {})
        out_ = sum(1 for r in rows if r["load"] == l and r["run"] == k and r["in_window"] == "0")
        lost = f"{x.get('it_lost','')}/{x.get('it_packets','')}" if x.get("it_packets") else ""
        ing = str(sum(1 for r in rows if r["load"] == l and r["run"] == k and r.get("in_guard") == "1")) if has_guard else "-"
        L.append(f"| {l}% | {k} | {b.size} | {out_} | {ing} | {q(b,50):.1f} | {q(b,99):.1f} | {q(b,99.9):.1f} | {b.max():.1f} | "
                 f"{x.get('it_target_mbps','')} | {x.get('it_sent_mbps','')} | {x.get('it_recv_mbps','')} | {lost} |")
L += ["", "## 구간 밖 프레임 (실행별)", "",
      "| 부하 | 실행 | 구간 밖 | 게이트 닫힘 뒤 최소 (ns) | 최대 (ns) | IT 송신 (Mbit/s) |", "|---|---|---|---|---|---|"]
for l in loads:
    for k in per[l]:
        ov = [int(r["phase_ns"]) - int(env["tsn_gate_ns"]) for r in rows if r["load"] == l and r["run"] == k and r["in_window"] == "0"]
        if ov:
            x = next((x for x in rr if x["load"] == l and x["run"] == k), {})
            L.append(f"| {l}% | {k} | {len(ov)} | {min(ov)} | {max(ov)} | {x.get('it_sent_mbps','')} |")
L.append("")
for l in loads:
    hit = sum(1 for k in per[l] if any(r["in_window"] == "0" for r in rows if r["load"] == l and r["run"] == k))
    L.append(f"- {l}%: 이탈이 있는 실행 {hit}/{len(per[l])}회.")
allov = [int(r["phase_ns"]) - int(env["tsn_gate_ns"]) for r in rows if r["in_window"] == "0"]
if allov:
    L.append(f"- 이탈 프레임 {len(allov)}건: 구간 끝(2.5 ms) 뒤 {min(allov)}~{max(allov)} ns. 원인은 확인하지 않았다.")
else:
    L.append("- 이탈 프레임 없음.")
L += ["", "## 실행 횟수 점검 (실행별 p50의 CV, C2)", ""]
for l in loads:
    p50 = np.array([q(b, 50) for b in per[l].values()])
    if p50.size > 1:
        cv = p50.std(ddof=1) / p50.mean()
        need = max(5, required_n(cv))
        L.append(f"- {l}%: 실행 {p50.size}회, p50의 CV {100*cv:.1f}% → 필요 실행 수 {need} ({'충족' if p50.size >= need else '미충족, 아래 참고'})")
L.append("- C2는 계산만 하고 실행 수를 늘리지 않았다(사용자 결정 2026-12-14). E6의 결론은 이탈 건수와 이탈률의 95% 상한으로 낸다. "
         "위상 p50은 0 근처(수십 µs)라 상대 정밀도 기준이 맞지 않는다(가드 밴드 없는 이전 실행 paper4-noguard, 태그 pre-prune-20261227).")
cap = os.path.join(run, "capacity.txt")
if os.path.exists(cap):
    L += ["", "## 링크 용량 실측 (taprio 없음, OT 없음, iperf3 UDP 1000 Mbit/s 제시 10 s)", "", "```", open(cap).read().strip(), "```"]
ex = [l.strip() for l in open(os.path.join(run, "excluded.txt"))] if os.path.exists(os.path.join(run, "excluded.txt")) else []
L += ["", "## 실패하거나 제외한 회차", ""] + ([f"- {x}" for x in ex if x] or ["- 없음"])
L.append("- 이탈 프레임과 이탈이 있는 실행은 제외하지 않았다.")
open(os.path.join(run, "summary.md"), "w").write("\n".join(L) + "\n")
print("\n".join(L))
