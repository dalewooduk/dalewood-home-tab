// Package isapi talks to Hikvision cameras over ISAPI with HTTP digest authentication.
package isapi

import (
	"context"
	"crypto/md5"
	"crypto/rand"
	"encoding/hex"
	"encoding/xml"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const help = "ISAPI uses the camera web port, usually 80 — the same one you open in a browser. Port 8000 is the Hikvision SDK port for iVMS-4200 and Hik-Connect, and this app does not use it. RTSP is usually 554."

// Errors returned to the rest of the app.
var (
	ErrAuth         = errors.New("the camera rejected the username or password")
	ErrNotSupported = errors.New("this camera does not support that control")
	ErrUnreachable  = errors.New("could not reach the camera")
)

// LockError is a refused login. Locked means Hikvision has stopped accepting
// passwords for a while; further attempts can make that wait longer.
type LockError struct {
	Locked      bool
	UnlockAfter time.Duration
	RetriesLeft int
}

func (e *LockError) Error() string {
	if e == nil {
		return ErrAuth.Error()
	}
	if e.Locked {
		return "Camera has locked logins after too many wrong passwords. Try again in " + humanWait(e.UnlockAfter) + "."
	}
	if e.RetriesLeft > 0 {
		return fmt.Sprintf("The camera did not accept that username or password. %d tries left before it locks logins. This page will wait before trying again.", e.RetriesLeft)
	}
	return "The camera did not accept that username or password. This page will wait before trying again so the camera does not lock you out."
}

func (e *LockError) Unwrap() error { return ErrAuth }

func humanWait(d time.Duration) string {
	if d <= 0 {
		return "about 30 minutes"
	}
	mins := int((d + time.Minute - time.Second) / time.Minute)
	if mins < 1 {
		mins = 1
	}
	if mins == 1 {
		return "1 minute"
	}
	return fmt.Sprintf("%d minutes", mins)
}

// ParseLock reads a Hikvision 401 body. unlockTime is seconds.
// A locked camera looks like <lockStatus>lock</lockStatus><unlockTime>1200</unlockTime>.
func ParseLock(body []byte) *LockError {
	if len(body) == 0 {
		return nil
	}
	var doc struct {
		Lock   string `xml:"lockStatus"`
		Unlock int    `xml:"unlockTime"`
		Retry  int    `xml:"retryLoginTime"`
	}
	if err := xml.Unmarshal(body, &doc); err != nil && doc.Lock == "" && doc.Unlock == 0 && doc.Retry == 0 {
		low := strings.ToLower(string(body))
		if !strings.Contains(low, "lockstatus") && !strings.Contains(low, "unlocktime") {
			return nil
		}
	}
	lock := strings.EqualFold(strings.TrimSpace(doc.Lock), "lock")
	if !lock && doc.Unlock <= 0 && doc.Retry <= 0 && !strings.Contains(strings.ToLower(string(body)), "lockstatus") {
		return nil
	}
	if !lock && doc.Unlock <= 0 && doc.Retry <= 0 {
		return nil
	}
	return &LockError{
		Locked:      lock,
		UnlockAfter: time.Duration(doc.Unlock) * time.Second,
		RetriesLeft: doc.Retry,
	}
}

// SuggestedName uses the camera's own deviceName when the label is still the model number.
func SuggestedName(current, deviceName, model string) string {
	deviceName = strings.TrimSpace(deviceName)
	current = strings.TrimSpace(current)
	model = strings.TrimSpace(model)
	if deviceName == "" || strings.EqualFold(deviceName, model) {
		if current != "" {
			return current
		}
		return model
	}
	if current == "" || strings.EqualFold(current, model) || strings.EqualFold(current, "Camera") {
		return deviceName
	}
	return current
}

// PortHelp is the short explanation shown in Settings and the README.
func PortHelp() string { return help }

// NormHTTPPort defaults a missing web port to 80.
func NormHTTPPort(p int) int {
	if p <= 0 {
		return 80
	}
	return p
}

// NormRTSPPort defaults a missing RTSP port to 554.
func NormRTSPPort(p int) int {
	if p <= 0 {
		return 554
	}
	return p
}

// NormChannel defaults a missing sensor channel to 1.
func NormChannel(ch int) int {
	if ch < 1 {
		return 1
	}
	return ch
}

// Clamp limits a Hikvision speed axis to the documented -100..100 range.
func Clamp(v int) int {
	if v > 100 {
		return 100
	}
	if v < -100 {
		return -100
	}
	return v
}

// StreamID is the Hikvision streaming channel. Main stream of channel 1 is 101, sub stream is 102.
func StreamID(channel, stream int) int {
	channel = NormChannel(channel)
	if stream != 2 {
		stream = 1
	}
	return channel*100 + stream
}

// StreamPath is the RTSP path for a main (stream=1) or sub (stream=2) feed.
func StreamPath(channel, stream int) string {
	return fmt.Sprintf("/Streaming/Channels/%d", StreamID(channel, stream))
}

// PicturePath is the ISAPI JPEG snapshot for that stream.
func PicturePath(channel, stream int) string {
	return fmt.Sprintf("/ISAPI/Streaming/channels/%d/picture", StreamID(channel, stream))
}

// HTTPBase is the camera's web origin. ISAPI is served here, never on the SDK port.
func HTTPBase(host string, port int) string {
	host = strings.TrimSpace(host)
	return "http://" + net.JoinHostPort(host, strconv.Itoa(NormHTTPPort(port)))
}

// RTSPURL builds a digest-style RTSP address. customPath overrides the Hikvision default when set.
func RTSPURL(host, user, pass string, port, channel, stream int, customPath string) string {
	path := customPath
	if strings.TrimSpace(path) == "" {
		path = StreamPath(channel, stream)
	}
	if !strings.HasPrefix(path, "/") {
		path = "/" + path
	}
	u := url.URL{
		Scheme: "rtsp",
		Host:   net.JoinHostPort(strings.TrimSpace(host), strconv.Itoa(NormRTSPPort(port))),
		Path:   path,
	}
	if user != "" {
		u.User = url.UserPassword(user, pass)
	}
	return u.String()
}

// SDKPortWarning returns a plain-language hint when someone typed the iVMS port.
func SDKPortWarning(httpPort int) string {
	if httpPort == 8000 {
		return "Port 8000 is the Hikvision SDK port used by iVMS-4200 and Hik-Connect. ISAPI uses the web port, usually 80."
	}
	return ""
}

// ContinuousXML is the body of PUT /ISAPI/PTZCtrl/channels/{n}/continuous.
// Positive pan is right, positive tilt is up, positive zoom is zoom in. All zeros is stop.
func ContinuousXML(pan, tilt, zoom int) string {
	pan, tilt, zoom = Clamp(pan), Clamp(tilt), Clamp(zoom)
	return xmlDoc("PTZData", fmt.Sprintf("<pan>%d</pan><tilt>%d</tilt><zoom>%d</zoom>", pan, tilt, zoom))
}

// PresetXML is the body used to save a preset name and position.
func PresetXML(id int, name string) string {
	var b strings.Builder
	xml.EscapeText(&b, []byte(name))
	return xmlDoc("PTZPreset", fmt.Sprintf("<id>%d</id><presetName>%s</presetName>", id, b.String()))
}

// FocusXML is the body of PUT .../focus. Negative is near, positive is far, zero stops.
func FocusXML(v int) string {
	return xmlDoc("FocusData", fmt.Sprintf("<focus>%d</focus>", Clamp(v)))
}

// IrisXML is the body of PUT .../iris. Negative closes, positive opens, zero stops.
func IrisXML(v int) string {
	return xmlDoc("IrisData", fmt.Sprintf("<iris>%d</iris>", Clamp(v)))
}

func xmlDoc(root, inner string) string {
	return `<?xml version="1.0" encoding="UTF-8"?>` + "\n" +
		`<` + root + ` version="2.0" xmlns="http://www.hikvision.com/ver20/XMLSchema">` +
		inner + `</` + root + `>`
}

// DeviceInfo is the identity reported by /ISAPI/System/deviceInfo.
type DeviceInfo struct {
	Name        string
	Model       string
	Serial      string
	Firmware    string
	DeviceType  string
	MAC         string
	PTZ         bool
	Focus       *bool
	Iris        *bool
	MaxPresets  int
	OpticalZoom int
}

// Preset is one saved camera position.
type Preset struct {
	ID   int    `json:"id"`
	Name string `json:"name"`
}

// Client calls one camera.
type Client struct {
	Host     string
	HTTPPort int
	Username string
	Password string
	HTTP     *http.Client
}

func (c *Client) http() *http.Client {
	if c.HTTP != nil {
		return c.HTTP
	}
	return &http.Client{Timeout: 12 * time.Second}
}

func (c *Client) base() string { return HTTPBase(c.Host, c.HTTPPort) }

// Continuous sends a press-and-hold move. Zeros stop the movement.
func (c *Client) Continuous(ctx context.Context, channel, pan, tilt, zoom int) error {
	path := fmt.Sprintf("/ISAPI/PTZCtrl/channels/%d/continuous", NormChannel(channel))
	return c.expectOK(ctx, http.MethodPut, path, ContinuousXML(pan, tilt, zoom))
}

// GotoPreset moves to a saved position.
func (c *Client) GotoPreset(ctx context.Context, channel, id int) error {
	path := fmt.Sprintf("/ISAPI/PTZCtrl/channels/%d/presets/%d/goto", NormChannel(channel), id)
	return c.expectOK(ctx, http.MethodPut, path, PresetXML(id, ""))
}

// SetPreset stores the current position under id and name.
func (c *Client) SetPreset(ctx context.Context, channel, id int, name string) error {
	path := fmt.Sprintf("/ISAPI/PTZCtrl/channels/%d/presets/%d", NormChannel(channel), id)
	return c.expectOK(ctx, http.MethodPut, path, PresetXML(id, name))
}

// Presets lists saved positions.
func (c *Client) Presets(ctx context.Context, channel int) ([]Preset, error) {
	path := fmt.Sprintf("/ISAPI/PTZCtrl/channels/%d/presets", NormChannel(channel))
	code, body, err := c.do(ctx, http.MethodGet, path, "")
	if err != nil {
		return nil, err
	}
	if err := statusErr(code, body); err != nil {
		return nil, err
	}
	var doc struct {
		Items []struct {
			ID   int    `xml:"id"`
			Name string `xml:"presetName"`
		} `xml:"PTZPreset"`
	}
	if err := xml.Unmarshal(body, &doc); err != nil {
		return nil, fmt.Errorf("could not read presets: %w", err)
	}
	out := make([]Preset, 0, len(doc.Items))
	for _, it := range doc.Items {
		if it.ID <= 0 {
			continue
		}
		name := it.Name
		if name == "" {
			name = fmt.Sprintf("Preset %d", it.ID)
		}
		out = append(out, Preset{ID: it.ID, Name: name})
	}
	return out, nil
}

// Focus starts or stops focus. Zero stops.
func (c *Client) Focus(ctx context.Context, channel, speed int) error {
	path := fmt.Sprintf("/ISAPI/System/Video/inputs/channels/%d/focus", NormChannel(channel))
	return c.expectOK(ctx, http.MethodPut, path, FocusXML(speed))
}

// Iris starts or stops the iris. Zero stops.
func (c *Client) Iris(ctx context.Context, channel, speed int) error {
	path := fmt.Sprintf("/ISAPI/System/Video/inputs/channels/%d/iris", NormChannel(channel))
	return c.expectOK(ctx, http.MethodPut, path, IrisXML(speed))
}

// Probe reads device info and PTZ capability.
func (c *Client) Probe(ctx context.Context, channel int) (DeviceInfo, error) {
	code, body, err := c.do(ctx, http.MethodGet, "/ISAPI/System/deviceInfo", "")
	if err != nil {
		return DeviceInfo{}, err
	}
	if err := statusErr(code, body); err != nil {
		return DeviceInfo{}, err
	}
	var doc struct {
		Name       string `xml:"deviceName"`
		Model      string `xml:"model"`
		Serial     string `xml:"serialNumber"`
		Firmware   string `xml:"firmwareVersion"`
		DeviceType string `xml:"deviceType"`
		MAC        string `xml:"macAddress"`
	}
	if err := xml.Unmarshal(body, &doc); err != nil {
		return DeviceInfo{}, fmt.Errorf("could not read device info: %w", err)
	}
	info := DeviceInfo{
		Name: doc.Name, Model: doc.Model, Serial: doc.Serial,
		Firmware: doc.Firmware, DeviceType: doc.DeviceType, MAC: doc.MAC,
	}
	capPath := fmt.Sprintf("/ISAPI/PTZCtrl/channels/%d/capabilities", NormChannel(channel))
	ccode, cbody, cerr := c.do(ctx, http.MethodGet, capPath, "")
	if cerr != nil {
		return info, cerr
	}
	if ccode == http.StatusForbidden || ccode == http.StatusNotFound {
		info.PTZ = false
		f, i := false, false
		info.Focus, info.Iris = &f, &i
		return info, nil
	}
	if ccode >= 300 {
		return info, statusErr(ccode, cbody)
	}
	info.PTZ = true
	var cap struct {
		MaxPreset int    `xml:"maxPresetNum"`
		Focus     string `xml:"isSupportFocus"`
		Iris      string `xml:"isSupportIris"`
		Optical   int    `xml:"opticalZoom"`
	}
	_ = xml.Unmarshal(cbody, &cap)
	low := strings.ToLower(string(cbody))
	if !strings.Contains(low, "continuouspantilt") && cap.MaxPreset == 0 && !strings.Contains(low, "issupportposition3d") {
		// A capabilities document with no movement ranges is not a PTZ.
		if !strings.Contains(low, "continuouszoom") {
			info.PTZ = false
		}
	}
	info.MaxPresets = cap.MaxPreset
	info.OpticalZoom = cap.Optical
	if cap.Focus != "" {
		v := strings.EqualFold(cap.Focus, "true")
		info.Focus = &v
	}
	if cap.Iris != "" {
		v := strings.EqualFold(cap.Iris, "true")
		info.Iris = &v
	}
	return info, nil
}

// DayNight reads the camera's day, night, or auto picture mode.
// It uses the IR-cut filter first and, if that page is missing, the ISP mode.
func (c *Client) DayNight(ctx context.Context, channel int) (string, error) {
	ch := NormChannel(channel)
	mode, err := c.dayNightFrom(ctx, fmt.Sprintf("/ISAPI/Image/channels/%d/IrcutFilter", ch), "IrcutFilterType")
	if err == nil {
		return mode, nil
	}
	if !dayNightMissing(err) {
		return "", err
	}
	return c.dayNightFrom(ctx, fmt.Sprintf("/ISAPI/Image/channels/%d/ISPMode", ch), "mode", "ISPModeType")
}

// SetDayNight switches the camera to day, night, or auto.
// Timing fields already on the camera, such as nightToDayFilterLevel, are sent back unchanged.
func (c *Client) SetDayNight(ctx context.Context, channel int, mode string) error {
	mode = strings.ToLower(strings.TrimSpace(mode))
	switch mode {
	case "day", "night", "auto":
	default:
		return fmt.Errorf("choose day, night, or auto")
	}
	ch := NormChannel(channel)
	ircut := fmt.Sprintf("/ISAPI/Image/channels/%d/IrcutFilter", ch)
	code, body, err := c.do(ctx, http.MethodGet, ircut, "")
	if err != nil {
		return err
	}
	if code == http.StatusNotFound || errors.Is(statusErr(code, body), ErrNotSupported) {
		return c.putDayNight(ctx, fmt.Sprintf("/ISAPI/Image/channels/%d/ISPMode", ch), mode, "mode", "ISPModeType")
	}
	if err := statusErr(code, body); err != nil {
		return err
	}
	return c.putRewritten(ctx, ircut, body, mode, "IrcutFilterType")
}

func (c *Client) dayNightFrom(ctx context.Context, path string, tags ...string) (string, error) {
	code, body, err := c.do(ctx, http.MethodGet, path, "")
	if err != nil {
		return "", err
	}
	if code == http.StatusNotFound {
		return "", ErrNotSupported
	}
	if err := statusErr(code, body); err != nil {
		return "", err
	}
	mode := xmlTag(body, tags...)
	mode = strings.ToLower(strings.TrimSpace(mode))
	switch mode {
	case "day", "night", "auto":
		return mode, nil
	default:
		return "", fmt.Errorf("the camera did not say whether it is in day or night mode")
	}
}

func (c *Client) putDayNight(ctx context.Context, path, mode string, tags ...string) error {
	code, body, err := c.do(ctx, http.MethodGet, path, "")
	if err != nil {
		return err
	}
	if code == http.StatusNotFound || errors.Is(statusErr(code, body), ErrNotSupported) {
		return ErrNotSupported
	}
	if err := statusErr(code, body); err != nil {
		return err
	}
	return c.putRewritten(ctx, path, body, mode, tags...)
}

func (c *Client) putRewritten(ctx context.Context, path string, current []byte, mode string, tags ...string) error {
	updated, ok := replaceXMLText(current, mode, tags...)
	if !ok {
		return fmt.Errorf("the camera did not accept a day or night change")
	}
	return c.expectOK(ctx, http.MethodPut, path, updated)
}

func dayNightMissing(err error) bool {
	return errors.Is(err, ErrNotSupported) || strings.Contains(strings.ToLower(err.Error()), "not say whether")
}

func xmlTag(body []byte, tags ...string) string {
	for _, tag := range tags {
		re := regexp.MustCompile(`(?i)<` + regexp.QuoteMeta(tag) + `(?:\s[^>]*)?>([^<]*)</` + regexp.QuoteMeta(tag) + `>`)
		m := re.FindSubmatch(body)
		if m != nil {
			return string(m[1])
		}
	}
	return ""
}

func replaceXMLText(body []byte, value string, tags ...string) (string, bool) {
	for _, tag := range tags {
		re := regexp.MustCompile(`(?i)(<` + regexp.QuoteMeta(tag) + `(?:\s[^>]*)?>)([^<]*)(</` + regexp.QuoteMeta(tag) + `>)`)
		if re.Match(body) {
			return string(re.ReplaceAll(body, []byte("${1}"+value+"${3}"))), true
		}
	}
	return "", false
}

// Snapshot downloads one JPEG. stream is 1 (main) or 2 (sub).
func (c *Client) Snapshot(ctx context.Context, channel, stream int) ([]byte, error) {
	code, body, err := c.do(ctx, http.MethodGet, PicturePath(channel, stream), "")
	if err != nil {
		return nil, err
	}
	if err := statusErr(code, body); err != nil {
		return nil, err
	}
	if len(body) < 3 || body[0] != 0xff || body[1] != 0xd8 {
		return nil, fmt.Errorf("camera did not return a JPEG")
	}
	return body, nil
}

// Reachable reports whether a TCP connection to the RTSP port succeeds.
func Reachable(ctx context.Context, host string, port int) bool {
	d := net.Dialer{Timeout: 3 * time.Second}
	conn, err := d.DialContext(ctx, "tcp", net.JoinHostPort(host, strconv.Itoa(NormRTSPPort(port))))
	if err != nil {
		return false
	}
	conn.Close()
	return true
}

func (c *Client) expectOK(ctx context.Context, method, path, body string) error {
	code, resp, err := c.do(ctx, method, path, body)
	if err != nil {
		return err
	}
	return statusErr(code, resp)
}

func statusErr(code int, body []byte) error {
	if code == http.StatusUnauthorized {
		if le := ParseLock(body); le != nil {
			return le
		}
		return ErrAuth
	}
	if code == http.StatusForbidden || code == http.StatusNotFound {
		if strings.Contains(strings.ToLower(string(body)), "notsupport") || code == http.StatusForbidden {
			return ErrNotSupported
		}
	}
	if code >= 300 {
		s := strings.TrimSpace(string(body))
		if len(s) > 180 {
			s = s[:180]
		}
		return fmt.Errorf("camera returned HTTP %d %s", code, s)
	}
	return nil
}

func (c *Client) do(ctx context.Context, method, path, body string) (int, []byte, error) {
	res, err := c.round(ctx, method, path, body, "")
	if err != nil {
		return 0, nil, err
	}
	if res.StatusCode != http.StatusUnauthorized {
		defer res.Body.Close()
		b, _ := io.ReadAll(io.LimitReader(res.Body, 8<<20))
		return res.StatusCode, b, nil
	}
	chal := parseAuth(res.Header.Get("WWW-Authenticate"))
	first, _ := io.ReadAll(io.LimitReader(res.Body, 1<<20))
	res.Body.Close()
	// A locked camera says so on the first 401. Do not send the password again.
	if le := ParseLock(first); le != nil && le.Locked {
		return http.StatusUnauthorized, first, le
	}
	if chal["nonce"] == "" {
		if le := ParseLock(first); le != nil {
			return http.StatusUnauthorized, first, le
		}
		return http.StatusUnauthorized, first, ErrAuth
	}
	header := digestHeader(c.Username, c.Password, method, path, chal)
	res, err = c.round(ctx, method, path, body, header)
	if err != nil {
		return 0, nil, err
	}
	defer res.Body.Close()
	b, _ := io.ReadAll(io.LimitReader(res.Body, 8<<20))
	if res.StatusCode == http.StatusUnauthorized {
		if le := ParseLock(b); le != nil {
			return res.StatusCode, b, le
		}
		return res.StatusCode, b, ErrAuth
	}
	return res.StatusCode, b, nil
}

func (c *Client) round(ctx context.Context, method, path, body, auth string) (*http.Response, error) {
	var rdr io.Reader
	if body != "" {
		rdr = strings.NewReader(body)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.base()+path, rdr)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "DalewoodFarmCameras/1.0")
	req.Header.Set("Accept", "*/*")
	if body != "" {
		req.Header.Set("Content-Type", "application/xml; charset=UTF-8")
	}
	if auth != "" {
		req.Header.Set("Authorization", auth)
	}
	res, err := c.http().Do(req)
	if err != nil {
		if errors.Is(err, context.DeadlineExceeded) || errors.Is(err, context.Canceled) {
			return nil, err
		}
		return nil, fmt.Errorf("%w (%s). Check the IP address and the web port. %s", ErrUnreachable, err.Error(), SDKPortWarning(c.HTTPPort))
	}
	return res, nil
}

func digestHeader(user, pass, method, uri string, chal map[string]string) string {
	realm := chal["realm"]
	nonce := chal["nonce"]
	qop := chal["qop"]
	opaque := chal["opaque"]
	cnonce := randHex(8)
	nc := "00000001"
	ha1 := md5hex(user + ":" + realm + ":" + pass)
	ha2 := md5hex(method + ":" + uri)
	var resp string
	if strings.Contains(qop, "auth") {
		qop = "auth"
		resp = md5hex(strings.Join([]string{ha1, nonce, nc, cnonce, qop, ha2}, ":"))
	} else {
		qop = ""
		resp = md5hex(ha1 + ":" + nonce + ":" + ha2)
	}
	b := fmt.Sprintf(`Digest username="%s", realm="%s", nonce="%s", uri="%s", response="%s", algorithm=MD5`,
		user, realm, nonce, uri, resp)
	if qop != "" {
		b += fmt.Sprintf(`, qop=auth, nc=%s, cnonce="%s"`, nc, cnonce)
	}
	if opaque != "" {
		b += fmt.Sprintf(`, opaque="%s"`, opaque)
	}
	return b
}

func parseAuth(h string) map[string]string {
	h = strings.TrimSpace(h)
	if i := strings.Index(strings.ToLower(h), "digest "); i >= 0 {
		h = h[i+len("digest "):]
	}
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
		v = strings.TrimSpace(v)
		v = strings.Trim(v, `"`)
		out[strings.ToLower(strings.TrimSpace(k))] = v
	}
	for _, r := range h {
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

func randHex(n int) string {
	b := make([]byte, n)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}
