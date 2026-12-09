#!/usr/bin/env python3
"""E1 trial driver: create a pod, time create -> bound to a node.

Usage: place.py <csv> <trials> <ns> <claim_template>
Appends rows  arm,trial,node,sched_ms  (arm = baseline | dratsn).

Timing (replaces the kubectl-wait timing of fig_placement, ~100 ms resolution):
  t0 = monotonic clock just before the Pod create request is sent
  t1 = monotonic clock when the watch delivers the Pod with spec.nodeName set
The watch starts at the resourceVersion returned by the create call, so the
binding event cannot be missed. sched_ms therefore covers API create, (dratsn:
ResourceClaim generation from the template + DRA allocation), scheduling and
binding, plus one watch delivery. Identical client path in both arms.

Arms are interleaved per trial (baseline i, dratsn i, baseline i+1, ...) so
slow drift of cluster state affects both arms alike.

Rotating start state (FILLER_NODES set, e.g. "alpha-w1 alpha-w2 alpha-w3"):
trial i prefers node P = FILLER_NODES[(i-1) % len]. Before trial i, every
other node in FILLER_NODES carries one filler pod (spec.nodeName fixed, so it
bypasses the scheduler; requests FILLER_CPU / FILLER_MEM, does nothing). The
default scorer (LeastAllocated) then prefers P. This reproduces "the scheduler
does not know in advance which node is least busy": with no requirement the
pod follows P, with a TSN requirement it must stay on a stream node.
Both arms of trial i see the same state. Column `preferred` records P.
"""
import csv
import os
import sys
import time

from kubernetes import client, config, watch

csv_path, trials, ns, tmpl = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
GAP_S = float(os.environ.get("TRIAL_GAP_S", "1"))
BIND_TIMEOUT_S = 60
FILLER_NODES = os.environ.get("FILLER_NODES", "").split()
FILLER_CPU = os.environ.get("FILLER_CPU", "3")
FILLER_MEM = os.environ.get("FILLER_MEM", "8Gi")

config.load_kube_config(context=os.environ.get("KCTX") or None)
v1 = client.CoreV1Api()


def pod_body(name, with_claim):
    spec = {
        "restartPolicy": "Never",
        "terminationGracePeriodSeconds": 0,
        "containers": [{
            "name": "main", "image": "busybox:1.36",
            "command": ["sh", "-c", "sleep 3600"],
        }],
    }
    if with_claim:
        spec["containers"][0]["resources"] = {"claims": [{"name": "tsn"}]}
        spec["resourceClaims"] = [{"name": "tsn", "resourceClaimTemplateName": tmpl}]
    return {"apiVersion": "v1", "kind": "Pod",
            "metadata": {"name": name, "namespace": ns, "labels": {"app": "e1-placement"}},
            "spec": spec}


def claims_left():
    out = os.popen(f"kubectl get resourceclaims -n {ns} -o name 2>/dev/null").read().strip()
    return out


def wait_gone(name, with_claim, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            v1.read_namespaced_pod(name, ns)
        except client.exceptions.ApiException as e:
            if e.status == 404:
                break
        time.sleep(0.2)
    if with_claim:
        while time.time() < end and claims_left():
            time.sleep(0.2)
    return time.time() < end


def filler_name(node):
    return f"e1-filler-{node}"


def set_fillers(preferred):
    """Filler on every FILLER_NODES node except `preferred`; returns when the
    API server has the desired set (deleted fillers fully gone)."""
    want = {n for n in FILLER_NODES if n != preferred}
    have = {p.spec.node_name for p in v1.list_namespaced_pod(
        ns, label_selector="app=e1-filler").items}
    for n in have - want:
        v1.delete_namespaced_pod(filler_name(n), ns, grace_period_seconds=0)
    for n in want - have:
        v1.create_namespaced_pod(ns, {
            "apiVersion": "v1", "kind": "Pod",
            "metadata": {"name": filler_name(n), "namespace": ns, "labels": {"app": "e1-filler"}},
            "spec": {"nodeName": n, "restartPolicy": "Never", "terminationGracePeriodSeconds": 0,
                     "containers": [{"name": "fill", "image": "busybox:1.36",
                                     "command": ["sh", "-c", "sleep 36000"],
                                     "resources": {"requests": {"cpu": FILLER_CPU, "memory": FILLER_MEM}}}]}})
    for n in have - want:
        wait_gone(filler_name(n), False)


def clear_fillers():
    for p in v1.list_namespaced_pod(ns, label_selector="app=e1-filler").items:
        v1.delete_namespaced_pod(p.metadata.name, ns, grace_period_seconds=0)
        wait_gone(p.metadata.name, False)


def trial(arm, i):
    name = f"e1-{arm}-{i}"
    with_claim = arm == "dratsn"
    t0 = time.monotonic()
    created = v1.create_namespaced_pod(ns, pod_body(name, with_claim))
    node = created.spec.node_name or ""
    t1 = t0
    if not node:
        w = watch.Watch()
        for ev in w.stream(v1.list_namespaced_pod, ns,
                           field_selector=f"metadata.name={name}",
                           resource_version=created.metadata.resource_version,
                           timeout_seconds=BIND_TIMEOUT_S):
            p = ev["object"]
            if p.spec.node_name:
                t1 = time.monotonic()
                node = p.spec.node_name
                w.stop()
                break
    else:
        t1 = time.monotonic()
    if not node:
        node, t1 = "UNSCHEDULED", time.monotonic()
    sched_ms = (t1 - t0) * 1000.0
    v1.delete_namespaced_pod(name, ns, grace_period_seconds=0)
    ok = wait_gone(name, with_claim)
    return node, sched_ms, ok


new = not os.path.exists(csv_path)
with open(csv_path, "a", newline="") as f:
    wr = csv.writer(f)
    if new:
        wr.writerow(["arm", "trial", "preferred", "node", "sched_ms"])
    try:
        for i in range(1, trials + 1):
            pref = FILLER_NODES[(i - 1) % len(FILLER_NODES)] if FILLER_NODES else ""
            if FILLER_NODES:
                set_fillers(pref)
                time.sleep(GAP_S)
            for arm in ("baseline", "dratsn"):
                node, ms, ok = trial(arm, i)
                wr.writerow([arm, i, pref, node, f"{ms:.1f}"])
                f.flush()
                print(f"  {arm:8s} {i:3d}/{trials} pref={pref or '-'} -> {node} {ms:.1f} ms"
                      + ("" if ok else "  (cleanup timeout)"), flush=True)
                time.sleep(GAP_S)
    finally:
        if FILLER_NODES:
            clear_fillers()
