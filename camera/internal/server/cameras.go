package server

import (
	"context"
	"errors"
	"fmt"
	"net"
	"net/http"
	"strconv"
	"strings"
	"time"

	"dalewood.farm/cameras/internal/config"
	"dalewood.farm/cameras/internal/discovery"
	"dalewood.farm/cameras/internal/isapi"
)

type cameraIn struct {
	Name         string  `json:"name"`
	Host         string  `json:"host"`
	HTTPPort     int     `json:"httpPort"`
	RTSPPort     int     `json:"rtspPort"`
	Username     string  `json:"username"`
	Password     *string `json:"password"`
	Channel      int     `json:"channel"`
	Note         string  `json:"note"`
	RTSPMainPath string  `json:"rtspMainPath"`
	RTSPSubPath  string  `json:"rtspSubPath"`
	Model        string  `json:"model"`
	Serial       string  `json:"serial"`
	Firmware     string  `json:"firmware"`
	DeviceType   string  `json:"deviceType"`
	PTZ          *bool   `json:"ptz"`
	Focus        *bool   `json:"focus"`
	Iris         *bool   `json:"iris"`
	MaxPresets   int     `json:"maxPresets"`
	OpticalZoom  int     `json:"opticalZoom"`
}

func (s *Server) listCameras(w http.ResponseWriter, r *http.Request) {
	cams := s.store.Cameras()
	out := make([]config.Public, 0, len(cams))
	for _, c := range cams {
		out = append(out, c.Public())
	}
	writeJSON(w, http.StatusOK, out)
}

func (s *Server) createCamera(w http.ResponseWriter, r *http.Request) {
	var in cameraIn
	if err := readJSON(r, &in); err != nil {
		writeErr(w, http.StatusBadRequest, "Could not read the camera details.")
		return
	}
	cam, err := cleanCamera(in, nil)
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	cam.ID = newID()
	if err := s.store.Put(cam); err != nil {
		writeErr(w, http.StatusInternalServerError, "Could not save the camera.")
		return
	}
	writeJSON(w, http.StatusOK, cam.Public())
}

func (s *Server) updateCamera(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	prev, ok := s.store.Get(id)
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	var in cameraIn
	if err := readJSON(r, &in); err != nil {
		writeErr(w, http.StatusBadRequest, "Could not read the camera details.")
		return
	}
	cam, err := cleanCamera(in, &prev)
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	credsChanged := cam.Password != prev.Password || cam.Host != prev.Host || cam.Username != prev.Username ||
		cam.RTSPPort != prev.RTSPPort || cam.RTSPMainPath != prev.RTSPMainPath || cam.RTSPSubPath != prev.RTSPSubPath ||
		cam.Channel != prev.Channel
	if err := s.store.Put(cam); err != nil {
		writeErr(w, http.StatusInternalServerError, "Could not save the camera.")
		return
	}
	if credsChanged {
		// Drop the paused login and the old video stream so the new password
		// is used without closing the program.
		s.gate.clear(prev.Host)
		s.gate.clear(cam.Host)
		s.stopStreams(cam.ID)
	}
	writeJSON(w, http.StatusOK, cam.Public())
}

func (s *Server) deleteCamera(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if s.relay != nil {
		ctx, cancel := context.WithTimeout(r.Context(), 3*time.Second)
		_ = s.relay.Release(ctx, id, "sub")
		_ = s.relay.Release(ctx, id, "main")
		cancel()
	}
	if err := s.store.Delete(id); err != nil {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	writeJSON(w, http.StatusOK, map[string]any{"ok": true})
}

func (s *Server) testCamera(w http.ResponseWriter, r *http.Request) {
	var in struct {
		cameraIn
		ID string `json:"id"`
	}
	if err := readJSON(r, &in); err != nil {
		writeErr(w, http.StatusBadRequest, "Could not read the camera details.")
		return
	}
	var prev *config.Camera
	if in.ID != "" {
		if p, ok := s.store.Get(in.ID); ok {
			prev = &p
		}
	}
	cam, err := cleanCamera(in.cameraIn, prev)
	if err != nil {
		writeErr(w, http.StatusBadRequest, err.Error())
		return
	}
	if s.rejectIfBlocked(w, cam.Host) {
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 12*time.Second)
	defer cancel()
	info, err := s.client(cam).Probe(ctx, cam.Channel)
	if err != nil {
		if msg, wait, ok := s.noteAuth(cam.Host, cam.ID, err); ok {
			writeRetry(w, msg, wait)
			return
		}
		writeErr(w, http.StatusBadGateway, friendlyProbeErr(err, cam.HTTPPort))
		return
	}
	s.gate.markOK(cam.Host, 15*time.Minute)
	rtsp := isapi.Reachable(ctx, cam.Host, cam.RTSPPort)
	suggested := isapi.SuggestedName(cam.Name, info.Name, info.Model)
	if prev != nil {
		prev.Model = info.Model
		prev.Serial = info.Serial
		prev.Firmware = info.Firmware
		prev.DeviceType = info.DeviceType
		prev.PTZ = &info.PTZ
		prev.Focus = info.Focus
		prev.Iris = info.Iris
		prev.MaxPresets = info.MaxPresets
		prev.OpticalZoom = info.OpticalZoom
		if suggested != "" && suggested != prev.Name {
			prev.Name = suggested
		}
		_ = s.store.Put(*prev)
	}
	writeJSON(w, http.StatusOK, map[string]any{
		"ok": true, "model": info.Model, "serial": info.Serial, "firmware": info.Firmware,
		"name": info.Name, "suggestedName": suggested, "ptz": info.PTZ, "focus": info.Focus, "iris": info.Iris,
		"maxPresets": info.MaxPresets, "opticalZoom": info.OpticalZoom,
		"rtspReachable": rtsp, "message": describeProbe(info, rtsp, cam.RTSPPort),
	})
}

func (s *Server) discover(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 4*time.Second)
	defer cancel()
	opt := discovery.Options{Timeout: 2500 * time.Millisecond}
	if s.farm != nil {
		opt.ExtraSADP = []string{s.farm.SADPAddr()}
		opt.ExtraONVIF = []string{s.farm.ONVIFAddr()}
	}
	found, _ := discovery.Discover(ctx, opt)
	if s.farm != nil {
		for _, d := range s.farm.Devices() {
			found = append(found, discovery.Device{
				Model: d.Model, Name: d.Name, IP: d.IP, HTTPPort: d.HTTPPort, SDKPort: d.SDKPort,
				Serial: d.Serial, MAC: d.MAC, Source: "simulator", Username: d.Username,
				Password: d.Password, Note: d.Note, Activated: d.Activated,
			})
		}
	}
	writeJSON(w, http.StatusOK, discovery.Merge(found))
}

func (s *Server) capabilities(w http.ResponseWriter, r *http.Request) {
	cam, ok := s.store.Get(r.PathValue("id"))
	if !ok {
		writeErr(w, http.StatusNotFound, "That camera is not in the list.")
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 12*time.Second)
	defer cancel()
	info, err := s.client(cam).Probe(ctx, cam.Channel)
	if err != nil {
		writeErr(w, http.StatusBadGateway, friendlyProbeErr(err, cam.HTTPPort))
		return
	}
	cam.Model, cam.Serial, cam.Firmware, cam.DeviceType = info.Model, info.Serial, info.Firmware, info.DeviceType
	cam.PTZ, cam.Focus, cam.Iris = &info.PTZ, info.Focus, info.Iris
	cam.MaxPresets, cam.OpticalZoom = info.MaxPresets, info.OpticalZoom
	_ = s.store.Put(cam)
	writeJSON(w, http.StatusOK, cam.Public())
}

func cleanCamera(in cameraIn, prev *config.Camera) (config.Camera, error) {
	name := strings.TrimSpace(in.Name)
	if name == "" {
		return config.Camera{}, errors.New("Give the camera a name, for example Yard Dome.")
	}
	if len([]rune(name)) > 60 {
		name = string([]rune(name)[:60])
	}
	host := strings.TrimSpace(in.Host)
	host = strings.TrimPrefix(host, "http://")
	host = strings.TrimPrefix(host, "https://")
	if i := strings.Index(host, "/"); i >= 0 {
		host = host[:i]
	}
	if h, p, err := net.SplitHostPort(host); err == nil {
		host = h
		if p == "8000" {
			return config.Camera{}, errors.New(isapi.SDKPortWarning(8000))
		}
		if in.HTTPPort == 0 || in.HTTPPort == 80 {
			if n, err := strconv.Atoi(p); err == nil {
				in.HTTPPort = n
			}
		}
	}
	if host == "" {
		return config.Camera{}, errors.New("Enter the camera's IP address, for example 192.168.1.100.")
	}
	if in.HTTPPort == 8000 {
		return config.Camera{}, errors.New(isapi.SDKPortWarning(8000))
	}
	httpPort := isapi.NormHTTPPort(in.HTTPPort)
	rtspPort := isapi.NormRTSPPort(in.RTSPPort)
	if httpPort > 65535 || rtspPort > 65535 || httpPort < 1 || rtspPort < 1 {
		return config.Camera{}, errors.New("That port number is not valid.")
	}
	pass := ""
	if in.Password != nil {
		pass = *in.Password
	} else if prev != nil {
		pass = prev.Password
	}
	user := strings.TrimSpace(in.Username)
	if user == "" {
		user = "admin"
	}
	c := config.Camera{
		Name: name, Host: host, HTTPPort: httpPort, RTSPPort: rtspPort,
		Username: user, Password: pass, Channel: isapi.NormChannel(in.Channel),
		Note:         strings.TrimSpace(in.Note),
		RTSPMainPath: strings.TrimSpace(in.RTSPMainPath), RTSPSubPath: strings.TrimSpace(in.RTSPSubPath),
		Model: strings.TrimSpace(in.Model), Serial: strings.TrimSpace(in.Serial),
		Firmware: strings.TrimSpace(in.Firmware), DeviceType: strings.TrimSpace(in.DeviceType),
		PTZ: in.PTZ, Focus: in.Focus, Iris: in.Iris, MaxPresets: in.MaxPresets, OpticalZoom: in.OpticalZoom,
	}
	if prev != nil {
		c.ID = prev.ID
		if c.RTSPMainPath == "" {
			c.RTSPMainPath = prev.RTSPMainPath
		}
		if c.RTSPSubPath == "" {
			c.RTSPSubPath = prev.RTSPSubPath
		}
		if c.Model == "" {
			c.Model = prev.Model
		}
		if c.Serial == "" {
			c.Serial = prev.Serial
		}
		if c.Firmware == "" {
			c.Firmware = prev.Firmware
		}
		if c.DeviceType == "" {
			c.DeviceType = prev.DeviceType
		}
		if c.PTZ == nil {
			c.PTZ = prev.PTZ
		}
		if c.Focus == nil {
			c.Focus = prev.Focus
		}
		if c.Iris == nil {
			c.Iris = prev.Iris
		}
		if c.MaxPresets == 0 {
			c.MaxPresets = prev.MaxPresets
		}
		if c.OpticalZoom == 0 {
			c.OpticalZoom = prev.OpticalZoom
		}
	}
	return c, nil
}

func (s *Server) client(cam config.Camera) *isapi.Client {
	return &isapi.Client{Host: cam.Host, HTTPPort: cam.HTTPPort, Username: cam.Username, Password: cam.Password}
}

func friendlyProbeErr(err error, httpPort int) string {
	var lock *isapi.LockError
	switch {
	case errors.As(err, &lock):
		return lock.Error()
	case errors.Is(err, isapi.ErrAuth):
		return "The camera did not accept that username and password."
	case errors.Is(err, isapi.ErrUnreachable):
		msg := "Could not reach the camera. Check it is switched on, on the same WiFi, and that the IP address is right."
		if w := isapi.SDKPortWarning(httpPort); w != "" {
			msg += " " + w
		}
		return msg
	default:
		return "Could not talk to the camera. " + err.Error()
	}
}

func describeProbe(info isapi.DeviceInfo, rtsp bool, rtspPort int) string {
	model := info.Model
	if model == "" {
		model = "the camera"
	}
	var b strings.Builder
	fmt.Fprintf(&b, "Connected to %s", model)
	if info.Serial != "" {
		fmt.Fprintf(&b, ", serial %s", info.Serial)
	}
	b.WriteString(". ")
	if info.PTZ {
		b.WriteString("Pan, tilt and zoom are available")
		if info.Focus != nil && *info.Focus {
			b.WriteString(", including focus")
		}
		if info.Iris != nil && *info.Iris {
			b.WriteString(" and iris")
		}
		b.WriteString(".")
		if info.OpticalZoom > 0 {
			fmt.Fprintf(&b, " %d× optical zoom.", info.OpticalZoom)
		}
		if info.MaxPresets > 0 {
			fmt.Fprintf(&b, " %d preset slots.", info.MaxPresets)
		}
	} else {
		b.WriteString("This camera does not pan or tilt.")
	}
	if rtsp {
		fmt.Fprintf(&b, " RTSP port %d is open.", rtspPort)
	} else {
		fmt.Fprintf(&b, " Could not open RTSP port %d. On the camera, turn RTSP on (usually port 554).", rtspPort)
	}
	return b.String()
}
