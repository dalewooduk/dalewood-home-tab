// Package mock is a Hikvision ISAPI, SADP and ONVIF stand-in for the cameras
// that are not on this network. The Yard Dome reports as a DS-2DE4A225IW-DE.
package mock

import (
	"context"
	"crypto/md5"
	"encoding/hex"
	"encoding/xml"
	"fmt"
	"image"
	"image/color"
	"image/jpeg"
	"io"
	"net"
	"net/http"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
)

// Recorded is one HTTP call the simulator received.
type Recorded struct {
	Method string
	Path   string
	Body   string
	Authed bool
	At     time.Time
}

// Camera is one simulated Hikvision device.
type Camera struct {
	Name        string
	Model       string
	Serial      string
	Firmware    string
	DeviceType  string
	MAC         string
	Note        string
	Username    string
	Password    string
	PTZ         bool
	Focus       bool
	Iris        bool
	MaxPresets  int
	OpticalZoom int
	SimName     string
	MainLavfi   string
	SubLavfi    string
	Presets     map[int]string

	mu          sync.Mutex
	addr        string
	srv         *http.Server
	reqs        []Recorded
	nonces      map[string]time.Time
	lockSeconds int
	pan         int
	tilt        int
	zoom        int
	focus       int
	iris        int
	lastGoto    int
	ircutMode   string
	ircutLevel  string
	ircutTime   string
	ispOnly     bool
	ispMode     string
}

// UseISPMode makes this stand-in reject the IR-cut page and answer with ISP mode instead.
func (c *Camera) UseISPMode() {
	c.mu.Lock()
	c.ispOnly = true
	if c.ispMode == "" {
		c.ispMode = "auto"
	}
	c.mu.Unlock()
}

// Farm is the set of simulated cameras plus their discovery sockets.
type Farm struct {
	cams       []*Camera
	sadp       *net.UDPConn
	onvif      *net.UDPConn
	sadpAddr   string
	onvifAddr  string
	cancelDisc context.CancelFunc
}

// Demo builds the four farm cameras. Nothing listens until Start.
func Demo() *Farm {
	return &Farm{cams: []*Camera{
		{
			Name: "Yard Dome", Model: "DS-2DE4A225IW-DE", Serial: "DS-2DE4A2252024YW01",
			Firmware: "V5.7.21", DeviceType: "IPDome", MAC: "A4-14-37-10-01-64",
			Note: "House yard", Username: "admin", Password: "farm-demo",
			PTZ: true, Focus: true, Iris: true, MaxPresets: 300, OpticalZoom: 25,
			SimName:   "yard",
			MainLavfi: "testsrc2=size=1280x720:rate=15", SubLavfi: "testsrc2=size=640x360:rate=12",
			Presets: map[int]string{1: "Gate", 2: "Feeders", 3: "Yard", 4: "Home"},
		},
		{
			Name: "Lower Barn", Model: "DS-2DE4A225IW-DE", Serial: "DS-2DE4A2252024LB02",
			Firmware: "V5.7.21", DeviceType: "IPDome", MAC: "A4-14-37-10-01-65",
			Note: "Lower barn, over the wireless bridge", Username: "admin", Password: "farm-demo",
			PTZ: true, Focus: true, Iris: true, MaxPresets: 300, OpticalZoom: 25,
			SimName:   "barn",
			MainLavfi: "smptebars=size=1280x720:rate=15", SubLavfi: "smptebars=size=640x360:rate=12",
			Presets: map[int]string{1: "Door", 2: "Stalls", 3: "Water"},
		},
		{
			Name: "Top Field", Model: "DS-2CD2347G2-LU", Serial: "DS-2CD2347G22024TF03",
			Firmware: "V5.7.15", DeviceType: "IPCamera", MAC: "A4-14-37-10-01-66",
			Note: "Top field", Username: "admin", Password: "farm-demo",
			PTZ: false, Focus: false, Iris: false,
			SimName:   "field",
			MainLavfi: "rgbtestsrc=size=1280x720:rate=15", SubLavfi: "rgbtestsrc=size=640x360:rate=12",
			Presets: map[int]string{},
		},
		{
			Name: "Lane Gate", Model: "DS-2DE3A400IW-DE", Serial: "DS-2DE3A4002024LG04",
			Firmware: "V5.5.80", DeviceType: "IPDome", MAC: "A4-14-37-10-01-67",
			Note: "Lane", Username: "admin", Password: "farm-demo",
			PTZ: true, Focus: true, Iris: false, MaxPresets: 300, OpticalZoom: 4,
			SimName:   "lane",
			MainLavfi: "testsrc=size=1280x720:rate=15", SubLavfi: "testsrc=size=640x360:rate=12",
			Presets: map[int]string{1: "Lane", 2: "Gate post"},
		},
	}}
}

// Start listens for ISAPI, SADP and ONVIF on localhost.
func (f *Farm) Start() error {
	for _, c := range f.cams {
		if c.Presets == nil {
			c.Presets = map[int]string{}
		}
		c.nonces = map[string]time.Time{}
		ln, err := net.Listen("tcp", "0.0.0.0:0")
		if err != nil {
			f.Close()
			return err
		}
		c.addr = ln.Addr().String()
		c.srv = &http.Server{Handler: c.handler(), ReadHeaderTimeout: 5 * time.Second}
		go c.srv.Serve(ln)
	}
	sadp, err := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1), Port: 0})
	if err != nil {
		f.Close()
		return err
	}
	onvif, err := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1), Port: 0})
	if err != nil {
		sadp.Close()
		f.Close()
		return err
	}
	f.sadp, f.onvif = sadp, onvif
	f.sadpAddr = sadp.LocalAddr().String()
	f.onvifAddr = onvif.LocalAddr().String()
	ctx, cancel := context.WithCancel(context.Background())
	f.cancelDisc = cancel
	go f.serveSADP(ctx, sadp)
	go f.serveONVIF(ctx, onvif)
	return nil
}

// Close stops every listener.
func (f *Farm) Close() {
	if f.cancelDisc != nil {
		f.cancelDisc()
	}
	if f.sadp != nil {
		f.sadp.Close()
	}
	if f.onvif != nil {
		f.onvif.Close()
	}
	for _, c := range f.cams {
		if c.srv != nil {
			ctx, cancel := context.WithTimeout(context.Background(), time.Second)
			_ = c.srv.Shutdown(ctx)
			cancel()
		}
	}
}

// Cameras returns the simulated devices.
func (f *Farm) Cameras() []*Camera { return f.cams }

// ByName finds a camera.
func (f *Farm) ByName(name string) *Camera {
	for _, c := range f.cams {
		if c.Name == name {
			return c
		}
	}
	return nil
}

// SADPAddr is the host:port tests and demo discovery should probe directly.
func (f *Farm) SADPAddr() string { return f.sadpAddr }

// ONVIFAddr is the ONVIF WS-Discovery socket.
func (f *Farm) ONVIFAddr() string { return f.onvifAddr }

// Sighting is a simulator camera as discovery should present it.
// IP is the address that actually answers ISAPI, so Add works in one step.
type Sighting struct {
	Model     string
	Name      string
	IP        string
	HTTPPort  int
	SDKPort   int
	Serial    string
	MAC       string
	Username  string
	Password  string
	Note      string
	Activated bool
}

// Devices is the discovery list for the in-process simulator.
func (f *Farm) Devices() []Sighting {
	out := make([]Sighting, 0, len(f.cams))
	for _, c := range f.cams {
		out = append(out, Sighting{
			Model: c.Model, Name: c.Name, IP: c.Host(), HTTPPort: c.Port(), SDKPort: 8000,
			Serial: c.Serial, MAC: c.MAC, Username: c.Username, Password: c.Password,
			Note: c.Note, Activated: true,
		})
	}
	return out
}

// Addr is host:port for ISAPI.
func (c *Camera) Addr() string { return c.addr }

// Host is the listen address.
func (c *Camera) Host() string {
	h, _, _ := net.SplitHostPort(c.addr)
	if h == "" || h == "0.0.0.0" || h == "::" {
		return "127.0.0.1"
	}
	return h
}

// Port is the ISAPI/web port (not 8000).
func (c *Camera) Port() int {
	_, p, _ := net.SplitHostPort(c.addr)
	n, _ := strconv.Atoi(p)
	return n
}

// SetLock makes every login answer with a Hikvision lockout body.
// seconds is the unlockTime the camera would report.
func (c *Camera) SetLock(seconds int) {
	c.mu.Lock()
	c.lockSeconds = seconds
	c.mu.Unlock()
}

// RequestCount is how many HTTP calls have arrived, including rejected logins.
func (c *Camera) RequestCount() int {
	c.mu.Lock()
	defer c.mu.Unlock()
	return len(c.reqs)
}

// Requests returns a copy of the call log.
func (c *Camera) Requests() []Recorded {
	c.mu.Lock()
	defer c.mu.Unlock()
	return append([]Recorded(nil), c.reqs...)
}

// Move is the last continuous pan, tilt and zoom this stand-in received.
func (c *Camera) Move() (pan, tilt, zoom int) {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.pan, c.tilt, c.zoom
}

// LastAuthed returns the latest authenticated call whose path equals path.
func (c *Camera) LastAuthed(method, path string) (Recorded, bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	for i := len(c.reqs) - 1; i >= 0; i-- {
		r := c.reqs[i]
		if r.Authed && r.Method == method && r.Path == path {
			return r, true
		}
	}
	return Recorded{}, false
}

func (c *Camera) record(method, path, body string, authed bool) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.reqs = append(c.reqs, Recorded{Method: method, Path: path, Body: body, Authed: authed, At: time.Now()})
	if len(c.reqs) > 300 {
		c.reqs = c.reqs[len(c.reqs)-300:]
	}
}

func (c *Camera) handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /ISAPI/System/deviceInfo", c.authed(c.deviceInfo))
	mux.HandleFunc("GET /ISAPI/PTZCtrl/channels/{ch}/capabilities", c.authed(c.capabilities))
	mux.HandleFunc("PUT /ISAPI/PTZCtrl/channels/{ch}/continuous", c.authed(c.continuous))
	mux.HandleFunc("GET /ISAPI/PTZCtrl/channels/{ch}/presets", c.authed(c.listPresets))
	mux.HandleFunc("PUT /ISAPI/PTZCtrl/channels/{ch}/presets/{id}/goto", c.authed(c.gotoPreset))
	mux.HandleFunc("PUT /ISAPI/PTZCtrl/channels/{ch}/presets/{id}", c.authed(c.setPreset))
	mux.HandleFunc("PUT /ISAPI/System/Video/inputs/channels/{ch}/focus", c.authed(c.setFocus))
	mux.HandleFunc("PUT /ISAPI/System/Video/inputs/channels/{ch}/iris", c.authed(c.setIris))
	mux.HandleFunc("GET /ISAPI/Streaming/channels/{id}/picture", c.authed(c.picture))
	mux.HandleFunc("GET /ISAPI/Image/channels/{ch}/IrcutFilter", c.authed(c.getIrcut))
	mux.HandleFunc("PUT /ISAPI/Image/channels/{ch}/IrcutFilter", c.authed(c.putIrcut))
	mux.HandleFunc("GET /ISAPI/Image/channels/{ch}/ISPMode", c.authed(c.getISP))
	mux.HandleFunc("PUT /ISAPI/Image/channels/{ch}/ISPMode", c.authed(c.putISP))
	return mux
}

func (c *Camera) getIrcut(w http.ResponseWriter, r *http.Request) {
	c.mu.Lock()
	ispOnly := c.ispOnly
	mode, level, when := c.ircutMode, c.ircutLevel, c.ircutTime
	c.mu.Unlock()
	if ispOnly {
		http.NotFound(w, r)
		return
	}
	if mode == "" {
		mode = "auto"
	}
	if level == "" {
		level = "4"
	}
	if when == "" {
		when = "5"
	}
	w.Header().Set("Content-Type", "application/xml")
	fmt.Fprintf(w, `<?xml version="1.0" encoding="UTF-8"?>
<IrcutFilter version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
<IrcutFilterType>%s</IrcutFilterType>
<nightToDayFilterLevel>%s</nightToDayFilterLevel>
<nightToDayFilterTime>%s</nightToDayFilterTime>
</IrcutFilter>`, mode, level, when)
}

func (c *Camera) putIrcut(w http.ResponseWriter, r *http.Request) {
	body, _ := io.ReadAll(io.LimitReader(r.Body, 1<<20))
	mode := xmlValue(body, "IrcutFilterType")
	if mode != "day" && mode != "night" && mode != "auto" {
		http.Error(w, "bad mode", http.StatusBadRequest)
		return
	}
	c.mu.Lock()
	c.ircutMode = mode
	c.mu.Unlock()
	w.WriteHeader(http.StatusOK)
	fmt.Fprint(w, `<?xml version="1.0" encoding="UTF-8"?><ResponseStatus><statusCode>1</statusCode><statusString>OK</statusString></ResponseStatus>`)
}

func (c *Camera) getISP(w http.ResponseWriter, r *http.Request) {
	c.mu.Lock()
	mode := c.ispMode
	c.mu.Unlock()
	if mode == "" {
		mode = "auto"
	}
	w.Header().Set("Content-Type", "application/xml")
	fmt.Fprintf(w, `<?xml version="1.0" encoding="UTF-8"?>
<ISPMode version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
<mode>%s</mode>
</ISPMode>`, mode)
}

func (c *Camera) putISP(w http.ResponseWriter, r *http.Request) {
	body, _ := io.ReadAll(io.LimitReader(r.Body, 1<<20))
	mode := xmlValue(body, "mode")
	if mode == "" {
		mode = xmlValue(body, "ISPModeType")
	}
	if mode != "day" && mode != "night" && mode != "auto" {
		http.Error(w, "bad mode", http.StatusBadRequest)
		return
	}
	c.mu.Lock()
	c.ispMode = mode
	c.mu.Unlock()
	w.WriteHeader(http.StatusOK)
	fmt.Fprint(w, `<?xml version="1.0" encoding="UTF-8"?><ResponseStatus><statusCode>1</statusCode><statusString>OK</statusString></ResponseStatus>`)
}

func xmlValue(body []byte, tag string) string {
	re := regexp.MustCompile(`(?i)<` + regexp.QuoteMeta(tag) + `(?:\s[^>]*)?>([^<]*)</` + regexp.QuoteMeta(tag) + `>`)
	m := re.FindSubmatch(body)
	if m == nil {
		return ""
	}
	return strings.ToLower(strings.TrimSpace(string(m[1])))
}

func (c *Camera) authed(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(io.LimitReader(r.Body, 1<<20))
		r.Body.Close()
		ok := c.checkDigest(r)
		c.record(r.Method, r.URL.Path, string(body), ok)
		if !ok {
			c.challenge(w)
			return
		}
		r.Body = io.NopCloser(strings.NewReader(string(body)))
		next(w, r)
	}
}

func (c *Camera) challenge(w http.ResponseWriter) {
	nonce := strconv.FormatInt(time.Now().UnixNano(), 16)
	c.mu.Lock()
	c.nonces[nonce] = time.Now()
	c.mu.Unlock()
	w.Header().Set("WWW-Authenticate", fmt.Sprintf(
		`Digest realm="Hikvision", nonce="%s", qop="auth", opaque="dalewood", algorithm=MD5`, nonce))
	w.WriteHeader(http.StatusUnauthorized)
	c.mu.Lock()
	lockFor := c.lockSeconds
	c.mu.Unlock()
	if lockFor > 0 {
		fmt.Fprintf(w, `<?xml version="1.0" encoding="UTF-8"?><userCheck><statusValue>401</statusValue><statusString>Unauthorized</statusString><lockStatus>lock</lockStatus><unlockTime>%d</unlockTime><retryLoginTime>0</retryLoginTime></userCheck>`, lockFor)
		return
	}
	_, _ = w.Write([]byte(`<?xml version="1.0" encoding="UTF-8"?><ResponseStatus><statusCode>4</statusCode><statusString>Unauthorized</statusString></ResponseStatus>`))
}

func (c *Camera) checkDigest(r *http.Request) bool {
	h := r.Header.Get("Authorization")
	if !strings.HasPrefix(strings.ToLower(h), "digest ") {
		return false
	}
	p := parseKV(h[len("Digest "):])
	if p["username"] != c.Username || p["realm"] != "Hikvision" || p["nonce"] == "" || p["response"] == "" {
		return false
	}
	c.mu.Lock()
	_, known := c.nonces[p["nonce"]]
	c.mu.Unlock()
	if !known {
		return false
	}
	uri := p["uri"]
	if uri != r.URL.RequestURI() {
		return false
	}
	ha1 := md5hex(c.Username + ":" + p["realm"] + ":" + c.Password)
	ha2 := md5hex(r.Method + ":" + uri)
	var expect string
	if p["qop"] == "auth" {
		expect = md5hex(strings.Join([]string{ha1, p["nonce"], p["nc"], p["cnonce"], "auth", ha2}, ":"))
	} else {
		expect = md5hex(ha1 + ":" + p["nonce"] + ":" + ha2)
	}
	return expect == p["response"]
}

func (c *Camera) deviceInfo(w http.ResponseWriter, r *http.Request) {
	writeXML(w, http.StatusOK, fmt.Sprintf(`<?xml version="1.0" encoding="UTF-8"?>
<DeviceInfo version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
<deviceName>%s</deviceName>
<deviceID>%s</deviceID>
<model>%s</model>
<serialNumber>%s</serialNumber>
<macAddress>%s</macAddress>
<firmwareVersion>%s</firmwareVersion>
<deviceType>%s</deviceType>
</DeviceInfo>`, xmlEscape(c.Name), xmlEscape(c.Serial), xmlEscape(c.Model), xmlEscape(c.Serial), xmlEscape(c.MAC), xmlEscape(c.Firmware), xmlEscape(c.DeviceType)))
}

func (c *Camera) capabilities(w http.ResponseWriter, r *http.Request) {
	if !c.PTZ {
		writeXML(w, http.StatusForbidden, `<?xml version="1.0" encoding="UTF-8"?><ResponseStatus><statusCode>4</statusCode><statusString>Invalid Operation</statusString><subStatusCode>notSupport</subStatusCode></ResponseStatus>`)
		return
	}
	focus, iris := "false", "false"
	if c.Focus {
		focus = "true"
	}
	if c.Iris {
		iris = "true"
	}
	max := c.MaxPresets
	if max == 0 {
		max = 300
	}
	writeXML(w, http.StatusOK, fmt.Sprintf(`<?xml version="1.0" encoding="UTF-8"?>
<PTZChanelCap version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">
<ContinuousPanTiltSpace><XRange><Min>-100</Min><Max>100</Max></XRange><YRange><Min>-100</Min><Max>100</Max></YRange></ContinuousPanTiltSpace>
<ContinuousZoomSpace><ZRange><Min>-100</Min><Max>100</Max></ZRange></ContinuousZoomSpace>
<maxPresetNum>%d</maxPresetNum>
<isSupportPosition3D>true</isSupportPosition3D>
<isSupportFocus>%s</isSupportFocus>
<isSupportIris>%s</isSupportIris>
<opticalZoom>%d</opticalZoom>
</PTZChanelCap>`, max, focus, iris, c.OpticalZoom))
}

func (c *Camera) continuous(w http.ResponseWriter, r *http.Request) {
	if !c.PTZ {
		notSupport(w)
		return
	}
	var doc struct {
		Pan  int `xml:"pan"`
		Tilt int `xml:"tilt"`
		Zoom int `xml:"zoom"`
	}
	body, _ := io.ReadAll(r.Body)
	if err := xml.Unmarshal(body, &doc); err != nil {
		http.Error(w, "bad xml", http.StatusBadRequest)
		return
	}
	c.mu.Lock()
	c.pan, c.tilt, c.zoom = doc.Pan, doc.Tilt, doc.Zoom
	c.mu.Unlock()
	okStatus(w)
}

func (c *Camera) listPresets(w http.ResponseWriter, r *http.Request) {
	if !c.PTZ {
		notSupport(w)
		return
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	var b strings.Builder
	b.WriteString(`<?xml version="1.0" encoding="UTF-8"?><PTZPresetList version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">`)
	ids := make([]int, 0, len(c.Presets))
	for id := range c.Presets {
		ids = append(ids, id)
	}
	sortInts(ids)
	for _, id := range ids {
		fmt.Fprintf(&b, `<PTZPreset><id>%d</id><enabled>true</enabled><presetName>%s</presetName></PTZPreset>`, id, xmlEscape(c.Presets[id]))
	}
	b.WriteString(`</PTZPresetList>`)
	writeXML(w, http.StatusOK, b.String())
}

func (c *Camera) gotoPreset(w http.ResponseWriter, r *http.Request) {
	if !c.PTZ {
		notSupport(w)
		return
	}
	id, _ := strconv.Atoi(r.PathValue("id"))
	c.mu.Lock()
	_, ok := c.Presets[id]
	if ok {
		c.lastGoto = id
	}
	c.mu.Unlock()
	if !ok {
		notSupport(w)
		return
	}
	okStatus(w)
}

func (c *Camera) setPreset(w http.ResponseWriter, r *http.Request) {
	if !c.PTZ {
		notSupport(w)
		return
	}
	id, _ := strconv.Atoi(r.PathValue("id"))
	body, _ := io.ReadAll(r.Body)
	var doc struct {
		Name string `xml:"presetName"`
	}
	_ = xml.Unmarshal(body, &doc)
	if doc.Name == "" {
		doc.Name = fmt.Sprintf("Preset %d", id)
	}
	c.mu.Lock()
	c.Presets[id] = doc.Name
	c.mu.Unlock()
	okStatus(w)
}

func (c *Camera) setFocus(w http.ResponseWriter, r *http.Request) {
	if !c.Focus {
		notSupport(w)
		return
	}
	body, _ := io.ReadAll(r.Body)
	var doc struct {
		Focus int `xml:"focus"`
	}
	if err := xml.Unmarshal(body, &doc); err != nil {
		http.Error(w, "bad xml", http.StatusBadRequest)
		return
	}
	c.mu.Lock()
	c.focus = doc.Focus
	c.mu.Unlock()
	okStatus(w)
}

func (c *Camera) setIris(w http.ResponseWriter, r *http.Request) {
	if !c.Iris {
		notSupport(w)
		return
	}
	body, _ := io.ReadAll(r.Body)
	var doc struct {
		Iris int `xml:"iris"`
	}
	if err := xml.Unmarshal(body, &doc); err != nil {
		http.Error(w, "bad xml", http.StatusBadRequest)
		return
	}
	c.mu.Lock()
	c.iris = doc.Iris
	c.mu.Unlock()
	okStatus(w)
}

func (c *Camera) picture(w http.ResponseWriter, r *http.Request) {
	img := image.NewRGBA(image.Rect(0, 0, 320, 180))
	col := color.RGBA{31, 122, 69, 255}
	for y := 0; y < 180; y++ {
		for x := 0; x < 320; x++ {
			img.SetRGBA(x, y, col)
		}
	}
	w.Header().Set("Content-Type", "image/jpeg")
	_ = jpeg.Encode(w, img, &jpeg.Options{Quality: 70})
}

func (f *Farm) serveSADP(ctx context.Context, conn *net.UDPConn) {
	buf := make([]byte, 64<<10)
	for {
		_ = conn.SetReadDeadline(time.Now().Add(500 * time.Millisecond))
		n, addr, err := conn.ReadFromUDP(buf)
		if ctx.Err() != nil {
			return
		}
		if err != nil {
			continue
		}
		if !strings.Contains(string(buf[:n]), "<Types>inquiry</Types>") {
			continue
		}
		for _, c := range f.cams {
			_, _ = conn.WriteToUDP(c.sadpPacket(), addr)
		}
	}
}

func (c *Camera) sadpPacket() []byte {
	host := c.Host()
	port := c.Port()
	return []byte(fmt.Sprintf(`<?xml version="1.0" encoding="utf-8"?>
<ProbeMatch>
<Uuid>%s</Uuid>
<Types>inquiry</Types>
<DeviceDescription>%s</DeviceDescription>
<DeviceSN>%s</DeviceSN>
<CommandPort>8000</CommandPort>
<HttpPort>%d</HttpPort>
<MAC>%s</MAC>
<IPv4Address>%s</IPv4Address>
<IPv4SubnetMask>255.255.255.0</IPv4SubnetMask>
<DHCP>false</DHCP>
<Activated>true</Activated>
<SoftwareVersion>%s</SoftwareVersion>
</ProbeMatch>`, xmlEscape(c.Serial), xmlEscape(c.Model), xmlEscape(c.Serial), port, xmlEscape(c.MAC), xmlEscape(host), xmlEscape(c.Firmware)))
}

func (f *Farm) serveONVIF(ctx context.Context, conn *net.UDPConn) {
	buf := make([]byte, 64<<10)
	for {
		_ = conn.SetReadDeadline(time.Now().Add(500 * time.Millisecond))
		n, addr, err := conn.ReadFromUDP(buf)
		if ctx.Err() != nil {
			return
		}
		if err != nil {
			continue
		}
		pkt := string(buf[:n])
		if !strings.Contains(pkt, "discovery/Probe") || strings.Contains(pkt, "ProbeMatches") {
			continue
		}
		for _, c := range f.cams {
			_, _ = conn.WriteToUDP(c.onvifPacket(), addr)
		}
	}
}

func (c *Camera) onvifPacket() []byte {
	host := c.Host()
	portStr := strconv.Itoa(c.Port())
	return []byte(fmt.Sprintf(`<?xml version="1.0" encoding="UTF-8"?>
<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" xmlns:wsa="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery">
<soap:Header>
<wsa:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/ProbeMatches</wsa:Action>
<wsa:MessageID>uuid:%s</wsa:MessageID>
</soap:Header>
<soap:Body>
<d:ProbeMatches>
<d:ProbeMatch>
<wsa:EndpointReference><wsa:Address>urn:uuid:%s</wsa:Address></wsa:EndpointReference>
<d:Types>dn:NetworkVideoTransmitter</d:Types>
<d:Scopes>onvif://www.onvif.org/hardware/%s onvif://www.onvif.org/name/%s onvif://www.onvif.org/serial/%s</d:Scopes>
<d:XAddrs>http://%s:%s/onvif/device_service</d:XAddrs>
<d:MetadataVersion>1</d:MetadataVersion>
</d:ProbeMatch>
</d:ProbeMatches>
</soap:Body>
</soap:Envelope>`, c.Serial, c.Serial, xmlEscape(c.Model), xmlEscape(strings.ReplaceAll(c.Name, " ", "%20")), xmlEscape(c.Serial), host, portStr))
}

func okStatus(w http.ResponseWriter) {
	writeXML(w, http.StatusOK, `<?xml version="1.0" encoding="UTF-8"?><ResponseStatus version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema"><statusCode>1</statusCode><statusString>OK</statusString><subStatusCode>ok</subStatusCode></ResponseStatus>`)
}

func notSupport(w http.ResponseWriter) {
	writeXML(w, http.StatusForbidden, `<?xml version="1.0" encoding="UTF-8"?><ResponseStatus><statusCode>4</statusCode><statusString>Invalid Operation</statusString><subStatusCode>notSupport</subStatusCode></ResponseStatus>`)
}

func writeXML(w http.ResponseWriter, code int, body string) {
	w.Header().Set("Content-Type", "application/xml; charset=UTF-8")
	w.WriteHeader(code)
	_, _ = io.WriteString(w, body)
}

func xmlEscape(s string) string {
	return strings.NewReplacer("&", "&amp;", "<", "&lt;", ">", "&gt;", `"`, "&quot;").Replace(s)
}

func sortInts(s []int) {
	for i := 1; i < len(s); i++ {
		j := i
		for j > 0 && s[j] < s[j-1] {
			s[j], s[j-1] = s[j-1], s[j]
			j--
		}
	}
}

func parseKV(s string) map[string]string {
	out := map[string]string{}
	var cur strings.Builder
	inQ := false
	flush := func() {
		part := strings.TrimSpace(cur.String())
		cur.Reset()
		if part == "" {
			return
		}
		k, v, ok := strings.Cut(part, "=")
		if !ok {
			return
		}
		v = strings.Trim(strings.TrimSpace(v), `"`)
		out[strings.ToLower(strings.TrimSpace(k))] = v
	}
	for _, r := range s {
		switch r {
		case '"':
			inQ = !inQ
			cur.WriteRune(r)
		case ',':
			if inQ {
				cur.WriteRune(r)
			} else {
				flush()
			}
		default:
			cur.WriteRune(r)
		}
	}
	flush()
	return out
}

func md5hex(s string) string {
	sum := md5.Sum([]byte(s))
	return hex.EncodeToString(sum[:])
}
