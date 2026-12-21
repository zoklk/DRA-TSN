#!/usr/bin/env bash
# Build and push the E5 "measurement build" of the driver image: the committed
# source compiled with -DTSN_TS_IN (bpf/tx.c t_in stamping). Works in a throwaway
# git worktree, so the repo's committed bpf2go objects (the deployed build) are
# never touched. Prints the pushed image reference.
# Usage: REGISTRY=192.168.110.11:30500 ./build_meas.sh
set -euo pipefail
cd "$(dirname "$0")/../.."
: "${REGISTRY:=192.168.110.11:30500}"
SHA="$(git rev-parse --short HEAD)"
IMG="$REGISTRY/dratsn-driver:e5meas-$SHA"
WT="$(mktemp -d)"; trap 'git worktree remove --force "$WT"' EXIT
git worktree add --detach "$WT" HEAD >/dev/null
BPF2GO="$(command -v bpf2go || echo "$HOME/go/bin/bpf2go")"
( cd "$WT/pkg/ebpf" && GOPACKAGE=ebpf "$BPF2GO" -cc clang -target bpfel -no-global-types tx ../../bpf/tx.c -- -I../../bpf -O2 -g -DTSN_TS_IN >&2 )
( cd "$WT" && mkdir -p bin && CGO_ENABLED=0 go build -o bin/kubeletplugin ./cmd/kubeletplugin )
docker build -q -f "$WT/deployments/Dockerfile.kubeletplugin" -t "$IMG" "$WT" >&2
docker push -q "$IMG" >&2
echo "$IMG"
