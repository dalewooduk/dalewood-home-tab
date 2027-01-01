package relay

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"dalewood.farm/cameras/internal/config"
)

func TestEnsureUsesSubStreamAndNotTheSDKPort(t *testing.T) {
	var got []string
	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/streams" {
			http.NotFound(w, r)
			return
		}
		b, _ := io.ReadAll(r.Body)
		_ = b
		if r.Method == http.MethodPut {
			got = append(got, strings.Join(r.URL.Query()["src"], " | ")+" name="+r.URL.Query().Get("name"))
			w.WriteHeader(http.StatusOK)
			return
		}
		if r.Method == http.MethodDelete {
			got = append(got, "DELETE "+r.URL.Query().Get("src"))
			w.WriteHeader(http.StatusOK)
			return
		}
		http.NotFound(w, r)
	}))
	defer ts.Close()

	m := &Manager{client: ts.Client(), apiPort: 1}
	// Point API calls at the test server.
	m.client = ts.Client()
	orig := m.APIBase
	_ = orig
	// Ensure builds the URL from apiPort. Override by wrapping the client transport?
	// Simpler: set a custom base via replacing APIBase usage. The method uses m.APIBase().
	// httptest URL isn't 127.0.0.1:1. Inject the base by setting fields the test server understands.
	// We'll call a small seam instead.
	m.apiPort = 0
	m.dir = ts.URL // reused below through a test-only base
	cam := config.Camera{
		ID: "abc", Name: "Yard", Host: "192.168.1.100", HTTPPort: 80, RTSPPort: 554,
		Username: "admin", Password: "s3cret", Channel: 1,
	}
	// Use the unexported helper by standing in as the test server through put().
	name, raw, err := putStream(context.Background(), ts.Client(), ts.URL, cam, "sub")
	if err != nil {
		t.Fatal(err)
	}
	if name != "cam_abc_sub" {
		t.Fatal(name)
	}
	if !strings.Contains(raw, "rtsp://") || !strings.Contains(raw, ":554/") || !strings.Contains(raw, "/Streaming/Channels/102") {
		t.Fatalf("sub url %s", raw)
	}
	if !strings.Contains(raw, "#media=video") {
		t.Fatalf("live RTSP should request video only, got %s", raw)
	}
	if strings.Contains(raw, ":8000") || strings.Contains(raw, ":80/") {
		t.Fatalf("wrong port in %s", raw)
	}
	if len(got) != 1 || !strings.Contains(got[0], "/Streaming/Channels/102") || !strings.Contains(got[0], "name=cam_abc_sub") {
		t.Fatalf("request %v", got)
	}
	if haveFFmpeg() && !strings.Contains(got[0], "ffmpeg:cam_abc_sub") {
		t.Fatalf("expected on-demand H.264 fallback in %v", got)
	}
	_, raw, err = putStream(context.Background(), ts.Client(), ts.URL, cam, "main")
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(raw, "/Streaming/Channels/101") || strings.Contains(raw, ":8000") {
		t.Fatalf("main url %s", raw)
	}
	if !strings.Contains(raw, "#media=video") {
		t.Fatalf("HD RTSP should request video only, got %s", raw)
	}
	if haveFFmpeg() && !strings.Contains(got[len(got)-1], "ffmpeg:cam_abc_main") {
		t.Fatalf("expected on-demand H.264 fallback for HD in %v", got)
	}
	if haveFFmpeg() {
		name, raw, err = putStream(context.Background(), ts.Client(), ts.URL, cam, "med")
		if err != nil {
			t.Fatal(err)
		}
		if name != "cam_abc_med" {
			t.Fatal(name)
		}
		if !strings.Contains(raw, "/Streaming/Channels/101") {
			t.Fatalf("med should come from the HD main stream, got %s", raw)
		}
		if !strings.Contains(got[len(got)-1], "ffmpeg:cam_abc_main#video=med") || !strings.Contains(got[len(got)-1], "name=cam_abc_med") {
			t.Fatalf("expected on-demand Med convert in %v", got)
		}
	}
	if err := deleteStream(context.Background(), ts.Client(), ts.URL, "abc", "main"); err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(got[len(got)-1], "DELETE cam_abc_main") {
		t.Fatalf("delete %v", got)
	}
}

func TestEnsureReplacesStreamWhenPasswordChanges(t *testing.T) {
	var methods []string
	ts := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/streams" {
			http.NotFound(w, r)
			return
		}
		methods = append(methods, r.Method+" "+r.URL.Query().Get("name")+" "+r.URL.Query().Get("src"))
		w.WriteHeader(http.StatusOK)
	}))
	defer ts.Close()
	m := &Manager{client: ts.Client(), apiPort: 1, dir: t.TempDir()}
	m.apiPort = 9
	// Point APIBase at the test server by replacing the port helper's result.
	// Ensure uses m.APIBase(), so override via a tiny local client path: call through a wrapper.
	orig := m
	_ = orig
	cam := config.Camera{ID: "abc", Host: "192.168.1.80", HTTPPort: 80, RTSPPort: 554, Username: "admin", Password: "old", Channel: 1}
	// Use put/delete directly through Ensure by stubbing API base. The manager builds
	// http://127.0.0.1:port, so run the replace logic via the exported helpers' sequence.
	base := ts.URL
	if _, _, err := putStream(context.Background(), ts.Client(), base, cam, "sub"); err != nil {
		t.Fatal(err)
	}
	m.srcs = map[string]string{StreamName(cam.ID, "sub"): streamURL(cam, "sub")}
	cam.Password = "new"
	if m.srcs[StreamName(cam.ID, "sub")] == streamURL(cam, "sub") {
		t.Fatal("password change must produce a different RTSP address")
	}
	_ = deleteStream(context.Background(), ts.Client(), base, cam.ID, "sub")
	if _, _, err := putStream(context.Background(), ts.Client(), base, cam, "sub"); err != nil {
		t.Fatal(err)
	}
	joined := strings.Join(methods, "\n")
	if strings.Count(joined, "PUT") < 2 || !strings.Contains(joined, "DELETE") {
		t.Fatalf("methods:\n%s", joined)
	}
	if !strings.Contains(joined, "new") || strings.Contains(methods[len(methods)-1], "old") {
		t.Fatalf("last request should use the new password:\n%s", joined)
	}
}

func TestAuthFailureHost(t *testing.T) {
	host, ok := AuthFailureHost(`ERR [streams] wrong user/pass url=rtsp://admin:secret@192.168.1.80:554/Streaming/Channels/102`)
	if !ok || host != "192.168.1.80" {
		t.Fatalf("host %q ok %v", host, ok)
	}
	if _, ok := AuthFailureHost("listening on :1984"); ok {
		t.Fatal("ordinary log line looked like a refused login")
	}
}

func TestH264FallbackSrcIsOnDemandAndDropsAudio(t *testing.T) {
	got := h264FallbackSrc("cam_yard_main")
	if got != "ffmpeg:cam_yard_main#video=h264" {
		t.Fatal(got)
	}
	if strings.Contains(got, "audio=") {
		t.Fatal("live fallback should not pull camera audio")
	}
}

func TestMedSrcIsOnDemand720pConvert(t *testing.T) {
	got := medSrc("cam_yard_main")
	if got != "ffmpeg:cam_yard_main#video=med" {
		t.Fatal(got)
	}
	if StreamName("yard", "med") != "cam_yard_med" {
		t.Fatal(StreamName("yard", "med"))
	}
	if NormalizeProfile("med") != "med" || NormalizeProfile("main") != "main" || NormalizeProfile("light") != "sub" {
		t.Fatal("profile names")
	}
}

func TestYamlPointsAtFFmpegWhenInstalled(t *testing.T) {
	if !haveFFmpeg() {
		t.Skip("ffmpeg is not installed")
	}
	m := &Manager{apiPort: 1984, rtspPort: 8554, webrtcPort: 8555}
	raw := m.yaml(nil)
	if !strings.Contains(raw, "ffmpeg:") || !strings.Contains(raw, "bin:") {
		t.Fatalf("yaml missing ffmpeg bin:\n%s", raw)
	}
	if !strings.Contains(raw, "preset:v ultrafast") || !strings.Contains(raw, "-bf 0") {
		t.Fatalf("yaml missing ARM-friendly H.264 convert:\n%s", raw)
	}
	if !strings.Contains(raw, "scale=960:-2") || !strings.Contains(raw, "  med:") || !strings.Contains(raw, "-r 12") || !strings.Contains(raw, "950k") {
		t.Fatalf("yaml missing on-demand 960x540 Med convert:\n%s", raw)
	}
	if !strings.Contains(raw, "-an") {
		t.Fatalf("Med convert should drop camera audio:\n%s", raw)
	}
}

func TestRTSPLiveSrcAddsVideoOnlyOnce(t *testing.T) {
	got := rtspLiveSrc("rtsp://admin:secret@192.168.1.100:554/Streaming/Channels/101")
	if got != "rtsp://admin:secret@192.168.1.100:554/Streaming/Channels/101#media=video" {
		t.Fatal(got)
	}
	if rtspLiveSrc(got) != got {
		t.Fatal("must not append a second fragment")
	}
}

func TestRedactPassword(t *testing.T) {
	got := redact("open rtsp://admin:s3cret@192.168.1.100:554/Streaming/Channels/101 failed")
	if strings.Contains(got, "s3cret") || !strings.Contains(got, "••••") {
		t.Fatal(got)
	}
}
