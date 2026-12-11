#!/usr/bin/env bash
# E5 (paper4): eBPF data-plane overhead on the TSN node (alpha-w1).
# Spec: paper/experiments.md E5, details in paper/procedures.md E5.
#   measurement 1/2: per-frame t0 (pod) -> t1 (veth eBPF) -> t2 (NIC-egress eBPF)
#                    -> t_nic (NIC tap), paths tsn / cni / noprog   (e5.py)
#   measurement 3:   BPF run_time_ns / run_cnt per program            (e5.py)
#   measurement 4:   CPU (mpstat, sender user/sys time)               (e5.py)
#   software-vs-hardware NIC stamp cross-check at low rate            (hwcheck phase)
# Needs SSH_PASS in the environment.
#
# Output: results/<RUN>/{meta.csv, hwcheck.csv, run.env, summary.md}, raw/ (gitignored)
# Usage:  RUNS=5 RATES="100 1000 10000" COUNT=10000 RUN=paper4 ./run.sh
#         SKIP_HW=1 to skip the hardware cross-check; HW_ONLY=1 to run only it.
set -u
cd "$(dirname "$0")"
. ../lib.sh
PHASE="e5_overhead"
: "${RUN:=$(date +%Y%m%d-%H%M%S)}"
: "${RUNS:=5}"; : "${RATES:=100 1000 10000}"; : "${COUNT:=10000}"; : "${FIRST_RUN:=1}"
: "${HW_COUNT:=2000}"; : "${HW_RATE:=100}"
OUT="results/$RUN"; mkdir -p "$OUT/raw"
NODE_IP="$TSN_NODE_IP"; export NODE_IP NS COUNT SSH_PASS FIRST_RUN
[ -n "$SSH_PASS" ] || die "SSH_PASS not set"
require tshark || { summary; exit 1; }

hdr "e5_overhead (RUNS=$RUNS RATES=$RATES COUNT=$COUNT -> $OUT)"
[ -x mock-vplc/mock_vplc ] || (cd mock-vplc && make >/dev/null) || die "build mock_vplc failed"
node_ssh "$NODE_IP" "mkdir -p /tmp/e5"
for f in node/dump_ts.py node/bpfstats.py node/hwcheck.py; do node_scp "$f" "$SSH_USER@$NODE_IP:/tmp/e5/"; done

if [ "${HW_ONLY:-0}" != 1 ]; then
  ensure_ns
  cnc_pf_start; ensure_streams "$TSN_NODE" "$TSN_IFACE" "" "$TSN_NODE_HOSTIP" 0; cnc_pf_stop
  for y in mock-vplc vplc-baseline; do
    resource_exists pod "$y" -n "$NS" || k apply -f "../../deployments/examples/$y.yaml" >/dev/null
  done
  for y in mock-vplc vplc-baseline; do
    k wait --for=condition=Ready "pod/$y" -n "$NS" --timeout=180s >/dev/null || { fail "$y not Ready"; summary; exit 1; }
    k cp mock-vplc/mock_vplc "$NS/$y:/tmp/mock_vplc" >/dev/null && k exec -n "$NS" "$y" -- chmod +x /tmp/mock_vplc
    [ "$(k get pod "$y" -n "$NS" -o jsonpath='{.spec.nodeName}')" = "$TSN_NODE" ] || { fail "$y not on $TSN_NODE"; summary; exit 1; }
  done
  sleep 3
  TAI_OFF_NS="$(node_ssh "$NODE_IP" "python3 -c 'import time; print(round((time.clock_gettime_ns(time.CLOCK_TAI) - time.clock_gettime_ns(time.CLOCK_REALTIME)) / 1e9) * 1000000000)'")"
  export TAI_OFF_NS
  BPF_STATS_OLD="$(node_sudo "$NODE_IP" "sysctl -n kernel.bpf_stats_enabled")"
  node_sudo "$NODE_IP" "sysctl -q -w kernel.bpf_stats_enabled=1"
  trap 'node_sudo "$NODE_IP" "sysctl -q -w kernel.bpf_stats_enabled=$BPF_STATS_OLD"' EXIT
  {
    echo "date=$(date -Is)"; echo "runs=$RUNS"; echo "first_run=$FIRST_RUN"; echo "rates=$RATES"; echo "count=$COUNT"
    echo "commit=$(git rev-parse --short HEAD)"; echo "context=$(kubectl config current-context)"
    echo "node=$TSN_NODE"; echo "kernel=$(node_ssh "$NODE_IP" uname -r)"
    echo "nic=$(node_ssh "$NODE_IP" "ethtool -i $TSN_IFACE | head -2 | tr '\n' ' '")"
    echo "cmdline=$(node_ssh "$NODE_IP" cat /proc/cmdline)"
    echo "tai_off_ns=$TAI_OFF_NS"; echo "bpf_stats_before=$BPF_STATS_OLD"
    echo "tsn_pod=mock-vplc (claim tsn-cell-a-arms, Guaranteed cpu 2)"; echo "noprog_pod=vplc-baseline (no claim, Guaranteed cpu 2)"
    echo "mock_vplc_sha256=$(sha256sum mock-vplc/mock_vplc | cut -c1-16)"
  } > "$OUT/run.env.tmp"
  [ -f "$OUT/run.env" ] && cat "$OUT/run.env.tmp" | sed 's/^/next_/' >> "$OUT/run.env" || mv "$OUT/run.env.tmp" "$OUT/run.env"
  rm -f "$OUT/run.env.tmp"
  "$EXP_PY" e5.py "$OUT" "$RUNS" "$RATES" || fail "e5.py failed"
fi

if [ "${SKIP_HW:-0}" != 1 ]; then
  hdr "hardware cross-check ($HW_COUNT frames at $HW_RATE Hz, host socket on $TSN_IFACE)"
  # PHC steered to CLOCK_REALTIME only for this check; HW TX stamping off afterwards.
  node_sudo "$NODE_IP" "hwstamp_ctl -i $TSN_IFACE -t 1 >/dev/null 2>&1; \
    nohup phc2sys -s CLOCK_REALTIME -c $TSN_IFACE -O 0 -m -R 8 > /tmp/e5/phc2sys.log 2>&1 & echo \$! > /tmp/e5/phc.pid; sleep 40; \
    rm -f /tmp/e5/hw.pcap; nohup tcpdump -i $TSN_IFACE -Q out -nn --time-stamp-precision=nano -w /tmp/e5/hw.pcap 'udp and dst port 9998' > /dev/null 2>&1 & echo \$! > /tmp/e5/hwcap.pid; sleep 2; \
    python3 /tmp/e5/hwcheck.py $TSN_IFACE 192.168.1.11 9998 $HW_COUNT $HW_RATE > /tmp/e5/hw.csv 2> /tmp/e5/hw.err; \
    sleep 1; kill -INT \$(cat /tmp/e5/hwcap.pid); kill \$(cat /tmp/e5/phc.pid); sleep 1; hwstamp_ctl -i $TSN_IFACE -t 0 >/dev/null 2>&1; chmod 644 /tmp/e5/hw.pcap /tmp/e5/phc2sys.log"
  node_scp "$SSH_USER@$NODE_IP:/tmp/e5/hw.csv" "$OUT/raw/hw.csv"
  node_scp "$SSH_USER@$NODE_IP:/tmp/e5/hw.pcap" "$OUT/raw/hw.pcap"
  node_scp "$SSH_USER@$NODE_IP:/tmp/e5/phc2sys.log" "$OUT/raw/phc2sys.log"
  node_ssh "$NODE_IP" "cat /tmp/e5/hw.err"
  "$EXP_PY" hwjoin.py "$OUT" && pass "hwcheck -> $OUT/hwcheck.csv"
fi
[ -f summarize.py ] && "$EXP_PY" summarize.py "$OUT" && pass "summary -> $OUT/summary.md"
summary
