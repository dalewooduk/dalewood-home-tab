// Dalewood Farm Cameras — a small website for the farm's Hikvision PTZ cameras.
package main

import (
	"context"
	"flag"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"syscall"
	"time"

	"dalewood.farm/cameras/internal/config"
	"dalewood.farm/cameras/internal/mock"
	"dalewood.farm/cameras/internal/relay"
	"dalewood.farm/cameras/internal/server"
)

func main() {
	demo := flag.Bool("demo", false, "run with simulated cameras on this PC")
	mockMode := flag.Bool("mock", false, "same as -demo")
	addr := flag.String("addr", "0.0.0.0:8787", "address to listen on (use 0.0.0.0 so a phone on the WiFi can connect)")
	configPath := flag.String("config", "", "path to the camera list")
	flag.Parse()

	simulate := *demo || *mockMode
	path := *configPath
	if path == "" {
		if simulate {
			path = filepath.Join("data", "demo.json")
		} else {
			path = filepath.Join("data", "config.json")
		}
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		fail(err)
	}
	store, err := config.Open(path)
	if err != nil {
		fmt.Println("The camera list could not be read, so it was left untouched:")
		fail(err)
	}

	var farm *mock.Farm
	var sims []relay.Sim
	if simulate {
		farm = mock.Demo()
		if err := farm.Start(); err != nil {
			fail(err)
		}
		defer farm.Close()
		for _, cam := range farm.Cameras() {
			sims = append(sims,
				relay.Sim{Name: cam.SimName + "-main", Lavfi: cam.MainLavfi},
				relay.Sim{Name: cam.SimName + "-sub", Lavfi: cam.SubLavfi},
			)
		}
		if _, err := exec.LookPath("ffmpeg"); err != nil {
			fmt.Println("Demo pictures need ffmpeg. Real cameras do not: snapshots and recording work without it.")
		}
	}

	rel := relay.New(filepath.Dir(path))
	if simulate {
		rel.PublishRTSP()
	}
	if err := rel.Start(sims); err != nil {
		rel.Close()
		rel = nil
		fmt.Println(err)
		fmt.Println("Continuing without live video. Adding cameras and pan/tilt can still be used.")
	} else {
		defer rel.Close()
	}

	if simulate {
		rtsp := 8554
		if rel != nil {
			rtsp = rel.RTSPPort()
		}
		if err := seedDemo(store, farm, rtsp); err != nil {
			fail(err)
		}
	}

	app := server.New(store, rel, farm, simulate, *addr)
	defer app.Close()

	ln, err := net.Listen("tcp", *addr)
	if err != nil {
		fmt.Printf("Could not listen on %s.\nIf Dalewood Farm Cameras is already open, close that window and try again.\n", *addr)
		fail(err)
	}
	srv := &http.Server{Handler: app.Handler(), ReadHeaderTimeout: 10 * time.Second, IdleTimeout: 2 * time.Minute}

	fmt.Println()
	fmt.Println("Dalewood Farm Cameras")
	fmt.Println("---------------------")
	if simulate {
		fmt.Println("Demo mode is on. The cameras are simulated on this PC.")
		fmt.Println("Simulator login for each camera: admin / farm-demo")
	}
	fmt.Printf("Camera list: %s\n", path)
	fmt.Println("Leave this window open while you watch the cameras.")
	_, port, _ := net.SplitHostPort(*addr)
	fmt.Printf("On this PC:    http://127.0.0.1:%s\n", port)
	for _, u := range server.LANURLs(*addr) {
		fmt.Printf("On your phone: %s\n", u)
	}
	fmt.Println("The phone must be on the same Wi-Fi. If Windows calls that network Public,")
	fmt.Println("set it to Private (Settings, Network and internet, Wi-Fi, your network),")
	fmt.Println("or allow Dalewood Farm Cameras through the firewall for Public networks.")
	fmt.Println()

	go func() {
		sig := make(chan os.Signal, 1)
		signal.Notify(sig, os.Interrupt, syscall.SIGTERM)
		<-sig
		fmt.Println()
		fmt.Println("Stopping Dalewood Farm Cameras…")
		ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
		defer cancel()
		_ = srv.Shutdown(ctx)
	}()
	if err := srv.Serve(ln); err != nil && err != http.ErrServerClosed {
		fail(err)
	}
}

func seedDemo(store *config.Store, farm *mock.Farm, rtspPort int) error {
	byName := map[string]*mock.Camera{}
	for _, cam := range farm.Cameras() {
		byName[cam.Name] = cam
	}
	existing := store.Cameras()
	if len(existing) > 0 {
		seen := map[string]bool{}
		for _, c := range existing {
			cam := byName[c.Name]
			if cam == nil || (c.Host != "127.0.0.1" && c.Host != cam.Host()) {
				continue
			}
			// The simulator picks a free web port each start. Point the saved
			// demo cameras at the listeners that are actually up.
			seen[cam.Name] = true
			c.Host = cam.Host()
			c.HTTPPort = cam.Port()
			c.RTSPPort = rtspPort
			c.RTSPMainPath = "/" + cam.SimName + "-main"
			c.RTSPSubPath = "/" + cam.SimName + "-sub"
			c.Username = cam.Username
			c.Password = cam.Password
			if err := store.Put(c); err != nil {
				return err
			}
		}
		for _, cam := range farm.Cameras() {
			if seen[cam.Name] {
				continue
			}
			if err := store.Put(demoCamera(cam, rtspPort)); err != nil {
				return err
			}
		}
		return nil
	}
	for _, cam := range farm.Cameras() {
		if err := store.Put(demoCamera(cam, rtspPort)); err != nil {
			return err
		}
	}
	return nil
}

func demoCamera(cam *mock.Camera, rtspPort int) config.Camera {
	ptz, focus, iris := cam.PTZ, cam.Focus, cam.Iris
	return config.Camera{
		ID: newDemoID(cam.SimName), Name: cam.Name, Host: cam.Host(), HTTPPort: cam.Port(),
		RTSPPort: rtspPort, Username: cam.Username, Password: cam.Password, Channel: 1, Note: cam.Note,
		RTSPMainPath: "/" + cam.SimName + "-main", RTSPSubPath: "/" + cam.SimName + "-sub",
		Model: cam.Model, Serial: cam.Serial, Firmware: cam.Firmware, DeviceType: cam.DeviceType,
		PTZ: &ptz, Focus: &focus, Iris: &iris, MaxPresets: cam.MaxPresets, OpticalZoom: cam.OpticalZoom,
	}
}

func newDemoID(name string) string {
	return "demo-" + name
}

func fail(err error) {
	fmt.Println(err)
	os.Exit(1)
}
