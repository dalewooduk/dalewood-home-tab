package auth

import (
	"strings"
	"testing"
)

func TestPasswordRoundTrip(t *testing.T) {
	hash, err := Hash("farm-gate")
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(hash, "farm-gate") {
		t.Fatalf("hash stored the password: %s", hash)
	}
	if !Verify(hash, "farm-gate") {
		t.Fatal("expected match")
	}
	if Verify(hash, "other") {
		t.Fatal("expected mismatch")
	}
	if Verify("not-a-hash", "x") {
		t.Fatal("garbage hash should not verify")
	}
}
