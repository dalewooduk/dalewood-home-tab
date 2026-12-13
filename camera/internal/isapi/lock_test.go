package isapi

import (
	"strings"
	"testing"
	"time"
)

func TestParseLockout(t *testing.T) {
	body := []byte(`<?xml version="1.0" encoding="UTF-8"?>
<userCheck>
<statusValue>401</statusValue>
<statusString>Unauthorized</statusString>
<lockStatus>lock</lockStatus>
<unlockTime>1200</unlockTime>
<retryLoginTime>0</retryLoginTime>
</userCheck>`)
	le := ParseLock(body)
	if le == nil || !le.Locked || le.UnlockAfter != 1200*time.Second {
		t.Fatalf("%+v", le)
	}
	if !strings.Contains(le.Error(), "locked logins") || !strings.Contains(le.Error(), "20 minutes") {
		t.Fatal(le.Error())
	}
	if ParseLock([]byte(`<ResponseStatus><statusString>Unauthorized</statusString></ResponseStatus>`)) != nil {
		t.Fatal("plain unauthorized looked like a lockout")
	}
	left := ParseLock([]byte(`<userCheck><lockStatus>unlock</lockStatus><unlockTime>0</unlockTime><retryLoginTime>3</retryLoginTime></userCheck>`))
	if left == nil || left.Locked || left.RetriesLeft != 3 || !strings.Contains(left.Error(), "3 tries left") {
		t.Fatalf("%+v %v", left, left)
	}
}

func TestSuggestedNameUsesDeviceName(t *testing.T) {
	if got := SuggestedName("DS-2DE4A225IW-DE", "Yard Dome", "DS-2DE4A225IW-DE"); got != "Yard Dome" {
		t.Fatal(got)
	}
	if got := SuggestedName("Lower barn", "IP Camera", "DS-2DE2A404IW-DE3"); got != "Lower barn" {
		t.Fatal(got)
	}
	if got := SuggestedName("", "Lane", "DS-2DE4A425IW-DE"); got != "Lane" {
		t.Fatal(got)
	}
	if got := SuggestedName("DS-2DE4A425IW-DE", "DS-2DE4A425IW-DE", "DS-2DE4A425IW-DE"); got != "DS-2DE4A425IW-DE" {
		t.Fatal(got)
	}
}
