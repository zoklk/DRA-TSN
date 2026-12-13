package nri

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/containerd/nri/pkg/api"
)

func TestClassify(t *testing.T) {
	a, b := [4]byte{10, 244, 2, 5}, [4]byte{10, 244, 2, 6}
	running := map[[4]byte]bool{b: true}
	cases := []struct {
		name     string
		expected bool
		ip       [4]byte
		ipsKnown bool
		want     sweepAction
	}{
		{"owned by a running record", true, b, true, sweepKeep},
		{"owned even if IP not listed", true, a, true, sweepKeep},
		{"IP of no running sandbox", false, a, true, sweepDelete},
		{"IP of a running sandbox, no record", false, b, true, sweepReport},
		{"some running IP unknown", false, a, false, sweepReport},
	}
	for _, c := range cases {
		if got := classify(c.expected, c.ip, running, c.ipsKnown); got != c.want {
			t.Errorf("%s: got %d, want %d", c.name, got, c.want)
		}
	}
}

func podWithNetns(path string) *api.PodSandbox {
	return &api.PodSandbox{Linux: &api.LinuxPodSandbox{
		Namespaces: []*api.LinuxNamespace{{Type: "network", Path: path}},
	}}
}

func TestSandboxRunning(t *testing.T) {
	ns := filepath.Join(t.TempDir(), "cni-test")
	if err := os.WriteFile(ns, nil, 0o600); err != nil {
		t.Fatal(err)
	}
	if !sandboxRunning(podWithNetns(ns)) {
		t.Error("existing netns: want running")
	}
	if sandboxRunning(podWithNetns(ns + "-gone")) {
		t.Error("missing netns: want stopped")
	}
	if !sandboxRunning(&api.PodSandbox{}) {
		t.Error("host network (no netns): want running")
	}
}
