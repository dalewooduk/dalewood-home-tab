package server

import (
	"context"
	"errors"
	"io"
	"net/http"
	"os"
	"strings"
	"sync"
	"time"

	"dalewood.farm/cameras/internal/isapi"
	"dalewood.farm/cameras/internal/relay"
)

// authGate stops repeat logins after a camera refuses a password.
// Hikvision counts every attempt, and a lockout lasts longer if you keep trying.
type authGate struct {
	mu   sync.Mutex
	hold map[string]gateHold
}

type gateHold struct {
	until   time.Time
	msg     string
	okUntil time.Time
}

func (g *authGate) blocked(host string) (string, time.Duration, bool) {
	g.mu.Lock()
	defer g.mu.Unlock()
	h, ok := g.hold[host]
	if !ok || !time.Now().Before(h.until) {
		return "", 0, false
	}
	return h.msg, time.Until(h.until), true
}

func (g *authGate) block(host, msg string, d time.Duration) {
	if d < time.Second {
		d = time.Second
	}
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.hold == nil {
		g.hold = map[string]gateHold{}
	}
	cur := g.hold[host]
	until := time.Now().Add(d)
	if until.Before(cur.until) {
		until = cur.until
		if cur.msg != "" {
			msg = cur.msg
		}
	}
	cur.until = until
	cur.msg = msg
	cur.okUntil = time.Time{}
	g.hold[host] = cur
}

func (g *authGate) markOK(host string, ttl time.Duration) {
	g.mu.Lock()
	defer g.mu.Unlock()
	if g.hold == nil {
		g.hold = map[string]gateHold{}
	}
	g.hold[host] = gateHold{okUntil: time.Now().Add(ttl)}
}

func (g *authGate) fresh(host string) bool {
	g.mu.Lock()
	defer g.mu.Unlock()
	h, ok := g.hold[host]
	return ok && time.Now().Before(h.okUntil)
}

func (g *authGate) clear(host string) {
	g.mu.Lock()
	defer g.mu.Unlock()
	delete(g.hold, host)
}

// noteAuth records a refused login and stops the live stream so go2rtc
// does not keep sending the password. ok is true when this was an auth failure.
func (s *Server) noteAuth(host, id string, err error) (string, time.Duration, bool) {
	var lock *isapi.LockError
	if errors.As(err, &lock) {
		wait := lock.UnlockAfter
		if lock.Locked && wait <= 0 {
			wait = 30 * time.Minute
		}
		if !lock.Locked {
			wait = 60 * time.Second
		}
		if wait < 45*time.Second {
			wait = 45 * time.Second
		}
		s.gate.block(host, lock.Error(), wait)
		s.stopStreams(id)
		return lock.Error(), wait, true
	}
	if errors.Is(err, isapi.ErrAuth) {
		msg := "The camera did not accept that username or password. This page will wait a minute before trying again so the camera does not lock you out."
		s.gate.block(host, msg, 60*time.Second)
		s.stopStreams(id)
		return msg, 60 * time.Second, true
	}
	return "", 0, false
}

func (s *Server) rejectIfBlocked(w http.ResponseWriter, host string) bool {
	msg, wait, blocked := s.gate.blocked(host)
	if !blocked {
		return false
	}
	writeRetry(w, msg, wait)
	return true
}

func (s *Server) stopStreams(id string) {
	if s.relay == nil || id == "" {
		return
	}
	s.relay.Forget(id)
	ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
	defer cancel()
	_ = s.relay.Release(ctx, id, "sub")
	_ = s.relay.Release(ctx, id, "main")
}

func (s *Server) watchVideoLog() {
	if s.relay == nil {
		return
	}
	path := s.relay.LogPath()
	var offset int64
	if info, err := os.Stat(path); err == nil {
		offset = info.Size()
	}
	tick := time.NewTicker(time.Second)
	defer tick.Stop()
	for {
		select {
		case <-s.stop:
			return
		case <-tick.C:
			offset = s.readNewLog(path, offset)
		}
	}
}

func (s *Server) readNewLog(path string, offset int64) int64 {
	f, err := os.Open(path)
	if err != nil {
		return offset
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil {
		return offset
	}
	if info.Size() < offset {
		offset = 0
	}
	if info.Size() == offset {
		return offset
	}
	if _, err := f.Seek(offset, io.SeekStart); err != nil {
		return offset
	}
	b, err := io.ReadAll(io.LimitReader(f, info.Size()-offset))
	if err != nil || len(b) == 0 {
		return offset
	}
	text := string(b)
	last := strings.LastIndex(text, "\n")
	if last < 0 {
		return offset
	}
	for _, line := range strings.Split(text[:last], "\n") {
		host, ok := relay.AuthFailureHost(line)
		if !ok {
			continue
		}
		s.quarantine(host, line)
	}
	return offset + int64(last+1)
}

func (s *Server) quarantine(host, line string) {
	msg := "The camera refused the password. Live view is paused so it is not locked out. Save the correct password, then open the camera again."
	for _, cam := range s.store.Cameras() {
		if host != "" && cam.Host != host && !strings.Contains(line, cam.ID) {
			continue
		}
		if host == "" && !strings.Contains(line, cam.ID) && s.gate.fresh(cam.Host) {
			continue
		}
		if _, _, blocked := s.gate.blocked(cam.Host); !blocked {
			s.gate.block(cam.Host, msg, 60*time.Second)
		}
		s.stopStreams(cam.ID)
	}
}
