// Package discovery finds Hikvision cameras on the LAN.
// It sends the SADP multicast probe Hikvision's own tool uses, and an ONVIF WS-Discovery probe.
package discovery

import (
	"context"
	"encoding/xml"
	"fmt"
	"net"
	"net/url"
	"strconv"
	"strings"
	"time"
)

const (
	sadpAddr  = "239.255.255.250:37020"
	onvifAddr = "239.255.255.250:3702"
)

// Device is one camera found on the network.
type Device struct {
	Model     string `json:"model"`
	Name      string `json:"name,omitempty"`
	IP        string `json:"ip"`
	HTTPPort  int    `json:"httpPort"`
	SDKPort   int    `json:"sdkPort,omitempty"`
	Serial    string `json:"serial,omitempty"`
	MAC       string `json:"mac,omitempty"`
	Source    string `json:"source"`
	Username  string `json:"username,omitempty"`
	Password  string `json:"password,omitempty"`
	Note      string `json:"note,omitempty"`
	Activated bool   `json:"activated"`
}

// Options tunes a search.
type Options struct {
	Timeout    time.Duration
	ExtraSADP  []string // extra host:port targets, used by the simulator and tests
	ExtraONVIF []string
}

// SADPProbe is the UDP payload sent to 239.255.255.250:37020.
func SADPProbe(id string) []byte {
	return []byte(`<?xml version="1.0" encoding="utf-8"?><Probe><Uuid>` + xmlEscape(id) + `</Uuid><Types>inquiry</Types></Probe>`)
}

// ONVIFProbe is a WS-Discovery Probe for network video transmitters.
func ONVIFProbe(messageID string) []byte {
	return []byte(`<?xml version="1.0" encoding="UTF-8"?>` +
		`<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" xmlns:dn="http://www.onvif.org/ver10/network/wsdl">` +
		`<e:Header><w:MessageID>uuid:` + xmlEscape(messageID) + `</w:MessageID>` +
		`<w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>` +
		`<w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>` +
		`<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>`)
}

// ParseSADP reads one SADP ProbeMatch datagram.
func ParseSADP(b []byte) (Device, error) {
	var doc struct {
		Description string `xml:"DeviceDescription"`
		SN          string `xml:"DeviceSN"`
		IP          string `xml:"IPv4Address"`
		HTTPPort    int    `xml:"HttpPort"`
		CommandPort int    `xml:"CommandPort"`
		MAC         string `xml:"MAC"`
		Activated   string `xml:"Activated"`
	}
	if err := xml.Unmarshal(b, &doc); err != nil {
		return Device{}, err
	}
	if doc.IP == "" && doc.Description == "" {
		return Device{}, fmt.Errorf("not a SADP match")
	}
	httpPort := doc.HTTPPort
	if httpPort == 0 {
		httpPort = 80
	}
	return Device{
		Model:     doc.Description,
		IP:        doc.IP,
		HTTPPort:  httpPort,
		SDKPort:   doc.CommandPort,
		Serial:    doc.SN,
		MAC:       doc.MAC,
		Source:    "sadp",
		Activated: strings.EqualFold(doc.Activated, "true"),
	}, nil
}

// ParseONVIF reads one WS-Discovery ProbeMatch.
func ParseONVIF(b []byte) (Device, error) {
	var doc struct {
		Scopes string `xml:"Body>ProbeMatches>ProbeMatch>Scopes"`
		XAddrs string `xml:"Body>ProbeMatches>ProbeMatch>XAddrs"`
	}
	if err := xml.Unmarshal(b, &doc); err != nil {
		return Device{}, err
	}
	if doc.XAddrs == "" && doc.Scopes == "" {
		return Device{}, fmt.Errorf("not an ONVIF match")
	}
	d := Device{Source: "onvif", HTTPPort: 80, Activated: true}
	for _, scope := range strings.Fields(doc.Scopes) {
		low := strings.ToLower(scope)
		switch {
		case strings.Contains(low, "/hardware/"):
			d.Model = lastSlash(scope)
		case strings.Contains(low, "/name/"):
			d.Name = urlUnescape(lastSlash(scope))
		case strings.Contains(low, "/serial/") || strings.Contains(low, "/serialnumber/"):
			d.Serial = lastSlash(scope)
		}
	}
	addr := strings.Fields(doc.XAddrs)
	if len(addr) > 0 {
		if u, err := url.Parse(addr[0]); err == nil {
			d.IP = u.Hostname()
			if p := u.Port(); p != "" {
				if n, err := strconv.Atoi(p); err == nil {
					d.HTTPPort = n
				}
			}
		}
	}
	if d.IP == "" && d.Model == "" {
		return Device{}, fmt.Errorf("onvif reply had no address")
	}
	return d, nil
}

// Discover searches the LAN and any extra simulator addresses.
func Discover(ctx context.Context, opt Options) ([]Device, error) {
	if opt.Timeout <= 0 {
		opt.Timeout = 3 * time.Second
	}
	sadpPayload := SADPProbe("dalewood-" + strconv.FormatInt(time.Now().UnixNano(), 16))
	onvifPayload := ONVIFProbe(strconv.FormatInt(time.Now().UnixNano(), 16))

	type result struct {
		devs []Device
	}
	ch := make(chan result, 2)
	go func() {
		raws := probe(ctx, sadpAddr, sadpPayload, opt.ExtraSADP, opt.Timeout)
		var devs []Device
		for _, raw := range raws {
			if d, err := ParseSADP(raw); err == nil {
				devs = append(devs, d)
			}
		}
		ch <- result{devs}
	}()
	go func() {
		raws := probe(ctx, onvifAddr, onvifPayload, opt.ExtraONVIF, opt.Timeout)
		var devs []Device
		for _, raw := range raws {
			if d, err := ParseONVIF(raw); err == nil {
				devs = append(devs, d)
			}
		}
		ch <- result{devs}
	}()
	var all []Device
	for i := 0; i < 2; i++ {
		r := <-ch
		all = append(all, r.devs...)
	}
	return merge(all), nil
}

// Merge combines duplicate sightings of the same IP and web port.
func Merge(in []Device) []Device { return merge(in) }

func merge(in []Device) []Device {
	type key struct {
		ip   string
		port int
	}
	order := []key{}
	by := map[key]Device{}
	for _, d := range in {
		if d.IP == "" {
			continue
		}
		k := key{d.IP, d.HTTPPort}
		prev, ok := by[k]
		if !ok {
			order = append(order, k)
			by[k] = d
			continue
		}
		if prev.Model == "" {
			prev.Model = d.Model
		}
		if prev.Serial == "" {
			prev.Serial = d.Serial
		}
		if prev.Name == "" {
			prev.Name = d.Name
		}
		if prev.MAC == "" {
			prev.MAC = d.MAC
		}
		if prev.SDKPort == 0 {
			prev.SDKPort = d.SDKPort
		}
		if d.Source == "sadp" {
			prev.Source = "sadp"
		}
		if prev.Username == "" {
			prev.Username = d.Username
		}
		if prev.Password == "" {
			prev.Password = d.Password
		}
		if prev.Note == "" {
			prev.Note = d.Note
		}
		by[k] = prev
	}
	out := make([]Device, 0, len(order))
	for _, k := range order {
		out = append(out, by[k])
	}
	return out
}

func probe(ctx context.Context, dest string, payload []byte, extras []string, timeout time.Duration) [][]byte {
	conn, err := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4zero, Port: 0})
	if err != nil {
		return nil
	}
	defer conn.Close()
	_ = conn.SetDeadline(time.Now().Add(timeout))
	targets := append([]string{dest}, extras...)
	for _, t := range targets {
		addr, err := net.ResolveUDPAddr("udp4", t)
		if err != nil {
			continue
		}
		_, _ = conn.WriteToUDP(payload, addr)
	}
	var out [][]byte
	buf := make([]byte, 64<<10)
	for {
		if ctx.Err() != nil {
			return out
		}
		n, _, err := conn.ReadFromUDP(buf)
		if err != nil {
			return out
		}
		pkt := append([]byte(nil), buf[:n]...)
		// Ignore our own probe if multicast loopback delivers it.
		if strings.Contains(string(pkt), "<Types>inquiry</Types>") && !strings.Contains(string(pkt), "ProbeMatch") {
			continue
		}
		if strings.Contains(string(pkt), "NetworkVideoTransmitter") && strings.Contains(string(pkt), "<d:Probe>") && !strings.Contains(string(pkt), "ProbeMatch") {
			continue
		}
		out = append(out, pkt)
	}
}

func xmlEscape(s string) string {
	r := strings.NewReplacer("&", "&amp;", "<", "&lt;", ">", "&gt;", `"`, "&quot;")
	return r.Replace(s)
}

func lastSlash(s string) string {
	if i := strings.LastIndex(s, "/"); i >= 0 {
		return s[i+1:]
	}
	return s
}

func urlUnescape(s string) string {
	if u, err := url.PathUnescape(s); err == nil {
		return u
	}
	return s
}
