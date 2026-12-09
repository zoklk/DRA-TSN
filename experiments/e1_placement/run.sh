#!/usr/bin/env bash
# E1 (paper4): placement correctness + placement time, baseline vs DRA-TSN.
# Spec: paper/experiments.md E1. Derived from ../fig_placement/run.sh.
#
# Topology (E0): three TSN nodes; streams only on STREAM_NODES (alpha-w1, alpha-w2).
#   baseline: pod WITHOUT a ResourceClaim -> placed by compute resources only.
#   dratsn:   pod + ResourceClaimTemplate (CEL domainId=='cell-A' && direction=='TX')
#             -> must land on a node in STREAM_NODES (correct placement).
# Arms are interleaved per trial; timing is done by place.py (API client,
# create -> spec.nodeName via watch, ms resolution).
#
# Output: results/<RUN>/placement.csv  arm,trial,node,sched_ms
#         results/<RUN>/run.env, summary.md (via summarize.py)
# Usage:  TRIALS=100 RUN=paper4 ./run.sh
set -u
cd "$(dirname "$0")"
. ../lib.sh
PHASE="e1_placement"
: "${RUN:=$(date +%Y%m%d-%H%M%S)}"
OUT="results/$RUN"; mkdir -p "$OUT"
CSV="$OUT/placement.csv"
TMPL=exp-tx-claim
# Rotating start state (see place.py): set FILLER_NODES="" to disable.
: "${FILLER_NODES=$TSN_NODES_ALL}"; : "${FILLER_CPU:=3}"; : "${FILLER_MEM:=8Gi}"
export FILLER_NODES FILLER_CPU FILLER_MEM

hdr "e1_placement (TRIALS=$TRIALS -> $OUT)"
require kubectl || { summary; exit 1; }
[ -x "$EXP_PY" ] || die "python venv missing: $EXP_PY"
[ -e "$CSV" ] && die "$CSV exists — pick another RUN"
ensure_ns

# --- streams on both stream nodes (mock-cnc keeps them in memory only) ---
cnc_pf_start
ensure_streams "$TSN_NODE" "$TSN_IFACE" "" "$TSN_NODE_HOSTIP" 0
ensure_streams "$TSN_NODE2" "$TSN_IFACE" "$TSN_NODE2_STREAM_SFX" "$TSN_NODE2_HOSTIP" 0
cnc_pf_stop

if resource_exists pod mock-vplc -n "$NS"; then
  info "deleting mock-vplc fixture (holds devices)"
  k delete pod mock-vplc -n "$NS" --wait=true >/dev/null
fi
wait_for 60 claims_gone || { fail "stale ResourceClaims in $NS"; summary; exit 1; }
for n in $STREAM_NODES; do
  for _ in $(seq 1 45); do [ "$(device_count "$n")" -ge 4 ] && break; sleep 2; done
  [ "$(device_count "$n")" -ge 4 ] || { fail "devices on $n not published"; summary; exit 1; }
  info "devices on $n: $(device_count "$n")"
done
info "devices on $TSN_NODE3 (no stream): $(device_count "$TSN_NODE3")"

k apply -f - >/dev/null <<YAML
apiVersion: resource.k8s.io/v1
kind: ResourceClaimTemplate
metadata: {name: $TMPL, namespace: $NS}
spec:
  spec:
    devices:
      requests:
      - name: tsn-stream
        exactly:
          deviceClassName: $DRIVER
          selectors:
          - cel:
              expression: >-
                device.attributes['$DRIVER'].domainId == 'cell-A' &&
                device.attributes['$DRIVER'].direction == 'TX'
YAML

{
  echo "date=$(date -Is)"; echo "trials=$TRIALS"; echo "stream_nodes=$STREAM_NODES"
  echo "tsn_nodes=$TSN_NODES_ALL"; echo "commit=$(git rev-parse --short HEAD)"
  echo "context=$(kubectl config current-context)"
  echo "k8s=$(kubectl version -o json 2>/dev/null | "$EXP_PY" -c 'import json,sys;print(json.load(sys.stdin)["serverVersion"]["gitVersion"])')"
  echo "workers=$(kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}:{.status.nodeInfo.kernelVersion}:{.status.nodeInfo.containerRuntimeVersion} {end}')"
  echo "trial_gap_s=${TRIAL_GAP_S:-1}"
  echo "filler_nodes=$FILLER_NODES"; echo "filler_cpu=$FILLER_CPU"; echo "filler_mem=$FILLER_MEM"
} > "$OUT/run.env"

"$EXP_PY" place.py "$CSV" "$TRIALS" "$NS" "$TMPL"
k delete resourceclaimtemplate "$TMPL" -n "$NS" >/dev/null 2>&1

"$EXP_PY" summarize.py "$OUT" && pass "summary -> $OUT/summary.md"
bad=$(awk -F, -v s=" $STREAM_NODES " 'NR>1 && $1=="dratsn" && index(s," "$4" ")==0 {c++} END{print c+0}' "$CSV")
[ "$bad" -eq 0 ] && pass "dratsn: all trials on a stream node" || fail "dratsn mis-placements: $bad"
summary
