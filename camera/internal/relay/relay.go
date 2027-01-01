// Package relay starts go2rtc and points it at each camera's RTSP stream.
// The browser never speaks RTSP. It uses WebRTC or MSE through this helper.
package relay

import (
	"archive/zip"
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"

	"dalewood.farm/cameras/internal/config"
	"dalewood.farm/cameras/internal/isapi"
)

const version = "1.10.0"

type asset struct {
	name string
	sum  string
	zip  bool
}

// Pinned go2rtc 1.10.0 builds. Checksums are the files from that GitHub release.
func go2rtcAsset() (asset, error) {
	switch runtime.GOOS + "/" + runtime.GOARCH {
	case "linux/amd64":
		return asset{name: "go2rtc_linux_amd64", sum: "4446615151954aa0dd107f69f93cbc643058d891c685c02ac93c385c67c5b922"}, nil
	case "windows/amd64":
		return asset{name: "go2rtc_win64.zip", sum: "59a5db8a77f6c364ec0ff604d42d3bc39455d7bdde344569753d62750bd20a8b", zip: true}, nil
	case "linux/arm64":
		return asset{name: "go2rtc_linux_arm64"}, nil
	case "darwin/amd64", "darwin/arm64":
		return asset{}, fmt.Errorf("on a Mac, download go2rtc %s (%s) from https://github.com/AlexxIT/go2rtc/releases/tag/v%s , unzip it, and save the program as data/bin/go2rtc", version, runtime.GOARCH, version)
	case "windows/arm64":
		return asset{name: "go2rtc_win_arm64.zip", zip: true}, nil
	default:
		return asset{}, fmt.Errorf("no go2rtc build for %s/%s", runtime.GOOS, runtime.GOARCH)
	}
}

// Sim is a labelled test pattern published over RTSP by go2rtc itself.
type Sim struct {
	Name  string
	Lavfi string
}

// Manager owns the go2rtc process.
type Manager struct {
	dir        string
	bin        string
	apiPort    int
	rtspPort   int
	webrtcPort int
	cmd        *exec.Cmd
	done       chan struct{}
	client     *http.Client
	srcMu      sync.Mutex
	srcs       map[string]string
	rtspPublic bool
}

// PublishRTSP lets other devices on the Wi-Fi open the demo pictures.
// Real camera streams stay on the cameras; this is only for the simulator.
func (m *Manager) PublishRTSP() {
	if m != nil {
		m.rtspPublic = true
	}
}

// New prepares a manager. Call Start before use.
func New(dataDir string) *Manager {
	return &Manager{
		dir:        dataDir,
		apiPort:    1984,
		rtspPort:   8554,
		webrtcPort: 8555,
		client:     &http.Client{Timeout: 20 * time.Second},
	}
}

// APIBase is the local go2rtc HTTP origin, for example http://127.0.0.1:1984.
func (m *Manager) APIBase() string {
	return fmt.Sprintf("http://127.0.0.1:%d", m.apiPort)
}

// RTSPPort is the port simulated cameras are pulled from. Real cameras use their own RTSP port.
func (m *Manager) RTSPPort() int { return m.rtspPort }

// WebRTCPort is the UDP/TCP port a phone uses for the low-latency picture.
func (m *Manager) WebRTCPort() int { return m.webrtcPort }

// NormalizeProfile maps a requested picture size onto a go2rtc profile.
// Light is the camera sub stream, HD is the main stream, and Med is an
// on-demand 960×540 H.264 convert of that main stream.
func NormalizeProfile(profile string) string {
	switch profile {
	case "main", "med":
		return profile
	default:
		return "sub"
	}
}

// StreamName is the go2rtc name for one camera profile.
func StreamName(id, profile string) string {
	return "cam_" + id + "_" + NormalizeProfile(profile)
}

// Start downloads go2rtc if needed, writes its config, and launches it.
func (m *Manager) Start(sims []Sim) error {
	bin, err := m.ensureBin()
	if err != nil {
		return err
	}
	m.bin = bin
	if err := m.pickPorts(); err != nil {
		return err
	}
	cfgPath := filepath.Join(m.dir, "go2rtc.yaml")
	if err := os.WriteFile(cfgPath, []byte(m.yaml(sims)), 0o644); err != nil {
		return err
	}
	logPath := filepath.Join(m.dir, "go2rtc.log")
	lf, err := os.OpenFile(logPath, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644)
	if err != nil {
		return err
	}
	cmd := exec.Command(bin, "-config", cfgPath)
	cmd.Stdout = lf
	cmd.Stderr = lf
	configureCmd(cmd)
	if err := cmd.Start(); err != nil {
		lf.Close()
		return fmt.Errorf("could not start the video helper: %w", err)
	}
	m.cmd = cmd
	m.done = make(chan struct{})
	go func() {
		_ = cmd.Wait()
		lf.Close()
		close(m.done)
	}()
	deadline := time.Now().Add(8 * time.Second)
	for time.Now().Before(deadline) {
		if m.Healthy() {
			return nil
		}
		time.Sleep(150 * time.Millisecond)
	}
	return fmt.Errorf("the video helper did not start. See %s", logPath)
}

// Healthy reports whether go2rtc's API is answering.
func (m *Manager) Healthy() bool {
	ctx, cancel := context.WithTimeout(context.Background(), 700*time.Millisecond)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, m.APIBase()+"/api", nil)
	if err != nil {
		return false
	}
	res, err := http.DefaultClient.Do(req)
	if err != nil {
		return false
	}
	res.Body.Close()
	return res.StatusCode < 500
}

// Ensure registers a camera stream. profile is "main", "med" or "sub".
// Only the profile you ask for is pulled, so the grid can stay on the lighter sub stream.
// Med registers the HD main stream too, then converts it to 960×540 H.264 only while
// someone is watching. If the address or password changed, the old stream is
// removed first so go2rtc does not keep retrying the previous login.
func (m *Manager) Ensure(ctx context.Context, cam config.Camera, profile string) (string, error) {
	if m == nil || m.apiPort == 0 {
		return "", errors.New("video helper is not running")
	}
	profile = NormalizeProfile(profile)
	if profile == "med" {
		if _, err := m.Ensure(ctx, cam, "main"); err != nil {
			return "", err
		}
	}
	raw := streamURL(cam, profile)
	name := StreamName(cam.ID, profile)
	m.srcMu.Lock()
	prev := ""
	if m.srcs != nil {
		prev = m.srcs[name]
	}
	m.srcMu.Unlock()
	if prev == raw {
		return name, nil
	}
	if prev != "" {
		_ = deleteStream(ctx, m.http(), m.APIBase(), cam.ID, profile)
	}
	gotName, _, err := putStream(ctx, m.http(), m.APIBase(), cam, profile)
	if err != nil {
		return "", err
	}
	m.srcMu.Lock()
	if m.srcs == nil {
		m.srcs = map[string]string{}
	}
	m.srcs[name] = raw
	m.srcMu.Unlock()
	return gotName, nil
}

func haveFFmpeg() bool {
	_, err := exec.LookPath("ffmpeg")
	return err == nil
}

// h264FallbackSrc is the go2rtc ffmpeg producer that turns a live stream into
// H.264 when a browser cannot play the camera codec. Audio is left out: the
// dashboard live view is muted, and Hikvision G.711 tracks break MP4 playback
// on some Android browsers.
func h264FallbackSrc(name string) string {
	return "ffmpeg:" + name + "#video=h264"
}

// medSrc is the on-demand 960×540 H.264 convert of a camera's HD main stream.
// go2rtc starts ffmpeg only while a viewer is watching the Med picture.
func medSrc(mainName string) string {
	return "ffmpeg:" + mainName + "#video=med"
}

func streamURL(cam config.Camera, profile string) string {
	stream := 2
	custom := cam.RTSPSubPath
	if profile == "main" || profile == "med" {
		stream = 1
		custom = cam.RTSPMainPath
	}
	return rtspLiveSrc(isapi.RTSPURL(cam.Host, cam.Username, cam.Password, cam.RTSPPort, cam.Channel, stream, custom))
}

// rtspLiveSrc asks go2rtc for video only. Hikvision G.711 audio breaks MP4/MSE
// playback on some Android browsers, and the live view is muted anyway.
// go2rtc already pulls RTSP over TCP, which avoids HD packet loss on Wi-Fi.
func rtspLiveSrc(raw string) string {
	if raw == "" || strings.Contains(raw, "#") {
		return raw
	}
	return raw + "#media=video"
}

// Forget drops the remembered address so the next Ensure rebuilds the stream.
func (m *Manager) Forget(id string) {
	if m == nil {
		return
	}
	m.srcMu.Lock()
	defer m.srcMu.Unlock()
	delete(m.srcs, StreamName(id, "sub"))
	delete(m.srcs, StreamName(id, "med"))
	delete(m.srcs, StreamName(id, "main"))
}

// LogPath is the video helper's log, watched for refused logins.
func (m *Manager) LogPath() string {
	if m == nil {
		return ""
	}
	return filepath.Join(m.dir, "go2rtc.log")
}

// AuthFailureHost returns the camera IP from a go2rtc "wrong user/pass" log line.
func AuthFailureHost(line string) (string, bool) {
	if !strings.Contains(strings.ToLower(line), "wrong user/pass") {
		return "", false
	}
	ip := regexp.MustCompile(`\b(\d{1,3}(?:\.\d{1,3}){3})\b`).FindString(line)
	if ip == "" {
		return "", true
	}
	return ip, true
}

func putStream(ctx context.Context, client *http.Client, base string, cam config.Camera, profile string) (string, string, error) {
	profile = NormalizeProfile(profile)
	if profile == "med" {
		if !haveFFmpeg() {
			return "", "", fmt.Errorf("Med needs the video converter, and it is not installed")
		}
		if _, _, err := putStream(ctx, client, base, cam, "main"); err != nil {
			return "", "", err
		}
		raw := streamURL(cam, "main")
		name := StreamName(cam.ID, "med")
		q := url.Values{}
		q.Set("name", name)
		q.Add("src", medSrc(StreamName(cam.ID, "main")))
		req, err := http.NewRequestWithContext(ctx, http.MethodPut, strings.TrimRight(base, "/")+"/api/streams?"+q.Encode(), nil)
		if err != nil {
			return "", raw, err
		}
		res, err := client.Do(req)
		if err != nil {
			return "", raw, fmt.Errorf("video helper: %w", err)
		}
		defer res.Body.Close()
		b, _ := io.ReadAll(io.LimitReader(res.Body, 4000))
		if res.StatusCode >= 300 {
			return "", raw, fmt.Errorf("could not open the med stream (%s)", redact(string(b)))
		}
		return name, raw, nil
	}
	stream := 2
	custom := cam.RTSPSubPath
	if profile == "main" {
		stream = 1
		custom = cam.RTSPMainPath
	}
	raw := rtspLiveSrc(isapi.RTSPURL(cam.Host, cam.Username, cam.Password, cam.RTSPPort, cam.Channel, stream, custom))
	name := StreamName(cam.ID, profile)
	q := url.Values{}
	q.Set("name", name)
	q.Add("src", raw)
	// Keep the camera RTSP as the first source so H.264 is copied as-is.
	// When ffmpeg is installed, add an on-demand H.264 producer. go2rtc starts
	// that converter only if a watcher cannot play the camera codec (often
	// H.265 on the HD main stream). Idle streams do not run ffmpeg.
	if haveFFmpeg() {
		q.Add("src", h264FallbackSrc(name))
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPut, strings.TrimRight(base, "/")+"/api/streams?"+q.Encode(), nil)
	if err != nil {
		return "", raw, err
	}
	res, err := client.Do(req)
	if err != nil {
		return "", raw, fmt.Errorf("video helper: %w", err)
	}
	defer res.Body.Close()
	b, _ := io.ReadAll(io.LimitReader(res.Body, 4000))
	if res.StatusCode >= 300 {
		return "", raw, fmt.Errorf("could not open the %s stream (%s)", profile, redact(string(b)))
	}
	return name, raw, nil
}

func deleteStream(ctx context.Context, client *http.Client, base, id, profile string) error {
	name := StreamName(id, profile)
	q := url.Values{}
	q.Set("src", name)
	req, err := http.NewRequestWithContext(ctx, http.MethodDelete, strings.TrimRight(base, "/")+"/api/streams?"+q.Encode(), nil)
	if err != nil {
		return err
	}
	res, err := client.Do(req)
	if err != nil {
		return err
	}
	res.Body.Close()
	return nil
}

func (m *Manager) http() *http.Client {
	if m.client != nil {
		return m.client
	}
	return http.DefaultClient
}

// Release stops pulling a profile. Closing the main stream when you leave a camera
// keeps the wireless link to the barn from carrying a picture nobody is watching.
func (m *Manager) Release(ctx context.Context, id, profile string) error {
	if m == nil || m.apiPort == 0 {
		return nil
	}
	profile = NormalizeProfile(profile)
	m.srcMu.Lock()
	delete(m.srcs, StreamName(id, profile))
	m.srcMu.Unlock()
	name := StreamName(id, profile)
	q := url.Values{}
	q.Set("src", name)
	req, err := http.NewRequestWithContext(ctx, http.MethodDelete, m.APIBase()+"/api/streams?"+q.Encode(), nil)
	if err != nil {
		return err
	}
	res, err := m.http().Do(req)
	if err != nil {
		return err
	}
	res.Body.Close()
	return nil
}

// FrameJPEG asks go2rtc for the current picture of a stream that is already running.
func (m *Manager) FrameJPEG(ctx context.Context, name string) ([]byte, error) {
	q := url.Values{}
	q.Set("src", name)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, m.APIBase()+"/api/frame.jpeg?"+q.Encode(), nil)
	if err != nil {
		return nil, err
	}
	res, err := m.http().Do(req)
	if err != nil {
		return nil, err
	}
	defer res.Body.Close()
	b, _ := io.ReadAll(io.LimitReader(res.Body, 12<<20))
	if res.StatusCode >= 300 || len(b) < 3 || b[0] != 0xff || b[1] != 0xd8 {
		return nil, fmt.Errorf("no jpeg from the live picture")
	}
	return b, nil
}

// Record copies the live stream into dest until ctx is cancelled, or for at most a few minutes.
func (m *Manager) Record(ctx context.Context, name, dest string) error {
	q := url.Values{}
	q.Set("src", name)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, m.APIBase()+"/api/stream.mp4?"+q.Encode(), nil)
	if err != nil {
		return err
	}
	// No client timeout: a recording is supposed to stay open.
	res, err := http.DefaultClient.Do(req)
	if err != nil {
		if ctx.Err() != nil {
			return nil
		}
		return err
	}
	defer res.Body.Close()
	if res.StatusCode >= 300 {
		b, _ := io.ReadAll(io.LimitReader(res.Body, 500))
		return fmt.Errorf("recording failed: %s", redact(string(b)))
	}
	f, err := os.Create(dest)
	if err != nil {
		return err
	}
	defer f.Close()
	_, err = io.Copy(f, res.Body)
	if ctx.Err() != nil {
		return nil
	}
	return err
}

// Close stops go2rtc and the test-pattern processes it started.
func (m *Manager) Close() {
	if m == nil || m.cmd == nil || m.cmd.Process == nil {
		return
	}
	killCmd(m.cmd)
	if m.done != nil {
		select {
		case <-m.done:
		case <-time.After(2 * time.Second):
			_ = m.cmd.Process.Kill()
		}
	}
}

func (m *Manager) yaml(sims []Sim) string {
	var b strings.Builder
	b.WriteString("# Written by Dalewood Farm Cameras. Safe to delete; it is rewritten on startup.\n")
	fmt.Fprintf(&b, "api:\n  listen: \"127.0.0.1:%d\"\n  origin: \"*\"\n", m.apiPort)
	rtspHost := "127.0.0.1"
	if m.rtspPublic {
		rtspHost = "0.0.0.0"
	}
	fmt.Fprintf(&b, "rtsp:\n  listen: \"%s:%d\"\n", rtspHost, m.rtspPort)
	fmt.Fprintf(&b, "webrtc:\n  listen: \":%d\"\n", m.webrtcPort)
	ffmpegBin, ffmpegErr := exec.LookPath("ffmpeg")
	if ffmpegErr == nil {
		if abs, err := filepath.Abs(ffmpegBin); err == nil {
			ffmpegBin = abs
		}
		fmt.Fprintf(&b, "ffmpeg:\n  bin: %s\n", strconv.Quote(ffmpegBin))
		// ultrafast keeps a single HD convert cheap on ARM64 NAS CPUs. Idle
		// streams still do not start ffmpeg. The Med template scales the HD
		// main stream to 960×540 H.264 at about 12 fps with no audio.
		b.WriteString("  h264: \"-codec:v libx264 -g:v 30 -preset:v ultrafast -tune:v zerolatency -profile:v main -level:v 4.1 -pix_fmt:v yuv420p -bf 0\"\n")
		b.WriteString("  med: \"-vf scale=960:-2 -r 12 -codec:v libx264 -g:v 24 -preset:v ultrafast -tune:v zerolatency -profile:v baseline -pix_fmt:v yuv420p -b:v 950k -maxrate:v 1000k -bufsize:v 1000k -bf 0 -an\"\n")
	}
	if ffmpegErr == nil && len(sims) > 0 {
		b.WriteString("streams:\n")
		for _, s := range sims {
			fmt.Fprintf(&b, "  %s: \"exec:ffmpeg -hide_banner -loglevel error -re -f lavfi -i %s -c:v libx264 -preset ultrafast -tune zerolatency -pix_fmt yuv420p -g 15 -an -f mpegts -\"\n", s.Name, s.Lavfi)
		}
	}
	return b.String()
}

func (m *Manager) pickPorts() error {
	api, err := pick(m.apiPort)
	if err != nil {
		return fmt.Errorf("the video helper port is busy. Close the other Dalewood Farm Cameras window and try again")
	}
	rtsp, err := pick(m.rtspPort)
	if err != nil {
		return fmt.Errorf("the video port %d is busy. Close the other Dalewood Farm Cameras window and try again", m.rtspPort)
	}
	web, err := pick(m.webrtcPort)
	if err != nil {
		return fmt.Errorf("the low-latency video port %d is busy. Close the other Dalewood Farm Cameras window and try again", m.webrtcPort)
	}
	m.apiPort, m.rtspPort, m.webrtcPort = api, rtsp, web
	return nil
}

func pick(want int) (int, error) {
	for p := want; p < want+10; p++ {
		ln, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", p))
		if err != nil {
			continue
		}
		ln.Close()
		return p, nil
	}
	return 0, fmt.Errorf("busy")
}

func (m *Manager) ensureBin() (string, error) {
	name := "go2rtc"
	if runtime.GOOS == "windows" {
		name = "go2rtc.exe"
	}
	dir := filepath.Join(m.dir, "bin")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return "", err
	}
	dest := filepath.Join(dir, name)
	verPath := filepath.Join(dir, "VERSION")
	if b, err := os.ReadFile(verPath); err == nil && strings.TrimSpace(string(b)) == version {
		if st, err := os.Stat(dest); err == nil && st.Size() > 0 {
			return dest, nil
		}
	}
	a, err := go2rtcAsset()
	if err != nil {
		return "", err
	}
	fmt.Printf("First start: downloading the video helper (go2rtc %s). This needs the internet once.\n", version)
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, "https://github.com/AlexxIT/go2rtc/releases/download/v"+version+"/"+a.name, nil)
	if err != nil {
		return "", err
	}
	req.Header.Set("User-Agent", "DalewoodFarmCameras/1.0")
	res, err := http.DefaultClient.Do(req)
	if err != nil {
		return "", downloadHint(err)
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return "", downloadHint(fmt.Errorf("download returned %s", res.Status))
	}
	data, err := io.ReadAll(io.LimitReader(res.Body, 80<<20))
	if err != nil {
		return "", downloadHint(err)
	}
	if a.sum != "" {
		sum := sha256.Sum256(data)
		if hex.EncodeToString(sum[:]) != a.sum {
			return "", fmt.Errorf("the video helper download did not match the expected checksum. Try again")
		}
	}
	if a.zip {
		exe, err := unzipExe(data)
		if err != nil {
			return "", err
		}
		data = exe
	}
	if err := os.WriteFile(dest, data, 0o755); err != nil {
		return "", err
	}
	_ = os.WriteFile(verPath, []byte(version+"\n"), 0o644)
	fmt.Println("Video helper ready.")
	return dest, nil
}

func unzipExe(data []byte) ([]byte, error) {
	zr, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		return nil, err
	}
	for _, f := range zr.File {
		if strings.HasSuffix(strings.ToLower(f.Name), ".exe") {
			rc, err := f.Open()
			if err != nil {
				return nil, err
			}
			defer rc.Close()
			return io.ReadAll(rc)
		}
	}
	return nil, fmt.Errorf("the video helper archive did not contain a program")
}

func downloadHint(err error) error {
	return fmt.Errorf("could not download the video helper (%v).\nThe page will still open and pan/tilt will work, but live video needs this file.\nDownload https://github.com/AlexxIT/go2rtc/releases/download/v%s/go2rtc_win64.zip\nUnzip it and put the program in the data\\bin folder as go2rtc.exe, then start again", err, version)
}

var rtspSecret = regexp.MustCompile(`rtsp://([^:/@]+):([^@]+)@`)

func redact(s string) string {
	return rtspSecret.ReplaceAllString(s, "rtsp://$1:••••@")
}
