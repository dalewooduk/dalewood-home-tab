package server

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"dalewood.farm/cameras/internal/isapi"
	"dalewood.farm/cameras/internal/relay"
)

func (s *Server) ptz(w http.ResponseWriter, r *http.Request) {
	cam, ok := s.store.Get(r.PathValue("id"))
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	var body struct {
		Pan  int `json:"pan"`
		Tilt int `json:"tilt"`
		Zoom int `json:"zoom"`
	}
	if err := readJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, "Could not read the move.")
		return
	}
	pan, tilt, zoom := isapi.Clamp(body.Pan), isapi.Clamp(body.Tilt), isapi.Clamp(body.Zoom)
	if s.rejectIfBlocked(w, cam.Host) {
		return
	}
	mu := s.lockCam(cam.ID)
	mu.Lock()
	defer mu.Unlock()
	if (pan != 0 || tilt != 0 || zoom != 0) && s.awaitingRelease(cam.ID) {
		writeJSON(w, http.StatusOK, map[string]any{"ok": true})
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 8*time.Second)
	defer cancel()
	if err := s.client(cam).Continuous(ctx, cam.Channel, pan, tilt, zoom); err != nil {
		if msg, wait, ok := s.noteAuth(cam.Host, cam.ID, err); ok {
			writeRetry(w, msg, wait)
			return
		}
		writeErr(w, http.StatusBadGateway, controlErr(err))
		return
	}
	s.note(cam.ID, pan, tilt, zoom, 0, 0, "ptz")
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) focus(w http.ResponseWriter, r *http.Request) {
	s.axis(w, r, "focus")
}

func (s *Server) iris(w http.ResponseWriter, r *http.Request) {
	s.axis(w, r, "iris")
}

func (s *Server) axis(w http.ResponseWriter, r *http.Request, kind string) {
	cam, ok := s.store.Get(r.PathValue("id"))
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	var body struct {
		Value int `json:"value"`
	}
	if err := readJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, "Could not read that.")
		return
	}
	v := isapi.Clamp(body.Value)
	if s.rejectIfBlocked(w, cam.Host) {
		return
	}
	mu := s.lockCam(cam.ID)
	mu.Lock()
	defer mu.Unlock()
	if v != 0 && s.awaitingRelease(cam.ID) {
		writeJSON(w, http.StatusOK, map[string]any{"ok": true})
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 8*time.Second)
	defer cancel()
	var err error
	if kind == "focus" {
		err = s.client(cam).Focus(ctx, cam.Channel, v)
	} else {
		err = s.client(cam).Iris(ctx, cam.Channel, v)
	}
	if err != nil {
		if msg, wait, ok := s.noteAuth(cam.Host, cam.ID, err); ok {
			writeRetry(w, msg, wait)
			return
		}
		writeErr(w, http.StatusBadGateway, controlErr(err))
		return
	}
	if kind == "focus" {
		s.note(cam.ID, 0, 0, 0, v, 0, "focus")
	} else {
		s.note(cam.ID, 0, 0, 0, 0, v, "iris")
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) presets(w http.ResponseWriter, r *http.Request) {
	cam, ok := s.store.Get(r.PathValue("id"))
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	if s.rejectIfBlocked(w, cam.Host) {
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 8*time.Second)
	defer cancel()
	list, err := s.client(cam).Presets(ctx, cam.Channel)
	if err != nil {
		if msg, wait, ok := s.noteAuth(cam.Host, cam.ID, err); ok {
			writeRetry(w, msg, wait)
			return
		}
		writeErr(w, http.StatusBadGateway, controlErr(err))
		return
	}
	writeJSON(w, http.StatusOK, list)
}

func (s *Server) gotoPreset(w http.ResponseWriter, r *http.Request) {
	cam, ok := s.store.Get(r.PathValue("id"))
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	id, err := strconv.Atoi(r.PathValue("pid"))
	if err != nil || id < 1 || id > 400 {
		writeErr(w, http.StatusBadRequest, "Preset numbers run from 1 upwards.")
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 8*time.Second)
	defer cancel()
	if err := s.client(cam).GotoPreset(ctx, cam.Channel, id); err != nil {
		writeErr(w, http.StatusBadGateway, controlErr(err))
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) savePreset(w http.ResponseWriter, r *http.Request) {
	cam, ok := s.store.Get(r.PathValue("id"))
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	id, err := strconv.Atoi(r.PathValue("pid"))
	if err != nil || id < 1 || id > 400 {
		writeErr(w, http.StatusBadRequest, "Preset numbers run from 1 upwards.")
		return
	}
	var body struct {
		Name string `json:"name"`
	}
	if err := readJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, "Give the preset a name.")
		return
	}
	name := strings.TrimSpace(body.Name)
	if name == "" {
		name = fmt.Sprintf("Preset %d", id)
	}
	if len([]rune(name)) > 40 {
		name = string([]rune(name)[:40])
	}
	ctx, cancel := context.WithTimeout(r.Context(), 8*time.Second)
	defer cancel()
	if err := s.client(cam).SetPreset(ctx, cam.Channel, id, name); err != nil {
		writeErr(w, http.StatusBadGateway, controlErr(err))
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true, "id": id, "name": name})
}

func (s *Server) openStream(w http.ResponseWriter, r *http.Request) {
	if s.relay == nil {
		writeErr(w, http.StatusServiceUnavailable, "Live video is not available yet. Pan and tilt still work.")
		return
	}
	cam, ok := s.store.Get(r.PathValue("id"))
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	var body struct {
		Profile string `json:"profile"`
	}
	if err := readJSON(r, &body); err != nil {
		body.Profile = "sub"
	}
	body.Profile = relay.NormalizeProfile(body.Profile)
	if s.rejectIfBlocked(w, cam.Host) {
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 8*time.Second)
	defer cancel()
	if !s.gate.fresh(cam.Host) {
		if _, err := s.client(cam).Probe(ctx, cam.Channel); err != nil {
			if msg, wait, ok := s.noteAuth(cam.Host, cam.ID, err); ok {
				writeRetry(w, msg, wait)
				return
			}
			writeErr(w, http.StatusBadGateway, friendlyProbeErr(err, cam.HTTPPort))
			return
		}
		s.gate.markOK(cam.Host, 15*time.Minute)
	}
	name, err := s.relay.Ensure(ctx, cam, body.Profile)
	if err != nil {
		writeErr(w, http.StatusBadGateway, err.Error())
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"name": name, "profile": body.Profile})
}

func (s *Server) closeStream(w http.ResponseWriter, r *http.Request) {
	if s.relay == nil {
		writeJSON(w, http.StatusOK, map[string]any{"ok": true})
		return
	}
	profile := relay.NormalizeProfile(r.URL.Query().Get("profile"))
	if r.URL.Query().Get("profile") == "" {
		profile = "main"
	}
	ctx, cancel := context.WithTimeout(r.Context(), 4*time.Second)
	defer cancel()
	_ = s.relay.Release(ctx, r.PathValue("id"), profile)
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) dayNight(w http.ResponseWriter, r *http.Request) {
	cam, ok := s.store.Get(r.PathValue("id"))
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	if s.rejectIfBlocked(w, cam.Host) {
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 8*time.Second)
	defer cancel()
	client := s.client(cam)
	if r.Method == http.MethodGet {
		mode, err := client.DayNight(ctx, cam.Channel)
		if err != nil {
			writeErr(w, http.StatusBadGateway, dayNightErr(err))
			return
		}
		writeJSON(w, http.StatusOK, map[string]any{"mode": mode})
		return
	}
	var body struct {
		Mode string `json:"mode"`
	}
	if err := readJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, "Could not read day or night.")
		return
	}
	if err := client.SetDayNight(ctx, cam.Channel, body.Mode); err != nil {
		writeErr(w, http.StatusBadGateway, dayNightErr(err))
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"mode": strings.ToLower(strings.TrimSpace(body.Mode))})
}

func dayNightErr(err error) string {
	if errors.Is(err, isapi.ErrNotSupported) {
		return "This camera does not have a day or night switch."
	}
	if errors.Is(err, isapi.ErrAuth) {
		return "The camera did not accept that username and password."
	}
	return err.Error()
}

func (s *Server) snapshot(w http.ResponseWriter, r *http.Request) {
	cam, ok := s.store.Get(r.PathValue("id"))
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	profile := r.URL.Query().Get("profile")
	stream := 2
	if profile == "main" || profile == "med" {
		stream = 1
		if profile != "main" {
			profile = "med"
		}
	} else {
		profile = "sub"
	}
	if s.rejectIfBlocked(w, cam.Host) {
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
	defer cancel()
	// The camera's own JPEG. This does not need ffmpeg, and it is a full still
	// rather than a frame grabbed out of the live stream.
	jpg, err := s.client(cam).Snapshot(ctx, cam.Channel, stream)
	if err != nil {
		if msg, wait, ok := s.noteAuth(cam.Host, cam.ID, err); ok {
			writeRetry(w, msg, wait)
			return
		}
	}
	if err != nil || len(jpg) == 0 {
		writeErr(w, http.StatusBadGateway, "Could not take a snapshot. "+controlErr(err))
		return
	}
	// Home-screen stills pass nosave=1 so a 1 GB Pi is not filling its card
	// with a new full-size JPEG every minute. A deliberate snapshot still saves.
	if r.URL.Query().Get("nosave") != "1" {
		dir := filepath.Join(s.dataDir(), "snapshots")
		_ = os.MkdirAll(dir, 0o755)
		file := filepath.Join(dir, safeName(cam.Name)+"-"+time.Now().Format("20060102-150405")+".jpg")
		_ = os.WriteFile(file, jpg, 0o644)
		w.Header().Set("Content-Disposition", fmt.Sprintf(`attachment; filename="%s"`, filepath.Base(file)))
		w.Header().Set("X-Saved-Path", file)
	}
	w.Header().Set("Content-Type", "image/jpeg")
	_, _ = w.Write(jpg)
	return
}

func (s *Server) startRec(w http.ResponseWriter, r *http.Request) {
	if s.relay == nil {
		writeErr(w, http.StatusServiceUnavailable, "Recording needs the video helper, and it is not running.")
		return
	}
	cam, ok := s.store.Get(r.PathValue("id"))
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	var body struct {
		Profile string `json:"profile"`
	}
	_ = readJSON(r, &body)
	if body.Profile != "sub" {
		body.Profile = "main"
	}
	s.mu.Lock()
	if _, busy := s.recs[cam.ID]; busy {
		s.mu.Unlock()
		writeErr(w, http.StatusConflict, "This camera is already recording.")
		return
	}
	s.mu.Unlock()
	if s.rejectIfBlocked(w, cam.Host) {
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Minute)
	if !s.gate.fresh(cam.Host) {
		if _, err := s.client(cam).Probe(ctx, cam.Channel); err != nil {
			cancel()
			if msg, wait, ok := s.noteAuth(cam.Host, cam.ID, err); ok {
				writeRetry(w, msg, wait)
				return
			}
			writeErr(w, http.StatusBadGateway, friendlyProbeErr(err, cam.HTTPPort))
			return
		}
		s.gate.markOK(cam.Host, 15*time.Minute)
	}
	name, err := s.relay.Ensure(ctx, cam, body.Profile)
	if err != nil {
		cancel()
		writeErr(w, http.StatusBadGateway, err.Error())
		return
	}
	dir := filepath.Join(s.dataDir(), "recordings")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		cancel()
		writeErr(w, http.StatusInternalServerError, "Could not create the recordings folder.")
		return
	}
	file := filepath.Join(dir, safeName(cam.Name)+"-"+time.Now().Format("20060102-150405")+".mp4")
	rec := &recording{cancel: cancel, file: file, started: time.Now(), done: make(chan struct{})}
	s.mu.Lock()
	s.recs[cam.ID] = rec
	s.mu.Unlock()
	go func() {
		rec.err = s.relay.Record(ctx, name, file)
		close(rec.done)
		s.mu.Lock()
		if cur, ok := s.recs[cam.ID]; ok && cur == rec {
			delete(s.recs, cam.ID)
		}
		s.mu.Unlock()
	}()
	writeJSON(w, http.StatusOK, map[string]any{"ok": true, "file": file, "maxSeconds": 180})
}

func (s *Server) stopRec(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	s.mu.Lock()
	rec := s.recs[id]
	s.mu.Unlock()
	if rec == nil {
		writeErr(w, http.StatusNotFound, "This camera is not recording.")
		return
	}
	rec.cancel()
	select {
	case <-rec.done:
	case <-time.After(5 * time.Second):
	}
	st, err := os.Stat(rec.file)
	var size int64
	if err == nil {
		size = st.Size()
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"ok": true, "file": rec.file, "bytes": size,
		"seconds": int(time.Since(rec.started).Seconds()),
	})
}

func controlErr(err error) string {
	var lock *isapi.LockError
	switch {
	case err == nil:
		return "The camera did not send a picture."
	case errors.As(err, &lock):
		return lock.Error()
	case errors.Is(err, isapi.ErrAuth):
		return "The camera did not accept the username or password saved for it."
	case errors.Is(err, isapi.ErrNotSupported):
		return "This camera does not support that control."
	case errors.Is(err, isapi.ErrUnreachable):
		return "Could not reach the camera."
	default:
		return err.Error()
	}
}

var unsafeName = regexp.MustCompile(`[^A-Za-z0-9_-]+`)

func safeName(name string) string {
	s := strings.Trim(unsafeName.ReplaceAllString(name, "-"), "-")
	if s == "" {
		return "camera"
	}
	return s
}

// keep the relay import used when the compiler checks stream names in tests
var _ = relay.StreamName
