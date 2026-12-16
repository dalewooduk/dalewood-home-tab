package isapi

import (
	"context"
	"encoding/xml"
	"net/url"
	"strings"
	"testing"
	"time"

	"dalewood.farm/cameras/internal/mock"
)

func TestURLBuilderUsesWebAndRTSPPorts(t *testing.T) {
	if got := HTTPBase("192.168.1.100", 80); got != "http://192.168.1.100:80" {
		t.Fatalf("http base = %s", got)
	}
	if got := HTTPBase("192.168.1.100", 0); got != "http://192.168.1.100:80" {
		t.Fatalf("default http base = %s", got)
	}
	main := RTSPURL("192.168.1.100", "admin", "secret", 554, 1, 1, "")
	sub := RTSPURL("192.168.1.100", "admin", "secret", 0, 1, 2, "")
	if main != "rtsp://admin:secret@192.168.1.100:554/Streaming/Channels/101" {
		t.Fatalf("main rtsp = %s", main)
	}
	if sub != "rtsp://admin:secret@192.168.1.100:554/Streaming/Channels/102" {
		t.Fatalf("sub rtsp = %s", sub)
	}
	if strings.Contains(main, ":8000") || strings.Contains(sub, ":8000") {
		t.Fatal("RTSP URL used the SDK port")
	}
	if PicturePath(1, 1) != "/ISAPI/Streaming/channels/101/picture" {
		t.Fatal(PicturePath(1, 1))
	}
	warn := SDKPortWarning(8000)
	if !strings.Contains(warn, "8000") || !strings.Contains(warn, "80") {
		t.Fatal(warn)
	}
	if SDKPortWarning(80) != "" {
		t.Fatal("unexpected warning for port 80")
	}
	if !strings.Contains(PortHelp(), "8000") || !strings.Contains(PortHelp(), "554") {
		t.Fatal(PortHelp())
	}
}

func TestClampAndXML(t *testing.T) {
	body := ContinuousXML(500, -5, 0)
	assertAxis(t, body, 100, -5, 0)
	if !strings.Contains(PresetXML(6, "Gate & Yard"), "Gate &amp; Yard") {
		t.Fatal(PresetXML(6, "Gate & Yard"))
	}
	if !strings.Contains(FocusXML(-30), "<focus>-30</focus>") {
		t.Fatal(FocusXML(-30))
	}
	if !strings.Contains(IrisXML(25), "<iris>25</iris>") {
		t.Fatal(IrisXML(25))
	}
}

func TestDS2DE4A225PTZCommands(t *testing.T) {
	farm := mock.Demo()
	if err := farm.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(farm.Close)
	yard := farm.ByName("Yard Dome")
	if yard.Model != "DS-2DE4A225IW-DE" {
		t.Fatalf("model %s", yard.Model)
	}
	if yard.Port() == 8000 || yard.Port() == 0 {
		t.Fatalf("simulator web port = %d", yard.Port())
	}
	ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
	defer cancel()
	c := &Client{Host: yard.Host(), HTTPPort: yard.Port(), Username: "admin", Password: "farm-demo"}

	info, err := c.Probe(ctx, 1)
	if err != nil {
		t.Fatal(err)
	}
	if info.Model != "DS-2DE4A225IW-DE" {
		t.Fatalf("model %q", info.Model)
	}
	if info.Serial != "DS-2DE4A2252024YW01" {
		t.Fatalf("serial %q", info.Serial)
	}
	if !info.PTZ {
		t.Fatal("expected PTZ")
	}
	if info.Focus == nil || !*info.Focus || info.Iris == nil || !*info.Iris {
		t.Fatalf("focus/iris %+v %+v", info.Focus, info.Iris)
	}
	if info.MaxPresets != 300 || info.OpticalZoom != 25 {
		t.Fatalf("presets %d zoom %d", info.MaxPresets, info.OpticalZoom)
	}

	moves := []struct {
		name         string
		pan, tilt, z int
	}{
		{"pan right", 40, 0, 0},
		{"pan left", -40, 0, 0},
		{"tilt up", 0, 40, 0},
		{"tilt down", 0, -25, 0},
		{"zoom in", 0, 0, 60},
		{"zoom out", 0, 0, -60},
		{"diagonal", 40, 40, 0},
		{"stop", 0, 0, 0},
	}
	for _, mv := range moves {
		t.Run(mv.name, func(t *testing.T) {
			if err := c.Continuous(ctx, 1, mv.pan, mv.tilt, mv.z); err != nil {
				t.Fatal(err)
			}
			rec, ok := yard.LastAuthed("PUT", "/ISAPI/PTZCtrl/channels/1/continuous")
			if !ok {
				t.Fatal("no continuous request")
			}
			assertAxis(t, rec.Body, mv.pan, mv.tilt, mv.z)
		})
	}

	if err := c.GotoPreset(ctx, 1, 2); err != nil {
		t.Fatal(err)
	}
	if _, ok := yard.LastAuthed("PUT", "/ISAPI/PTZCtrl/channels/1/presets/2/goto"); !ok {
		t.Fatal("missing goto")
	}
	if err := c.SetPreset(ctx, 1, 6, "Gate & Yard"); err != nil {
		t.Fatal(err)
	}
	rec, ok := yard.LastAuthed("PUT", "/ISAPI/PTZCtrl/channels/1/presets/6")
	if !ok {
		t.Fatal("missing set preset")
	}
	if !strings.Contains(rec.Body, "<presetName>Gate &amp; Yard</presetName>") {
		t.Fatalf("preset body %s", rec.Body)
	}
	presets, err := c.Presets(ctx, 1)
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, p := range presets {
		if p.ID == 6 && p.Name == "Gate & Yard" {
			found = true
		}
	}
	if !found {
		t.Fatalf("presets %+v", presets)
	}

	if err := c.Focus(ctx, 1, -30); err != nil {
		t.Fatal(err)
	}
	frec, ok := yard.LastAuthed("PUT", "/ISAPI/System/Video/inputs/channels/1/focus")
	if !ok || !strings.Contains(frec.Body, "<focus>-30</focus>") {
		t.Fatalf("focus %+v", frec)
	}
	if err := c.Focus(ctx, 1, 0); err != nil {
		t.Fatal(err)
	}
	if err := c.Iris(ctx, 1, 25); err != nil {
		t.Fatal(err)
	}
	irec, ok := yard.LastAuthed("PUT", "/ISAPI/System/Video/inputs/channels/1/iris")
	if !ok || !strings.Contains(irec.Body, "<iris>25</iris>") {
		t.Fatalf("iris %+v", irec)
	}
	if err := c.Iris(ctx, 1, 0); err != nil {
		t.Fatal(err)
	}

	jpg, err := c.Snapshot(ctx, 1, 2)
	if err != nil {
		t.Fatal(err)
	}
	if jpg[0] != 0xff || jpg[1] != 0xd8 {
		t.Fatal("snapshot is not a jpeg")
	}
	if _, ok := yard.LastAuthed("GET", "/ISAPI/Streaming/channels/102/picture"); !ok {
		t.Fatal("snapshot used the wrong stream id")
	}

	bad := &Client{Host: yard.Host(), HTTPPort: yard.Port(), Username: "admin", Password: "wrong"}
	if err := bad.Continuous(ctx, 1, 10, 0, 0); err != ErrAuth {
		t.Fatalf("wrong password: %v", err)
	}
}

func TestFixedCameraAndIrisSupport(t *testing.T) {
	farm := mock.Demo()
	if err := farm.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(farm.Close)
	ctx := context.Background()
	field := farm.ByName("Top Field")
	fc := &Client{Host: field.Host(), HTTPPort: field.Port(), Username: "admin", Password: "farm-demo"}
	info, err := fc.Probe(ctx, 1)
	if err != nil {
		t.Fatal(err)
	}
	if info.PTZ {
		t.Fatal("fixed camera reported PTZ")
	}
	if err := fc.Continuous(ctx, 1, 10, 0, 0); err != ErrNotSupported {
		t.Fatalf("got %v", err)
	}
	lane := farm.ByName("Lane Gate")
	lc := &Client{Host: lane.Host(), HTTPPort: lane.Port(), Username: "admin", Password: "farm-demo"}
	if err := lc.Iris(ctx, 1, 10); err != ErrNotSupported {
		t.Fatalf("iris: %v", err)
	}
	if err := lc.Focus(ctx, 1, 10); err != nil {
		t.Fatal(err)
	}
}

func TestPasswordIsNotPutInRTSPPathUnencoded(t *testing.T) {
	raw := RTSPURL("192.168.1.100", "admin", "a/b c", 554, 1, 1, "")
	u, err := url.Parse(raw)
	if err != nil {
		t.Fatal(err)
	}
	pass, _ := u.User.Password()
	if pass != "a/b c" {
		t.Fatalf("password round trip %q in %s", pass, raw)
	}
	if !strings.Contains(u.Path, "/Streaming/Channels/101") {
		t.Fatal(u.Path)
	}
}

func TestDayNightKeepsTimingAndFallsBackToISPMode(t *testing.T) {
	farm := mock.Demo()
	if err := farm.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(farm.Close)
	yard := farm.ByName("Yard Dome")
	ctx, cancel := context.WithTimeout(context.Background(), 8*time.Second)
	defer cancel()
	c := &Client{Host: yard.Host(), HTTPPort: yard.Port(), Username: "admin", Password: "farm-demo"}

	mode, err := c.DayNight(ctx, 1)
	if err != nil || mode != "auto" {
		t.Fatalf("mode %q %v", mode, err)
	}
	if err := c.SetDayNight(ctx, 1, "day"); err != nil {
		t.Fatal(err)
	}
	sent, ok := yard.LastAuthed("PUT", "/ISAPI/Image/channels/1/IrcutFilter")
	if !ok {
		t.Fatal("IR-cut filter was not updated")
	}
	if !strings.Contains(sent.Body, "<IrcutFilterType>day</IrcutFilterType>") {
		t.Fatal(sent.Body)
	}
	if !strings.Contains(sent.Body, "<nightToDayFilterLevel>4</nightToDayFilterLevel>") || !strings.Contains(sent.Body, "<nightToDayFilterTime>5</nightToDayFilterTime>") {
		t.Fatalf("timing was not kept\n%s", sent.Body)
	}
	mode, err = c.DayNight(ctx, 1)
	if err != nil || mode != "day" {
		t.Fatalf("after set %q %v", mode, err)
	}
	if err := c.SetDayNight(ctx, 1, "sideways"); err == nil {
		t.Fatal("bad mode was accepted")
	}

	barn := farm.ByName("Lower Barn")
	barn.UseISPMode()
	barnClient := &Client{Host: barn.Host(), HTTPPort: barn.Port(), Username: "admin", Password: "farm-demo"}
	if err := barnClient.SetDayNight(ctx, 1, "night"); err != nil {
		t.Fatal(err)
	}
	if _, ok := barn.LastAuthed("PUT", "/ISAPI/Image/channels/1/IrcutFilter"); ok {
		t.Fatal("ISP-only camera was sent an IR-cut update")
	}
	isp, ok := barn.LastAuthed("PUT", "/ISAPI/Image/channels/1/ISPMode")
	if !ok || !strings.Contains(isp.Body, "<mode>night</mode>") {
		t.Fatalf("ISP mode %+v", isp)
	}
	got, err := barnClient.DayNight(ctx, 1)
	if err != nil || got != "night" {
		t.Fatalf("isp read %q %v", got, err)
	}
}

func assertAxis(t *testing.T, body string, pan, tilt, zoom int) {
	t.Helper()
	var doc struct {
		Pan  int `xml:"pan"`
		Tilt int `xml:"tilt"`
		Zoom int `xml:"zoom"`
	}
	if err := xml.Unmarshal([]byte(body), &doc); err != nil {
		t.Fatal(err)
	}
	if doc.Pan != pan || doc.Tilt != tilt || doc.Zoom != zoom {
		t.Fatalf("body pan=%d tilt=%d zoom=%d\n%s", doc.Pan, doc.Tilt, doc.Zoom, body)
	}
}
