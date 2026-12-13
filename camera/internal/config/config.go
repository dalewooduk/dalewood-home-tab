// Package config stores the camera list on disk. Passwords live only in that file.
package config

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sync"
)

// PortHelp is shown next to the port fields. Port 8000 is intentionally not the default.
const PortHelp = "ISAPI uses the camera web port, usually 80 — the same one you open in a browser. Port 8000 is the Hikvision SDK port for iVMS-4200 and Hik-Connect, and this app does not use it. RTSP is usually 554."

// Keep this sentence identical to isapi.PortHelp. It is duplicated so this package
// does not depend on the camera client.

// Camera is one Hikvision device on the LAN.
type Camera struct {
	ID           string `json:"id"`
	Name         string `json:"name"`
	Host         string `json:"host"`
	HTTPPort     int    `json:"httpPort"`
	RTSPPort     int    `json:"rtspPort"`
	Username     string `json:"username"`
	Password     string `json:"password,omitempty"`
	Channel      int    `json:"channel"`
	Note         string `json:"note,omitempty"`
	RTSPMainPath string `json:"rtspMainPath,omitempty"`
	RTSPSubPath  string `json:"rtspSubPath,omitempty"`
	Model        string `json:"model,omitempty"`
	Serial       string `json:"serial,omitempty"`
	Firmware     string `json:"firmware,omitempty"`
	DeviceType   string `json:"deviceType,omitempty"`
	PTZ          *bool  `json:"ptz,omitempty"`
	Focus        *bool  `json:"focus,omitempty"`
	Iris         *bool  `json:"iris,omitempty"`
	MaxPresets   int    `json:"maxPresets,omitempty"`
	OpticalZoom  int    `json:"opticalZoom,omitempty"`
}

// Public is the camera as the browser sees it. The password itself is never sent back.
type Public struct {
	ID           string `json:"id"`
	Name         string `json:"name"`
	Host         string `json:"host"`
	HTTPPort     int    `json:"httpPort"`
	RTSPPort     int    `json:"rtspPort"`
	Username     string `json:"username"`
	PasswordSet  bool   `json:"passwordSet"`
	Channel      int    `json:"channel"`
	Note         string `json:"note,omitempty"`
	RTSPMainPath string `json:"rtspMainPath,omitempty"`
	RTSPSubPath  string `json:"rtspSubPath,omitempty"`
	Model        string `json:"model,omitempty"`
	Serial       string `json:"serial,omitempty"`
	Firmware     string `json:"firmware,omitempty"`
	DeviceType   string `json:"deviceType,omitempty"`
	PTZ          *bool  `json:"ptz,omitempty"`
	Focus        *bool  `json:"focus,omitempty"`
	Iris         *bool  `json:"iris,omitempty"`
	MaxPresets   int    `json:"maxPresets,omitempty"`
	OpticalZoom  int    `json:"opticalZoom,omitempty"`
}

func (c Camera) Public() Public {
	return Public{
		ID: c.ID, Name: c.Name, Host: c.Host, HTTPPort: c.HTTPPort, RTSPPort: c.RTSPPort,
		Username: c.Username, PasswordSet: c.Password != "", Channel: c.Channel, Note: c.Note,
		RTSPMainPath: c.RTSPMainPath, RTSPSubPath: c.RTSPSubPath,
		Model: c.Model, Serial: c.Serial, Firmware: c.Firmware, DeviceType: c.DeviceType,
		PTZ: c.PTZ, Focus: c.Focus, Iris: c.Iris, MaxPresets: c.MaxPresets, OpticalZoom: c.OpticalZoom,
	}
}

// File is the on-disk document.
type File struct {
	PasswordHash string   `json:"passwordHash,omitempty"`
	Cameras      []Camera `json:"cameras"`
}

// Store is a process-wide locked copy of the config file.
type Store struct {
	mu   sync.Mutex
	path string
	file File
}

// Open reads the config file. A missing file starts empty and is not an error.
// A corrupt file is returned as an error so it is never overwritten by accident.
func Open(path string) (*Store, error) {
	s := &Store{path: path, file: File{Cameras: []Camera{}}}
	b, err := os.ReadFile(path)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return s, nil
		}
		return nil, err
	}
	if len(bytesTrim(b)) == 0 {
		return s, nil
	}
	if err := json.Unmarshal(b, &s.file); err != nil {
		return nil, fmt.Errorf("could not read %s: %w", path, err)
	}
	if s.file.Cameras == nil {
		s.file.Cameras = []Camera{}
	}
	return s, nil
}

func bytesTrim(b []byte) []byte {
	i := 0
	for i < len(b) && (b[i] == ' ' || b[i] == '\n' || b[i] == '\r' || b[i] == '\t') {
		i++
	}
	return b[i:]
}

func (s *Store) Path() string { return s.path }

func (s *Store) Snapshot() File {
	s.mu.Lock()
	defer s.mu.Unlock()
	out := File{PasswordHash: s.file.PasswordHash, Cameras: append([]Camera(nil), s.file.Cameras...)}
	return out
}

func (s *Store) PasswordHash() string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.file.PasswordHash
}

func (s *Store) SetPasswordHash(hash string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.file.PasswordHash = hash
	return s.saveLocked()
}

func (s *Store) Cameras() []Camera {
	s.mu.Lock()
	defer s.mu.Unlock()
	return append([]Camera(nil), s.file.Cameras...)
}

func (s *Store) Get(id string) (Camera, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	for _, c := range s.file.Cameras {
		if c.ID == id {
			return c, true
		}
	}
	return Camera{}, false
}

func (s *Store) Put(c Camera) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	for i := range s.file.Cameras {
		if s.file.Cameras[i].ID == c.ID {
			s.file.Cameras[i] = c
			return s.saveLocked()
		}
	}
	s.file.Cameras = append(s.file.Cameras, c)
	return s.saveLocked()
}

func (s *Store) Delete(id string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	next := s.file.Cameras[:0]
	found := false
	for _, c := range s.file.Cameras {
		if c.ID == id {
			found = true
			continue
		}
		next = append(next, c)
	}
	if !found {
		return os.ErrNotExist
	}
	s.file.Cameras = next
	return s.saveLocked()
}

func (s *Store) saveLocked() error {
	if err := os.MkdirAll(filepath.Dir(s.path), 0o755); err != nil {
		return err
	}
	if s.file.Cameras == nil {
		s.file.Cameras = []Camera{}
	}
	b, err := json.MarshalIndent(s.file, "", "  ")
	if err != nil {
		return err
	}
	b = append(b, '\n')
	tmp := s.path + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	_ = os.Remove(s.path)
	if err := os.Rename(tmp, s.path); err != nil {
		return err
	}
	_ = os.Chmod(s.path, 0o600)
	return nil
}
