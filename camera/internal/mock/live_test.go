package mock_test

import (
	"context"
	"testing"
	"time"

	"dalewood.farm/cameras/internal/discovery"
	"dalewood.farm/cameras/internal/mock"
)

func TestDiscoverDS2DE4A225(t *testing.T) {
	farm := mock.Demo()
	if err := farm.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(farm.Close)

	seen := farm.Devices()
	if len(seen) != 4 {
		t.Fatalf("devices %d", len(seen))
	}
	if seen[0].Model != "DS-2DE4A225IW-DE" || seen[0].HTTPPort == 8000 || seen[0].SDKPort != 8000 {
		t.Fatalf("%+v", seen[0])
	}

	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	devs, err := discovery.Discover(ctx, discovery.Options{
		Timeout:    700 * time.Millisecond,
		ExtraSADP:  []string{farm.SADPAddr()},
		ExtraONVIF: []string{farm.ONVIFAddr()},
	})
	if err != nil {
		t.Fatal(err)
	}
	var yard *discovery.Device
	for i := range devs {
		if devs[i].Serial == "DS-2DE4A2252024YW01" {
			yard = &devs[i]
			break
		}
	}
	if yard == nil {
		t.Fatalf("probe did not find the DS-2DE4A225IW-DE: %+v", devs)
	}
	if yard.Model != "DS-2DE4A225IW-DE" || yard.HTTPPort == 8000 || yard.SDKPort != 8000 {
		t.Fatalf("%+v", yard)
	}
}
