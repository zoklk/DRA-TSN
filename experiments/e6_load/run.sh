#!/usr/bin/env bash
# E6 (paper4): OT gate-window compliance under IT load, real cluster (alpha-w1).
# Spec: paper/experiments.md E6, details in paper/procedures.md E6.
# taprio: cycle and windows of ../fig_tagging/run_taprio.sh plus a guard band (GUARD_NS):
#   cycle 10 ms; tc1 (PCP 6) [0, 2.45 ms); all closed [2.45, 2.5 ms); tc0 [2.5, 10 ms)
# OT: claimed pod mock-vplc runs mock_vplc to the stream dst 192.168.1.11:4840,
#     COUNT frames at OT_RATE Hz (77 Hz = 12.99 ms, never aligned to the cycle, so
#     send phases sweep the whole cycle; replaces fig_tagging's 13 ms shell loop).
# IT: iperf3 UDP from a claimless pod on the same node through the same NIC to an
#     iperf3 server on alpha-w2's isolated-net address; load = 0, 50 %, 90 % of the
#     link capacity measured first without taprio and without OT.
# Capture: tcpdump on eno1 egress (packet tap after the qdisc), OT frames only.
# Needs SSH_PASS. Output: results/<RUN>/{taprio_load.csv, runs.csv, capacity.txt, run.env, summary.md}
# Usage: RUNS=5 COUNT=10000 RUN=paper4 ./run.sh
set -u
cd "$(dirname "$0")"
. ../lib.sh
PHASE="e6_load"
: "${RUN:=$(date +%Y%m%d-%H%M%S)}"
: "${RUNS:=5}"; : "${COUNT:=10000}"; : "${OT_RATE:=77}"; : "${FIRST_RUN:=1}"
: "${CYCLE_NS:=10000000}"; : "${TSN_GATE_NS:=2500000}"
# Guard band at the end of the TSN window: all gates closed for GUARD_NS (2026-12-14,
# user decision; G = 50 us >= max packet tap -> NIC transmit 37.65 us measured in E5).
: "${GUARD_NS:=50000}"
: "${LOADS:=0 50 90}"
: "${CAPACITY_MBPS:=}"        # set to reuse a measured capacity (else measured now)
OUT="results/$RUN"; mkdir -p "$OUT/raw"
NODE_IP="$TSN_NODE_IP"; SRV_IP="$TSN_NODE2_HOSTIP"
[ -n "$SSH_PASS" ] || die "SSH_PASS not set"
require tshark || { summary; exit 1; }
MV=../e5_overhead/mock-vplc/mock_vplc
[ -x "$MV" ] || (cd ../e5_overhead/mock-vplc && make >/dev/null) || die "build mock_vplc failed"

hdr "e6_load (RUNS=$RUNS COUNT=$COUNT loads=$LOADS -> $OUT)"
ensure_ns
cnc_pf_start; ensure_streams "$TSN_NODE" "$TSN_IFACE" "" "$TSN_NODE_HOSTIP" 0; cnc_pf_stop
node_ssh "$NODE_IP" "mkdir -p /tmp/e6"

# --- pods: OT sender (claimed), IT sender (claimless, same node), IT receiver (hostNetwork on w2)
# A previous invocation's teardown deletes the iperf pods without waiting; wait here so the
# apply below does not hit a terminating pod.
k delete pod e6-iperf-client e6-iperf-server -n "$NS" --ignore-not-found --wait=true --timeout=120s >/dev/null 2>&1
resource_exists pod mock-vplc -n "$NS" || k apply -f ../../deployments/examples/mock-vplc.yaml >/dev/null
k apply -f - >/dev/null <<YAML
apiVersion: v1
kind: Pod
metadata: {name: e6-iperf-client, namespace: $NS, labels: {app: e6-load}}
spec:
  nodeName: $TSN_NODE
  terminationGracePeriodSeconds: 0
  containers:
  - {name: c, image: nicolaka/netshoot, command: ["sleep", "infinity"],
     resources: {requests: {cpu: "1", memory: 256Mi}}}
---
apiVersion: v1
kind: Pod
metadata: {name: e6-iperf-server, namespace: $NS, labels: {app: e6-load}}
spec:
  nodeName: $TSN_NODE2
  hostNetwork: true
  terminationGracePeriodSeconds: 0
  containers:
  - {name: s, image: nicolaka/netshoot, command: ["iperf3", "-s", "-B", "$SRV_IP", "-p", "5201"],
     resources: {requests: {cpu: "1", memory: 256Mi}}}
YAML
for p in mock-vplc e6-iperf-client e6-iperf-server; do
  k wait --for=condition=Ready "pod/$p" -n "$NS" --timeout=180s >/dev/null || { fail "$p not Ready"; summary; exit 1; }
done
k cp "$MV" "$NS/mock-vplc:/tmp/mock_vplc" >/dev/null && k exec -n "$NS" mock-vplc -- chmod +x /tmp/mock_vplc
sleep 3

teardown() {
  node_sudo "$NODE_IP" "tc qdisc del dev $TSN_IFACE root 2>/dev/null; tc qdisc show dev $TSN_IFACE | head -1" || true
  k delete pod e6-iperf-client e6-iperf-server -n "$NS" --grace-period=0 --wait=false >/dev/null 2>&1
}
trap 'info "restoring default qdisc, removing iperf pods"; teardown' EXIT

iperf() { # <Mbit/s> <seconds> -> JSON on stdout
  k exec -n "$NS" e6-iperf-client -- iperf3 -c "$SRV_IP" -p 5201 -u -b "${1}M" -l 1400 -t "$2" --json 2>/dev/null
}

# --- link capacity (default qdisc, no OT) ---
if [ -z "$CAPACITY_MBPS" ]; then
  hdr "link capacity: iperf3 UDP at 1000 Mbit/s offered, default qdisc"
  node_sudo "$NODE_IP" "tc qdisc del dev $TSN_IFACE root 2>/dev/null; true"
  iperf 1000 10 > "$OUT/raw/capacity.json"
  CAPACITY_MBPS="$("$EXP_PY" -c '
import json,sys; d=json.load(open(sys.argv[1]))["end"]
s=d.get("sum_received") or d["sum"]
print(round(s["bits_per_second"]/1e6, 1))' "$OUT/raw/capacity.json")"
  "$EXP_PY" -c '
import json,sys; d=json.load(open(sys.argv[1]))["end"]
for k in ("sum_sent","sum_received","sum"):
    if k in d: s=d[k]; print(k, round(s["bits_per_second"]/1e6,1), "Mbit/s lost", s.get("lost_packets"), "/", s.get("packets"))' \
    "$OUT/raw/capacity.json" | tee "$OUT/capacity.txt"
fi
info "capacity = $CAPACITY_MBPS Mbit/s"
[ -n "$CAPACITY_MBPS" ] || { fail "capacity not measured"; summary; exit 1; }

# --- taprio (configuration of fig_tagging/run_taprio.sh) ---
BASE_NS="$(node_ssh "$NODE_IP" "python3 -c 'import time; t=time.clock_gettime_ns(time.CLOCK_TAI)+3_000_000_000; print(t - t % $CYCLE_NS)'")"
BE_NS=$((CYCLE_NS - TSN_GATE_NS)); OPEN_NS=$((TSN_GATE_NS - GUARD_NS))
node_sudo "$NODE_IP" "tc qdisc replace dev $TSN_IFACE root taprio num_tc 2 \
  map 0 0 0 0 0 0 1 0 0 0 0 0 0 0 0 0 \
  queues 3@0 1@3 base-time $BASE_NS clockid CLOCK_TAI \
  sched-entry S 2 $OPEN_NS sched-entry S 0 $GUARD_NS sched-entry S 1 $BE_NS flags 0x0" \
  || { fail "taprio setup failed"; summary; exit 1; }
node_sudo "$NODE_IP" "tc qdisc show dev $TSN_IFACE" | tee "$OUT/raw/qdisc.txt"
grep -q "interval $OPEN_NS" "$OUT/raw/qdisc.txt" && grep -q "interval $GUARD_NS" "$OUT/raw/qdisc.txt" \
  || { fail "taprio schedule not as configured (see raw/qdisc.txt)"; summary; exit 1; }
TAI_OFF_NS="$(node_ssh "$NODE_IP" "python3 -c 'import time; print(round((time.clock_gettime_ns(time.CLOCK_TAI) - time.clock_gettime_ns(time.CLOCK_REALTIME)) / 1e9) * 1000000000)'")"

{
  echo "date=$(date -Is)"; echo "runs=$RUNS"; echo "first_run=$FIRST_RUN"; echo "count=$COUNT"; echo "ot_rate_hz=$OT_RATE"
  echo "loads=$LOADS"; echo "capacity_mbps=$CAPACITY_MBPS"; echo "cycle_ns=$CYCLE_NS"; echo "tsn_gate_ns=$TSN_GATE_NS"; echo "guard_ns=$GUARD_NS"
  echo "base_ns=$BASE_NS"; echo "tai_off_ns=$TAI_OFF_NS"; echo "commit=$(git rev-parse --short HEAD)"
  echo "context=$(kubectl config current-context)"; echo "node=$TSN_NODE"; echo "kernel=$(node_ssh "$NODE_IP" uname -r)"
  echo "iperf_server=$TSN_NODE2 $SRV_IP:5201 (hostNetwork)"; echo "iperf_len=1400"
} > "$OUT/run.env.tmp"
[ -f "$OUT/run.env" ] && sed 's/^/next_/' "$OUT/run.env.tmp" >> "$OUT/run.env" || cp "$OUT/run.env.tmp" "$OUT/run.env"
rm -f "$OUT/run.env.tmp"

[ -f "$OUT/runs.csv" ] || echo "load,run,sent,at_nic,cap_dropped,it_target_mbps,it_sent_mbps,it_recv_mbps,it_lost,it_packets" > "$OUT/runs.csv"
DUR=$(( COUNT / OT_RATE + 4 ))
for r in $(seq "$FIRST_RUN" $((FIRST_RUN + RUNS - 1))); do
  for L in $LOADS; do
    tag="L$L-run$r"
    node_sudo "$NODE_IP" "rm -f /tmp/e6/cap.pcap; nohup tcpdump -i $TSN_IFACE -Q out -nn --time-stamp-precision=nano -B 65536 \
      -w /tmp/e6/cap.pcap '(vlan and udp dst port 4840) or (udp dst port 4840)' > /tmp/e6/cap.err 2>&1 & echo \$! > /tmp/e6/cap.pid"
    MB=""; IPID=""
    if [ "$L" != 0 ]; then
      MB="$("$EXP_PY" -c "print(round($CAPACITY_MBPS * $L / 100, 1))")"
      iperf "$MB" $((DUR + 4)) > "$OUT/raw/$tag.iperf.json" & IPID=$!
      sleep 2
    fi
    sleep 1
    k exec -n "$NS" mock-vplc -- sh -c "rm -rf /tmp/e6m; mkdir -p /tmp/e6m; cpu=\$(cut -d, -f1 /sys/fs/cgroup/cpuset.cpus.effective | cut -d- -f1); \
      env ARMS='$ARM1_IP,4840,4840,ot' COUNT=$COUNT RATE=$OT_RATE GRACE=1 CPU=\$cpu MEASURE_DIR=/tmp/e6m /tmp/mock_vplc" \
      > /dev/null 2> "$OUT/raw/$tag.vplc.err"
    [ -n "$IPID" ] && wait "$IPID"
    node_sudo "$NODE_IP" "kill -INT \$(cat /tmp/e6/cap.pid); sleep 1.5; chmod 644 /tmp/e6/cap.pcap"
    node_scp "$SSH_USER@$NODE_IP:/tmp/e6/cap.pcap" "$OUT/raw/$tag.pcap"
    k cp "$NS/mock-vplc:/tmp/e6m/send.csv" "$OUT/raw/$tag.send.csv" >/dev/null 2>&1
    drop="$(node_ssh "$NODE_IP" "cat /tmp/e6/cap.err" | sed -n 's/^\([0-9]*\) packets dropped by kernel/\1/p')"
    "$EXP_PY" parse.py "$OUT" "$L" "$r" "$tag" "$BASE_NS" "$TAI_OFF_NS" "$CYCLE_NS" "$TSN_GATE_NS" "${drop:-}" "${MB:-0}" "$GUARD_NS"
  done
done
"$EXP_PY" summarize.py "$OUT" && pass "summary -> $OUT/summary.md"
summary
