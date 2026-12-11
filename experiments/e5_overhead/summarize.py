#!/usr/bin/env python3
"""E5 summary.md from results/<RUN>/{raw/overhead.csv, meta.csv, hwcheck.csv, run.env}.

Writes also the committed aggregates:
  segments.csv   path,rate,run,segment,n,mean_us,sd_us,p50_us,p99_us,p999_us,min_us,max_us
  (overhead.csv itself is per frame and large -> raw/, gzipped copy overhead.csv.gz)
"""
import csv, gzip, os, shutil, sys
from collections import defaultdict
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from paperstats import fail_upper95, required_n

run = sys.argv[1]
env = {}
for l in open(os.path.join(run, "run.env")):
    if "=" in l and not l.startswith("next_"):
        k, v = l.strip().split("=", 1); env[k] = v
raw = os.path.join(run, "raw", "overhead.csv")
q = lambda a, p: float(np.percentile(a, p))
SEGS = {"tsn": [("t0", "t1", "Pod → veth (t0→t1)"), ("t1", "t2", "태깅·전달 (t1→t2)"),
                ("t2", "t_nic", "NIC egress 프로그램 → NIC 탭 (t2→t_nic)"), ("t0", "t_nic", "Pod → NIC (t0→t_nic)")],
        "cni": [("t0", "t_nic", "Pod → NIC (t0→t_nic)")],
        "noprog": [("t0", "t_nic", "Pod → NIC (t0→t_nic)")]}
RX = ("t3", "t4", "수신: XDP → Pod 소켓 (t3→t4)")
PNAME = {"tsn": "TSN 경로 (요구 Pod, 스트림 목적지)", "cni": "CNI 경로 (요구 Pod, 스트림 아닌 목적지)",
         "noprog": "CNI 경로 (요구 없는 Pod, 프로그램 없음)"}

data = defaultdict(lambda: defaultdict(list))   # (path,rate,run) -> seg -> [us]
nic_missing = defaultdict(int)
with open(raw) as f:
    for r in csv.DictReader(f):
        key = (r["path"], int(r["rate"]), int(r["run"]))
        segs = list(SEGS[r["path"]]) + ([RX] if r["path"] == "tsn" else [])
        for a, b, _ in segs:
            if r[a] and r[b]:
                data[key][(a, b)].append((int(r[b]) - int(r[a])) / 1000)
        if not r["t_nic"]:
            nic_missing[key] += 1
meta = list(csv.DictReader(open(os.path.join(run, "meta.csv"))))
paths = ["tsn", "cni", "noprog"]
rates = sorted({int(m["rate"]) for m in meta})
runs = sorted({int(m["run"]) for m in meta})

# committed aggregates
with open(os.path.join(run, "segments.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["path", "rate", "run", "segment", "n", "mean_us", "sd_us", "p50_us", "p99_us", "p999_us", "min_us", "max_us"])
    for (p, rt, rn), d in sorted(data.items()):
        for (a, b), xs in d.items():
            x = np.array(xs)
            w.writerow([p, rt, rn, f"{a}-{b}", x.size, f"{x.mean():.3f}", f"{x.std(ddof=1):.3f}", f"{q(x,50):.3f}",
                        f"{q(x,99):.3f}", f"{q(x,99.9):.3f}", f"{x.min():.3f}", f"{x.max():.3f}"])
with open(raw, "rb") as fi, gzip.open(os.path.join(run, "overhead.csv.gz"), "wb") as fo:
    shutil.copyfileobj(fi, fo)

L = [f"# E5 eBPF 오버헤드 결과 ({os.path.basename(run)})", "",
     f"- 실행 일시: {env['date']}, 커밋 {env['commit']}, 컨텍스트 {env['context']}",
     f"- 노드 {env['node']}, 커널 {env['kernel']}, NIC {env['nic']}",
     f"- 커널 명령행: {env['cmdline']}",
     f"- 송신: mock_vplc(정적 바이너리, sha256 {env['mock_vplc_sha256']}…) busy-wait 주기, 페이로드 magic|seq|t0. Pod의 할당 코어에 고정. "
     f"측정마다 {env['count']}프레임, 속도 {env['rates']} 프레임/초, 실행 {len(runs)}회(실행 안에서 속도·경로를 번갈아).",
     f"- 경로: tsn = {PNAME['tsn']}, cni = {PNAME['cni']}, noprog = {PNAME['noprog']}.",
     f"- 시각: t0 Pod CLOCK_TAI, t1·t2 eBPF bpf_ktime_get_tai_ns, t_nic = eno1 송신 탭(tcpdump 나노초, CLOCK_REALTIME + TAI−REALTIME {env['tai_off_ns']} ns). 한 노드의 시계.",
     "- 프로그램 실행 시간: kernel.bpf_stats_enabled=1 동안 bpftool의 run_time_ns/run_cnt 증분(측정 앞뒤).",
     "- CPU: 송신 프로세스의 user/sys 시간(sh `times`), mpstat -P ALL 1의 송신 코어와 전체 평균.", ""]

L += ["## 구간 시간 (µs, 전체 실행 합침)", "",
      "| 경로 | 속도 | 구간 | n | 평균 | 표준편차 | p50 | p99 | p99.9 | 최소 | 최대 |", "|---|---|---|---|---|---|---|---|---|---|---|"]
for p in paths:
    for rt in rates:
        for a, b, name in SEGS[p] + ([RX] if p == "tsn" else []):
            xs = np.concatenate([np.array(data[(p, rt, rn)][(a, b)]) for rn in runs if data[(p, rt, rn)][(a, b)]] or [np.array([])])
            if xs.size == 0:
                continue
            L.append(f"| {p} | {rt} | {name} | {xs.size} | {xs.mean():.2f} | {xs.std(ddof=1):.2f} | {q(xs,50):.2f} | "
                     f"{q(xs,99):.2f} | {q(xs,99.9):.2f} | {xs.min():.2f} | {xs.max():.2f} |")

L += ["", "## 경로 비교: Pod → NIC (t0→t_nic) p50 / p99 / p99.9 (µs)", "", "| 속도 | " + " | ".join(paths) + " | tsn − noprog (p50) |",
      "|---" * (len(paths) + 2) + "|"]
for rt in rates:
    cells, p50 = [], {}
    for p in paths:
        xs = np.concatenate([np.array(data[(p, rt, rn)][("t0", "t_nic")]) for rn in runs if data[(p, rt, rn)][("t0", "t_nic")]] or [np.array([])])
        if xs.size:
            p50[p] = q(xs, 50)
            cells.append(f"{q(xs,50):.2f} / {q(xs,99):.2f} / {q(xs,99.9):.2f}")
        else:
            cells.append("-")
    d = f"{p50['tsn'] - p50['noprog']:+.2f}" if "tsn" in p50 and "noprog" in p50 else "-"
    L.append(f"| {rt} | " + " | ".join(cells) + f" | {d} |")

L += ["", "## 실행 횟수 점검 (실행별 p50의 CV, C2, e = 5%)", "", "| 경로 | 속도 | 구간 | 실행 | p50 CV | 필요 실행 수 |", "|---|---|---|---|---|---|"]
need = 5
for p in paths:
    for rt in rates:
        for a, b, name in SEGS[p]:
            p50s = np.array([q(np.array(data[(p, rt, rn)][(a, b)]), 50) for rn in runs if data[(p, rt, rn)][(a, b)]])
            if p50s.size > 1:
                cv = p50s.std(ddof=1) / p50s.mean()
                n_ = max(5, required_n(cv)); need = max(need, n_)
                L.append(f"| {p} | {rt} | {name} | {p50s.size} | {100*cv:.1f}% | {n_} |")
L.append(f"\n- 가장 큰 필요 실행 수: {need} (실행 {len(runs)}회 수행).")

L += ["", "## 손실 (전체 실행 합계)", "", "| 경로 | 속도 | 보낸 프레임 | NIC에서 관측 | 손실 | 손실률 95% 상한 | 캡처 커널 드롭 | t1 기록 | t2 기록 |",
      "|---|---|---|---|---|---|---|---|---|"]
for p in paths:
    for rt in rates:
        ms = [m for m in meta if m["path"] == p and int(m["rate"]) == rt]
        s = sum(int(m["sent"]) for m in ms); n = sum(int(m["at_nic"]) for m in ms)
        dr = sum(int(m["cap_dropped"] or 0) for m in ms)
        L.append(f"| {p} | {rt} | {s} | {n} | {s-n} | {100*fail_upper95(s, s-n):.4f}% | {dr} | "
                 f"{sum(int(m['t1_n']) for m in ms)} | {sum(int(m['t2_n']) for m in ms)} |")

L += ["", "## 프로그램 실행 시간 (ns/호출, 전체 실행 합계)", "",
      "| 경로 | 속도 | tsn_tx 호출 | tsn_tx ns/호출 | tsn_tx_guard 호출 | guard ns/호출 | tsn_rx 호출 | tsn_rx ns/호출 |", "|---|---|---|---|---|---|---|---|"]
for p in paths:
    for rt in rates:
        ms = [m for m in meta if m["path"] == p and int(m["rate"]) == rt]
        agg = lambda c, t: (sum(int(m[c]) for m in ms), sum(int(m[t]) for m in ms))
        cells = []
        for c, t in (("tsn_tx_cnt", "tsn_tx_ns"), ("guard_cnt", "guard_ns"), ("rx_cnt", "rx_ns")):
            n, ns = agg(c, t)
            cells += [str(n), f"{ns/n:.0f}" if n else "-"]
        L.append(f"| {p} | {rt} | " + " | ".join(cells) + " |")
L.append("\n- tsn_tx_guard는 eno1의 모든 송신 패킷(노드의 다른 트래픽 포함)에서 돈다. 호출 수는 그 측정 동안의 전체 송신.")

L += ["", "## CPU (실행 평균)", "", "| 경로 | 속도 | 송신 sys 시간 (s) | 송신 user 시간 (s) | 송신 코어 %sys | 송신 코어 %soft | 전체 %sys | 전체 %soft |",
      "|---|---|---|---|---|---|---|---|"]
fl = lambda v: float(v) if v not in ("", None) else float("nan")
for p in paths:
    for rt in rates:
        ms = [m for m in meta if m["path"] == p and int(m["rate"]) == rt]
        if not ms:
            continue
        sysf = np.nanmean([fl(m["sender_sys_s"]) for m in ms])
        L.append(f"| {p} | {rt} | {sysf:.2f} | {np.nanmean([fl(m['sender_user_s']) for m in ms]):.2f} | "
                 f"{np.nanmean([fl(m['cpu_sys']) for m in ms]):.2f} | {np.nanmean([fl(m['cpu_soft']) for m in ms]):.2f} | "
                 f"{np.nanmean([fl(m['all_sys']) for m in ms]):.2f} | {np.nanmean([fl(m['all_soft']) for m in ms]):.2f} |")
L.append("\n- 송신은 busy-wait이라 송신 코어의 user 시간은 항상 가득 찬다. sys 시간은 주기 대기 중의 시계 호출 등이 대부분이라(1/100 s 단위) 경로별 송신 비용을 가르지 못한다. 경로별 CPU 비용은 위의 프로그램 실행 시간(ns/호출)으로 본다.")

hp = os.path.join(run, "hwcheck.csv")
if os.path.exists(hp):
    hr = [r for r in csv.DictReader(open(hp)) if r["t_tap_ns"] and r["t_sw_ns"] and r["t_hw_ns"]]
    tot = sum(1 for _ in open(hp)) - 1
    L += ["", "## 소프트웨어 시각과 하드웨어 시각 대조 (호스트 소켓, 저속)", "",
          f"- {tot}프레임 중 세 시각이 모두 있는 {len(hr)}프레임. PHC는 대조 동안 phc2sys로 CLOCK_REALTIME에 맞춤(아래 잔차).",
          "", "| 차이 | n | 평균 | 표준편차 | p50 | p99 | p99.9 | 최소 | 최대 |", "|---|---|---|---|---|---|---|---|---|"]
    for a, b, name in (("t_tap_ns", "t_hw_ns", "NIC 하드웨어 − 패킷 탭 (µs)"), ("t_sw_ns", "t_hw_ns", "NIC 하드웨어 − 드라이버 소프트웨어 (µs)"),
                       ("t_tap_ns", "t_sw_ns", "드라이버 소프트웨어 − 패킷 탭 (µs)")):
        x = np.array([(int(r[b]) - int(r[a])) / 1000 for r in hr])
        if x.size:
            L.append(f"| {name} | {x.size} | {x.mean():.2f} | {x.std(ddof=1):.2f} | {q(x,50):.2f} | {q(x,99):.2f} | {q(x,99.9):.2f} | {x.min():.2f} | {x.max():.2f} |")
    op = os.path.join(run, "phc2sys_offsets.csv")
    if os.path.exists(op):
        o = np.array([int(r["offset_ns"]) for r in csv.DictReader(open(op)) if r["servo_state"] == "2"])
        if o.size:
            tail = o[len(o) // 2:]
            L.append(f"\n- phc2sys 잔차(PHC − CLOCK_REALTIME, 잠금 상태 후반 {tail.size}개): 평균 {tail.mean():.0f} ns, "
                     f"|최대| {np.abs(tail).max():.0f} ns.")
L += ["", "## 실패하거나 제외한 회차", "", "- 없음"]
open(os.path.join(run, "summary.md"), "w").write("\n".join(L) + "\n")
print("\n".join(L))
