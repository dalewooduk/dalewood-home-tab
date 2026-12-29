package server

import (
	"net/http/httptest"
	"testing"
	"time"

	"dalewood.farm/cameras/internal/config"
	"dalewood.farm/cameras/internal/mock"
)

func TestPTZHoldLimitIsSixSeconds(t *testing.T) {
	if ptzHoldLimit != 6*time.Second {
		t.Fatalf("ptzHoldLimit = %s, want 6s", ptzHoldLimit)
	}
}

func TestPTZStopsImmediatelyOnRelease(t *testing.T) {
	ts, yard, id := startPTZFarm(t)
	postJSON(t, ts.URL+"/api/cameras/"+id+"/ptz", map[string]any{"pan": 0, "tilt": 40, "zoom": 0})
	pan, tilt, zoom := yard.Move()
	if pan != 0 || tilt != 40 || zoom != 0 {
		t.Fatalf("move = %d,%d,%d", pan, tilt, zoom)
	}
	postJSON(t, ts.URL+"/api/cameras/"+id+"/ptz", map[string]any{"pan": 0, "tilt": 0, "zoom": 0})
	pan, tilt, zoom = yard.Move()
	if pan != 0 || tilt != 0 || zoom != 0 {
		t.Fatalf("release did not stop: %d,%d,%d", pan, tilt, zoom)
	}
}

func TestPTZHoldContinuesPastTwoSecondsAndStopsAtSix(t *testing.T) {
	ts, yard, id := startPTZFarm(t)
	postJSON(t, ts.URL+"/api/cameras/"+id+"/ptz", map[string]any{"pan": 35, "tilt": 0, "zoom": 0})

	time.Sleep(3 * time.Second)
	pan, tilt, zoom := yard.Move()
	if pan != 35 || tilt != 0 || zoom != 0 {
		t.Fatalf("stopped too soon at 3s: %d,%d,%d", pan, tilt, zoom)
	}

	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		pan, tilt, zoom = yard.Move()
		if pan == 0 && tilt == 0 && zoom == 0 {
			return
		}
		time.Sleep(100 * time.Millisecond)
	}
	t.Fatalf("still moving after the 6s safety stop: %d,%d,%d", pan, tilt, zoom)
}

func TestPTZKeepaliveDoesNotOutliveSixSeconds(t *testing.T) {
	ts, yard, id := startPTZFarm(t)
	stop := time.Now().Add(7 * time.Second)
	for time.Now().Before(stop) {
		postJSON(t, ts.URL+"/api/cameras/"+id+"/ptz", map[string]any{"pan": 0, "tilt": -30, "zoom": 0})
		pan, tilt, zoom := yard.Move()
		elapsed := 7*time.Second - time.Until(stop)
		if elapsed < 5500*time.Millisecond && (pan != 0 || tilt != -30 || zoom != 0) {
			t.Fatalf("keepalive stopped early at %s: %d,%d,%d", elapsed, pan, tilt, zoom)
		}
		if elapsed > 6500*time.Millisecond && pan == 0 && tilt == 0 && zoom == 0 {
			return
		}
		time.Sleep(400 * time.Millisecond)
	}
	pan, tilt, zoom := yard.Move()
	if pan != 0 || tilt != 0 || zoom != 0 {
		t.Fatalf("keepalive ran past 6s: %d,%d,%d", pan, tilt, zoom)
	}
}

func startPTZFarm(t *testing.T) (*httptest.Server, *mock.Camera, string) {
	t.Helper()
	farm := mock.Demo()
	if err := farm.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(farm.Close)
	yard := farm.ByName("Yard Dome")
	store, err := config.Open(t.TempDir() + "/config.json")
	if err != nil {
		t.Fatal(err)
	}
	s := New(store, nil, farm, true, "127.0.0.1:8787")
	t.Cleanup(s.Close)
	ts := httptest.NewServer(s.Handler())
	t.Cleanup(ts.Close)
	created := postJSON(t, ts.URL+"/api/cameras", map[string]any{
		"name": "Yard Dome", "host": yard.Host(), "httpPort": yard.Port(), "rtspPort": 554,
		"username": "admin", "password": "farm-demo", "channel": 1,
	})
	id, _ := created["id"].(string)
	if id == "" {
		t.Fatal(created)
	}
	return ts, yard, id
}
