package main

import (
	"context"
	"encoding/json"
	"errors"
	"log"
	"net/http"
	"os"
	"os/signal"
	"sync/atomic"
	"syscall"
	"time"
)

var revision = "local"

type Version struct {
	Revision    string `json:"revision"`
	Environment string `json:"environment"`
	Slot        string `json:"slot"`
	Pod         string `json:"pod"`
}

func routes(info Version, ready *atomic.Bool) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
	})
	mux.HandleFunc("GET /readyz", func(w http.ResponseWriter, r *http.Request) {
		if !ready.Load() {
			http.Error(w, "draining", http.StatusServiceUnavailable)
			return
		}
		w.WriteHeader(http.StatusOK)
	})
	mux.HandleFunc("GET /version", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("Cache-Control", "no-store")
		if err := json.NewEncoder(w).Encode(info); err != nil {
			log.Printf("response failed: %v", err)
		}
	})
	return mux
}

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	pod, _ := os.Hostname()
	info := Version{revision, os.Getenv("ENVIRONMENT"), os.Getenv("SLOT"), pod}
	var ready atomic.Bool
	srv := &http.Server{Addr: ":8080", Handler: routes(info, &ready), ReadHeaderTimeout: 3 * time.Second, WriteTimeout: 5 * time.Second, IdleTimeout: 30 * time.Second}
	ready.Store(true)
	go func() {
		if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Fatal(err)
		}
	}()
	log.Printf("serving %s in %s/%s", revision, info.Environment, info.Slot)
	<-ctx.Done()
	ready.Store(false)
	time.Sleep(3 * time.Second)
	deadline, cancel := context.WithTimeout(context.Background(), 8*time.Second)
	defer cancel()
	if err := srv.Shutdown(deadline); err != nil {
		log.Fatal(err)
	}
}
