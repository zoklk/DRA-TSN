#!/usr/bin/env bash
# Shared config for reproducible experiments (experiments/).
# Source from each run.sh: `. "$(dirname "$0")/../env.sh"`.
# Override anything via environment.

_EXP_ENV_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# --- node, namespace, RX endpoint (alpha-w1 values, experiments/E0_setup.md) ---
: "${TSN_IFACE:=eno1}"              # TSN NIC on every worker
: "${NS:=dratsn-test}"              # experiment workload namespace (matches tests/lib.sh)
: "${KUBECTL:=kubectl}"
: "${RX_ENDPOINT_IP:=192.168.1.1}"  # alpha-w1 eno1: RX stream listener (DNAT to the pod)
: "${RX_ENDPOINT_PORT:=4840}"       # s-rx (arm-1) node-endpoint port; s-rx2 (arm-2) uses 4841
: "${RX_VLAN:=100}"                 # RX stream VLAN

# --- ui helpers ---
RED=$'\e[31m'; GRN=$'\e[32m'; YEL=$'\e[33m'; DIM=$'\e[2m'; RST=$'\e[0m'
info() { printf '%s[ .. ]%s %s\n' "$DIM" "$RST" "$*"; }
ok()   { printf '%s[ ok ]%s %s\n' "$GRN" "$RST" "$*"; }
warn() { printf '%s[warn]%s %s\n' "$YEL" "$RST" "$*"; }
die()  { printf '%s[fail]%s %s\n' "$RED" "$RST" "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

# --- cluster access ---
: "${TSN_NODE:=alpha-w1}"          # node holding the TSN NIC
: "${TSN_NODE_IP:=192.168.110.12}" # mgmt IP of TSN_NODE (ssh)
: "${INJECT_NODE:=alpha-w2}"       # node used to inject RX frames on the isolated net
: "${INJECT_NODE_IP:=192.168.110.13}"
: "${SSH_USER:=$USER}"           # ssh account on the workers
# E0 (paper4) topology: all three workers are TSN nodes (capable-nics=eno1);
# streams exist only on alpha-w1 (TSN_NODE) and alpha-w2 (TSN_NODE2).
# alpha-w3 (TSN_NODE3) is a TSN node with no stream. *_HOSTIP = eno1 on the isolated net.
: "${TSN_NODE_HOSTIP:=192.168.1.1}"
: "${TSN_NODE2:=alpha-w2}"; : "${TSN_NODE2_IP:=192.168.110.13}"; : "${TSN_NODE2_HOSTIP:=192.168.1.2}"
: "${TSN_NODE3:=alpha-w3}"; : "${TSN_NODE3_IP:=192.168.110.14}"; : "${TSN_NODE3_HOSTIP:=192.168.1.3}"
: "${STREAM_NODES:=$TSN_NODE $TSN_NODE2}"           # nodes whose ResourceSlice publishes streams
: "${TSN_NODES_ALL:=$TSN_NODE $TSN_NODE2 $TSN_NODE3}" # nodes labelled tsn.dra.net/capable=true
: "${TSN_NODE2_STREAM_SFX:=-w2}"                      # stream-id suffix used for alpha-w2 in mock-cnc
# SSH_PASS: set in your shell for password auth (never committed).
#   export SSH_PASS='...'   -> lib.sh node_ssh/node_scp use sshpass.
# Leave empty to use plain ssh (key-based auth).
: "${SSH_PASS:=}"

# --- experiment sizing ---
: "${TRIALS:=30}"      # control-plane repetitions per arm
: "${FRAMES:=200}"     # data-plane frames per sub-scenario

# --- python for plots ---
: "${EXP_VENV:=$_EXP_ENV_DIR/.venv}"
EXP_PY="$EXP_VENV/bin/python"

# --- streams (mirror of tests/loop.sh scenario; used to verify/restore mock-cnc) ---
# arm-1: 192.168.1.11 mac 0c:c4:7a:ca:3b:f2 (beta-w2)  s-tx (TX vlan200 pcp6) / s-rx (RX vlan100 pcp5, port 4840)
# arm-2: 192.168.1.12 mac 0c:c4:7a:ca:3c:02 (beta-w3)  s-tx2 / s-rx2 (RX port 4841)
: "${ARM1_IP:=192.168.1.11}"; : "${ARM1_MAC:=0c:c4:7a:ca:3b:f2}"
: "${ARM2_IP:=192.168.1.12}"; : "${ARM2_MAC:=0c:c4:7a:ca:3c:02}"
: "${TX_VLAN:=200}"; : "${TX_PCP:=6}"
# 802.1Qcc max-latency budget (ns) attached to every stream; per-node
# accumulated-latency is passed to ensure_streams (5th arg) to differentiate
# slack for the tsn-scheduler score. slack = MAX_LATENCY_NS - accumulated.
: "${MAX_LATENCY_NS:=1000000}"
