#!/usr/bin/env bash
# E5 (paper5 re-run): eBPF data-plane overhead on the TSN node (alpha-w1).
# Spec: paper/experiments.md "E5 재실험", details in paper/procedures.md E5.
#   MODE=A    time: measurement build of the driver (-DTSN_TS_IN), bpf_stats 0,
#             per-frame t0 -> t_in -> t1 -> t2 -> t_nic; the claimless pod's veth
#             gets the measurement-only probe e5_tin for its t_in (attached here,
#             detached on exit)
#   MODE=B    CPU: deployed build, bpf_stats 1 during the run (restored on exit)
#   MODE=COST like B on the measurement build (instrumentation cost)
#   MODE=C    like B, reading every program on the hooks the frames pass (both pods' host
#             veth tcx ingress, eno1 egress; by id) plus every program that ran: Cilium included
#   software-vs-hardware NIC stamp cross-check (paper4 only; SKIP_HW=1 for paper5)
# The script checks that the tsn_tx on mock-vplc's veth is the build the mode needs.
# Needs SSH_PASS in the environment. (paper4 used this script at commit bf9ac19.)
#
# Output: results/<RUN>/{meta_a.csv, meta_b.csv, run.env, summary.md}, raw/ (gitignored)
# Usage:  MODE=A RUNS=5 RATES="100 500 1000 2000 5000 10000" COUNT=10000 RUN=paper5 SKIP_HW=1 ./run.sh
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
: "${MODE:=A}"; : "${PATHS:=tsn cni noprog}"; export MODE
[ -f tin/tin_probe.o ] || make -C tin >/dev/null || die "build tin_probe.o failed"
(cd ../.. && CGO_ENABLED=0 go build -o experiments/e5_overhead/tinload/tinload ./experiments/e5_overhead/tinload) || die "build tinload failed"
for f in node/dump_ts.py node/bpfstats.py node/bpfstats_all.py node/buildcheck.py node/hwcheck.py tin/tin_probe.o tinload/tinload; do node_scp "$f" "$SSH_USER@$NODE_IP:/tmp/e5/"; done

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
  veth_of() { local i; i="$(k exec -n "$NS" "$1" -- cat /sys/class/net/eth0/iflink | tr -d '\r')"; node_ssh "$NODE_IP" "ip -o link show | awk -F': ' '\$1==$i {sub(/@.*/,\"\",\$2); print \$2}'"; }
  TSN_VETH="$(veth_of mock-vplc)"; BASE_VETH="$(veth_of vplc-baseline)"
  BUILD="$(node_sudo "$NODE_IP" "python3 /tmp/e5/buildcheck.py $TSN_VETH")"
  WANT=meas; case "$MODE" in B|C) WANT=deploy;; esac
  export TSN_VETH BASE_VETH
  [ "$BUILD" = "$WANT" ] || { fail "tsn_tx on $TSN_VETH is '$BUILD', MODE=$MODE needs '$WANT'"; summary; exit 1; }
  pass "tsn_tx on $TSN_VETH: $BUILD build (MODE=$MODE)"
  BPF_STATS_OLD="$(node_sudo "$NODE_IP" "sysctl -n kernel.bpf_stats_enabled")"
  STATS=0; [ "$MODE" != A ] && STATS=1
  node_sudo "$NODE_IP" "sysctl -q -w kernel.bpf_stats_enabled=$STATS"
  TIN_PIN=/sys/fs/bpf/e5_tin_link
  cleanup() {
    node_sudo "$NODE_IP" "sysctl -q -w kernel.bpf_stats_enabled=$BPF_STATS_OLD"
    [ "$MODE" = A ] && node_sudo "$NODE_IP" "[ -e $TIN_PIN ] && /tmp/e5/tinload detach $TIN_PIN"
  }
  trap cleanup EXIT
  if [ "$MODE" = A ]; then
    node_sudo "$NODE_IP" "[ -e $TIN_PIN ] && /tmp/e5/tinload detach $TIN_PIN; /tmp/e5/tinload attach /tmp/e5/tin_probe.o $BASE_VETH $TIN_PIN" \
      || { fail "attach e5_tin on $BASE_VETH"; summary; exit 1; }
    pass "e5_tin attached on $BASE_VETH (TCX HEAD ingress)"
  fi
  {
    echo "date=$(date -Is)"; echo "runs=$RUNS"; echo "first_run=$FIRST_RUN"; echo "rates=$RATES"; echo "count=$COUNT"
    echo "commit=$(git rev-parse --short HEAD)"; echo "context=$(kubectl config current-context)"
    echo "node=$TSN_NODE"; echo "kernel=$(node_ssh "$NODE_IP" uname -r)"
    echo "nic=$(node_ssh "$NODE_IP" "ethtool -i $TSN_IFACE | head -2 | tr '\n' ' '")"
    echo "cmdline=$(node_ssh "$NODE_IP" cat /proc/cmdline)"
    echo "tai_off_ns=$TAI_OFF_NS"; echo "bpf_stats_before=$BPF_STATS_OLD"; echo "bpf_stats=$STATS"
    echo "mode=$MODE"; echo "build=$BUILD"; echo "paths=$PATHS"; echo "tsn_veth=$TSN_VETH"; echo "base_veth=$BASE_VETH"
    echo "driver_image=$(k get ds dratsn -n kube-system -o jsonpath='{.spec.template.spec.containers[0].image}')"
    echo "driver_image_id=$(k get pod -n kube-system -l app=dratsn --field-selector spec.nodeName=$TSN_NODE -o jsonpath='{.items[0].status.containerStatuses[0].imageID}')"
    echo "tsn_pod=mock-vplc (claim tsn-cell-a-arms, Guaranteed cpu 2)"; echo "noprog_pod=vplc-baseline (no claim, Guaranteed cpu 2)"
    echo "mock_vplc_sha256=$(sha256sum mock-vplc/mock_vplc | cut -c1-16)"
    echo "cilium_image=$(k get ds cilium -n kube-system -o jsonpath='{.spec.template.spec.containers[0].image}')"
    for cp in $(k get pods -n kube-system -l k8s-app=cilium -o jsonpath='{range .items[*]}{.metadata.name},{.spec.nodeName}{"\n"}{end}'); do
      echo "cilium_version_${cp#*,}=$(k exec -n kube-system "${cp%,*}" -c cilium-agent -- cilium-dbg version 2>/dev/null | awk '/^Daemon:/{print $2, $3}')"
    done
  } > "$OUT/run.env.tmp"
  ENVF="$OUT/run.env"; [ "$MODE" != A ] && ENVF="$OUT/run_$(echo "$MODE" | tr A-Z a-z).env"
  [ -f "$ENVF" ] && sed 's/^/next_/' "$OUT/run.env.tmp" >> "$ENVF" || mv "$OUT/run.env.tmp" "$ENVF"
  rm -f "$OUT/run.env.tmp"
  "$EXP_PY" e5.py "$OUT" "$RUNS" "$RATES" "$PATHS" || fail "e5.py failed"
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
[ "${SKIP_SUMMARY:-0}" != 1 ] && [ -f summarize.py ] && "$EXP_PY" summarize.py "$OUT" && pass "summary -> $OUT/summary.md"
summary
