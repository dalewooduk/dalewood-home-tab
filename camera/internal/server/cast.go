package server

import (
	"io"
	"net"
	"net/http"
	"net/url"
	"strings"
	"sync"
	"time"
)

type castGrant struct {
	stream string
	until  time.Time
}

type castBook struct {
	mu     sync.Mutex
	grants map[string]castGrant
}

func (s *Server) castLink(w http.ResponseWriter, r *http.Request) {
	if s.relay == nil {
		writeErr(w, http.StatusServiceUnavailable, "Live video is not available yet.")
		return
	}
	var body struct {
		CameraID string `json:"cameraId"`
		Profile  string `json:"profile"`
	}
	if err := readJSON(r, &body); err != nil {
		writeErr(w, http.StatusBadRequest, "Could not read that.")
		return
	}
	cam, ok := s.store.Get(body.CameraID)
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	if body.Profile != "sub" {
		body.Profile = "main"
	}
	ctx := r.Context()
	name, err := s.relay.Ensure(ctx, cam, body.Profile)
	if err != nil {
		writeErr(w, http.StatusBadGateway, err.Error())
		return
	}
	token := randHex(16)
	s.casts.mu.Lock()
	if s.casts.grants == nil {
		s.casts.grants = map[string]castGrant{}
	}
	s.casts.grants[token] = castGrant{stream: name, until: time.Now().Add(2 * time.Hour)}
	s.casts.mu.Unlock()
	base := castBase(r)
	writeJSON(w, http.StatusOK, map[string]any{
		"url":   base + "/cast/playlist.m3u8?token=" + token,
		"title": cam.Name,
	})
}

func castBase(r *http.Request) string {
	_, port, err := net.SplitHostPort(r.Host)
	if err != nil || port == "" {
		port = "8787"
	}
	urls := LANURLs("0.0.0.0:" + port)
	for _, u := range urls {
		if !strings.Contains(u, "127.0.0.1") {
			return strings.TrimRight(u, "/")
		}
	}
	if len(urls) > 0 {
		return strings.TrimRight(urls[0], "/")
	}
	return "http://" + r.Host
}

func (s *Server) grant(token string) (castGrant, bool) {
	s.casts.mu.Lock()
	defer s.casts.mu.Unlock()
	g, ok := s.casts.grants[token]
	if !ok || time.Now().After(g.until) {
		return castGrant{}, false
	}
	return g, true
}

func (s *Server) castPlaylist(w http.ResponseWriter, r *http.Request) {
	g, ok := s.grant(r.URL.Query().Get("token"))
	if !ok || s.relay == nil {
		http.Error(w, "expired", http.StatusForbidden)
		return
	}
	upstream := s.relay.APIBase() + "/api/stream.m3u8?src=" + url.QueryEscape(g.stream)
	res, err := http.Get(upstream)
	if err != nil || res.StatusCode >= 300 {
		if res != nil {
			res.Body.Close()
		}
		http.Error(w, "no playlist", http.StatusBadGateway)
		return
	}
	defer res.Body.Close()
	raw, _ := io.ReadAll(io.LimitReader(res.Body, 1<<20))
	base := castBase(r)
	token := r.URL.Query().Get("token")
	var b strings.Builder
	for _, line := range strings.Split(string(raw), "\n") {
		trim := strings.TrimSpace(line)
		if trim == "" || strings.HasPrefix(trim, "#") {
			b.WriteString(line)
			b.WriteByte('\n')
			continue
		}
		b.WriteString(base + "/cast/media?token=" + token + "&u=" + url.QueryEscape(trim))
		b.WriteByte('\n')
	}
	w.Header().Set("Content-Type", "application/vnd.apple.mpegurl")
	w.Header().Set("Access-Control-Allow-Origin", "*")
	_, _ = io.WriteString(w, b.String())
}

func (s *Server) castMedia(w http.ResponseWriter, r *http.Request) {
	if _, ok := s.grant(r.URL.Query().Get("token")); !ok || s.relay == nil {
		http.Error(w, "expired", http.StatusForbidden)
		return
	}
	target := r.URL.Query().Get("u")
	if target == "" {
		http.Error(w, "missing", http.StatusBadRequest)
		return
	}
	if !strings.HasPrefix(target, "http") {
		target = s.relay.APIBase() + "/" + strings.TrimPrefix(target, "/")
	}
	req, err := http.NewRequestWithContext(r.Context(), http.MethodGet, target, nil)
	if err != nil {
		http.Error(w, "bad url", http.StatusBadRequest)
		return
	}
	res, err := http.DefaultClient.Do(req)
	if err != nil {
		http.Error(w, "upstream", http.StatusBadGateway)
		return
	}
	defer res.Body.Close()
	for k, vs := range res.Header {
		if strings.EqualFold(k, "Content-Type") || strings.EqualFold(k, "Content-Length") {
			for _, v := range vs {
				w.Header().Add(k, v)
			}
		}
	}
	w.Header().Set("Access-Control-Allow-Origin", "*")
	w.WriteHeader(res.StatusCode)
	_, _ = io.Copy(w, res.Body)
}
