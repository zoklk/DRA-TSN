// tinload attaches / detaches the E5 measurement-only probe (tin/tin_probe.o) on a
// host-side veth. Run as root on the TSN node.
//
//	tinload attach <tin_probe.o> <veth> <link_pin>   TCX HEAD ingress, tx_ts_in = pinned map
//	tinload detach <link_pin>                        removes the link (and the pin)
//
// The probe's tx_ts_in map is replaced by the measurement build's pinned
// /sys/fs/bpf/tsn/tx_ts_in, so tsn_tx and the probe write to the same map.
package main

import (
	"fmt"
	"net"
	"os"

	"github.com/cilium/ebpf"
	"github.com/cilium/ebpf/link"
)

const pinnedMap = "/sys/fs/bpf/tsn/tx_ts_in"

func attach(obj, ifName, pin string) error {
	iface, err := net.InterfaceByName(ifName)
	if err != nil {
		return err
	}
	spec, err := ebpf.LoadCollectionSpec(obj)
	if err != nil {
		return err
	}
	m, err := ebpf.LoadPinnedMap(pinnedMap, nil)
	if err != nil {
		return fmt.Errorf("%s (measurement build deployed?): %w", pinnedMap, err)
	}
	defer m.Close()
	coll, err := ebpf.NewCollectionWithOptions(spec, ebpf.CollectionOptions{
		MapReplacements: map[string]*ebpf.Map{"tx_ts_in": m},
	})
	if err != nil {
		return err
	}
	defer coll.Close()
	l, err := link.AttachTCX(link.TCXOptions{
		Interface: iface.Index,
		Program:   coll.Programs["e5_tin"],
		Attach:    ebpf.AttachTCXIngress,
		Anchor:    link.Head(),
	})
	if err != nil {
		return err
	}
	defer l.Close()
	return l.Pin(pin)
}

func detach(pin string) error {
	l, err := link.LoadPinnedLink(pin, nil)
	if err != nil {
		return err
	}
	defer l.Close()
	return l.Unpin()
}

func main() {
	var err error
	switch {
	case len(os.Args) == 5 && os.Args[1] == "attach":
		err = attach(os.Args[2], os.Args[3], os.Args[4])
	case len(os.Args) == 3 && os.Args[1] == "detach":
		err = detach(os.Args[2])
	default:
		err = fmt.Errorf("usage: tinload attach <obj> <veth> <link_pin> | detach <link_pin>")
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "tinload:", err)
		os.Exit(1)
	}
}
