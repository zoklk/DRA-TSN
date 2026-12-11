#!/usr/bin/env python3
"""E4 summary.md from results/<RUN>/run*/summary.csv (+ rx_latency.csv).

Per flow, the expected fate and what counts as a violation:
  tx-ot  (claimed pod -> stream dst :4840)   expect VLAN/PCP of the stream on eno1 egress
  tx-it  (claimed pod -> same dst :9999)     expect untagged (CNI path)
  txbase-ot / txbase-it (claimless pod)      expect untagged
  rx-ot  (registered talker, injected)       expect delivered into the claimed pod
  rx-it  (unknown talker, injected)          expect NOT delivered into the pod, passed to host stack (eno1)
  rxbase-ot / rxbase-it (no claimed pod)     expect NOT delivered into any pod
Missing frames (sent but not captured) are reported separately from violations.
"""
import csv, glob, math, os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from paperstats import fail_upper95, required_n

run = sys.argv[1]
env = dict(l.strip().split("=", 1) for l in open(os.path.join(run, "run.env")) if "=" in l)
F = int(env["frames_per_flow"])
runs = sorted(glob.glob(os.path.join(run, "run*/summary.csv")), key=lambda p: int(p.split("run")[-1].split("/")[0]))
S = {}
for p in runs:
    k = os.path.basename(os.path.dirname(p))
    S[k] = {(r["scenario"], r["point"]): {x: int(r[x]) for x in ("total", "tagged_correct", "tagged_wrong", "untagged", "delivered")}
            for r in csv.DictReader(open(p))}

FLOWS = [
    ("tx-ot", "wire", "TX OT (요구 Pod → 스트림 수신자 :4840)", "VLAN 200/PCP 6", lambda c: c["total"] - c["tagged_correct"]),
    ("tx-it", "wire", "TX IT (요구 Pod → 같은 수신자 :9999)", "태그 없음", lambda c: c["tagged_correct"] + c["tagged_wrong"]),
    ("txbase-ot", "wire", "TX OT, 요구 없는 Pod", "태그 없음", lambda c: c["tagged_correct"] + c["tagged_wrong"]),
    ("txbase-it", "wire", "TX IT, 요구 없는 Pod", "태그 없음", lambda c: c["tagged_correct"] + c["tagged_wrong"]),
    ("rx-ot", "pod", "RX OT (등록 송신자) → Pod", "Pod에 전달", lambda c: F - c["delivered"]),
    ("rx-it", "pod", "RX IT (모르는 송신자) → Pod", "Pod에 전달 안 됨", lambda c: c["delivered"]),
    ("rxbase-ot", "pod", "RX OT, 요구 Pod 없음", "Pod에 전달 안 됨", lambda c: c["delivered"]),
    ("rxbase-it", "pod", "RX IT, 요구 Pod 없음", "Pod에 전달 안 됨", lambda c: c["delivered"]),
]
L = [f"# E4 태깅과 수신 결과 ({os.path.basename(run)})", "",
     f"- 실행 일시: {env['date']}", f"- 커밋: {env['commit']}, 컨텍스트: {env['context']}, Kubernetes {env['k8s']}",
     f"- TSN 노드(이름:커널): {env['node']}, 주입 노드: {env['inject_node']}",
     f"- 흐름마다 한 실행에 {F}프레임, {env['runs']}회 실행. 한 실행 안에서 OT와 IT를 번갈아 보낸다(동시 흐름).",
     "- 위반: TX는 eno1 송신 캡처에서 기대와 다른 태그, RX는 기대와 다른 전달(Pod 캡처). 캡처되지 않은 프레임은 '누락'으로 따로 센다.",
     "- 위반율의 95% 상한: Clopper-Pearson 한쪽, 전체 실행을 합친 프레임 수 기준.", ""]
L += ["## 흐름별 결과 (전체 실행 합계)", "",
      "| 흐름 | 기대 | 보낸 프레임 | 관측 | 기대대로 | 위반 | 위반율의 95% 상한 | 누락 |", "|---|---|---|---|---|---|---|---|"]
per_run = []
for sc, pt, name, exp, viol in FLOWS:
    sent = F * len(S); obs = ok = v = 0
    for k, d in S.items():
        c = d.get((sc, pt))
        if not c:
            continue
        vi = viol(c)
        if sc.startswith("tx"):
            obs += c["total"]; v += vi; ok += c["total"] - vi
        else:
            # RX at the pod point: total = frames seen in the pod; wire/xdp below
            obs += c["total"]; v += vi; ok += (c["delivered"] if sc == "rx-ot" else F - vi)
        per_run.append((k, sc, c, vi))
    miss = sent - obs if sc.startswith("tx") else ""
    L.append(f"| {name} | {exp} | {sent} | {obs} | {ok} | {v} | {100*fail_upper95(sent, v):.4f}% | {miss} |")

L += ["", "## 수신 지점별 관측 (전체 실행 합계, 프레임 수)", "", "| 흐름 | eno1 (스택) | XDP 진입 | Pod |", "|---|---|---|---|"]
for sc in ("rx-ot", "rx-it", "rxbase-ot", "rxbase-it"):
    tot = {pt: sum(d.get((sc, pt), {}).get("total", 0) for d in S.values()) for pt in ("wire", "xdp", "pod")}
    L.append(f"| {sc} | {tot['wire']} | {tot['xdp']} | {tot['pod']} |")

L += ["", "## 실행별", "", "| 실행 | 흐름 | 관측 | 위반 |", "|---|---|---|---|"]
for k, sc, c, vi in per_run:
    L.append(f"| {k} | {sc} | {c['total']} | {vi} |")

# RX XDP -> pod latency (frame-level time: 2절 rules)
lat = {}
for p in glob.glob(os.path.join(run, "run*/rx_latency.csv")):
    k = os.path.basename(os.path.dirname(p))
    xs = [float(r["lat_us"]) for r in csv.DictReader(open(p)) if r["side"] == "rx" and r["class"] == "ot" and r["delivered"] == "1"]
    if xs:
        lat[k] = np.array(xs)
if lat:
    q = lambda a, p: float(np.percentile(a, p))
    L += ["", "## 참고: RX OT의 XDP(t3) → Pod 도착 시간 (µs)", "",
          "| 실행 | n | 평균 | 표준편차 | p50 | p99 | p99.9 | 최소 | 최대 |", "|---|---|---|---|---|---|---|---|---|"]
    for k in sorted(lat, key=lambda s: int(s[3:])):
        a = lat[k]
        L.append(f"| {k} | {a.size} | {a.mean():.1f} | {a.std(ddof=1):.1f} | {q(a,50):.1f} | {q(a,99):.1f} | {q(a,99.9):.1f} | {a.min():.1f} | {a.max():.1f} |")
    allv = np.concatenate(list(lat.values()))
    L.append(f"| 전체 | {allv.size} | {allv.mean():.1f} | {allv.std(ddof=1):.1f} | {q(allv,50):.1f} | {q(allv,99):.1f} | {q(allv,99.9):.1f} | {allv.min():.1f} | {allv.max():.1f} |")
    p50s = np.array([q(a, 50) for a in lat.values()])
    if p50s.size > 1:
        cv = p50s.std(ddof=1) / p50s.mean()
        L += ["", f"- 실행별 p50의 CV {100*cv:.1f}% → C2 필요 실행 수 {required_n(cv)} (실행 {p50s.size}회)."]
    L.append("- pod 캡처는 Pod 안 tcpdump의 시각(실시간 시계 + TAI 오프셋), t3는 XDP의 bpf_ktime_get_tai_ns. 같은 노드의 시계.")
L += ["", "## 실패하거나 제외한 회차", "", "- 없음" if len(S) == int(env["runs"]) else f"- 완료된 실행 {len(S)}/{env['runs']}"]
open(os.path.join(run, "summary.md"), "w").write("\n".join(L) + "\n")
print("\n".join(L))
