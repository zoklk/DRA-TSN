package nri

import (
	"errors"
	"io/fs"
	"net/netip"
	"os"

	"github.com/containerd/nri/pkg/api"
	"k8s.io/klog/v2"

	"tsn.dra.net/dratsn/pkg/checkpoint"
	"tsn.dra.net/dratsn/pkg/ebpf"
)

// sandboxRunning reports whether a sandbox the runtime lists still has its
// network: host-network pods (no netns) count as running; a pod netns path that
// no longer exists means the sandbox was stopped. Any other stat error is
// treated as running, so an unsure case never leads to deleting its entries.
func sandboxRunning(pod *api.PodSandbox) bool {
	ns := networkNamespace(pod)
	if ns == "" {
		return true
	}
	_, err := os.Stat(ns)
	return !errors.Is(err, fs.ErrNotExist)
}

// addExpected records the map keys a running pod's checkpoint record owns.
func addExpected(rec *checkpoint.PodRecord, tx map[ebpf.TXKey]bool, rx map[ebpf.RXKey]bool) {
	for _, cfg := range rec.Streams {
		switch cfg.Direction {
		case "TX":
			if k, err := ebpf.NewTXKey(rec.PodIP, cfg.DstIP, cfg.DstPort, udpProto); err == nil {
				tx[k] = true
			}
		case "RX":
			if k, err := ebpf.NewRXKey(cfg.TalkerIP, cfg.DstIP, cfg.DstPort, udpProto); err == nil {
				rx[k] = true
			}
		}
	}
}

type sweepAction int

const (
	sweepKeep   sweepAction = iota // owned by a running pod's checkpoint record
	sweepDelete                    // its pod IP belongs to no running sandbox
	sweepReport                    // pod IP is running but no record owns the entry: unsure, log only
)

// classify decides what the sweep does with one map entry whose pod-side IP is
// ownerIP (tx_flows: key src IP; rx_flows: value pod IP). ipsKnown is false when
// some running sandbox reported no IPv4: then no entry can be shown to be ownerless.
func classify(expected bool, ownerIP [4]byte, runningIPs map[[4]byte]bool, ipsKnown bool) sweepAction {
	switch {
	case expected:
		return sweepKeep
	case runningIPs[ownerIP] || !ipsKnown:
		return sweepReport
	default:
		return sweepDelete
	}
}

// sweep removes tx_flows / rx_flows entries and pinned veth links that no
// running pod owns. Called from Synchronize (driver start and every NRI
// reconnect) with the lock held.
func (p *Plugin) sweep(expTX map[ebpf.TXKey]bool, expRX map[ebpf.RXKey]bool, runningIPs map[[4]byte]bool, ipsKnown bool, live map[string]*api.PodSandbox) {
	ip := func(b [4]byte) string { return netip.AddrFrom4(b).String() }
	var del, rep int
	if keys, err := p.loader.TXKeys(); err != nil {
		klog.Errorf("sweep: read tx_flows: %v", err)
	} else {
		for _, k := range keys {
			switch classify(expTX[k], k.SrcIP, runningIPs, ipsKnown) {
			case sweepDelete:
				if err := p.loader.DelTX(k); err != nil {
					klog.Errorf("sweep: delete tx_flows src %s dst %s: %v", ip(k.SrcIP), ip(k.DstIP), err)
					continue
				}
				del++
				klog.Infof("sweep: removed stale tx_flows entry src %s dst %s (no running pod has this IP)", ip(k.SrcIP), ip(k.DstIP))
			case sweepReport:
				rep++
				klog.Warningf("sweep: tx_flows entry src %s dst %s: pod IP is running (or unknown) but no checkpoint stream owns it; left in place", ip(k.SrcIP), ip(k.DstIP))
			}
		}
	}
	if keys, vals, err := p.loader.RXEntries(); err != nil {
		klog.Errorf("sweep: read rx_flows: %v", err)
	} else {
		for i, k := range keys {
			switch classify(expRX[k], vals[i].PodIP, runningIPs, ipsKnown) {
			case sweepDelete:
				if err := p.loader.DelRX(k); err != nil {
					klog.Errorf("sweep: delete rx_flows talker %s -> pod %s: %v", ip(k.SrcIP), ip(vals[i].PodIP), err)
					continue
				}
				del++
				klog.Infof("sweep: removed stale rx_flows entry talker %s -> pod %s (no running pod has this IP)", ip(k.SrcIP), ip(vals[i].PodIP))
			case sweepReport:
				rep++
				klog.Warningf("sweep: rx_flows entry talker %s -> pod %s: pod IP is running (or unknown) but no checkpoint stream owns it; left in place", ip(k.SrcIP), ip(vals[i].PodIP))
			}
		}
	}
	// Pinned links are keyed by pod UID: a pin whose pod is not running is stale.
	if tcx, veth, err := p.loader.PinnedPodUIDs(); err != nil {
		klog.Errorf("sweep: list pinned links: %v", err)
	} else {
		for _, uid := range tcx {
			if live[uid] == nil {
				if err := p.loader.DetachVethTCX(uid); err == nil {
					del++
					klog.Infof("sweep: removed TX link pin of pod %s (not running)", uid)
				}
			}
		}
		for _, uid := range veth {
			if live[uid] == nil {
				if err := p.loader.DetachVethXDP(uid); err == nil {
					del++
					klog.Infof("sweep: removed RX dummy XDP pin of pod %s (not running)", uid)
				}
			}
		}
	}
	klog.Infof("sweep: %d stale entries/links removed, %d left in place for review", del, rep)
}
