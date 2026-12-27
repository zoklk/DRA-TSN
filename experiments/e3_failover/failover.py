#!/usr/bin/env python3
"""E3 trial driver: stop the node holding both arms' pods, time the move, recover.

Usage: failover.py <out_dir> <trials>
Env:   SSH_USER, SSH_PASS (ssh account and sudo/ssh password, never written), NS, TSN node names/IPs (env.sh)

Arms (one Deployment each, replicas 1, both pods start on the same node X):
  dratsn: pod + ResourceClaimTemplate (CEL domainId=='cell-A' && direction=='TX')
  label:  pod + nodeSelector tsn.dra.net/capable=true (all three workers carry it)
Both pods tolerate node.kubernetes.io/{unreachable,not-ready}:NoExecute for 0 s,
so the taint manager evicts them as soon as the node controller marks X.

Trial i:
  X  = STOP_NODES[(i-1) % 2]  (alpha-w1, alpha-w2 alternate; both stream nodes)
  S  = the other stream node, W3 = the node without streams
  P  = [S, W3][((i-1)//2) % 2] : the node the default scorer prefers for the
       label pod; one filler pod (nodeName fixed, cpu FILLER_CPU, mem FILLER_MEM)
       sits on the other one (same idea as E1's rotating start state).
  1. setup: both Deployments get preferred node affinity to X (weight 100);
     wait until each has exactly one Ready pod on X and nothing terminating.
  2. t_fault: `systemctl stop kubelet containerd` on X (containerd
     KillMode=process: containers keep running, the node just stops reporting).
  3. watches record, per arm (ms after t_fault, local monotonic clock):
     t_notready  node X Ready condition no longer True
     t_evicted   old pod gets deletionTimestamp
     t_created   replacement pod appears
     t_scheduled replacement pod has spec.nodeName
     t_running   replacement pod Ready
  4. dratsn: tagging check on the replacement node (tcpdump -e on its eno1,
     egress, while the pod sends TAG_FRAMES UDP frames to its stream's
     listener:4840). tagged = yes if every captured frame carries the stream's
     VLAN/PCP and the count matches.
  5. recover X: `systemctl start containerd kubelet`, wait Ready, old pods gone,
     X's devices republished; then wait (<= FLOW_WAIT s) until X's tx_flows has
     lost the old dratsn pod's entry, i.e. equals the number of claimed pods
     now on X, and record the count (x_tx_flows_after; x_tx_flows_before =
     count with both pods on X, before the stop).
  Stop: any dratsn re-placement off the stream nodes, tagging != yes, or
  x_tx_flows_after > claimed pods on X stops the run (user rule 2026-12-14).
Rows -> failover.csv.
"""
import csv, json, os, subprocess, sys, threading, time
from kubernetes import client, config, watch

out_dir, trials = sys.argv[1], int(sys.argv[2])
E = os.environ
NS = E.get("NS", "dratsn-test")
W1, W2, W3 = E.get("TSN_NODE", "alpha-w1"), E.get("TSN_NODE2", "alpha-w2"), E.get("TSN_NODE3", "alpha-w3")
IP = {W1: E.get("TSN_NODE_IP", "192.168.110.12"), W2: E.get("TSN_NODE2_IP", "192.168.110.13"),
      W3: E.get("TSN_NODE3_IP", "192.168.110.14")}
STREAM = {W1, W2}
STOP_NODES = [W1, W2]
FILLER_CPU, FILLER_MEM = E.get("FILLER_CPU", "3"), E.get("FILLER_MEM", "8Gi")
TAG_FRAMES = int(E.get("TAG_FRAMES", "20"))
IFACE = E.get("TSN_IFACE", "eno1")
VLAN, PCP = E.get("TX_VLAN", "200"), E.get("TX_PCP", "6")
IMAGE = E.get("E3_IMAGE", "nicolaka/netshoot")
TMPL = "e3-tx-claim"
TIMEOUT_MOVE = 240
SSH_CTL = f"/tmp/dratsn-e3-ssh-%h"

config.load_kube_config(context=E.get("KCTX") or None)
v1 = client.CoreV1Api(); apps = client.AppsV1Api(); co = client.CustomObjectsApi()


# ---------------- ssh ----------------
def ssh(node, cmd, sudo=False, timeout=60):
    base = ["sshpass", "-e", "ssh", "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ControlMaster=auto", "-o", f"ControlPath={SSH_CTL}", "-o", "ControlPersist=15m",
            f"{E['SSH_USER']}@{IP[node]}"]
    if sudo:
        full = base + [f"sudo -S -p '' bash -c {sh_quote(cmd)}"]
        inp = E["SSH_PASS"] + "\n"
    else:
        full, inp = base + [cmd], None
    env = dict(os.environ, SSHPASS=E["SSH_PASS"])
    return subprocess.run(full, input=inp, capture_output=True, text=True, timeout=timeout, env=env)


def sh_quote(s):
    return "'" + s.replace("'", "'\"'\"'") + "'"


# ---------------- objects ----------------
def deployment(arm, x):
    spec = {"terminationGracePeriodSeconds": 0,
            "tolerations": [{"key": k, "operator": "Exists", "effect": "NoExecute", "tolerationSeconds": 0}
                            for k in ("node.kubernetes.io/unreachable", "node.kubernetes.io/not-ready")],
            "affinity": {"nodeAffinity": {"preferredDuringSchedulingIgnoredDuringExecution": [
                {"weight": 100, "preference": {"matchExpressions": [
                    {"key": "kubernetes.io/hostname", "operator": "In", "values": [x]}]}}]}},
            "containers": [{"name": "main", "image": IMAGE, "imagePullPolicy": "IfNotPresent",
                            "command": ["sh", "-c", "sleep infinity"],
                            "resources": {"requests": {"cpu": "100m", "memory": "64Mi"}}}]}
    if arm == "dratsn":
        spec["containers"][0]["resources"]["claims"] = [{"name": "tsn"}]
        spec["resourceClaims"] = [{"name": "tsn", "resourceClaimTemplateName": TMPL}]
    else:
        spec["nodeSelector"] = {"tsn.dra.net/capable": "true"}
    lab = {"app": "e3-failover", "arm": arm}
    return {"apiVersion": "apps/v1", "kind": "Deployment",
            "metadata": {"name": f"e3-{arm}", "namespace": NS, "labels": lab},
            "spec": {"replicas": 1, "strategy": {"type": "Recreate"},
                     "selector": {"matchLabels": lab},
                     "template": {"metadata": {"labels": lab}, "spec": spec}}}


def apply_deploy(arm, x):
    body = deployment(arm, x)
    try:
        apps.read_namespaced_deployment(body["metadata"]["name"], NS)
        apps.replace_namespaced_deployment(body["metadata"]["name"], NS, body)
    except client.exceptions.ApiException as e:
        if e.status != 404:
            raise
        apps.create_namespaced_deployment(NS, body)


def arm_pods(arm):
    return v1.list_namespaced_pod(NS, label_selector=f"app=e3-failover,arm={arm}").items


def pod_ready(p):
    return p.status.phase == "Running" and any(
        c.type == "Ready" and c.status == "True" for c in (p.status.conditions or []))


def settled_on(x):
    for arm in ("dratsn", "label"):
        ps = arm_pods(arm)
        if len(ps) != 1 or ps[0].metadata.deletion_timestamp or ps[0].spec.node_name != x or not pod_ready(ps[0]):
            return False
    return True


def filler_name(n):
    return f"e3-filler-{n}"


def set_filler(node):
    have = {p.spec.node_name: p.metadata.name for p in
            v1.list_namespaced_pod(NS, label_selector="app=e3-filler").items}
    for n, name in have.items():
        if n != node:
            v1.delete_namespaced_pod(name, NS, grace_period_seconds=0)
    if node not in have:
        v1.create_namespaced_pod(NS, {
            "apiVersion": "v1", "kind": "Pod",
            "metadata": {"name": filler_name(node), "namespace": NS, "labels": {"app": "e3-filler"}},
            "spec": {"nodeName": node, "restartPolicy": "Never", "terminationGracePeriodSeconds": 0,
                     "containers": [{"name": "fill", "image": IMAGE, "imagePullPolicy": "IfNotPresent",
                                     "command": ["sh", "-c", "sleep infinity"],
                                     "resources": {"requests": {"cpu": FILLER_CPU, "memory": FILLER_MEM}}}]}})
    end = time.time() + 120
    while time.time() < end:
        ps = v1.list_namespaced_pod(NS, label_selector="app=e3-filler").items
        if len(ps) == 1 and ps[0].spec.node_name == node and not ps[0].metadata.deletion_timestamp:
            return True
        time.sleep(0.5)
    return False


def node_ready(n):
    nd = v1.read_node(n)
    return any(c.type == "Ready" and c.status == "True" for c in nd.status.conditions or [])


def device_count(n):
    sl = co.list_cluster_custom_object("resource.k8s.io", "v1", "resourceslices")["items"]
    return sum(len(s["spec"].get("devices") or []) for s in sl if s["spec"].get("pool", {}).get("name") == n)


FLOW_WAIT = int(E.get("FLOW_WAIT", "180"))


def x_flows(node):
    """Number of tx_flows entries on node, or "" if it cannot be read."""
    try:
        rr = ssh(node, "bpftool map dump pinned /sys/fs/bpf/tsn/tx_flows -j", sudo=True)
        return len(json.loads(rr.stdout))
    except Exception:
        return ""


def claimed_pods_on(node):
    """Pods on node that hold a ResourceClaim: each owns one TX entry (E3 claims one TX stream)."""
    return sum(1 for po in v1.list_pod_for_all_namespaces(field_selector=f"spec.nodeName={node}").items
               if po.spec.resource_claims and not po.metadata.deletion_timestamp)


def wait(pred, timeout, step=0.5):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if pred():
                return True
        except Exception:
            pass
        time.sleep(step)
    return False


def stream_dst(pod):
    """Device (= TSNStream name) allocated to this dratsn pod's claim."""
    for c in co.list_namespaced_custom_object("resource.k8s.io", "v1", NS, "resourceclaims")["items"]:
        refs = (c.get("status") or {}).get("reservedFor") or []
        if any(r.get("name") == pod.metadata.name for r in refs):
            return c["status"]["allocation"]["devices"]["results"][0]["device"]
    return None


def tsnstream_dst(dev):
    out = subprocess.run(["kubectl", "get", "tsnstreams", "-A", "-o",
                          "jsonpath={range .items[*]}{.metadata.name} {.spec.dst.ip}{\"\\n\"}{end}"],
                         capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] == dev:
            return parts[1]
    return None


def tag_check(pod, node):
    dev = stream_dst(pod)
    dst = tsnstream_dst(dev) if dev else None
    if not dst:
        return "no-dst", dev or "", 0, 0
    cap = {}

    def capture():
        r = ssh(node, f"timeout 8 tcpdump -i {IFACE} -Q out -nn -e -l "
                      f"'(udp dst port 4840 and dst host {dst}) or (vlan and udp dst port 4840 and dst host {dst})' 2>/dev/null",
                sudo=True, timeout=30)
        cap["out"] = r.stdout
    th = threading.Thread(target=capture); th.start()
    time.sleep(2.0)
    subprocess.run(["kubectl", "exec", "-n", NS, pod.metadata.name, "--", "bash", "-c",
                    f"for i in $(seq 1 {TAG_FRAMES}); do printf 'E3-%04d' $i > /dev/udp/{dst}/4840; sleep 0.01; done"],
                   capture_output=True, timeout=30)
    th.join()
    lines = [l for l in cap.get("out", "").splitlines() if f"> {dst}.4840" in l]
    tagged = sum(1 for l in lines if f"vlan {VLAN}, p {PCP}" in l)
    ok = "yes" if tagged == len(lines) == TAG_FRAMES else "no"
    return ok, dev, tagged, len(lines)


# ---------------- one trial ----------------
def trial(i, wr, f):
    x = STOP_NODES[(i - 1) % 2]
    s = (STREAM - {x}).pop()
    p = [s, W3][((i - 1) // 2) % 2]
    fill = W3 if p == s else s
    # preconditions
    for n in (W1, W2, W3):
        if not wait(lambda n=n: node_ready(n), 300):
            raise RuntimeError(f"{n} not Ready before trial {i}")
    for n in STREAM:
        if not wait(lambda n=n: device_count(n) >= 4, 180):
            raise RuntimeError(f"devices on {n} not published before trial {i}")
    if not set_filler(fill):
        raise RuntimeError("filler not placed")
    for arm in ("dratsn", "label"):
        apply_deploy(arm, x)
    if not wait(lambda: settled_on(x), 240):
        raise RuntimeError(f"pods did not settle on {x} before trial {i}")
    time.sleep(2)
    old = {arm: arm_pods(arm)[0].metadata.name for arm in ("dratsn", "label")}
    flows_before = x_flows(x)  # includes the dratsn pod's entry on X

    T = {arm: {} for arm in old}
    T_node = {}
    lk = threading.Lock()
    stop_ev = threading.Event()
    rv_n = v1.list_node().metadata.resource_version
    rv_p = v1.list_namespaced_pod(NS, label_selector="app=e3-failover").metadata.resource_version

    def watch_nodes():
        w = watch.Watch()
        while not stop_ev.is_set():
            try:
                for ev in w.stream(v1.list_node, resource_version=rv_n, timeout_seconds=5,
                                   field_selector=f"metadata.name={x}"):
                    nd = ev["object"]
                    rd = [c for c in nd.status.conditions or [] if c.type == "Ready"]
                    if rd and rd[0].status != "True" and "nr" not in T_node and "t0" in T_node:
                        with lk:
                            T_node["nr"] = time.monotonic()
                    if stop_ev.is_set():
                        w.stop(); break
            except Exception:
                time.sleep(0.2)

    def watch_pods():
        w = watch.Watch()
        while not stop_ev.is_set():
            try:
                for ev in w.stream(v1.list_namespaced_pod, NS, label_selector="app=e3-failover",
                                   resource_version=rv_p, timeout_seconds=5):
                    po = ev["object"]; arm = po.metadata.labels.get("arm"); now = time.monotonic()
                    if arm not in T or "t0" not in T_node:
                        continue
                    r = T[arm]
                    with lk:
                        if po.metadata.name == old[arm]:
                            if po.metadata.deletion_timestamp:
                                r.setdefault("ev", now)
                        else:
                            r.setdefault("cr", now)
                            if po.spec.node_name:
                                r.setdefault("sc", now); r["node"] = po.spec.node_name; r["pod"] = po.metadata.name
                            if pod_ready(po):
                                r.setdefault("ru", now)
                    if stop_ev.is_set():
                        w.stop(); break
            except Exception:
                time.sleep(0.2)

    ths = [threading.Thread(target=watch_nodes, daemon=True), threading.Thread(target=watch_pods, daemon=True)]
    for t in ths:
        t.start()
    time.sleep(1)
    T_node["t0"] = time.monotonic()
    t_fault_wall = time.time()
    r = ssh(x, "systemctl stop kubelet containerd", sudo=True)
    stop_rc = r.returncode
    done = wait(lambda: all("ru" in T[a] for a in T), TIMEOUT_MOVE, step=0.2)
    stop_ev.set()

    # tagging check on the dratsn replacement (in parallel with recovery of X)
    tag = ("NA", "", 0, 0)
    rec = {}

    def recover():
        ssh(x, "systemctl start containerd kubelet", sudo=True)
        a = wait(lambda: node_ready(x), 300)
        # No dratsn daemon restart any more (F-E3-1 fixed in ab271b9: the NRI plugin
        # reconnects by itself). Wait for the old pods to go, the devices to be
        # republished, and the old dratsn pod's tx_flows entry on X to be removed
        # (claim unprepare, ~60 s after kubelet start), then record the count.
        b = wait(lambda: all(po.metadata.name not in old.values()
                             for po in v1.list_namespaced_pod(NS, label_selector="app=e3-failover").items), 300)
        c = wait(lambda: device_count(x) >= 4, 300)
        rec["ok"] = a and b and c
        rec["expect"] = claimed_pods_on(x)
        wait(lambda: x_flows(x) == rec["expect"], FLOW_WAIT, step=2)
        rec["flows"] = x_flows(x)
        rec["t"] = time.monotonic() - T_node["t0"]
    rt = threading.Thread(target=recover); rt.start()
    if "ru" in T["dratsn"]:
        po = v1.read_namespaced_pod(T["dratsn"]["pod"], NS)
        time.sleep(1.0)
        try:
            tag = tag_check(po, T["dratsn"]["node"])
        except Exception as e:  # recorded, not raised
            tag = (f"err:{type(e).__name__}", "", 0, 0)
    rt.join()

    t0 = T_node["t0"]
    ms = lambda v: "" if v is None else f"{(v - t0) * 1000:.0f}"
    for arm in ("dratsn", "label"):
        rr = T[arm]
        to = rr.get("node", "")
        wr.writerow([arm, i, x, to, "" if not to else ("yes" if to in STREAM else "no"),
                     (tag[0] if arm == "dratsn" else "NA"), f"{t_fault_wall:.3f}",
                     ms(T_node.get("nr")), ms(rr.get("sc")), ms(rr.get("ru")),
                     ms(rr.get("ev")), ms(rr.get("cr")), p, fill,
                     (tag[1] if arm == "dratsn" else ""), (f"{tag[2]}/{tag[3]}" if arm == "dratsn" else ""),
                     stop_rc, "yes" if rec.get("ok") else "no", f"{rec.get('t', 0):.1f}", rec.get("flows", ""), flows_before])
    f.flush()
    d, l = T["dratsn"], T["label"]
    print(f"  trial {i:3d} X={x} P={p}: dratsn->{d.get('node','-')} {ms(d.get('ru'))} ms tag={tag[0]} {tag[2]}/{tag[3]} | "
          f"label->{l.get('node','-')} {ms(l.get('ru'))} ms | notready {ms(T_node.get('nr'))} ms | "
          f"recovered={rec.get('ok')} {rec.get('t',0):.0f}s flows@X={rec.get('flows','')}" + ("" if done else " (TIMEOUT)"), flush=True)
    # Stop rule (user, 2026-12-14): any failed re-placement, failed tagging or
    # growth of X's tx_flows stops the run.
    problems = []
    if T["dratsn"].get("node") not in STREAM:
        problems.append(f"dratsn re-placed to {T['dratsn'].get('node', '-')}")
    if tag[0] != "yes":
        problems.append(f"tagging {tag[0]} {tag[2]}/{tag[3]}")
    fl = rec.get("flows", "")
    if not isinstance(fl, int) or fl > rec.get("expect", 0):
        problems.append(f"tx_flows on {x}: {fl} after recovery, expected {rec.get('expect')} "
                        f"(claimed pods on {x}; {flows_before} before the stop)")
    if problems:
        print(f"  trial {i}: STOP — " + "; ".join(problems), flush=True)
    return done and rec.get("ok") and not problems


def cleanup():
    for arm in ("dratsn", "label"):
        try:
            apps.delete_namespaced_deployment(f"e3-{arm}", NS)
        except client.exceptions.ApiException:
            pass
    for po in v1.list_namespaced_pod(NS, label_selector="app=e3-filler").items:
        v1.delete_namespaced_pod(po.metadata.name, NS, grace_period_seconds=0)


csv_path = os.path.join(out_dir, "failover.csv")
new = not os.path.exists(csv_path)
start = int(E.get("START_TRIAL", "1"))
with open(csv_path, "a", newline="") as f:
    wr = csv.writer(f)
    if new:
        wr.writerow(["arm", "trial", "from_node", "to_node", "to_has_stream", "tagged", "t_fault",
                     "t_notready", "t_scheduled", "t_running", "t_evicted", "t_created",
                     "preferred", "filler_node", "device", "tag_frames", "stop_rc", "recovered", "recover_s", "x_tx_flows_after", "x_tx_flows_before"])
    try:
        for i in range(start, start + trials):
            ok = trial(i, wr, f)
            if not ok:
                print(f"  trial {i}: move timeout or recovery failed — stopping", flush=True)
                break
    finally:
        if E.get("KEEP_E3", "0") != "1":
            cleanup()
