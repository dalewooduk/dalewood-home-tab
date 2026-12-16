package server

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"dalewood.farm/cameras/internal/config"
	"dalewood.farm/cameras/internal/mock"
)

func TestAPISendsDS2DE4A225PTZ(t *testing.T) {
	farm := mock.Demo()
	if err := farm.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(farm.Close)
	yard := farm.ByName("Yard Dome")
	dir := t.TempDir()
	store, err := config.Open(dir + "/config.json")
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

	res := postJSON(t, ts.URL+"/api/cameras/"+id+"/ptz", map[string]any{"pan": 40, "tilt": -25, "zoom": 60})
	if res["ok"] != true {
		t.Fatal(res)
	}
	rec, ok := yard.LastAuthed("PUT", "/ISAPI/PTZCtrl/channels/1/continuous")
	if !ok {
		t.Fatal("API did not send a continuous move")
	}
	for _, want := range []string{"<pan>40</pan>", "<tilt>-25</tilt>", "<zoom>60</zoom>"} {
		if !strings.Contains(rec.Body, want) {
			t.Fatalf("body missing %s\n%s", want, rec.Body)
		}
	}
	if strings.Contains(rec.Path, "8000") {
		t.Fatal(rec.Path)
	}

	postJSON(t, ts.URL+"/api/cameras/"+id+"/ptz", map[string]any{"pan": 0, "tilt": 0, "zoom": 0})
	stop, ok := yard.LastAuthed("PUT", "/ISAPI/PTZCtrl/channels/1/continuous")
	if !ok || !strings.Contains(stop.Body, "<pan>0</pan>") || !strings.Contains(stop.Body, "<zoom>0</zoom>") {
		t.Fatalf("stop %+v", stop)
	}

	postJSON(t, ts.URL+"/api/cameras/"+id+"/presets/2/goto", map[string]any{})
	if _, ok := yard.LastAuthed("PUT", "/ISAPI/PTZCtrl/channels/1/presets/2/goto"); !ok {
		t.Fatal("goto preset was not sent")
	}
	putJSON(t, ts.URL+"/api/cameras/"+id+"/presets/8", map[string]any{"name": "Stackyard"})
	saved, ok := yard.LastAuthed("PUT", "/ISAPI/PTZCtrl/channels/1/presets/8")
	if !ok || !strings.Contains(saved.Body, "<presetName>Stackyard</presetName>") {
		t.Fatalf("save preset %+v", saved)
	}
	got := getJSON(t, ts.URL+"/api/cameras/"+id+"/daynight")
	if got["mode"] != "auto" {
		t.Fatalf("daynight %+v", got)
	}
	set := putJSON(t, ts.URL+"/api/cameras/"+id+"/daynight", map[string]any{"mode": "night"})
	if set["mode"] != "night" {
		t.Fatalf("set daynight %+v", set)
	}
	again := getJSON(t, ts.URL+"/api/cameras/"+id+"/daynight")
	if again["mode"] != "night" {
		t.Fatalf("read back %+v", again)
	}

	postJSON(t, ts.URL+"/api/cameras/"+id+"/focus", map[string]any{"value": -30})
	focus, ok := yard.LastAuthed("PUT", "/ISAPI/System/Video/inputs/channels/1/focus")
	if !ok || !strings.Contains(focus.Body, "<focus>-30</focus>") {
		t.Fatalf("focus %+v", focus)
	}
	postJSON(t, ts.URL+"/api/cameras/"+id+"/iris", map[string]any{"value": 25})
	iris, ok := yard.LastAuthed("PUT", "/ISAPI/System/Video/inputs/channels/1/iris")
	if !ok || !strings.Contains(iris.Body, "<iris>25</iris>") {
		t.Fatalf("iris %+v", iris)
	}

	bad := postStatus(t, ts.URL+"/api/cameras", map[string]any{
		"name": "Wrong port", "host": "192.168.1.100", "httpPort": 8000, "rtspPort": 554,
	})
	if bad.code != http.StatusBadRequest || !strings.Contains(bad.body, "8000") || !strings.Contains(bad.body, "80") {
		t.Fatalf("port 8000 should be refused: %d %s", bad.code, bad.body)
	}

	st := getJSON(t, ts.URL+"/api/status")
	help, _ := st["portHelp"].(string)
	if !strings.Contains(help, "8000") || !strings.Contains(help, "usually 80") || !strings.Contains(help, "554") {
		t.Fatal(help)
	}
	if st["name"] != "Dalewood Farm Cameras" {
		t.Fatal(st["name"])
	}
	phone, _ := st["phoneHelp"].(string)
	if !strings.Contains(phone, "Private") || !strings.Contains(phone, "Public") || !strings.Contains(phone, "192.168") {
		t.Fatal(phone)
	}

	shot, err := http.Get(ts.URL + "/api/cameras/" + id + "/snapshot?profile=main")
	if err != nil {
		t.Fatal(err)
	}
	defer shot.Body.Close()
	img, _ := io.ReadAll(shot.Body)
	if shot.StatusCode != 200 || len(img) < 3 || img[0] != 0xff || img[1] != 0xd8 {
		t.Fatalf("snapshot %d %d bytes", shot.StatusCode, len(img))
	}
	if _, ok := yard.LastAuthed("GET", "/ISAPI/Streaming/channels/101/picture"); !ok {
		t.Fatal("snapshot did not use the camera's own JPEG")
	}
}

func TestLockoutDoesNotRetry(t *testing.T) {
	farm := mock.Demo()
	if err := farm.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(farm.Close)
	yard := farm.ByName("Yard Dome")
	yard.SetLock(1200)
	store, err := config.Open(t.TempDir() + "/config.json")
	if err != nil {
		t.Fatal(err)
	}
	s := New(store, nil, farm, true, "127.0.0.1:8787")
	t.Cleanup(s.Close)
	ts := httptest.NewServer(s.Handler())
	t.Cleanup(ts.Close)
	body := map[string]any{
		"name": "DS-2DE4A225IW-DE", "host": yard.Host(), "httpPort": yard.Port(), "rtspPort": 554,
		"username": "admin", "password": "farm-demo", "channel": 1,
	}
	first := postStatus(t, ts.URL+"/api/test-camera", body)
	if first.code != http.StatusTooManyRequests || !strings.Contains(first.body, "locked logins") || !strings.Contains(first.body, "20 minutes") {
		t.Fatalf("first %d %s", first.code, first.body)
	}
	if !strings.Contains(first.body, "retryAfter") {
		t.Fatal(first.body)
	}
	n := yard.RequestCount()
	if n == 0 {
		t.Fatal("expected one login attempt")
	}
	second := postStatus(t, ts.URL+"/api/test-camera", body)
	if second.code != http.StatusTooManyRequests {
		t.Fatalf("second %d %s", second.code, second.body)
	}
	if yard.RequestCount() != n {
		t.Fatalf("lockout was probed again: %d then %d", n, yard.RequestCount())
	}
}

func TestTvPairingExport(t *testing.T) {
	store, err := config.Open(t.TempDir() + "/config.json")
	if err != nil {
		t.Fatal(err)
	}
	if err := store.Put(config.Camera{
		ID: "cam1", Name: "Yard", Host: "192.168.1.80", HTTPPort: 80, RTSPPort: 554,
		Username: "admin", Password: "secret-pass", Channel: 1, Model: "DS-2DE4A225IW-DE",
	}); err != nil {
		t.Fatal(err)
	}
	s := New(store, nil, nil, false, "0.0.0.0:8787")
	t.Cleanup(s.Close)
	ts := httptest.NewServer(s.Handler())
	t.Cleanup(ts.Close)
	info := getJSON(t, ts.URL+"/api/tv/info")
	if info["name"] != "Dalewood Farm Cameras" {
		t.Fatal(info)
	}
	bad := postStatus(t, ts.URL+"/api/tv/export", map[string]any{"code": "000000"})
	if bad.code != http.StatusForbidden || strings.Contains(bad.body, "secret-pass") {
		t.Fatalf("bad export %d %s", bad.code, bad.body)
	}
	codeBody := getJSON(t, ts.URL+"/api/tv/code")
	code, _ := codeBody["code"].(string)
	if len(code) != 6 {
		t.Fatal(codeBody)
	}
	got := postJSON(t, ts.URL+"/api/tv/export", map[string]any{"code": code})
	raw, _ := json.Marshal(got)
	if !strings.Contains(string(raw), "192.168.1.80") || !strings.Contains(string(raw), "secret-pass") {
		t.Fatal(string(raw))
	}
}

func TestSendCommandToPairedTV(t *testing.T) {
	dir := t.TempDir()
	store, err := config.Open(dir + "/config.json")
	if err != nil {
		t.Fatal(err)
	}
	if err := store.Put(config.Camera{ID: "yard", Name: "Yard Dome", Host: "192.168.1.80", HTTPPort: 80, RTSPPort: 554, Channel: 1}); err != nil {
		t.Fatal(err)
	}
	s := New(store, nil, nil, false, "0.0.0.0:8787")
	t.Cleanup(s.Close)
	ts := httptest.NewServer(s.Handler())
	t.Cleanup(ts.Close)
	code, _ := getJSON(t, ts.URL+"/api/tv/code")["code"].(string)
	reg := postJSON(t, ts.URL+"/api/tv/register", map[string]any{"code": code, "name": "Living room", "deviceId": "stick1"})
	token, _ := reg["token"].(string)
	tvID, _ := reg["id"].(string)
	got := make(chan string, 1)
	go func() {
		res, err := http.Get(ts.URL + "/api/tv/wait?token=" + token)
		if err != nil {
			got <- err.Error()
			return
		}
		defer res.Body.Close()
		b, _ := io.ReadAll(res.Body)
		got <- string(b)
	}()
	time.Sleep(150 * time.Millisecond)
	postJSON(t, ts.URL+"/api/tv/command", map[string]any{"tvId": tvID, "action": "open", "cameraId": "yard"})
	select {
	case body := <-got:
		if !strings.Contains(body, `"action":"open"`) || !strings.Contains(body, "yard") {
			t.Fatal(body)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("Fire TV wait did not receive the command")
	}
}

func TestAppPassword(t *testing.T) {
	store, err := config.Open(t.TempDir() + "/config.json")
	if err != nil {
		t.Fatal(err)
	}
	s := New(store, nil, nil, false, "127.0.0.1:8787")
	t.Cleanup(s.Close)
	ts := httptest.NewServer(s.Handler())
	t.Cleanup(ts.Close)
	putJSON(t, ts.URL+"/api/password", map[string]any{"new": "herd"})
	res, err := http.Get(ts.URL + "/api/cameras")
	if err != nil {
		t.Fatal(err)
	}
	res.Body.Close()
	if res.StatusCode != http.StatusUnauthorized {
		t.Fatalf("status %d", res.StatusCode)
	}
	login, err := http.Post(ts.URL+"/api/login", "application/json", strings.NewReader(`{"password":"herd"}`))
	if err != nil {
		t.Fatal(err)
	}
	defer login.Body.Close()
	if login.StatusCode != 200 {
		b, _ := io.ReadAll(login.Body)
		t.Fatalf("login %d %s", login.StatusCode, b)
	}
	req, _ := http.NewRequest(http.MethodGet, ts.URL+"/api/cameras", nil)
	for _, c := range login.Cookies() {
		req.AddCookie(c)
	}
	ok, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	ok.Body.Close()
	if ok.StatusCode != 200 {
		t.Fatalf("with cookie %d", ok.StatusCode)
	}
}

type statusBody struct {
	code int
	body string
}

func postStatus(t *testing.T, url string, v any) statusBody {
	t.Helper()
	b, _ := json.Marshal(v)
	res, err := http.Post(url, "application/json", bytes.NewReader(b))
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	raw, _ := io.ReadAll(res.Body)
	return statusBody{res.StatusCode, string(raw)}
}

func postJSON(t *testing.T, url string, v any) map[string]any {
	t.Helper()
	st := postStatus(t, url, v)
	if st.code >= 300 {
		t.Fatalf("POST %s -> %d %s", url, st.code, st.body)
	}
	var out map[string]any
	if err := json.Unmarshal([]byte(st.body), &out); err != nil {
		t.Fatal(st.body)
	}
	return out
}

func putJSON(t *testing.T, url string, v any) map[string]any {
	t.Helper()
	b, _ := json.Marshal(v)
	req, err := http.NewRequest(http.MethodPut, url, bytes.NewReader(b))
	if err != nil {
		t.Fatal(err)
	}
	req.Header.Set("Content-Type", "application/json")
	res, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	raw, _ := io.ReadAll(res.Body)
	if res.StatusCode >= 300 {
		t.Fatalf("PUT %s -> %d %s", url, res.StatusCode, raw)
	}
	var out map[string]any
	_ = json.Unmarshal(raw, &out)
	return out
}

func getJSON(t *testing.T, url string) map[string]any {
	t.Helper()
	res, err := http.Get(url)
	if err != nil {
		t.Fatal(err)
	}
	defer res.Body.Close()
	var out map[string]any
	if err := json.NewDecoder(res.Body).Decode(&out); err != nil {
		t.Fatal(err)
	}
	if res.StatusCode >= 300 {
		t.Fatalf("GET %d %v", res.StatusCode, out)
	}
	return out
}
