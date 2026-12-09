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
"""
import csv
import os
import sys
import time

from kubernetes import client, config, watch

csv_path, trials, ns, tmpl = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
GAP_S = float(os.environ.get("TRIAL_GAP_S", "1"))
BIND_TIMEOUT_S = 60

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
        wr.writerow(["arm", "trial", "node", "sched_ms"])
    for i in range(1, trials + 1):
        for arm in ("baseline", "dratsn"):
            node, ms, ok = trial(arm, i)
            wr.writerow([arm, i, node, f"{ms:.1f}"])
            f.flush()
            print(f"  {arm:8s} {i:3d}/{trials} -> {node} {ms:.1f} ms"
                  + ("" if ok else "  (cleanup timeout)"), flush=True)
            time.sleep(GAP_S)
