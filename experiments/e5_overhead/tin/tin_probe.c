// E5 re-run (paper5): measurement-only program, not part of DRA-TSN.
// Attached by the experiment script at the TCX HEAD of the host-side veth ingress
// of the claimless pod (vplc-baseline), i.e. the same hook and position where
// tsn_tx runs for a claimed pod. It stamps t_in for probe frames into the pinned
// tx_ts_in map of the measurement build (map replaced at load time) and always
// returns TCX_NEXT, so the frame continues to cilium unchanged.
// Build: make -C experiments/e5_overhead/tin
#include "headers/vmlinux.h"
#include <bpf/bpf_helpers.h>
#include <bpf/bpf_endian.h>
#include "tsn_common.h"

char _license[] SEC("license") = "GPL";

struct {
	__uint(type, BPF_MAP_TYPE_ARRAY);
	__type(key, __u32);
	__type(value, __u64);
	__uint(max_entries, TS_MAX_SAMPLES);
} tx_ts_in SEC(".maps");

SEC("tcx/ingress")
int e5_tin(struct __sk_buff *skb)
{
	__u64 t_in = bpf_ktime_get_tai_ns(); // on entry, as in tsn_tx (-DTSN_TS_IN)
	void *data = (void *)(long)skb->data;
	void *data_end = (void *)(long)skb->data_end;

	struct ethhdr *eth = data;
	if ((void *)(eth + 1) > data_end || eth->h_proto != bpf_htons(ETH_P_IP))
		return TCX_NEXT;
	struct iphdr *iph = (void *)(eth + 1);
	if ((void *)(iph + 1) > data_end || iph->protocol != IPPROTO_UDP)
		return TCX_NEXT;
	__u32 ihl = iph->ihl * 4;
	if (ihl < sizeof(struct iphdr))
		return TCX_NEXT;
	struct udphdr *udph = (void *)iph + ihl;
	if ((void *)(udph + 1) > data_end)
		return TCX_NEXT;

	__u32 seq;
	if (ts_probe_seq((void *)(udph + 1), data_end, &seq)) {
		__u64 *tin = bpf_map_lookup_elem(&tx_ts_in, &seq);
		if (tin)
			*tin = t_in;
	}
	return TCX_NEXT;
}
