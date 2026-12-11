#!/usr/bin/env bash
# E3 (paper4): node stop -> re-placement, DRA arm vs label arm, real cluster.
# Spec: paper/experiments.md E3, details in paper/procedures.md E3.
# Node stop = `systemctl stop kubelet containerd` on the node holding both pods,
# recovery = `systemctl start containerd kubelet` (user-approved 2026-12-09).
# Needs SSH_PASS in the environment (never written to files).
#
# Output: results/<RUN>/failover.csv, run.env, summary.md
# Usage:  TRIALS=100 RUN=paper4 SSH_PASS=... ./run.sh
set -u
cd "$(dirname "$0")"
. ../lib.sh
PHASE="e3_failover"
: "${RUN:=$(date +%Y%m%d-%H%M%S)}"
OUT="results/$RUN"; mkdir -p "$OUT"
TMPL=e3-tx-claim
: "${FILLER_CPU:=3}"; : "${FILLER_MEM:=8Gi}"; : "${TAG_FRAMES:=20}"
export FILLER_CPU FILLER_MEM TAG_FRAMES NS TSN_NODE TSN_NODE2 TSN_NODE3 TSN_NODE_IP TSN_NODE2_IP TSN_NODE3_IP \
       SSH_USER SSH_PASS TSN_IFACE TX_VLAN TX_PCP
M1_IP=192.168.110.11

hdr "e3_failover (TRIALS=$TRIALS -> $OUT)"
require kubectl || { summary; exit 1; }
require sshpass || { summary; exit 1; }
[ -n "$SSH_PASS" ] || die "SSH_PASS not set"
[ -x "$EXP_PY" ] || die "python venv missing: $EXP_PY"
ensure_ns

cnc_pf_start
ensure_streams "$TSN_NODE" "$TSN_IFACE" "" "$TSN_NODE_HOSTIP" 0
ensure_streams "$TSN_NODE2" "$TSN_IFACE" "$TSN_NODE2_STREAM_SFX" "$TSN_NODE2_HOSTIP" 0
cnc_pf_stop
for n in $TSN_NODES_ALL; do
  [ "$(k get node "$n" -o jsonpath='{.metadata.labels.tsn\.dra\.net/capable}')" = true ] \
    || { fail "$n lacks tsn.dra.net/capable=true"; summary; exit 1; }
done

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

cm_flag() { node_sudo "$M1_IP" "grep -oE -- '--$1=[^ ]+' /etc/kubernetes/manifests/kube-controller-manager.yaml" | cut -d= -f2; }
{
  echo "date=$(date -Is)"; echo "trials=$TRIALS"; echo "stream_nodes=$STREAM_NODES"
  echo "tsn_nodes=$TSN_NODES_ALL"; echo "commit=$(git rev-parse --short HEAD)"
  echo "context=$(kubectl config current-context)"
  echo "k8s=$(kubectl version -o json 2>/dev/null | "$EXP_PY" -c 'import json,sys;print(json.load(sys.stdin)["serverVersion"]["gitVersion"])')"
  echo "workers=$(kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}:{.status.nodeInfo.kernelVersion}:{.status.nodeInfo.containerRuntimeVersion} {end}')"
  echo "node_monitor_grace_period=$(cm_flag node-monitor-grace-period)"
  echo "node_monitor_period=$(cm_flag node-monitor-period)"
  echo "toleration_seconds=0"; echo "filler_cpu=$FILLER_CPU"; echo "filler_mem=$FILLER_MEM"; echo "tag_frames=$TAG_FRAMES"
} > "$OUT/run.env"

"$EXP_PY" failover.py "$OUT" "$TRIALS"
k delete resourceclaimtemplate "$TMPL" -n "$NS" >/dev/null 2>&1

for ip in "$TSN_NODE_IP" "$TSN_NODE2_IP" "$TSN_NODE3_IP"; do
  node_sudo "$ip" "systemctl is-active --quiet kubelet && systemctl is-active --quiet containerd" \
    && pass "$ip: kubelet+containerd active" || fail "$ip: kubelet/containerd NOT active — start them"
done
[ -f summarize.py ] && "$EXP_PY" summarize.py "$OUT" && pass "summary -> $OUT/summary.md"
summary
