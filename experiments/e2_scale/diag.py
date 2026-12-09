#!/usr/bin/env python3
"""E2 diagnosis (not paper data): per-pod timeline of the dratsn arm.

Usage: diag.py <out.csv> <repeats> <claim_pods>
Needs a KWOK cluster already prepared by run.sh-style setup (nodes, slices,
DeviceClass, ResourceClaimTemplate scale-tx-claim) and KCTX set.

For each pod, monotonic ms relative to the batch start (t0):
  sent       create request sent
  claim_add  watch sees the ResourceClaim generated for the pod
  alloc      watch sees that claim with status.allocation
  bound      watch sees the pod with spec.nodeName
Rows: repeat,pod,sent,claim_add,alloc,bound
"""
import csv, os, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from kubernetes import client, config, watch

out, R, P = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
NS = "default"
config.load_kube_config(context=os.environ["KCTX"])
v1 = client.CoreV1Api()
co = client.CustomObjectsApi()
SEL = "app=scale-diag"


def pod(name):
    return {"apiVersion": "v1", "kind": "Pod",
            "metadata": {"name": name, "labels": {"app": "scale-diag"}},
            "spec": {"restartPolicy": "Never", "terminationGracePeriodSeconds": 0,
                     "containers": [{"name": "main", "image": "fake",
                                     "resources": {"requests": {"cpu": "100m", "memory": "64Mi"},
                                                   "claims": [{"name": "tsn"}]}}],
                     "resourceClaims": [{"name": "tsn", "resourceClaimTemplateName": "scale-tx-claim"}]}}


def cleanup():
    v1.delete_collection_namespaced_pod(NS, label_selector=SEL, grace_period_seconds=0)
    end = time.time() + 120
    while time.time() < end:
        if not v1.list_namespaced_pod(NS, label_selector=SEL).items and \
           not co.list_namespaced_custom_object("resource.k8s.io", "v1", NS, "resourceclaims")["items"]:
            return
        time.sleep(0.2)


def one(rep, wr):
    names = [f"dg-{rep}-{i}" for i in range(P)]
    T = {n: {} for n in names}
    lk = threading.Lock()
    rv_p = v1.list_namespaced_pod(NS, label_selector=SEL).metadata.resource_version
    rv_c = co.list_namespaced_custom_object("resource.k8s.io", "v1", NS, "resourceclaims")["metadata"]["resourceVersion"]
    stop = threading.Event()

    def watch_claims():
        w = watch.Watch()
        for ev in w.stream(co.list_namespaced_custom_object, "resource.k8s.io", "v1", NS,
                           "resourceclaims", resource_version=rv_c, timeout_seconds=60):
            o = ev["object"]
            owner = (o["metadata"].get("annotations") or {}).get("resource.kubernetes.io/pod-claim-name")
            refs = o["metadata"].get("ownerReferences") or []
            pn = refs[0]["name"] if refs else None
            now = time.monotonic()
            with lk:
                if pn in T:
                    T[pn].setdefault("claim_add", now)
                    if (o.get("status") or {}).get("allocation"):
                        T[pn].setdefault("alloc", now)
            if stop.is_set():
                w.stop(); break

    th = threading.Thread(target=watch_claims, daemon=True); th.start()
    w = watch.Watch()
    stream = w.stream(v1.list_namespaced_pod, NS, label_selector=SEL,
                      resource_version=rv_p, timeout_seconds=60)
    time.sleep(0.2)
    t0 = time.monotonic()

    def create(n):
        with lk:
            T[n]["sent"] = time.monotonic()
        v1.create_namespaced_pod(NS, pod(n))

    ex = ThreadPoolExecutor(max_workers=P)
    for n in names:
        ex.submit(create, n)
    nb = 0
    for ev in stream:
        p = ev["object"]
        if p.spec.node_name and "bound" not in T[p.metadata.name]:
            with lk:
                T[p.metadata.name]["bound"] = time.monotonic()
            nb += 1
        if nb == P:
            w.stop(); break
    ex.shutdown()
    time.sleep(0.3)
    stop.set()
    for n in names:
        r = T[n]
        wr.writerow([rep, n] + [f"{(r[k]-t0)*1000:.1f}" if k in r else "" for k in ("sent", "claim_add", "alloc", "bound")])
    cleanup()


with open(out, "w", newline="") as f:
    wr = csv.writer(f)
    wr.writerow(["repeat", "pod", "sent", "claim_add", "alloc", "bound"])
    for rep in range(1, R + 1):
        one(rep, wr); f.flush()
        print(f"  diag {rep}/{R}", flush=True)
        time.sleep(0.5)
