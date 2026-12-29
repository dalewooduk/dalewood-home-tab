# Dalewood Farm Cameras

The pictures below are from the built-in demo (colour test patterns stand in for the real cameras).

![Four cameras in the grid, each on the sub stream](docs/screenshots/grid-desktop.png)

![Yard Dome open, with pan, tilt, zoom, focus, iris and presets](docs/screenshots/single-ptz.png)

![Settings, with Find cameras and the note that port 8000 is not the web port](docs/screenshots/settings.png)

![The same grid on a phone](docs/screenshots/grid-mobile.png)

A simple website for the Hikvision cameras at Dalewood Farm (Dalewood Simmentals, near Pickering). It runs on a PC in the house, on the same Wi‑Fi as the cameras. You open it in a browser on that PC, or on a phone joined to the same Wi‑Fi.

It is meant to replace iVMS-4200 for day-to-day viewing and moving the domes.

The yard dome on the sheet is a **DS-2DE4A225IW-DE** at **192.168.1.100**. Its web page is `http://192.168.1.100` (port **80**). That is the port this app uses. Port **8000** on the sheet is the Hikvision SDK port for iVMS-4200 and Hik-Connect. Do not type 8000 into this app.

## What you can do

- See all the cameras together. The grid uses the lighter **sub stream**, so it is kinder to the wireless bridge between the house and the lower barn.
- Open one camera large. That uses the sharper **main stream**, and drops it again when you go back, so the bridge is not carrying a picture nobody is watching.
- Pan, tilt and zoom by holding a joystick or the arrow buttons. Letting go sends stop. There is also a Stop button.
- Set the speed, go to a preset, and save the current view under a name.
- Focus and iris, when the camera says it can (the DS-2DE4A225IW-DE can).
- Save a JPEG snapshot, and record a short clip on this PC (up to 3 minutes).
- Search the Wi‑Fi for Hikvision cameras and add one in a click. You still type the camera password yourself.
- Optionally set a password for this website, so a visitor on the Wi‑Fi cannot open it.

If the picture drops, it tries to connect again on its own.

## Windows: start it

1. Copy this folder onto the PC (for example `C:\Dalewood Farm Cameras`).
2. Double-click **start.bat**.
3. Leave the black window open. Closing it stops the cameras page.
4. The window prints addresses. On the PC, open `http://127.0.0.1:8787`.
5. The first start downloads a small video helper (go2rtc) and needs the internet once. After that it works offline.
6. If Windows Firewall asks, allow Dalewood Farm Cameras on **private** networks. If a phone on the Wi‑Fi can open the page but the picture will not start, also allow **go2rtc** if Windows asks about it.

To put a shortcut on the desktop: right-click `start.bat`, choose **Show more options**, then **Send to**, then **Desktop**.

If `dist\dalewood-cameras.exe` is missing and the window says Go is not installed, install Go once from [https://go.dev/dl/](https://go.dev/dl/) (the Windows installer), then double-click `start.bat` again. You do not need to learn Go.

### Phone on the same Wi‑Fi

The phone must be on the house Wi‑Fi, not mobile data. In the black window, use the line **On your phone**. It looks like `http://192.168.1.20:8787`. The same address is on the **Settings** page under **On your phone**. Prefer the one that starts with 192.168.

Windows often calls the home Wi‑Fi a **Public** network. A phone cannot open the page until that network is **Private**, or you allow the program through the firewall for public networks.

1. Settings → Network & internet → Wi‑Fi → the house network → **Private**.
2. If a firewall window pops up, tick **Private** and **Public**, then Allow.

Leave the black window open, and set the PC not to sleep while you want the pictures: Settings → System → Power → when plugged in, set sleep to **Never**.

To keep the name **Dalewood Farm Cameras** on the home screen:

- iPhone: Safari → Share → **Add to Home Screen**. The name is Dalewood Farm Cameras.
- Android: Chrome menu → **Add to Home screen** or **Install**.

### A password for the page

Settings → **App password**. This is a password for the website, separate from each camera’s password. Anyone who can join the Wi‑Fi could otherwise open the page.

Do not open port 8787 on the router. This app is for the home network only. There is no lock icon in the browser because it stays on the Wi‑Fi and does not use the public internet.

## Add your cameras

Open **Settings**.

**Find cameras** searches the Wi‑Fi (the same kind of search as Hikvision SADP, plus ONVIF). It lists the model, IP address and serial number. **Add** puts that camera in the list. Type the camera password (the same one you use on the camera’s web page; the username is often `admin`) and press **Save**, then **Test connection**.

Or press **Add a camera** and type it yourself. For the yard dome:

| Field | Value |
| --- | --- |
| Name | Yard Dome |
| IP address | 192.168.1.100 |
| Web port | 80 |
| RTSP port | 554 |
| Username | admin |
| Password | the camera’s own password |
| Channel | 1 |

Channel 1 is right for a normal dome. Only change it for a recorder that has several cameras on it.

The note under the ports is deliberate: port 8000 is not the web port. If a test says the password is wrong, check Caps Lock. If it cannot reach the camera, check the IP and that this PC is on the same network.

### How to find an IP address

1. Use **Find cameras** in Settings. That is the easiest.
2. Or look at the list you already wrote down. The yard dome is 192.168.1.100.
3. Or log in to the house router and look at connected devices.
4. Hikvision’s SADP tool, if you still have it, shows the same addresses. The “Server port” or “SDK port” of 8000 in that tool is not the port you type here.

### Turn on ISAPI and RTSP

On a PC browser, open the camera, for example `http://192.168.1.100`, and log in.

Firmware menus differ slightly. Look for these:

1. **Configuration → Network → Advanced Settings → Integration Protocol**. Tick **Enable Hikvision-CGI** (this is ISAPI) and save.
2. **Configuration → Network → Advanced Settings → RTSP**. Tick enable. Port **554**. Authentication can stay digest/basic. Save.
3. **Configuration → Network → Basic Settings → Port**. Note the **HTTP port** (usually 80). Leave the SDK / server port at 8000 for iVMS if you still use it, but type **80** in this app, not 8000.
4. **Configuration → Video/Audio → Video**. Set the sub stream to **H.264**, a small size (640×360 is plenty) and a modest bitrate. Set the main stream to **H.264** as well if a picture will not start. Browsers are happiest with H.264. H.265 often shows a black picture.
5. The user needs permission to preview and to control PTZ. The admin user already has that.

You do not need Hik-Connect enabled for this app.

### Moving a dome

Open the camera from the grid.

- Drag the round pad, or hold an arrow. Up on the screen tilts the camera up.
- Zoom + and Zoom −.
- The slider is the speed, from 1 to 100.
- **Stop** stops a move immediately. Letting go also sends stop. A hold lasts up to 6 seconds. If the phone locks or the page closes mid-move, the PC sends stop on its own after 6 seconds so a dome is not left spinning.
- Presets: tap a saved view to go there. Aim the camera, type a number and a name (Gate, Feeders), press **Save view**. The DS-2DE4A225IW-DE has 300 preset slots. The first eight also answer the number keys.
- Focus near / far, and iris close / open, appear when the camera reports them.

On a keyboard: arrow keys move, `+` and `-` zoom, `[` and `]` focus, `,` and `.` iris, `S` snapshot. `F` fills the screen with that camera (double-click the picture does the same). `Esc` leaves full screen, then goes back to the grid. In full screen a small pad stays on the picture so you can still move the camera; it fades until you move the mouse.

**Send to TV** on a camera (or on the full-screen picture) lists Fire TVs that imported from this PC and are still running the app. Pick one to open that camera full screen on the stick, or to show every camera. The stick has to have Dalewood Farm Cameras open. A short message on the stick says it is linked.

**Cast** (Chrome or Edge) sends one camera to a Chromecast or Google TV on the same Wi-Fi. On any Windows PC, **Win+K** mirrors the whole screen to a Miracast TV.

### The barn link

The lower barn is reached over a Ubiquiti NanoStation, so the link is the narrow part. The grid only pulls sub streams. Opening one camera pulls that camera’s main stream and releases it when you go back. If the large picture keeps stalling, tick **Use the lighter sub stream** under the picture.

### Snapshots and recordings

**Snapshot** asks the camera for a JPEG (its own still picture, not a program called ffmpeg) and saves it in `data\snapshots`. The browser downloads a copy too.

**Record** saves an MP4 in `data\recordings` for up to 3 minutes, from the picture already on screen. Press **Stop recording** sooner if you want a shorter clip. Neither button needs any other software installed.

## Try it before the cameras are plugged in

Double-click **start-demo.bat** (or `./start-demo.sh` on Mac/Linux).

This starts four simulated cameras on the PC, including a DS-2DE4A225IW-DE with pan, tilt, zoom, focus, iris and presets. Nothing is sent to the real network. The simulator password is `admin` / `farm-demo`, shown on the blue banner. The demo needs ffmpeg if you want the test pictures (real cameras do not need ffmpeg for live view).

Your real camera list is a different file (`data\config.json`) and is not touched by the demo.

## Fire TV Stick

The Fire TV app is in `android-tv/`. It talks to the cameras on the Wi-Fi by itself, so the laptop can be off while you watch. Step-by-step sideloading is in `FIRE-TV-INSTALL.txt`. Double-click `install-to-firestick.bat` after ADB debugging is turned on, and type the stick's IP address.

On the PC Settings page, **Fire TV** shows a 6 digit code. On the stick, choose **Import from the house PC** and enter that code with the arrows. That copies the camera names and passwords so you do not type them on the remote, and it pairs the stick so **Send to TV** on the PC can open a camera there. Leave the Fire TV app running. The same page shows a Downloader address ending in `/Dalewood-Farm-Cameras.apk` if you would rather install it from the stick. If the stick already had an older copy, install this one over it.

## Mac or Linux

```bash
chmod +x start.sh start-demo.sh
./start.sh
```

You need Go installed (`sudo apt install golang-go` on Ubuntu, or the installer from [https://go.dev/dl/](https://go.dev/dl/)). ffmpeg is only needed for the demo pictures and is already on many Linux PCs (`sudo apt install ffmpeg`).

## If something is wrong

| What you see | What to try |
| --- | --- |
| Test connection says the password is wrong | Retype it, then wait. Do not keep pressing Test. Username is usually `admin`. |
| It says the camera has locked logins | Too many wrong passwords. Wait the number of minutes it shows. Saving the right password, then opening the camera again, starts the picture without closing this program. |
| Test connection cannot reach the camera | Same Wi‑Fi? Right IP? If the web port is 8000, change it to 80. |
| Test connection mentions ISAPI or Hikvision-CGI | Turn on Integration Protocol, as above. |
| The page opens but the picture says Reconnecting | Turn on RTSP, port 554. Set the stream to H.264. |
| The PC has a picture and the phone does not | The phone is on mobile data, or the firewall blocked the program. Allow it on private networks. Use the 192.168 address from the window, not 127.0.0.1. |
| A dome will not move | It may be a fixed camera (Top Field in the demo is). Or the user is not allowed PTZ control. |
| A dome keeps moving | Press Stop, or refresh the page. The app also stops a move if it stops hearing from the phone. |
| “Port is busy” | Dalewood Farm Cameras is already running. Close the other window. |

Camera passwords live only in `data\config.json` on this PC. Do not email that file.

## For someone setting the program up again

The page is a small Go program. `start.bat` runs `dist\dalewood-cameras.exe` if it is there, otherwise it builds it with Go. Live video is go2rtc 1.10.0, downloaded into `data\bin` on first start and checked against a known checksum. The browser never speaks RTSP. go2rtc pulls the camera’s RTSP address (`/Streaming/Channels/101` for main, `102` for sub) and the page plays it back as WebRTC, or as MSE if WebRTC cannot get through.

PTZ is Hikvision ISAPI with digest login: `PUT /ISAPI/PTZCtrl/channels/1/continuous` with pan, tilt and zoom. Zero means stop. Presets, focus and iris use the matching ISAPI paths. Tests in this folder check those requests against a simulated DS-2DE4A225IW-DE, including that port 8000 is refused as a web port.

```bash
go test ./...
go run ./cmd/dalewood --demo
```
