#!/usr/bin/env python3
"""E2 trial driver for one (nodes, devices) cell on the KWOK cluster.

Usage: scale.py <csv> <nodes> <devices> <repeats> <tsn_nodes> <claim_pods> [overflow]
Appends rows: nodes,devices,arm,repeat,pods,makespan_ms,on_tsn,mispl,overflow_pending,
             pod_mean_ms,pod_max_ms

The <claim_pods> create requests are sent concurrently (one thread each) after a
watch has been opened, so the batch reaches the API server at once.
makespan_ms: monotonic clock from just before the first create request to the
watch event in which the last pod has spec.nodeName (API client, ms resolution;
replaces fig_scale's 100 ms kubectl polling).
pod_mean_ms / pod_max_ms: per pod, its own create request -> its bound event.
Arms alternate order per repeat (odd: baseline first, even: dratsn first).
overflow (optional, dratsn, first repeat only): one extra claim pod beyond
capacity must stay Pending for 5 s.
"""
import csv, os, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from kubernetes import client, config, watch

(csv_path, N, D, R, TSN, P) = (sys.argv[1], int(sys.argv[2]), int(sys.argv[3]),
                               int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6]))
OVERFLOW = len(sys.argv) > 7 and sys.argv[7] == "1"
NS = "default"
config.load_kube_config(context=os.environ["KCTX"])
v1 = client.CoreV1Api()
tsn_nodes = {f"kwok-node-{i}" for i in range(TSN)}
SEL = "app=scale-exp"


def pod(name, claim):
    c = {"name": "main", "image": "fake",
         "resources": {"requests": {"cpu": "100m", "memory": "64Mi"}}}
    spec = {"restartPolicy": "Never", "terminationGracePeriodSeconds": 0, "containers": [c]}
    if claim:
        c["resources"]["claims"] = [{"name": "tsn"}]
        spec["resourceClaims"] = [{"name": "tsn", "resourceClaimTemplateName": "scale-tx-claim"}]
    return {"apiVersion": "v1", "kind": "Pod",
            "metadata": {"name": name, "labels": {"app": "scale-exp"}}, "spec": spec}


def cleanup():
    v1.delete_collection_namespaced_pod(NS, label_selector=SEL, grace_period_seconds=0)
    rapi = client.CustomObjectsApi()
    end = time.time() + 120
    while time.time() < end:
        left = v1.list_namespaced_pod(NS, label_selector=SEL).items
        claims = rapi.list_namespaced_custom_object("resource.k8s.io", "v1", NS, "resourceclaims")["items"]
        if not left and not claims:
            return True
        time.sleep(0.2)
    return False


def run_arm(arm, rep):
    claim = arm == "dratsn"
    names = [f"sp-{arm}-{rep}-{i}" for i in range(P)]
    lst = v1.list_namespaced_pod(NS, label_selector=SEL)
    sent, bound, tb = {}, {}, {}
    lock = threading.Lock()

    def create(n):
        with lock:
            sent[n] = time.monotonic()
        v1.create_namespaced_pod(NS, pod(n, claim))

    w = watch.Watch()
    stream = w.stream(v1.list_namespaced_pod, NS, label_selector=SEL,
                      resource_version=lst.metadata.resource_version, timeout_seconds=120)
    t0 = time.monotonic()
    ex = ThreadPoolExecutor(max_workers=P)
    futs = [ex.submit(create, n) for n in names]
    for ev in stream:
        p = ev["object"]
        n = p.metadata.name
        if p.spec.node_name and n not in bound:
            bound[n] = p.spec.node_name
            tb[n] = time.monotonic()
        if len(bound) == P:
            w.stop(); break
    for f_ in futs:
        f_.result()
    ex.shutdown()
    t1 = max(tb.values()) if len(bound) == P else None
    ms = (t1 - t0) * 1000 if t1 else float("nan")
    per = [(tb[n] - sent[n]) * 1000 for n in tb]
    on = sum(1 for x in bound.values() if x in tsn_nodes)
    mis = sum(1 for x in bound.values() if x not in tsn_nodes)
    of = "NA"
    if claim and OVERFLOW and rep == 1:
        v1.create_namespaced_pod(NS, pod(f"sp-overflow-{rep}", True))
        time.sleep(5)
        of = "no" if v1.read_namespaced_pod(f"sp-overflow-{rep}", NS).spec.node_name else "yes"
    ok = cleanup()
    return [N, D, arm, rep, P, "" if t1 is None else f"{ms:.1f}", on, mis, of,
            f"{sum(per)/len(per):.1f}" if per else "", f"{max(per):.1f}" if per else ""], ok, len(bound)


new = not os.path.exists(csv_path)
with open(csv_path, "a", newline="") as f:
    wr = csv.writer(f)
    if new:
        wr.writerow(["nodes", "devices", "arm", "repeat", "pods", "makespan_ms", "on_tsn", "mispl", "overflow_pending", "pod_mean_ms", "pod_max_ms"])
    for rep in range(1, R + 1):
        order = ("baseline", "dratsn") if rep % 2 else ("dratsn", "baseline")
        for arm in order:
            row, ok, nb = run_arm(arm, rep)
            wr.writerow(row); f.flush()
            print(f"  N={N} D={D} {arm:8s} {rep:3d}/{R} makespan={row[5]} ms bound={nb}/{P} "
                  f"pod_mean={row[9]} mispl={row[7]} overflow={row[8]}" + ("" if ok else " (cleanup timeout)"), flush=True)
            time.sleep(float(os.environ.get("TRIAL_GAP_S", "0.5")))
