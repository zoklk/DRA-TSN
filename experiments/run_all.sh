#!/usr/bin/env bash
# Run selected experiments E1-E6 and render their figures.
# Each experiment's run.sh already writes results/<RUN>/summary.md; this driver
# adds plot.py (and regress.py for E2) afterwards. See README.md and each
# experiment's README.md for prerequisites (cluster, KWOK, SSH_PASS).
#
# Usage:
#   EXPS="e1 e4" RUN=myrun ./run_all.sh
# EXPS has no default on purpose: E3 stops kubelet/containerd on a worker and
# E4-E6 change the TSN node's NIC, so every experiment is chosen explicitly.
# Per-experiment knobs (TRIALS, RUNS, FRAMES, NODES_LIST, ...) pass through the
# environment to run.sh. SSH_PASS is read from the environment only.
set -u
cd "$(dirname "$0")"
[ -n "${EXPS:-}" ] || { echo "set EXPS, e.g. EXPS=\"e1 e2\" (choices: e1 e2 e3 e4 e5 e6)"; exit 2; }
: "${RUN:=$(date +%Y%m%d-%H%M%S)}"
export RUN
PY="$PWD/.venv/bin/python"
[ -x "$PY" ] || { echo "venv missing: python3 -m venv .venv && .venv/bin/pip install matplotlib numpy scipy"; exit 1; }
rc=0

for e in $EXPS; do
  case "$e" in
    e1) d=e1_placement ;;
    e2) d=e2_scale ;;
    e3) d=e3_failover ;;
    e4) d=e4_tagging ;;
    e5) d=e5_overhead ;;
    e6) d=e6_load ;;
    *) echo "unknown experiment: $e"; rc=1; continue ;;
  esac
  echo "=== $e ($d), RUN=$RUN"
  if ! (cd "$d" && ./run.sh); then rc=1; continue; fi
  (cd "$d" && "$PY" plot.py "results/$RUN") || rc=1
  if [ "$e" = e2 ]; then (cd "$d" && "$PY" regress.py "results/$RUN") || rc=1; fi
done

echo
echo "=== figures (RUN=$RUN) ==="
find e*_*/results/"$RUN" -maxdepth 1 -name '*.png' 2>/dev/null
exit "$rc"
