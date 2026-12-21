# Measurement-only probe for the claimless pod's veth (E5 paper5).
tin_probe.o: tin_probe.c ../../../bpf/tsn_common.h
	clang -O2 -g -target bpf -I../../../bpf -c $< -o $@
