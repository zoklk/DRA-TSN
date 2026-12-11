#!/usr/bin/env bash
# E4 (paper4): tagging and reception, FRAMES per flow per run, RUNS runs.
# Spec: paper/experiments.md E4 (+ 2절 frame-level rules). One run = run_once.sh
# (copied from fig_tagging/run.sh): TX baseline (claimless pod), TX mix (claimed
# pod, OT :4840 interleaved with IT :9999), RX baseline (no claim, rx_flows empty),
# RX mix (OT talker / IT talker interleaved). parse.sh classifies every frame.
# Needs SSH_PASS in the environment.
#
# Output: results/<RUN>/run<k>/{*.pcap (gitignored), summary.csv, packets.csv, meta.env}
#         results/<RUN>/run.env, summary.md
# Usage:  RUNS=5 FRAMES=10000 RUN=paper4 ./run.sh
set -u
cd "$(dirname "$0")"
: "${RUN:=$(date +%Y%m%d-%H%M%S)}"
: "${RUNS:=5}"
FRAMES="${FRAMES:-10000}"; export FRAMES
. ../lib.sh
PHASE="e4_tagging"
OUT="results/$RUN"; mkdir -p "$OUT"
[ -n "$SSH_PASS" ] || die "SSH_PASS not set"
{
  echo "date=$(date -Is)"; echo "runs=$RUNS"; echo "frames_per_flow=$FRAMES"
  echo "commit=$(git rev-parse --short HEAD)"; echo "context=$(kubectl config current-context)"
  echo "k8s=$(kubectl version -o json 2>/dev/null | "$EXP_PY" -c 'import json,sys;print(json.load(sys.stdin)["serverVersion"]["gitVersion"])')"
  echo "node=$TSN_NODE:$(kubectl get node "$TSN_NODE" -o jsonpath='{.status.nodeInfo.kernelVersion}')"
  echo "inject_node=$INJECT_NODE"
} > "$OUT/run.env"
for r in $(seq 1 "$RUNS"); do
  hdr "E4 run $r/$RUNS"
  RUN="$RUN/run$r" ./run_once.sh || { fail "run $r failed"; break; }
  ./parse.sh "$OUT/run$r" >/dev/null || { fail "parse run $r failed"; break; }
done
"$EXP_PY" summarize.py "$OUT" && pass "summary -> $OUT/summary.md"
summary
