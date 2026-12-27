#!/usr/bin/env python3
"""E5 (paper5 re-run) summary.md from results/<RUN>/:
  raw/overhead.csv   path,rate,run,seq,t0,t_in,t1,t2,t_nic   (measurement A, per frame)
  meta_a.csv         one row per measurement A
  meta_b.csv         one row per measurement B (tag B) and the instrumentation-cost check (tag COST)
  meta_c.csv, progs_c.csv  measurement C (Cilium programs included; one row per measurement / per
                     measurement and program that ran)
  run.env, run_b.env, run_cost.env
  excluded.md        optional, free text: failed or excluded runs (copied into section 10)

Writes also the committed aggregates:
  segments.csv   path,rate,run,segment,n,mean_us,sd_us,p50_us,p95_us,p99_us,p999_us,min_us,max_us
  cpu.csv        tag,path,rate,program,calls,run_time_ns,ns_per_call,interval_ns,occupancy_pct,
                 send_span_ns,occupancy_send_pct,frames        (sum over runs)
  cpu_c.csv      path,rate,program,hook,calls,run_time_ns,ns_per_call,frames,send_span_ns,passes
                 (measurement C, sum over runs; program TOTAL = sum over passing programs,
                 ns_per_call = ns per frame, plus occupancy_pct)
  cpu_c_runs.csv path,rate,run,ns_per_frame,occupancy_pct   (measurement C, per run, same programs)
  overhead.csv.gz (per-frame copy of raw/overhead.csv; committed, input of experiments/figures/make_figures.py)
(paper4 used this script at commit bf9ac19.)
"""
import csv, gzip, os, shutil, sys
from collections import defaultdict
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from paperstats import fail_upper95, required_n
from scipy.stats import t as _t

run = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))


def readenv(name):
    env = {}
    p = os.path.join(run, name)
    if os.path.exists(p):
        for l in open(p):
            if "=" in l and not l.startswith("next_"):
                k, v = l.strip().split("=", 1); env[k] = v
    return env


env, envb, envc, envC = readenv("run.env"), readenv("run_b.env"), readenv("run_cost.env"), readenv("run_c.env")
q = lambda a, p: float(np.percentile(a, p))
PATHS = ["tsn", "cni", "noprog"]
PNAME = {"tsn": "DRA-TSN 스트림 (요구 Pod → 스트림 목적지)", "cni": "CNI (요구 Pod → 스트림 아닌 목적지)",
         "noprog": "CNI (요구 없는 Pod, 비교 기준)"}
TAG = ("t_in", "t_nic")
POD = ("t0", "t_nic")
BREAK = [("t0", "t_in", "Pod → veth 훅 (t0→t_in)"), ("t_in", "t1", "송신 프로그램: 매칭·재작성·태그 (t_in→t1)"),
         ("t1", "t2", "redirect → NIC 가드 (t1→t2)"), ("t2", "t_nic", "NIC 가드 → 송신 탭 (t2→t_nic)")]
SEGS = {"tsn": [TAG, POD] + [(a, b) for a, b, _ in BREAK], "cni": [TAG, POD, ("t0", "t_in")],
        "noprog": [TAG, POD, ("t0", "t_in")]}
ORDER = {"tsn": ["t0", "t_in", "t1", "t2", "t_nic"], "cni": ["t0", "t_in", "t_nic"], "noprog": ["t0", "t_in", "t_nic"]}

# ---------------- measurement A ----------------
raw = os.path.join(run, "raw", "overhead.csv")
data = defaultdict(lambda: defaultdict(list))   # (path,rate,run) -> seg -> [us]
missing = defaultdict(lambda: defaultdict(int))  # (path,rate) -> field -> count
order_bad = defaultdict(int); order_n = defaultdict(int)
if os.path.exists(raw):
    with open(raw) as f:
        for r in csv.DictReader(f):
            p = r["path"]; key = (p, int(r["rate"]), int(r["run"]))
            for a, b in SEGS[p]:
                if r[a] and r[b]:
                    data[key][(a, b)].append((int(r[b]) - int(r[a])) / 1000)
            for fld in ORDER[p]:
                if not r[fld]:
                    missing[key[:2]][fld] += 1
            vals = [r[x] for x in ORDER[p]]
            if all(vals):
                order_n[key[:2]] += 1
                v = [int(x) for x in vals]
                if any(v[i] > v[i + 1] for i in range(len(v) - 1)):
                    order_bad[key[:2]] += 1
    with open(raw, "rb") as fi, gzip.open(os.path.join(run, "overhead.csv.gz"), "wb") as fo:
        shutil.copyfileobj(fi, fo)
meta_a = list(csv.DictReader(open(os.path.join(run, "meta_a.csv")))) if os.path.exists(os.path.join(run, "meta_a.csv")) else []
meta_b = list(csv.DictReader(open(os.path.join(run, "meta_b.csv")))) if os.path.exists(os.path.join(run, "meta_b.csv")) else []
rates = sorted({int(m["rate"]) for m in meta_a + meta_b})
runs = sorted({int(m["run"]) for m in meta_a})


def pooled(p, rt, seg):
    xs = [np.array(data[(p, rt, rn)][seg]) for rn in runs if data[(p, rt, rn)][seg]]
    return np.concatenate(xs) if xs else np.array([])


def statrow(x):
    return (f"{x.size} | {x.mean():.2f} | {x.std(ddof=1):.2f} | {q(x,50):.2f} | {q(x,95):.2f} | {q(x,99):.2f} | {q(x,99.9):.2f} | "
            f"{x.min():.2f} | {x.max():.2f}")


T975 = {n: float(_t.ppf(0.975, n - 1)) for n in range(2, 40)}


def run_p50s(p, rt, seg):
    return np.array([q(np.array(data[(p, rt, rn)][seg]), 50) for rn in runs if data[(p, rt, rn)][seg]])


def ci(v):
    """mean and 95% CI half-width (t, df = n - 1) of per-run values"""
    v = np.asarray(v, float)
    return v.mean(), T975[v.size] * v.std(ddof=1) / np.sqrt(v.size)


STATH = "n | 평균 | 표준편차 | p50 | p95 | p99 | p99.9 | 최소 | 최대"

with open(os.path.join(run, "segments.csv"), "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["path", "rate", "run", "segment", "n", "mean_us", "sd_us", "p50_us", "p95_us", "p99_us", "p999_us", "min_us", "max_us"])
    for (p, rt, rn), d in sorted(data.items()):
        for (a, b), xs in d.items():
            x = np.array(xs)
            w.writerow([p, rt, rn, f"{a}-{b}", x.size, f"{x.mean():.3f}", f"{x.std(ddof=1):.3f}", f"{q(x,50):.3f}", f"{q(x,95):.3f}",
                        f"{q(x,99):.3f}", f"{q(x,99.9):.3f}", f"{x.min():.3f}", f"{x.max():.3f}"])

L = [f"# E5 재실험 결과 ({os.path.basename(run)})", ""]
if env:
    L += [f"- 측정 A(시간): {env.get('date')}, 커밋 {env.get('commit')}, 드라이버 {env.get('driver_image')} "
          f"({env.get('driver_image_id', '').split('@')[-1][:19]}), 빌드 {env.get('build')}, bpf_stats_enabled={env.get('bpf_stats')}",
          f"- 노드 {env.get('node')}, 커널 {env.get('kernel')}, NIC {env.get('nic')}",
          f"- 커널 명령행: {env.get('cmdline')}",
          f"- 송신: mock_vplc(sha256 {env.get('mock_vplc_sha256')}…) busy-wait 주기, 페이로드 magic|seq|t0, Pod 할당 코어에 고정. "
          f"측정마다 {env.get('count')}프레임, 속도 {env.get('rates')} 프레임/초, 실행 {len(runs)}회(실행 안에서 속도·경로를 번갈아).",
          f"- 경로: tsn = {PNAME['tsn']}, cni = {PNAME['cni']}, noprog = {PNAME['noprog']}."]
if envb:
    L.append(f"- 측정 B(CPU): {envb.get('date')}, 커밋 {envb.get('commit')}, 드라이버 {envb.get('driver_image')} "
             f"({envb.get('driver_image_id', '').split('@')[-1][:19]}), 빌드 {envb.get('build')}, bpf_stats_enabled=1(측정 동안), "
             f"실행 {len({m['run'] for m in meta_b if m['tag'] == 'B'})}회.")
if envc:
    L.append(f"- 계측 비용 확인: {envc.get('date')}, 빌드 {envc.get('build')}, 속도 {envc.get('rates')}, 실행 {envc.get('runs')}회.")
L += ["- 시각: t0 Pod CLOCK_TAI; t_in = 호스트 쪽 veth tcx ingress 진입(tsn·cni: tsn_tx 진입 직후, noprog: 측정 전용 e5_tin, 같은 훅의 맨 앞); "
      "t1 = tsn_tx의 redirect 직전; t2 = eno1 egress tsn_tx_guard; t_nic = eno1 송신 탭(tcpdump 나노초, CLOCK_REALTIME + TAI−REALTIME "
      f"{env.get('tai_off_ns', '?')} ns). 모두 한 노드의 시계.",
      "- 태깅 시간 = t_in → t_nic.", ""]

L += ["## 1. 태깅 시간 t_in → t_nic (µs, 전체 실행 합침)", "",
      "- 실행별 p50의 평균과 95% 신뢰구간: 조건마다 실행별 p50으로 계산(t 분포, 자유도 = 실행 수 − 1).", "",
      f"| 경로 | 속도 | {STATH} | 실행별 p50 평균 | 95% 신뢰구간 |", "|---" * 13 + "|"]
for p in PATHS:
    for rt in rates:
        x = pooled(p, rt, TAG)
        if x.size:
            m_, h_ = ci(run_p50s(p, rt, TAG))
            L.append(f"| {p} | {rt} | {statrow(x)} | {m_:.3f} | [{m_-h_:.3f}, {m_+h_:.3f}] |")

L += ["", "## 2. 태깅 시간의 차이 (p50, µs)", "",
      "- 차이는 합친 분포의 p50끼리 뺀 값. 신뢰구간은 실행별 차이(같은 실행의 tsn p50 − noprog p50)의 평균과 95% 구간(t 분포, 자유도 = 실행 수 − 1).", "",
      "| 속도 | tsn p50 | cni p50 | noprog p50 | tsn − noprog | 실행별 차이 평균 [95% 신뢰구간] | cni − noprog | 실행별 차이 평균 [95% 신뢰구간] |",
      "|---|---|---|---|---|---|---|---|"]
for rt in rates:
    m = {p: q(pooled(p, rt, TAG), 50) for p in PATHS if pooled(p, rt, TAG).size}
    if "noprog" not in m:
        continue
    def d(p):
        if p not in m:
            return "- | -"
        dv = [q(np.array(data[(p, rt, rn)][TAG]), 50) - q(np.array(data[("noprog", rt, rn)][TAG]), 50)
              for rn in runs if data[(p, rt, rn)][TAG] and data[("noprog", rt, rn)][TAG]]
        m_, h_ = ci(dv)
        return f"{m[p] - m['noprog']:+.2f} | {m_:+.3f} [{m_-h_:+.3f}, {m_+h_:+.3f}]"
    L.append(f"| {rt} | " + " | ".join(f"{m[p]:.2f}" if p in m else "-" for p in PATHS) + f" | {d('tsn')} | {d('cni')} |")

L += ["", "## 3. tsn 경로의 구간 분해 (µs, 전체 실행 합침)", "", f"| 속도 | 구간 | {STATH} |", "|---" * 11 + "|"]
for rt in rates:
    for a, b, name in BREAK:
        x = pooled("tsn", rt, (a, b))
        if x.size:
            L.append(f"| {rt} | {name} | {statrow(x)} |")
L += ["", "참고: cni, noprog의 Pod → veth 훅 (t0→t_in)", "", f"| 경로 | 속도 | {STATH} |", "|---" * 11 + "|"]
for p in ("cni", "noprog"):
    for rt in rates:
        x = pooled(p, rt, ("t0", "t_in"))
        if x.size:
            L.append(f"| {p} | {rt} | {statrow(x)} |")

L += ["", "## 4. Pod → NIC t0 → t_nic (µs, 전체 실행 합침)", "", f"| 경로 | 속도 | {STATH} |", "|---" * 11 + "|"]
for p in PATHS:
    for rt in rates:
        x = pooled(p, rt, POD)
        if x.size:
            L.append(f"| {p} | {rt} | {statrow(x)} |")

L += ["", "## 5. 손실과 기록 누락 (측정 A, 전체 실행 합계)", "",
      "| 경로 | 속도 | 보낸 프레임 | NIC에서 관측 | 손실 | 손실률 95% 상한 | 캡처 커널 드롭 | t_in 누락 | t1 누락 | t2 누락 | 실제 송신 속도 최소~최대 (/s) | 시각 순서 위반 |",
      "|---|---|---|---|---|---|---|---|---|---|---|---|"]
for p in PATHS:
    for rt in rates:
        ms = [m for m in meta_a if m["path"] == p and int(m["rate"]) == rt]
        if not ms:
            continue
        s = sum(int(m["sent"]) for m in ms); n = sum(int(m["at_nic"]) for m in ms)
        dr = sum(int(m["cap_dropped"] or 0) for m in ms)
        mi = missing[(p, rt)]
        ra = [float(m["rate_actual"]) for m in ms]
        L.append(f"| {p} | {rt} | {s} | {n} | {s-n} | {100*fail_upper95(s, s-n):.4f}% | {dr} | {mi['t_in']} | "
                 + (f"{mi['t1']} | {mi['t2']}" if p == "tsn" else "- | -")
                 + f" | {min(ra):.1f}~{max(ra):.1f} | {order_bad[(p, rt)]} / {order_n[(p, rt)]} |")
L.append("\n- 시각 순서: tsn은 t0 ≤ t_in ≤ t1 ≤ t2 ≤ t_nic, cni·noprog는 t0 ≤ t_in ≤ t_nic. 모든 시각이 있는 프레임 중 어긋난 수.")

# ---------------- measurement B ----------------
cpu_rows = []
if meta_b:
    L += ["", "## 6. 프로그램 실행 시간과 코어 점유율 (측정 B, 배포 빌드)", "",
          "- 호출당 실행 시간 = Δrun_time_ns ÷ Δrun_cnt. 코어 점유율(주 값) = Δrun_time_ns ÷ 송신 구간(첫 t0 ~ 마지막 t0). "
          "참고로 측정 구간(통계를 읽은 두 시점 사이, 노드 CLOCK_MONOTONIC)으로 나눈 값도 적는다. 측정 구간은 송신 시작 전과 끝난 뒤의 "
          "읽기 사이라 송신 시간보다 길다(kubectl exec 기동, GRACE 1 s 포함).",
          "- tsn_tx_guard는 eno1의 모든 송신 패킷에서 돈다. 호출 수 − 측정 프레임 수 = 같은 구간의 다른 eno1 송신.", "",
          "| 경로 | 속도 | 프로그램 | 호출 수 | 측정 프레임 | 호출 − 프레임 | ns/호출 | 송신 구간 (s) | 점유율 (%) | 측정 구간 (s, 참고) | 측정 구간 기준 점유율 (%, 참고) |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for tag in ("B", "COST"):
        for p in PATHS:
            for rt in rates:
                ms = [m for m in meta_b if m["tag"] == tag and m["path"] == p and int(m["rate"]) == rt]
                if not ms:
                    continue
                fr = sum(int(m["sent"]) for m in ms)
                iv = sum(int(m["stat_interval_ns"]) for m in ms); sp = sum(int(m["send_span_ns"]) for m in ms)
                for prog, c, t in (("tsn_tx", "tsn_tx_cnt", "tsn_tx_ns"), ("tsn_tx_guard", "guard_cnt", "guard_ns")):
                    n = sum(int(m[c]) for m in ms); ns = sum(int(m[t]) for m in ms)
                    cpu_rows.append([tag, p, rt, prog, n, ns, f"{ns/n:.1f}" if n else "", iv, f"{100*ns/iv:.5f}",
                                     sp, f"{100*ns/sp:.5f}" if sp else "", fr])
                    if tag == "B":
                        L.append(f"| {p} | {rt} | {prog} | {n} | {fr} | {n-fr:+d} | {ns/n:.0f} | {sp/1e9:.2f} | "
                                 f"{100*ns/sp:.4f} | {iv/1e9:.1f} | {100*ns/iv:.4f} |" if n else
                                 f"| {p} | {rt} | {prog} | 0 | {fr} | {-fr:+d} | - | {sp/1e9:.2f} | 0 | {iv/1e9:.1f} | 0 |")
    L += ["", "합계: DRA-TSN 스트림 = tsn 경로의 tsn_tx + tsn_tx_guard, noprog 가드 = noprog 경로의 tsn_tx_guard (점유율 %). "
          "Cilium 프로그램을 넣은 CNI 경로의 값은 11절(측정 C).", "",
          "| 속도 | DRA-TSN 스트림 | noprog 가드 | DRA-TSN 스트림 (측정 구간 기준, 참고) | noprog 가드 (측정 구간 기준, 참고) |", "|---|---|---|---|---|"]
    by = {(r[0], r[1], r[2], r[3]): r for r in cpu_rows}
    for rt in rates:
        a = [by.get(("B", "tsn", rt, pr)) for pr in ("tsn_tx", "tsn_tx_guard")]
        b = by.get(("B", "noprog", rt, "tsn_tx_guard"))
        if all(a) and b:
            L.append(f"| {rt} | {sum(float(x[10]) for x in a):.4f} | {float(b[10]):.4f} | "
                     f"{sum(float(x[8]) for x in a):.4f} | {float(b[8]):.4f} |")
    cost = [r for r in cpu_rows if r[0] == "COST" and r[3] == "tsn_tx"]
    if cost:
        L += ["", "계측 자체의 비용 (tsn_tx ns/호출, 측정 빌드 − 배포 빌드)", "", "| 경로 | 속도 | 배포 빌드 | 측정 빌드 | 차이 |", "|---|---|---|---|---|"]
        for r in cost:
            d = by.get(("B", r[1], r[2], "tsn_tx"))
            if d and d[6] and r[6]:
                L.append(f"| {r[1]} | {r[2]} | {float(d[6]):.0f} | {float(r[6]):.0f} | {float(r[6]) - float(d[6]):+.0f} |")
    with open(os.path.join(run, "cpu.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["tag", "path", "rate", "program", "calls", "run_time_ns", "ns_per_call", "interval_ns", "occupancy_pct",
                    "send_span_ns", "occupancy_send_pct", "frames"])
        w.writerows(cpu_rows)

    fl = lambda v: float(v) if v not in ("", None) else float("nan")
    L += ["", "## 7. mpstat, 송신 프로세스 시간 (측정 B, 실행 평균, 참고)", "",
          "| 경로 | 속도 | 송신 user (s) | 송신 sys (s) | 송신 코어 %sys | 송신 코어 %soft | 전체 %sys | 전체 %soft |",
          "|---|---|---|---|---|---|---|---|"]
    for p in PATHS:
        for rt in rates:
            ms = [m for m in meta_b if m["tag"] == "B" and m["path"] == p and int(m["rate"]) == rt]
            if ms:
                L.append(f"| {p} | {rt} | " + " | ".join(f"{np.nanmean([fl(m[k]) for m in ms]):.2f}" for k in
                         ("sender_user_s", "sender_sys_s", "cpu_sys", "cpu_soft", "all_sys", "all_soft")) + " |")
    L.append("\n- 송신은 busy-wait이라 송신 코어의 user 시간은 송신 시간 내내 가득 찬다. 경로별 비용은 6절로 본다.")
    L += ["", "측정 B의 손실", "", "| 경로 | 속도 | 보낸 프레임 | NIC에서 관측 | 캡처 커널 드롭 |", "|---|---|---|---|---|"]
    for p in PATHS:
        for rt in rates:
            ms = [m for m in meta_b if m["tag"] == "B" and m["path"] == p and int(m["rate"]) == rt]
            if ms:
                L.append(f"| {p} | {rt} | {sum(int(m['sent']) for m in ms)} | {sum(int(m['at_nic']) for m in ms)} | "
                         f"{sum(int(m['cap_dropped'] or 0) for m in ms)} |")

# ---------------- C2 ----------------
L += ["", "## 8. 실행 횟수 점검 (측정 A, 실행별 p50의 CV, C2, e = 5%)", "", "| 경로 | 속도 | 구간 | 실행 | p50 CV | 필요 실행 수 |",
      "|---|---|---|---|---|---|"]
need = 5
for p in PATHS:
    for rt in rates:
        for seg, name in ((TAG, "태깅 시간 t_in→t_nic"), (POD, "Pod→NIC t0→t_nic")):
            p50s = run_p50s(p, rt, seg)
            if p50s.size > 1:
                cv = p50s.std(ddof=1) / p50s.mean()
                n_ = max(5, required_n(cv)); need = max(need, n_)
                L.append(f"| {p} | {rt} | {name} | {p50s.size} | {100*cv:.1f}% | {n_} |")
L.append(f"\n- 가장 큰 필요 실행 수: {need} (실행 {len(runs)}회 수행).")

# ---------------- paper4 comparison ----------------
p4 = os.path.join(HERE, "results", "paper4", "overhead.csv.gz")
if os.path.exists(p4) and os.path.basename(run) != "paper4":
    d4 = defaultdict(list)
    with gzip.open(p4, "rt") as f:
        for r in csv.DictReader(f):
            if r["t0"] and r["t_nic"]:
                d4[(r["path"], int(r["rate"]))].append((int(r["t_nic"]) - int(r["t0"])) / 1000)
    L += ["", "## 9. paper4와의 대조: Pod → NIC p50 (µs, 전체 실행 합침)", "",
          "- paper4: 배포 빌드, 측정 중 bpf_stats_enabled=1, 측정마다 mpstat 동시 실행. 이번 측정 A: 측정 빌드(t_in 계측), bpf_stats_enabled=0, mpstat 없음.", "",
          "| 경로 | 속도 | paper4 | 이번 | 차이 | 차이 (%) |", "|---|---|---|---|---|---|"]
    for p in PATHS:
        for rt in rates:
            x = pooled(p, rt, POD)
            if (p, rt) in d4 and x.size:
                a, b = q(np.array(d4[(p, rt)]), 50), q(x, 50)
                L.append(f"| {p} | {rt} | {a:.2f} | {b:.2f} | {b-a:+.2f} | {100*(b-a)/a:+.1f}% |")

L += ["", "## 10. 실패하거나 제외한 회차", ""]
ex = os.path.join(run, "excluded.md")
L.append(open(ex).read().strip() if os.path.exists(ex) else "- 없음")
# ---------------- measurement C ----------------
pc = os.path.join(run, "progs_c.csv")
if os.path.exists(pc):
    meta_c = list(csv.DictReader(open(os.path.join(run, "meta_c.csv"))))
    progs = list(csv.DictReader(open(pc)))
    ratesC = sorted({int(m["rate"]) for m in meta_c})
    tv, bv = envC.get("tsn_veth"), envC.get("base_veth")
    HK = {"tsn": {f"{tv}:ingress", "eno1:egress"}, "cni": {f"{tv}:ingress", "eno1:egress"},
          "noprog": {f"{bv}:ingress", "eno1:egress"}}
    hooks_of = lambda r: {":".join(h.split(":")[:2]) for h in r["hooks"].split(";") if h}
    pos_of = lambda r, hk: min(int(h.split(":")[2]) for h in r["hooks"].split(";") if h and h.startswith(hk + ":"))
    cvers = sorted((k[len("cilium_version_"):], v) for k, v in envC.items() if k.startswith("cilium_version_"))
    L += ["", "## 11. 측정 C: 프레임이 지나는 eBPF 프로그램 전체 (Cilium 포함, 배포 빌드)", "",
          f"- {envC.get('date')}, 커밋 {envC.get('commit')}, 드라이버 {envC.get('driver_image')} "
          f"({envC.get('driver_image_id', '').split('@')[-1][:19]}), 빌드 {envC.get('build')}, bpf_stats_enabled=1(측정 동안), "
          f"실행 {len({m['run'] for m in meta_c})}회, 측정마다 {envC.get('count')}프레임.",
          f"- Cilium: {envC.get('cilium_image')}; 노드별 agent " + ", ".join(f"{n} {v}" for n, v in cvers) + ".",
          f"- 읽은 훅: tsn·cni = 요구 Pod의 호스트 쪽 veth({tv}) tcx ingress + eno1 egress, noprog = 요구 없는 Pod의 veth({bv}) "
          "tcx ingress + eno1 egress. 프로그램은 이름이 아니라 그 훅에 붙은 프로그램 id로 골랐다.",
          "- '프레임이 지남' = 그 훅의 프로그램 중 호출 수가 측정 프레임 수의 절반 이상인 것. 프레임 하나의 실행 시간 = 지나는 프로그램의 ns/호출 합계. "
          "코어 점유율 = 그 합계 × 측정 프레임 수 ÷ 송신 구간(첫 t0 ~ 마지막 t0).",
          "- eno1의 프로그램은 다른 송신 패킷에서도 돈다. 호출 − 프레임 = 같은 구간의 다른 호출.", "",
          "### 11.1 경로 × 속도 × 프로그램 (전체 실행 합계)", "",
          "| 경로 | 속도 | 훅 | 순서 | 프로그램 | 호출 수 | 측정 프레임 | 호출 − 프레임 | ns/호출 | 프레임이 지남 |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    crow, tot, runrows = [], {}, []
    for p in PATHS:
        for rt in ratesC:
            ms = [m for m in meta_c if m["path"] == p and int(m["rate"]) == rt]
            if not ms:
                continue
            fr = sum(int(m["sent"]) for m in ms); sp = sum(int(m["send_span_ns"]) for m in ms)
            agg = {}
            for r in progs:
                if r["path"] != p or int(r["rate"]) != rt:
                    continue
                for hk in sorted(hooks_of(r) & HK[p]):
                    a = agg.setdefault((hk, r["name"]), [0, 0, pos_of(r, hk)])
                    a[0] += int(r["calls"]); a[1] += int(r["run_time_ns"])
            nsf = 0.0; names = []
            for (hk, name), (c, ns, pos) in sorted(agg.items(), key=lambda kv: (kv[0][0] != f"{tv}:ingress" and kv[0][0] != f"{bv}:ingress", kv[1][2])):
                ps = c >= fr / 2
                if ps:
                    nsf += ns / c; names.append(name)
                crow.append([p, rt, name, hk, c, ns, f"{ns/c:.1f}", fr, sp, int(ps)])
                L.append(f"| {p} | {rt} | {hk} | {pos} | {name} | {c} | {fr} | {c-fr:+d} | {ns/c:.0f} | {'예' if ps else '아니오'} |")
            # per run: same programs (chosen on the pooled counts), ns/call summed within the run
            pr_ = []
            for rn in sorted({m["run"] for m in ms}, key=int):
                mr = [m for m in ms if m["run"] == rn]
                frr = sum(int(m["sent"]) for m in mr); spr = sum(int(m["send_span_ns"]) for m in mr)
                acc = defaultdict(lambda: [0, 0])
                for r in progs:
                    if r["path"] == p and int(r["rate"]) == rt and r["run"] == rn:
                        for hk in hooks_of(r) & HK[p]:
                            acc[(hk, r["name"])][0] += int(r["calls"]); acc[(hk, r["name"])][1] += int(r["run_time_ns"])
                v = sum(acc[k][1] / acc[k][0] for k, (c, ns, pos) in agg.items() if c >= fr / 2 and acc[k][0])
                pr_.append((rn, v, 100 * v * frr / spr))
                runrows.append([p, rt, rn, f"{v:.1f}", f"{100*v*frr/spr:.5f}"])
            tot[(p, rt)] = (nsf, 100 * nsf * fr / sp, names, fr, sp, pr_)
            crow.append([p, rt, "TOTAL", "+".join(names), "", "", f"{nsf:.4f}", fr, sp, "", f"{100*nsf*fr/sp:.8f}"])
    L += ["", "### 11.2 경로 × 속도: 프레임 하나가 지나는 프로그램의 합계", "",
          "- 실행별 값: 같은 프로그램들의 실행마다의 ns/호출 합계. 95% 신뢰구간은 실행별 값으로 계산(t 분포, 자유도 = 실행 수 − 1).", "",
          "| 경로 | 속도 | 지나는 프로그램 | ns/프레임 | 코어 점유율 (%, 송신 구간 기준) | 실행별 ns/프레임 평균 [95% 신뢰구간] | 실행별 점유율 평균 [95% 신뢰구간] |",
          "|---|---|---|---|---|---|---|"]
    for p in PATHS:
        for rt in ratesC:
            if (p, rt) in tot:
                nsf, occ, names, fr, sp, pr_ = tot[(p, rt)]
                mn, hn = ci([x[1] for x in pr_]); mo, ho = ci([x[2] for x in pr_])
                L.append(f"| {p} | {rt} | {' + '.join(names)} | {nsf:.0f} | {occ:.4f} | {mn:.0f} [{mn-hn:.0f}, {mn+hn:.0f}] | "
                         f"{mo:.4f} [{mo-ho:.4f}, {mo+ho:.4f}] |")
    # programs outside the read hooks that ran about once per frame
    L += ["", "### 11.3 읽은 훅 밖에서 프레임 수만큼 돈 프로그램 (점검)", "",
          "- 조건마다 호출 수가 측정 프레임 수의 0.9~1.1배인, 읽은 훅에 붙지 않은 프로그램. tc(sched_cls) 프로그램이면 프레임 경로에 있을 수 있어 따로 본다.", ""]
    oth = defaultdict(lambda: [0, 0, 0, set()])
    for r in progs:
        p, rt = r["path"], int(r["rate"])
        if hooks_of(r) & HK[p]:
            continue
        o = oth[(p, rt, r["type"], r["name"])]; o[0] += int(r["calls"]); o[1] += int(r["run_time_ns"]); o[3].add(r["prog_id"])
    hit = []
    for (p, rt, typ, name), (c, ns, _, ids) in sorted(oth.items()):
        fr = tot.get((p, rt), (0, 0, 0, 0, 0, 0))[3]
        if fr and 0.9 * fr <= c <= 1.1 * fr:
            hit.append(f"| {p} | {rt} | {typ} | {name} | {','.join(sorted(ids))} | {c} | {fr} | {ns/c:.0f} |")
    L += (["| 경로 | 속도 | 형식 | 프로그램 | id | 호출 수 | 측정 프레임 | ns/호출 |", "|---|---|---|---|---|---|---|---|"] + hit) if hit else ["- 없음"]
    L += ["", "측정 C의 손실", "", "| 경로 | 속도 | 보낸 프레임 | NIC에서 관측 | 캡처 커널 드롭 |", "|---|---|---|---|---|"]
    for p in PATHS:
        for rt in ratesC:
            ms = [m for m in meta_c if m["path"] == p and int(m["rate"]) == rt]
            if ms:
                L.append(f"| {p} | {rt} | {sum(int(m['sent']) for m in ms)} | {sum(int(m['at_nic']) for m in ms)} | "
                         f"{sum(int(m['cap_dropped'] or 0) for m in ms)} |")
    with open(os.path.join(run, "cpu_c.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["path", "rate", "program", "hook", "calls", "run_time_ns", "ns_per_call", "frames", "send_span_ns",
                    "passes", "occupancy_pct"])
        w.writerows(crow)
    with open(os.path.join(run, "cpu_c_runs.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["path", "rate", "run", "ns_per_frame", "occupancy_pct"])
        w.writerows(runrows)

open(os.path.join(run, "summary.md"), "w").write("\n".join(L) + "\n")
print("\n".join(L))
