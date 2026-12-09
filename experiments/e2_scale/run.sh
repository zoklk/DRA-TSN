#!/usr/bin/env bash
# E2 (paper4): scheduler-side scale of TSN-aware placement on KWOK.
# Spec: paper/experiments.md E2. Derived from ../fig_scale/run.sh.
#
# kwokctl runs a real kube-apiserver + kube-scheduler + controller-manager with
# N fake nodes (no kubelet). ResourceSlices are injected synthetically: the
# scheduler's structured-DRA allocation needs no driver at scheduling time.
#
# Grid: NODES_LIST x DEVICES_LIST, REPEATS per cell, both arms per repeat.
#   TSN_NODES fake nodes publish DEVICES/TSN_NODES TX devices each (cell-A).
#   Each arm creates CLAIM_PODS pods at once (dratsn: with TSN claim, baseline:
#   without) and records the makespan to all-bound (scale.py, API watch).
#   Overflow check (one extra claim pod must stay Pending) only where
#   CLAIM_PODS == DEVICES (full capacity), first repeat.
#
# Output: results/<RUN>/scale.csv
#   nodes,devices,arm,repeat,pods,makespan_ms,on_tsn,mispl,overflow_pending,pod_mean_ms,pod_max_ms
#   (pods are created concurrently; see scale.py for the timing definitions)
# Usage:  REPEATS=100 RUN=paper4 ./run.sh
set -u
cd "$(dirname "$0")"
. ../lib.sh
PHASE="e2_scale"
: "${RUN:=$(date +%Y%m%d-%H%M%S)}"
: "${NODES_LIST:=10 100 1000}"
: "${DEVICES_LIST:=10 100}"
: "${REPEATS:=100}"
: "${TSN_NODES:=5}"
: "${CLAIM_PODS:=10}"
: "${KWOK_NAME:=dratsn-scale}"
# Gap between batches. 0.5 s let the previous dratsn batch's pod/claim deletion
# overlap the next batch (slow mode ~400 ms); >=1.5 s removes it (procedures.md E2).
: "${TRIAL_GAP_S:=2}"; export TRIAL_GAP_S
: "${KUBE_VERSION:=v1.34.3}"
OUT="results/$RUN"; mkdir -p "$OUT"
CSV="$OUT/scale.csv"
export KCTX="kwok-$KWOK_NAME"
KC="kubectl --context $KCTX"

hdr "e2_scale (nodes: $NODES_LIST, devices: $DEVICES_LIST, repeats $REPEATS -> $OUT)"
command -v kwokctl >/dev/null || { fail "kwokctl not found"; summary; exit 1; }
[ -e "$CSV" ] && die "$CSV exists — pick another RUN"

if kwokctl get clusters 2>/dev/null | grep -qx "$KWOK_NAME"; then
  info "deleting stale kwok cluster $KWOK_NAME"; kwokctl delete cluster --name "$KWOK_NAME" >/dev/null 2>&1
fi
info "creating kwok cluster ($KUBE_VERSION)"
PREV_CTX=$(kubectl config current-context 2>/dev/null)  # kwokctl create/delete resets it
KWOK_KUBE_VERSION="$KUBE_VERSION" kwokctl create cluster --name "$KWOK_NAME" --wait 120s \
  ${KWOK_EXTRA:+--extra-args "$KWOK_EXTRA"} >/dev/null 2>&1 \
  || { fail "kwokctl create cluster failed"; summary; exit 1; }
$KC apply -f ../../deployments/deviceclass.yaml >/dev/null

node_manifest() { # $1=name
  cat <<YAML
---
apiVersion: v1
kind: Node
metadata:
  name: $1
  annotations: {kwok.x-k8s.io/node: fake}
  labels: {type: kwok, kubernetes.io/os: linux, kubernetes.io/hostname: $1}
status:
  allocatable: {cpu: "32", memory: 256Gi, pods: "110"}
  capacity: {cpu: "32", memory: 256Gi, pods: "110"}
  nodeInfo: {kubeletVersion: fake}
YAML
}
slice_manifest() { # $1=node $2=devices-per-node $3=generation
  cat <<YAML
---
apiVersion: resource.k8s.io/v1
kind: ResourceSlice
metadata:
  name: $1-tsn
spec:
  driver: tsn.dra.net
  nodeName: $1
  pool: {name: $1, generation: $3, resourceSliceCount: 1}
  devices:
$(for d in $(seq 1 "$2"); do cat <<DEV
  - name: s-tx$d-$1-eth0-tx
    attributes:
      streamId: {string: s-tx$d}
      ifName: {string: eth0}
      direction: {string: "TX"}
      domainId: {string: cell-A}
DEV
done)
YAML
}

$KC apply -f - >/dev/null <<YAML
apiVersion: resource.k8s.io/v1
kind: ResourceClaimTemplate
metadata: {name: scale-tx-claim, namespace: default}
spec:
  spec:
    devices:
      requests:
      - name: tsn-stream
        exactly:
          deviceClassName: tsn.dra.net
          selectors:
          - cel:
              expression: >-
                device.attributes['tsn.dra.net'].domainId == 'cell-A' &&
                device.attributes['tsn.dra.net'].direction == 'TX'
YAML

{
  echo "date=$(date -Is)"; echo "host=$(hostname)"; echo "cpus=$(nproc)"; echo "kernel=$(uname -r)"
  echo "kwokctl=$(kwokctl --version 2>/dev/null)"; echo "kube_version=$KUBE_VERSION"
  echo "nodes_list=$NODES_LIST"; echo "devices_list=$DEVICES_LIST"; echo "repeats=$REPEATS"
  echo "tsn_nodes=$TSN_NODES"; echo "claim_pods=$CLAIM_PODS"; echo "trial_gap_s=$TRIAL_GAP_S"; echo "commit=$(git rev-parse --short HEAD)"
} > "$OUT/run.env"

CUR=0; GEN=1
for N in $NODES_LIST; do
  hdr "scale to $N nodes"
  if [ "$N" -gt "$CUR" ]; then
    { for i in $(seq "$CUR" $((N-1))); do node_manifest "kwok-node-$i"; done; } | $KC create -f - >/dev/null
    CUR="$N"
  fi
  ready() { [ "$($KC get nodes --no-headers 2>/dev/null | awk '$2=="Ready"' | wc -l)" -ge "$N" ]; }
  wait_for 300 ready || { fail "nodes not Ready at N=$N"; break; }
  for D in $DEVICES_LIST; do
    per=$(( D / TSN_NODES )); GEN=$((GEN+1))
    $KC delete resourceslices --all --wait=true >/dev/null 2>&1
    { for i in $(seq 0 $((TSN_NODES-1))); do slice_manifest "kwok-node-$i" "$per" "$GEN"; done; } | $KC create -f - >/dev/null
    got=$($KC get resourceslices -o json | "$EXP_PY" -c 'import json,sys;print(sum(len(s["spec"]["devices"]) for s in json.load(sys.stdin)["items"]))')
    info "N=$N D=$D: $TSN_NODES TSN nodes x $per devices = $got published"
    [ "$got" = "$D" ] || { fail "device count mismatch at N=$N D=$D"; break 2; }
    sleep 2
    of=0; [ "$CLAIM_PODS" = "$D" ] && of=1
    "$EXP_PY" scale.py "$CSV" "$N" "$D" "$REPEATS" "$TSN_NODES" "$CLAIM_PODS" "$of" || { fail "scale.py failed"; break 2; }
  done
done

if [ "${KEEP_CLUSTER:-0}" != 1 ]; then
  info "deleting kwok cluster (KEEP_CLUSTER=1 to keep)"
  kwokctl delete cluster --name "$KWOK_NAME" >/dev/null 2>&1
fi
[ -n "$PREV_CTX" ] && kubectl config use-context "$PREV_CTX" >/dev/null 2>&1

"$EXP_PY" summarize.py "$OUT" && pass "summary -> $OUT/summary.md"
bad=$(awk -F, 'NR>1 && $3=="dratsn" && ($8!="0" || $9=="no" || $6==""){c++} END{print c+0}' "$CSV")
[ "$bad" -eq 0 ] && pass "dratsn: 0 misplacements, overflow contained" || fail "$bad dratsn rows with misplacement/overflow leak/timeout"
summary
