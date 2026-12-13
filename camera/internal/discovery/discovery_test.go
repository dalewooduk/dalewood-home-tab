package discovery

import (
	"strings"
	"testing"
)

func TestParseSADPUserCamera(t *testing.T) {
	raw := []byte(`<?xml version="1.0" encoding="utf-8"?>
<ProbeMatch>
<Uuid>abc</Uuid>
<Types>inquiry</Types>
<DeviceDescription>DS-2DE4A225IW-DE</DeviceDescription>
<DeviceSN>DS2DE4A225IWDE0001</DeviceSN>
<CommandPort>8000</CommandPort>
<HttpPort>80</HttpPort>
<MAC>a4-14-37-10-01-64</MAC>
<IPv4Address>192.168.1.100</IPv4Address>
<Activated>true</Activated>
</ProbeMatch>`)
	d, err := ParseSADP(raw)
	if err != nil {
		t.Fatal(err)
	}
	if d.Model != "DS-2DE4A225IW-DE" || d.IP != "192.168.1.100" || d.Serial != "DS2DE4A225IWDE0001" {
		t.Fatalf("%+v", d)
	}
	if d.HTTPPort != 80 {
		t.Fatalf("http port %d", d.HTTPPort)
	}
	if d.SDKPort != 8000 {
		t.Fatalf("sdk port %d", d.SDKPort)
	}
	if d.HTTPPort == d.SDKPort {
		t.Fatal("web port and SDK port must stay separate")
	}
}

func TestParseONVIF(t *testing.T) {
	raw := []byte(`<?xml version="1.0" encoding="UTF-8"?>
<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery">
<soap:Body><d:ProbeMatches><d:ProbeMatch>
<d:Scopes>onvif://www.onvif.org/hardware/DS-2DE4A225IW-DE onvif://www.onvif.org/name/Yard%20Dome onvif://www.onvif.org/serial/YW01</d:Scopes>
<d:XAddrs>http://192.168.1.100/onvif/device_service</d:XAddrs>
</d:ProbeMatch></d:ProbeMatches></soap:Body></soap:Envelope>`)
	d, err := ParseONVIF(raw)
	if err != nil {
		t.Fatal(err)
	}
	if d.Model != "DS-2DE4A225IW-DE" || d.IP != "192.168.1.100" || d.HTTPPort != 80 || d.Name != "Yard Dome" || d.Serial != "YW01" {
		t.Fatalf("%+v", d)
	}
}

func TestProbePayloads(t *testing.T) {
	sadp := string(SADPProbe("abc"))
	if !strings.Contains(sadp, "<Types>inquiry</Types>") || !strings.Contains(sadp, "<Probe>") {
		t.Fatal(sadp)
	}
	onvif := string(ONVIFProbe("abc"))
	if !strings.Contains(onvif, "http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe") {
		t.Fatal("missing probe action")
	}
	if !strings.Contains(onvif, "NetworkVideoTransmitter") {
		t.Fatal(onvif)
	}
}
