// Package server is the Dalewood Farm Cameras web app.
package server

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"dalewood.farm/cameras/internal/auth"
	"dalewood.farm/cameras/internal/config"
	"dalewood.farm/cameras/internal/icon"
	"dalewood.farm/cameras/internal/mock"
	"dalewood.farm/cameras/internal/relay"
	"dalewood.farm/cameras/web"
)

// Version is shown in the browser and the startup message.
const Version = "1.0.0"

// Server is the local website.
type Server struct {
	store  *config.Store
	relay  *relay.Manager
	farm   *mock.Farm
	demo   bool
	listen string
	mu     sync.Mutex
	locks  map[string]*sync.Mutex
	moves  map[string]*motion
	recs   map[string]*recording
	sess   map[string]time.Time
	gate   authGate
	pairs  pairState
	tvs    tvHub
	casts  castBook
	stop   chan struct{}
	once   sync.Once
	proxy  http.Handler
}

// ptzHoldLimit is the longest a continuous pan, tilt or zoom may run. The
// dashboard refreshes a hold while a finger or button is down, and this limit
// stops the camera if a release never arrives or the hold is kept alive too long.
const ptzHoldLimit = 6 * time.Second

type motion struct {
	at              time.Time
	started         time.Time
	pan, tilt, zoom int
	focus, iris     int
	active          bool
	needRelease     bool
}

type recording struct {
	cancel  context.CancelFunc
	file    string
	started time.Time
	done    chan struct{}
	err     error
}

// New starts the watchdog that stops a camera if the phone drops off mid-move.
func New(store *config.Store, rel *relay.Manager, farm *mock.Farm, demo bool, listen string) *Server {
	s := &Server{
		store: store, relay: rel, farm: farm, demo: demo, listen: listen,
		locks: map[string]*sync.Mutex{}, moves: map[string]*motion{},
		recs: map[string]*recording{}, sess: map[string]time.Time{},
		stop: make(chan struct{}),
	}
	if rel != nil {
		s.proxy = s.reverseProxy()
		go s.watchVideoLog()
	}
	go s.watch()
	go s.beaconLoop()
	return s
}

// Close stops background work.
func (s *Server) Close() {
	s.once.Do(func() {
		close(s.stop)
		s.mu.Lock()
		recs := s.recs
		s.recs = map[string]*recording{}
		s.mu.Unlock()
		for _, r := range recs {
			r.cancel()
		}
	})
}

// Handler is the website.
func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /{$}", s.asset("index.html", "text/html; charset=utf-8"))
	mux.HandleFunc("GET /app.js", s.asset("app.js", "text/javascript; charset=utf-8"))
	mux.HandleFunc("GET /app.css", s.asset("app.css", "text/css; charset=utf-8"))
	mux.HandleFunc("GET /sw.js", s.asset("sw.js", "text/javascript; charset=utf-8"))
	mux.HandleFunc("GET /manifest.webmanifest", s.asset("manifest.webmanifest", "application/manifest+json"))
	mux.HandleFunc("GET /favicon.svg", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "image/svg+xml")
		w.Header().Set("Cache-Control", "no-cache")
		_, _ = io.WriteString(w, icon.SVG())
	})
	mux.HandleFunc("GET /favicon.ico", s.png(64))
	mux.HandleFunc("GET /icon-180.png", s.png(180))
	mux.HandleFunc("GET /icon-192.png", s.png(192))
	mux.HandleFunc("GET /icon-512.png", s.png(512))
	mux.HandleFunc("GET /apple-touch-icon.png", s.png(180))

	mux.HandleFunc("POST /api/tv/register", s.tvRegister)
	mux.HandleFunc("GET /api/tv/wait", s.tvWait)
	mux.HandleFunc("GET /api/tv/devices", s.guard(s.tvDevices))
	mux.HandleFunc("POST /api/tv/command", s.guard(s.tvCommand))
	mux.HandleFunc("POST /api/cast-link", s.guard(s.castLink))
	mux.HandleFunc("GET /cast/playlist.m3u8", s.castPlaylist)
	mux.HandleFunc("GET /cast/media", s.castMedia)
	mux.HandleFunc("GET /api/tv/info", s.tvInfo)
	mux.HandleFunc("GET /api/tv/export", s.tvExport)
	mux.HandleFunc("POST /api/tv/export", s.tvExport)
	mux.HandleFunc("GET /api/tv/code", s.guard(s.tvCode))
	mux.HandleFunc("GET /api/tv/qr.png", s.guard(s.tvQR))
	mux.HandleFunc("GET /Dalewood-Farm-Cameras.apk", s.serveApk)
	mux.HandleFunc("GET /api/session", s.session)
	mux.HandleFunc("POST /api/login", s.login)
	mux.HandleFunc("POST /api/logout", s.logout)

	mux.HandleFunc("GET /api/status", s.guard(s.status))
	mux.HandleFunc("PUT /api/password", s.guard(s.setPassword))
	mux.HandleFunc("GET /api/cameras", s.guard(s.listCameras))
	mux.HandleFunc("POST /api/cameras", s.guard(s.createCamera))
	mux.HandleFunc("PUT /api/cameras/{id}", s.guard(s.updateCamera))
	mux.HandleFunc("DELETE /api/cameras/{id}", s.guard(s.deleteCamera))
	mux.HandleFunc("POST /api/test-camera", s.guard(s.testCamera))
	mux.HandleFunc("POST /api/discover", s.guard(s.discover))
	mux.HandleFunc("POST /api/cameras/{id}/ptz", s.guard(s.ptz))
	mux.HandleFunc("POST /api/cameras/{id}/focus", s.guard(s.focus))
	mux.HandleFunc("POST /api/cameras/{id}/iris", s.guard(s.iris))
	mux.HandleFunc("GET /api/cameras/{id}/presets", s.guard(s.presets))
	mux.HandleFunc("POST /api/cameras/{id}/presets/{pid}/goto", s.guard(s.gotoPreset))
	mux.HandleFunc("PUT /api/cameras/{id}/presets/{pid}", s.guard(s.savePreset))
	mux.HandleFunc("GET /api/cameras/{id}/capabilities", s.guard(s.capabilities))
	mux.HandleFunc("POST /api/cameras/{id}/stream", s.guard(s.openStream))
	mux.HandleFunc("DELETE /api/cameras/{id}/stream", s.guard(s.closeStream))
	mux.HandleFunc("GET /api/cameras/{id}/snapshot", s.guard(s.snapshot))
	mux.HandleFunc("GET /api/cameras/{id}/daynight", s.guard(s.dayNight))
	mux.HandleFunc("PUT /api/cameras/{id}/daynight", s.guard(s.dayNight))
	mux.HandleFunc("POST /api/cameras/{id}/recording/start", s.guard(s.startRec))
	mux.HandleFunc("POST /api/cameras/{id}/recording/stop", s.guard(s.stopRec))

	if s.proxy != nil {
		mux.Handle("/rtc/", s.auth(s.proxy))
	} else {
		mux.HandleFunc("/rtc/", func(w http.ResponseWriter, r *http.Request) {
			http.Error(w, "Live video is not available right now.", http.StatusServiceUnavailable)
		})
	}
	return mux
}

func (s *Server) asset(name, ctype string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		b, err := web.Files.ReadFile(name)
		if err != nil {
			http.NotFound(w, r)
			return
		}
		w.Header().Set("Content-Type", ctype)
		w.Header().Set("Cache-Control", "no-cache")
		_, _ = w.Write(b)
	}
}

func (s *Server) png(size int) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		b, err := icon.PNG(size)
		if err != nil {
			http.Error(w, "icon", http.StatusInternalServerError)
			return
		}
		w.Header().Set("Content-Type", "image/png")
		w.Header().Set("Cache-Control", "public, max-age=86400")
		_, _ = w.Write(b)
	}
}

func (s *Server) reverseProxy() http.Handler {
	target, _ := url.Parse(s.relay.APIBase())
	p := httputil.NewSingleHostReverseProxy(target)
	p.FlushInterval = -1
	p.ErrorHandler = func(w http.ResponseWriter, r *http.Request, err error) {
		http.Error(w, "Live video is not available right now.", http.StatusBadGateway)
	}
	orig := p.Director
	p.Director = func(r *http.Request) {
		orig(r)
		r.URL.Path = strings.TrimPrefix(r.URL.Path, "/rtc")
		if r.URL.Path == "" {
			r.URL.Path = "/"
		}
		r.Host = target.Host
	}
	return p
}

func (s *Server) guard(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if !s.allowed(r) {
			writeErr(w, http.StatusUnauthorized, "Enter the app password to continue.")
			return
		}
		next(w, r)
	}
}

func (s *Server) auth(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !s.allowed(r) {
			http.Error(w, "Enter the app password to continue.", http.StatusUnauthorized)
			return
		}
		next.ServeHTTP(w, r)
	})
}

func (s *Server) allowed(r *http.Request) bool {
	if s.store.PasswordHash() == "" {
		return true
	}
	c, err := r.Cookie("dalewood")
	if err != nil || c.Value == "" {
		return false
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	_, ok := s.sess[c.Value]
	return ok
}

func (s *Server) session(w http.ResponseWriter, r *http.Request) {
	required := s.store.PasswordHash() != ""
	writeJSON(w, http.StatusOK, map[string]any{
		"required":      required,
		"authenticated": !required || s.allowed(r),
		"demo":          s.demo,
	})
}

func (s *Server) login(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Password string `json:"password"`
	}
	if err := readJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, "Enter the password.")
		return
	}
	hash := s.store.PasswordHash()
	if hash == "" || !auth.Verify(hash, body.Password) {
		writeErr(w, http.StatusUnauthorized, "That password is not right.")
		return
	}
	token := randToken()
	s.mu.Lock()
	s.sess[token] = time.Now()
	s.mu.Unlock()
	http.SetCookie(w, &http.Cookie{
		Name: "dalewood", Value: token, Path: "/", HttpOnly: true,
		SameSite: http.SameSiteLaxMode, MaxAge: 86400 * 30,
	})
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) logout(w http.ResponseWriter, r *http.Request) {
	if c, err := r.Cookie("dalewood"); err == nil {
		s.mu.Lock()
		delete(s.sess, c.Value)
		s.mu.Unlock()
	}
	http.SetCookie(w, &http.Cookie{Name: "dalewood", Value: "", Path: "/", MaxAge: -1, HttpOnly: true})
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) setPassword(w http.ResponseWriter, r *http.Request) {
	var body struct {
		Current string `json:"current"`
		New     string `json:"new"`
	}
	if err := readJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, "Could not read that.")
		return
	}
	hash := s.store.PasswordHash()
	if hash != "" && !auth.Verify(hash, body.Current) {
		writeErr(w, http.StatusUnauthorized, "The current password is not right.")
		return
	}
	next := ""
	if strings.TrimSpace(body.New) != "" {
		if len(body.New) < 4 {
			writeErr(w, http.StatusBadRequest, "Use at least 4 characters, so it is easy to type on a phone but not blank.")
			return
		}
		h, err := auth.Hash(body.New)
		if err != nil {
			writeErr(w, http.StatusInternalServerError, "Could not save the password.")
			return
		}
		next = h
	}
	if err := s.store.SetPasswordHash(next); err != nil {
		writeErr(w, http.StatusInternalServerError, "Could not save the password.")
		return
	}
	s.mu.Lock()
	s.sess = map[string]time.Time{}
	s.mu.Unlock()
	if next != "" {
		token := randToken()
		s.mu.Lock()
		s.sess[token] = time.Now()
		s.mu.Unlock()
		http.SetCookie(w, &http.Cookie{
			Name: "dalewood", Value: token, Path: "/", HttpOnly: true,
			SameSite: http.SameSiteLaxMode, MaxAge: 86400 * 30,
		})
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true, "enabled": next != ""})
}

func (s *Server) status(w http.ResponseWriter, r *http.Request) {
	video := s.relay != nil && s.relay.Healthy()
	writeJSON(w, http.StatusOK, map[string]any{
		"demo":      s.demo,
		"go2rtc":    video,
		"version":   Version,
		"urls":      LANURLs(s.listen),
		"portHelp":  config.PortHelp,
		"phoneHelp": PhoneHelp,
		"name":      "Dalewood Farm Cameras",
	})
}

// PhoneHelp explains how a phone on the same Wi-Fi reaches this PC, including a Windows Public network.
const PhoneHelp = "On your phone, join the same Wi-Fi and open the address below (the black window shows it too). Prefer the one that starts with 192.168. Windows often marks home Wi-Fi as a Public network, and then the phone cannot connect. Set it to Private: Settings → Network & internet → Wi-Fi → your network → Private. If a firewall window appears, allow Dalewood Farm Cameras on both Private and Public."

// LANURLs lists addresses a phone on the same WiFi can open.
func LANURLs(listen string) []string {
	host, port, err := net.SplitHostPort(listen)
	if err != nil {
		port = "8787"
		host = listen
	}
	if host == "" || host == "0.0.0.0" || host == "::" {
		var urls []string
		for _, ip := range privateIPv4() {
			urls = append(urls, "http://"+net.JoinHostPort(ip, port))
		}
		if len(urls) == 0 {
			urls = append(urls, "http://"+net.JoinHostPort("127.0.0.1", port))
		}
		return urls
	}
	return []string{"http://" + net.JoinHostPort(host, port)}
}

func privateIPv4() []string {
	var out []string
	addrs, err := net.InterfaceAddrs()
	if err != nil {
		return out
	}
	for _, a := range addrs {
		ipn, ok := a.(*net.IPNet)
		if !ok || ipn.IP.IsLoopback() {
			continue
		}
		ip := ipn.IP.To4()
		if ip == nil || !ip.IsPrivate() {
			continue
		}
		out = append(out, ip.String())
	}
	return out
}

func randToken() string {
	b := make([]byte, 24)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

func newID() string {
	b := make([]byte, 8)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

func writeJSON(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(code)
	enc := json.NewEncoder(w)
	enc.SetEscapeHTML(true)
	_ = enc.Encode(v)
}

func writeErr(w http.ResponseWriter, code int, msg string) {
	writeJSON(w, code, map[string]string{"error": msg})
}

func writeRetry(w http.ResponseWriter, msg string, wait time.Duration) {
	secs := int(wait.Round(time.Second) / time.Second)
	if secs < 1 {
		secs = 1
	}
	writeJSON(w, http.StatusTooManyRequests, map[string]any{"error": msg, "retryAfter": secs})
}

func readJSON(r *http.Request, dst any) error {
	defer r.Body.Close()
	dec := json.NewDecoder(io.LimitReader(r.Body, 1<<20))
	if err := dec.Decode(dst); err != nil {
		return err
	}
	return nil
}

func (s *Server) lockCam(id string) *sync.Mutex {
	s.mu.Lock()
	defer s.mu.Unlock()
	m, ok := s.locks[id]
	if !ok {
		m = &sync.Mutex{}
		s.locks[id] = m
	}
	return m
}

func (s *Server) note(id string, pan, tilt, zoom, focus, iris int, kind string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	m := s.moves[id]
	if m == nil {
		m = &motion{}
		s.moves[id] = m
	}
	now := time.Now()
	wasActive := m.active
	m.at = now
	switch kind {
	case "ptz":
		m.pan, m.tilt, m.zoom = pan, tilt, zoom
	case "focus":
		m.focus = focus
	case "iris":
		m.iris = iris
	}
	m.active = m.pan != 0 || m.tilt != 0 || m.zoom != 0 || m.focus != 0 || m.iris != 0
	if m.active && !wasActive {
		m.started = now
	}
	if !m.active {
		m.started = time.Time{}
		m.needRelease = false
	}
}

func (s *Server) awaitingRelease(id string) bool {
	s.mu.Lock()
	defer s.mu.Unlock()
	m := s.moves[id]
	return m != nil && m.needRelease
}

func (s *Server) watch() {
	t := time.NewTicker(500 * time.Millisecond)
	defer t.Stop()
	for {
		select {
		case <-s.stop:
			return
		case <-t.C:
			s.stopStale()
		}
	}
}

func (s *Server) stopStale() {
	s.mu.Lock()
	var ids []string
	for id, m := range s.moves {
		if m.active && ptzHoldExpired(m) {
			ids = append(ids, id)
		}
	}
	s.mu.Unlock()
	for _, id := range ids {
		s.sendStop(id)
	}
}

func (s *Server) sendStop(id string) {
	mu := s.lockCam(id)
	mu.Lock()
	defer mu.Unlock()
	s.mu.Lock()
	m := s.moves[id]
	if m == nil || !m.active || !ptzHoldExpired(m) {
		s.mu.Unlock()
		return
	}
	pan, tilt, zoom, focus, iris := m.pan, m.tilt, m.zoom, m.focus, m.iris
	s.mu.Unlock()
	cam, ok := s.store.Get(id)
	if !ok {
		return
	}
	c := s.client(cam)
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()
	if pan != 0 || tilt != 0 || zoom != 0 {
		_ = c.Continuous(ctx, cam.Channel, 0, 0, 0)
	}
	if focus != 0 {
		_ = c.Focus(ctx, cam.Channel, 0)
	}
	if iris != 0 {
		_ = c.Iris(ctx, cam.Channel, 0)
	}
	s.mu.Lock()
	if m2 := s.moves[id]; m2 != nil && ptzHoldExpired(m2) {
		m2.active = false
		m2.pan, m2.tilt, m2.zoom, m2.focus, m2.iris = 0, 0, 0, 0, 0
		m2.started = time.Time{}
		m2.needRelease = true
	}
	s.mu.Unlock()
}

func ptzHoldExpired(m *motion) bool {
	if m == nil || !m.active {
		return false
	}
	if time.Since(m.at) > ptzHoldLimit {
		return true
	}
	return !m.started.IsZero() && time.Since(m.started) > ptzHoldLimit
}

func (s *Server) dataDir() string {
	return filepath.Dir(s.store.Path())
}
