package server

import (
	"crypto/rand"
	"crypto/subtle"
	"encoding/json"
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"sync"
	"time"

	"github.com/skip2/go-qrcode"
)

const pairTTL = 15 * time.Minute

type pairState struct {
	mu    sync.Mutex
	code  string
	until time.Time
	fails int
	pause time.Time
}

func (p *pairState) current() (string, time.Time) {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.code == "" || time.Now().After(p.until) {
		p.code = newPairCode()
		p.until = time.Now().Add(pairTTL)
		p.fails = 0
	}
	return p.code, p.until
}

func (p *pairState) check(code string) bool {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.code == "" || time.Now().After(p.until) || time.Now().Before(p.pause) {
		return false
	}
	ok := subtle.ConstantTimeCompare([]byte(code), []byte(p.code)) == 1
	if !ok {
		p.fails++
		if p.fails >= 8 {
			p.pause = time.Now().Add(time.Minute)
			p.fails = 0
		}
	}
	return ok
}

func newPairCode() string {
	var b [4]byte
	_, _ = rand.Read(b[:])
	n := int(b[0])<<16 | int(b[1])<<8 | int(b[2])
	return fmt.Sprintf("%06d", n%1000000)
}

func (s *Server) tvInfo(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]any{
		"name":    "Dalewood Farm Cameras",
		"version": Version,
		"demo":    s.demo,
	})
}

func (s *Server) tvCode(w http.ResponseWriter, r *http.Request) {
	code, until := s.pairs.current()
	writeJSON(w, http.StatusOK, map[string]any{
		"code":      code,
		"expiresIn": int(time.Until(until).Seconds()),
		"apk":       "/Dalewood-Farm-Cameras.apk",
	})
}

func (s *Server) tvQR(w http.ResponseWriter, r *http.Request) {
	code, _ := s.pairs.current()
	host := r.Host
	if host == "" {
		host = "127.0.0.1:8787"
	}
	text := fmt.Sprintf("dalewood://pair?host=%s&code=%s", host, code)
	png, err := qrcode.Encode(text, qrcode.Medium, 280)
	if err != nil {
		http.Error(w, "qr", http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "image/png")
	w.Header().Set("Cache-Control", "no-store")
	_, _ = w.Write(png)
}

func (s *Server) tvExport(w http.ResponseWriter, r *http.Request) {
	code := r.URL.Query().Get("code")
	if code == "" && r.Body != nil {
		var body struct {
			Code string `json:"code"`
		}
		_ = json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20)).Decode(&body)
		code = body.Code
	}
	if !s.pairs.check(code) {
		writeErr(w, http.StatusForbidden, "That pairing code is not right, or it has expired. Look at the house PC and try the code on the screen.")
		return
	}
	type row struct {
		ID           string `json:"id"`
		Name         string `json:"name"`
		Host         string `json:"host"`
		HTTPPort     int    `json:"httpPort"`
		RTSPPort     int    `json:"rtspPort"`
		Username     string `json:"username"`
		Password     string `json:"password"`
		Channel      int    `json:"channel"`
		Model        string `json:"model,omitempty"`
		RTSPMainPath string `json:"rtspMainPath,omitempty"`
		RTSPSubPath  string `json:"rtspSubPath,omitempty"`
	}
	out := make([]row, 0)
	for _, c := range s.store.Cameras() {
		out = append(out, row{
			ID: c.ID, Name: c.Name, Host: c.Host, HTTPPort: c.HTTPPort, RTSPPort: c.RTSPPort,
			Username: c.Username, Password: c.Password, Channel: c.Channel, Model: c.Model,
			RTSPMainPath: c.RTSPMainPath, RTSPSubPath: c.RTSPSubPath,
		})
	}
	writeJSON(w, http.StatusOK, map[string]any{"demo": s.demo, "cameras": out})
}

func (s *Server) serveApk(w http.ResponseWriter, r *http.Request) {
	for _, p := range []string{
		"dist/Dalewood-Farm-Cameras.apk",
		filepath.Join(s.dataDir(), "..", "dist", "Dalewood-Farm-Cameras.apk"),
	} {
		f, err := os.Open(p)
		if err != nil {
			continue
		}
		defer f.Close()
		st, err := f.Stat()
		if err != nil {
			return
		}
		w.Header().Set("Content-Type", "application/vnd.android.package-archive")
		w.Header().Set("Content-Disposition", `attachment; filename="Dalewood-Farm-Cameras.apk"`)
		http.ServeContent(w, r, "Dalewood-Farm-Cameras.apk", st.ModTime(), f)
		return
	}
	http.Error(w, "The Fire TV app is not in the dist folder on this PC yet.", http.StatusNotFound)
}

func (s *Server) beaconLoop() {
	conn, err := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4zero, Port: 0})
	if err != nil {
		return
	}
	defer conn.Close()
	enableBroadcast(conn)
	dest, err := net.ResolveUDPAddr("udp4", "255.255.255.255:47878")
	if err != nil {
		return
	}
	_, port, _ := net.SplitHostPort(s.listen)
	if port == "" {
		port = "8787"
	}
	nport, _ := strconv.Atoi(port)
	msg := []byte(fmt.Sprintf(`DALEWOOD {"name":"Dalewood Farm Cameras","port":%d}`, nport))
	tick := time.NewTicker(3 * time.Second)
	defer tick.Stop()
	_, _ = conn.WriteToUDP(msg, dest)
	for {
		select {
		case <-s.stop:
			return
		case <-tick.C:
			_, _ = conn.WriteToUDP(msg, dest)
		}
	}
}
