package server

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"sync"
	"time"
)

type tvCommand struct {
	Action     string `json:"action"`
	CameraID   string `json:"cameraId,omitempty"`
	CameraName string `json:"cameraName,omitempty"`
}

type tvDevice struct {
	ID       string    `json:"id"`
	Name     string    `json:"name"`
	Token    string    `json:"token"`
	LastSeen time.Time `json:"lastSeen"`
	pending  *tvCommand
	waiters  []chan tvCommand
}

type tvHub struct {
	mu      sync.Mutex
	loaded  bool
	devices []*tvDevice
}

func (h *tvHub) path(dir string) string {
	return filepath.Join(dir, "tv-devices.json")
}

func (h *tvHub) load(dir string) {
	b, err := os.ReadFile(h.path(dir))
	if err != nil {
		return
	}
	var rows []*tvDevice
	if json.Unmarshal(b, &rows) == nil {
		h.devices = rows
	}
}

func (h *tvHub) save(dir string) {
	rows := make([]*tvDevice, 0, len(h.devices))
	for _, d := range h.devices {
		rows = append(rows, &tvDevice{ID: d.ID, Name: d.Name, Token: d.Token, LastSeen: d.LastSeen})
	}
	b, err := json.MarshalIndent(rows, "", "  ")
	if err != nil {
		return
	}
	_ = os.MkdirAll(dir, 0o755)
	_ = os.WriteFile(h.path(dir), b, 0o600)
}

func (s *Server) ensureTVs() {
	s.tvs.mu.Lock()
	defer s.tvs.mu.Unlock()
	if s.tvs.loaded {
		return
	}
	s.tvs.load(s.dataDir())
	s.tvs.loaded = true
}

func (s *Server) tvRegister(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Code     string `json:"code"`
		Token    string `json:"token"`
		Name     string `json:"name"`
		DeviceID string `json:"deviceId"`
	}
	if err := readJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, "Could not read that.")
		return
	}
	if body.Name == "" {
		body.Name = "Fire TV"
	}
	s.ensureTVs()
	s.tvs.mu.Lock()
	defer s.tvs.mu.Unlock()
	if body.Token != "" {
		for _, d := range s.tvs.devices {
			if d.Token == body.Token {
				if body.Name != "" {
					d.Name = body.Name
				}
				d.LastSeen = time.Now()
				s.tvs.save(s.dataDir())
				writeJSON(w, http.StatusOK, map[string]any{"id": d.ID, "token": d.Token, "name": d.Name})
				return
			}
		}
		writeErr(w, http.StatusUnauthorized, "This Fire TV is not paired any more. Import from the house PC again.")
		return
	}
	if !s.pairs.check(body.Code) {
		writeErr(w, http.StatusForbidden, "That pairing code is not right, or it has expired.")
		return
	}
	var dev *tvDevice
	if body.DeviceID != "" {
		for _, d := range s.tvs.devices {
			if d.ID == body.DeviceID {
				dev = d
				break
			}
		}
	}
	if dev == nil {
		dev = &tvDevice{ID: "tv-" + randHex(4), Token: randHex(16)}
		s.tvs.devices = append(s.tvs.devices, dev)
	}
	dev.Name = body.Name
	dev.LastSeen = time.Now()
	if body.DeviceID != "" && dev.ID != body.DeviceID && len(body.DeviceID) < 80 {
		dev.ID = body.DeviceID
	}
	s.tvs.save(s.dataDir())
	writeJSON(w, http.StatusOK, map[string]any{"id": dev.ID, "token": dev.Token, "name": dev.Name})
}

func (s *Server) tvDevices(w http.ResponseWriter, r *http.Request) {
	s.ensureTVs()
	s.tvs.mu.Lock()
	defer s.tvs.mu.Unlock()
	type row struct {
		ID     string `json:"id"`
		Name   string `json:"name"`
		Online bool   `json:"online"`
	}
	out := make([]row, 0, len(s.tvs.devices))
	now := time.Now()
	for _, d := range s.tvs.devices {
		out = append(out, row{ID: d.ID, Name: d.Name, Online: now.Sub(d.LastSeen) < 40*time.Second})
	}
	writeJSON(w, http.StatusOK, out)
}

func (s *Server) tvWait(w http.ResponseWriter, r *http.Request) {
	token := r.URL.Query().Get("token")
	s.ensureTVs()
	s.tvs.mu.Lock()
	var dev *tvDevice
	for _, d := range s.tvs.devices {
		if d.Token == token {
			dev = d
			break
		}
	}
	if dev == nil {
		s.tvs.mu.Unlock()
		writeErr(w, http.StatusUnauthorized, "Not paired.")
		return
	}
	dev.LastSeen = time.Now()
	if dev.pending != nil {
		cmd := *dev.pending
		dev.pending = nil
		s.tvs.mu.Unlock()
		writeJSON(w, http.StatusOK, cmd)
		return
	}
	ch := make(chan tvCommand, 1)
	dev.waiters = append(dev.waiters, ch)
	s.tvs.mu.Unlock()
	defer func() {
		s.tvs.mu.Lock()
		n := dev.waiters[:0]
		for _, wch := range dev.waiters {
			if wch != ch {
				n = append(n, wch)
			}
		}
		dev.waiters = n
		s.tvs.mu.Unlock()
	}()
	select {
	case cmd := <-ch:
		writeJSON(w, http.StatusOK, cmd)
	case <-time.After(25 * time.Second):
		writeJSON(w, http.StatusOK, tvCommand{})
	case <-r.Context().Done():
	}
}

func (s *Server) tvCommand(w http.ResponseWriter, r *http.Request) {
	var body struct {
		TvID     string `json:"tvId"`
		Action   string `json:"action"`
		CameraID string `json:"cameraId"`
	}
	if err := readJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, "Could not read that.")
		return
	}
	if body.Action != "open" && body.Action != "grid" {
		writeErr(w, http.StatusBadRequest, "Unknown command.")
		return
	}
	var name string
	if body.Action == "open" {
		cam, ok := s.store.Get(body.CameraID)
		if !ok {
			writeErr(w, http.StatusNotFound, "That camera is not in the list.")
			return
		}
		name = cam.Name
	}
	s.ensureTVs()
	s.tvs.mu.Lock()
	defer s.tvs.mu.Unlock()
	var dev *tvDevice
	for _, d := range s.tvs.devices {
		if d.ID == body.TvID {
			dev = d
			break
		}
	}
	if dev == nil {
		writeErr(w, http.StatusNotFound, "That Fire TV is not paired. Open Dalewood Farm Cameras on the stick.")
		return
	}
	if time.Since(dev.LastSeen) > 40*time.Second {
		writeErr(w, http.StatusConflict, dev.Name+" is not connected. Open Dalewood Farm Cameras on the Fire TV and leave it running.")
		return
	}
	cmd := tvCommand{Action: body.Action, CameraID: body.CameraID, CameraName: name}
	if len(dev.waiters) == 0 {
		dev.pending = &cmd
	} else {
		for _, ch := range dev.waiters {
			select {
			case ch <- cmd:
			default:
			}
		}
		dev.waiters = nil
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true, "name": dev.Name})
}

func randHex(n int) string {
	b := make([]byte, n)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}
