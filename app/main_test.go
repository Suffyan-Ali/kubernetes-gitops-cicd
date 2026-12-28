package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
)

func TestIdentity(t *testing.T) {
	var ready atomic.Bool
	want := Version{"abc123", "staging", "green", "probe-1"}
	w := httptest.NewRecorder()
	routes(want, &ready).ServeHTTP(w, httptest.NewRequest("GET", "/version", nil))
	var got Version
	if err := json.NewDecoder(w.Body).Decode(&got); err != nil || got != want || w.Code != 200 {
		t.Fatalf("response: %+v, err: %v", got, err)
	}
	if w.Header().Get("Content-Type") != "application/json" || w.Header().Get("Cache-Control") != "no-store" {
		t.Fatal(w.Header())
	}
}

func TestProbesAndMethods(t *testing.T) {
	var ready atomic.Bool
	h := routes(Version{}, &ready)
	for _, c := range []struct {
		method, path string
		ready        bool
		code         int
	}{
		{"GET", "/healthz", false, 200}, {"GET", "/readyz", false, 503}, {"GET", "/readyz", true, 200},
		{"POST", "/version", true, 405}, {"GET", "/unknown", true, 404}, {"HEAD", "/healthz", true, http.StatusOK},
	} {
		t.Run(c.method+c.path+http.StatusText(c.code), func(t *testing.T) {
			ready.Store(c.ready)
			w := httptest.NewRecorder()
			h.ServeHTTP(w, httptest.NewRequest(c.method, c.path, nil))
			if w.Code != c.code {
				t.Fatalf("got %d, wanted %d", w.Code, c.code)
			}
		})
	}
}
