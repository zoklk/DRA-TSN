#!/usr/bin/env python3
"""Run as root on the TSN node. Low-rate cross-check of software vs hardware
transmit timestamps on the TSN NIC (E5, paper/procedures.md).

Sends COUNT UDP frames (payload magic|seq|t0, same layout as mock_vplc) from a
host socket bound to IFACE at RATE Hz and asks the kernel for:
  SOF_TIMESTAMPING_TX_SOFTWARE  -> driver stamp (igb: skb_tx_timestamp, CLOCK_REALTIME)
  SOF_TIMESTAMPING_TX_HARDWARE  -> NIC stamp (I210 PHC; PHC is steered to
                                   CLOCK_REALTIME by phc2sys during the check)
The same frames are captured by tcpdump on IFACE egress (packet tap stamp,
CLOCK_REALTIME) by the caller and joined on seq.
Requires HW TX timestamping enabled on IFACE (hwstamp_ctl -t 1) by the caller.

usage: hwcheck.py IFACE DST_IP DST_PORT COUNT RATE > rows.csv
rows: seq,t_user_ns,t_sw_ns,t_hw_ns
"""
import socket, struct, sys, time

iface, dst, dport, count, rate = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), float(sys.argv[5])
SO_TIMESTAMPING = 37
SCM_TIMESTAMPING = SO_TIMESTAMPING
F_TX_HW, F_TX_SW, F_SW, F_RAW_HW, F_OPT_ID, F_OPT_TSONLY = 1 << 0, 1 << 1, 1 << 4, 1 << 6, 1 << 7, 1 << 11
MSG_ERRQUEUE = 0x2000
IP_RECVERR = 11
MAGIC = 0x54534E31

s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, iface.encode())
s.setsockopt(socket.SOL_SOCKET, SO_TIMESTAMPING,
             F_TX_HW | F_TX_SW | F_SW | F_RAW_HW | F_OPT_ID | F_OPT_TSONLY | (1 << 14))  # OPT_TX_SWHW: keep SW stamp too
s.setsockopt(socket.IPPROTO_IP, IP_RECVERR, 1)

sw, hw, tu = {}, {}, {}


def drain(timeout):
    """Read every queued error-queue message (timestamps, ICMP errors) until
    the queue is empty and `timeout` seconds have passed."""
    end = time.time() + timeout
    while True:
        try:
            _, anc, _, _ = s.recvmsg(64, 1024, MSG_ERRQUEUE | socket.MSG_DONTWAIT)
        except (BlockingIOError, InterruptedError):
            if time.time() >= end:
                return
            time.sleep(0.0002)
            continue
        ts = eid = None
        for lvl, typ, data in anc:
            if lvl == socket.SOL_SOCKET and typ == SCM_TIMESTAMPING:
                ts = [struct.unpack_from("qq", data, 16 * i) for i in range(3)]
            elif lvl == socket.IPPROTO_IP and typ == IP_RECVERR:
                e = struct.unpack_from("IBBBBII", data)
                if e[1] == 4:          # SO_EE_ORIGIN_TIMESTAMPING
                    eid = e[6]
        if ts is None or eid is None:
            continue
        a = ts[0][0] * 10**9 + ts[0][1]
        c = ts[2][0] * 10**9 + ts[2][1]
        if a:
            sw[eid] = a
        if c:
            hw[eid] = c


period = 1.0 / rate
start = time.time()
for i in range(count):
    while time.time() < start + i * period:
        drain(0.0005)
    t0 = time.clock_gettime_ns(time.CLOCK_REALTIME)
    for _ in range(5):  # a pending ICMP port-unreachable surfaces as ECONNREFUSED; resend
        try:
            s.sendto(struct.pack(">IIQ", MAGIC, i, t0), (dst, dport))
            break
        except ConnectionRefusedError:
            continue
    tu[i] = t0
    drain(0.0)
drain(2.0)
print("seq,t_user_ns,t_sw_ns,t_hw_ns")
for i in range(count):
    print(f"{i},{tu[i]},{sw.get(i, '')},{hw.get(i, '')}")
print(f"hwcheck: sent {count}, sw {len(sw)}, hw {len(hw)}", file=sys.stderr)
