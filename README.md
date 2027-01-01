# Dalewood Home Tab

The home screen for Dalewood Farm. It runs on the Raspberry Pi in the house and shows the weather, the cameras, Spotify, Eufy and the birds, on the touch display.

A mouse and a keyboard work as well, if the touch screen ever misbehaves. The little white bar on the left is the menu. Click it, or rest the mouse pointer on it. The pointer hides after a few seconds of sitting still, and comes back as soon as you move the mouse.

![Home screen](docs/screenshots/home-menu-closed.png)

## Try it on a laptop first

You can look at the dashboard on a Windows laptop before it goes on the Pi. The pictures are samples. Nothing is sent to the farm.

1. Install Python from [python.org](https://www.python.org/downloads/). On the first screen of the installer, tick **Add python.exe to PATH**. That install includes the `py` command.
2. On the project page, choose **Code**, then **Download ZIP**, and unzip it.
3. Open Command Prompt in the unzipped folder. It is the folder that contains `install.sh` and a folder named `dashboard`.
4. Run:

```bat
py -m dashboard
```

5. Open [http://127.0.0.1:8090/?demo=1](http://127.0.0.1:8090/?demo=1)

Click the white bar on the left. The menu should open. Resting the mouse on the bar opens it too. If `py` is not found, use `python -m dashboard` instead.

## Put it on the Pi

On a new Raspberry Pi 5, with Raspberry Pi OS (64-bit, desktop) and the Pi on the internet, open **Terminal** and paste this one line:

```bash
curl -fsSL https://raw.githubusercontent.com/dalewooduk/dalewood-home-tab/main/install.sh | bash
```

Type your login password if the Pi asks. The installer tells you what it is doing, in plain English. It is safe to run the same line again later. It will not wipe the settings you have typed on the screen.

When it finishes, restart the Pi:

```bash
sudo reboot
```

The dashboard opens by itself after that, including after a power cut.

This is written for Raspberry Pi OS Bookworm. A newer Raspberry Pi OS called Trixie works too. It is only for a Raspberry Pi 5, 64-bit.

## Running on a NAS with Docker (UGREEN / ARM64)

The same dashboard can run 24/7 on a home NAS, including a UGREEN NASync DH2300, next to Frigate. The Pi install above is unchanged.

The hands-off setup pulls a ready-made image. After a pull request is merged into `main`, GitHub builds that image, and the NAS picks it up by itself. There is no zip download and no rebuild on the NAS.

### Auto-updating UGREEN NAS setup

1. On the NAS, create the settings folder. In **Files**, open `docker`, make a folder named `dalewood-home-tab`, and inside it make a folder named `config`. Or, over SSH:

```bash
mkdir -p /volume1/docker/dalewood-home-tab/config
```

2. Open **UGREEN Docker**, then **Project**, then **Create**. Name the project `dalewood-home-tab`. Paste this, which is the same as [`docker-compose.nas.yml`](docker-compose.nas.yml), and start the project:

```yaml
services:
  dalewood:
    image: ghcr.io/dalewooduk/dalewood-home-tab:latest
    container_name: dalewood-home-tab
    restart: unless-stopped
    ports:
      - "8090:8090"
    environment:
      TZ: Europe/London
      DALEWOOD_HOST: "0.0.0.0"
      DALEWOOD_PORT: "8090"
      DALEWOOD_CONFIG: /config/config.json
      DALEWOOD_DOCKER: "1"
    volumes:
      - /volume1/docker/dalewood-home-tab/config:/config
    labels:
      com.centurylinklabs.watchtower.enable: "true"

  watchtower:
    image: nickfedor/watchtower:latest
    container_name: dalewood-home-tab-watchtower
    restart: unless-stopped
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
    command: --label-enable --cleanup --interval 900
    environment:
      TZ: Europe/London
      DOCKER_API_VERSION: "1.44"
```

That file pulls `ghcr.io/dalewooduk/dalewood-home-tab:latest`. Camera passwords and weather keys stay in `/volume1/docker/dalewood-home-tab/config`, so an update never touches them. Only port **8090** is published. A small Watchtower helper checks for a new image every 15 minutes and updates only Dalewood Home Tab. Frigate and Tailscale on the same NAS are left alone.

3. After the first GitHub Actions run, GitHub may create the container package as **Private**. Open the package on GitHub (`dalewood-home-tab` under Packages for `dalewooduk`), then **Package settings**, and change the visibility to **Public**. This is a one-time step so the NAS can pull the image with no login.

Then open `http://<nas-ip>:8090` from a computer, tablet or phone on the home Wi-Fi. Type the camera passwords and weather keys in **Settings**.

### Build it on the NAS instead

If you would rather build on the NAS, with Docker already installed:

```bash
mkdir -p /volume1/docker/dalewood-home-tab
cd /volume1/docker/dalewood-home-tab
git clone https://github.com/dalewooduk/dalewood-home-tab.git .
docker compose up -d --build
```

If the NAS has no Git, copy this project folder onto it and run `docker compose up -d --build` in that folder.

Those files stay in the `config` folder next to `docker-compose.yml`. Rebuilding the container does not wipe them.

Only port **8090** is published. Camera pictures, live view and pan/tilt all go through that port, so Frigate can keep `8971` and `8554`.

To update a local build later:

```bash
cd /volume1/docker/dalewood-home-tab
git pull
docker compose up -d --build
```

**Away from home.** Install Tailscale on the NAS and on the phone. Leave Tailscale connected, then open `http://<nas-tailscale-ip>:8090`. The same pages, still pictures and live cameras work over Tailscale. Add the page to the home screen in Chrome for a full-screen window.

On a landscape tablet the 1920×1200 screen scales to fit, so Home still shows Weather, all three cameras and Flight Radar. A phone held upright uses a scrolling layout. Live camera view plays through port 8090. Light uses the camera’s smaller sub-stream. Med is a 960×540 H.264 picture made from the HD main stream while someone is watching. HD uses the main stream. Tablets and phones ask for H.264, so the NAS copies H.264 through when the camera already sends it and converts H.265 only while someone is watching. The NAS starts on Med, which stays smooth on a tablet or phone over the home Wi-Fi or Tailscale. Live playback keeps about a second of picture in hand, so a short hitch on Med or HD does not freeze the view. The still picture stays on screen until live video actually has a frame, including while HD or Med is starting. Nothing is converted while the cameras are idle. The Pi touch display still uses the original 1920×1200 landscape screen and its own on-screen keyboard. Tablets and phones use the device keyboard.

## First time on the screen

The first screen is a short setup. You can skip any step and fill it in later under **Settings**. Everything you type stays on this Pi. It is not uploaded with the dashboard.

The on-screen keyboard appears when you tap a box. A USB keyboard types in the normal way as well. There is also a **Keyboard** button in the menu. On a tablet or phone the device’s own keyboard is used instead, so two keyboards do not appear together.

## Weather (Ecowitt)

If the little Ecowitt gateway box is on the same Wi-Fi as the Pi, the dashboard finds it and shows the weather with no keys at all.

To use the Ecowitt website instead, two things are required, and one extra key:

1. The **API key**
2. The station **MAC address** (it looks like `A1:B2:C3:D4:E5:F6`)
3. The **Application Key**. The Ecowitt cloud will not answer without it. On [ecowitt.net](https://ecowitt.net), sign in, open your profile, then **Private Center**, and copy the Application Key.

On the Pi you can type them in Settings, or paste one line in the Terminal. Use your own key and MAC, not an example:

```bash
dalewood-home-tab set weather --api-key YOUR_API_KEY --mac YOUR_MAC --app-key YOUR_APPLICATION_KEY
```

The line `--app-key` can be left off when the gateway is on the Wi-Fi. The dashboard restarts and the weather shows straight away.

The numbers on the screen come from your station. The next hours and the 5-day forecast are a Met Office forecast for Cropton. The line under the big temperature is today’s temperature from the station. On the Weather page, tap Temperature, Rain today or Wind to see the last 24 hours and the last 7 days.

## Update

Your settings, camera passwords, and the logins in the browser (Eufy, Spotify, Google) stay on the Pi when you update. They are not inside the program folder.

```bash
dalewood-home-tab update
```

Running the install line again does the same thing and also leaves those files alone.

After that install, you can update from the screen: **Settings**, then **About**, then **Update now**. It shows the version on this Pi and whether a newer one is on GitHub. The first time, the button is not there until you run the install line above over SSH. After that, the button does the same update. If it cannot download, the screen says what went wrong and keeps the version you already have.

## Spotify

Two different things are going on, and only one of them needs a code from you.

**The speaker.** After install, this Pi shows up in the Spotify app on your phone as a speaker called **Dalewood Farm**. Open Spotify, tap the speaker icon, and choose Dalewood Farm. That needs Spotify Premium, which you already have. You do not type your Spotify password into Dalewood Home Tab for this part.

**The buttons on the screen.** Play, pause, skip and volume need a free Spotify app that you create once:

1. On a computer, open [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard) and log in with Spotify.
2. Create an app. The name can be `Dalewood`.
3. In the app’s settings, add this redirect address exactly, then save:

   `http://127.0.0.1:8090/api/spotify/callback`

4. Copy the **Client ID**.
5. On the Pi, open **Settings**, paste the Client ID, tap **Save**, then **Sign in to Spotify**. From the Terminal, the same Client ID is:

```bash
dalewood-home-tab set spotify --client-id YOUR_CLIENT_ID
```

6. Log in with your Spotify account in the window that opens. You only do this once. The SSH line does not sign you in by itself.

If the sound should come out of a Bluetooth speaker, open **Settings**, then **Bluetooth speaker**. Put the speaker in pairing mode, tap **Look for speakers**, then **Use**. A USB speaker needs no pairing: plug it in and choose it as the Pi’s sound output if the Pi does not do that itself.

## Photos for the slideshow

When nobody has touched the screen for a few minutes (you choose how many, in Settings), the Pi shows your photos with the clock and the weather. Each photo stays for 3 minutes, then the next one fades in. You can change that in Settings. Touch the screen, click, or move the mouse, and you are back at home.

Easiest way, with Google Drive:

1. Put the photos in a folder on Google Drive.
2. Share that folder as **Anyone with the link** can view.
3. Copy the link.
4. On the Pi, open **Settings** and paste it into **Google Drive folder link**. Tap **Save**. From the Terminal:

```bash
dalewood-home-tab set photos --drive-url "https://drive.google.com/drive/folders/FOLDER_ID?usp=sharing"
```

A bare folder id works too: `dalewood-home-tab set photos --drive-url FOLDER_ID`. The dashboard restarts and the slideshow uses that folder. Other settings are left as they are.

You do not need a Google API key for that. If the folder later shows no pictures, you can add a key from Google Cloud (APIs & Services → Credentials → Create API key, and turn on the Google Drive API). Paste that key in the box underneath. Most people will not need it.

Even easier, with no Google account: copy pictures onto the Pi in the folder `Pictures/Dalewood` inside your home folder (a USB stick is fine). They are included in the slideshow as well.

## Cameras

The yard, lower barn and cattle shed are already filled in:

| Name | Address | Model |
| --- | --- | --- |
| Yard | 192.168.1.80 | DS-2DE4A225IW-DE |
| Lower Barn | 192.168.1.81 | DS-2DE2A404IW-DE3 |
| Cattle Shed | 192.168.1.82 | DS-2DE4A425IW-DE |

In **Settings**, type the password for each camera (the same one you use on the camera’s own web page). The username is usually `admin`. Leave the ports as they are: web port **80**, picture port **554**. Port 8000 is for the old Hikvision program and is not used here.

On the camera’s own web page, turn on **Hikvision-CGI / ISAPI** and **RTSP**, and set the picture to **H.264** if a camera stays black.

The home screen shows a still picture from each of the three cameras, stacked as three equal landscape pictures and refreshed every 30 seconds while Home is open, and again when you come back if a picture is older than about 25 seconds. Under the weather, Flight Radar shows the nearest aircraft, and a military aircraft always comes first. The card shows a photo of that aircraft when one can be found, or a drawing of the type if the Pi is offline. Tap that card for a live radar map around Cropton, with a dark map of the towns, roads and coast behind the range rings. The map opens at 5 miles. You can switch between 5, 10, 25, 50 and 100 miles, zoom in or out, and tap an aircraft for its details and photo. The range rings are labelled in miles. If the map tiles cannot be reached, the radar still shows the range rings. The stills are sharper than a tiny thumbnail, and they stay still pictures so this 1 GB Pi does not have to run three live streams on Home. Each still says what time it was taken. Tap a picture to open that camera live. On the Pi, live view starts on **HD**, the camera’s sharper main stream. On the NAS it starts on **Med**, a 720p picture that stays smooth on a tablet or phone. Tap **Light** when you want the smaller stream, or **HD** for the full main stream. Hold an arrow to move a dome, for up to 6 seconds. Let go and it stops at once. The arrow keys on a keyboard do the same. In full screen, **+** and **−** zoom, and the arrows sit on the picture. **Day**, **Night** and **Auto** tell that camera how to handle darkness. The one that is lit is the mode the camera is in now.

The camera page is the same program that already ran the Hikvision domes. It starts with the dashboard. The small video helper it needs is downloaded the first time, from the internet, into this Pi. It is not stored in the public project.

## Eufy

**Eufy cameras** opens Eufy’s own website, [mysecurity.eufylife.com](https://mysecurity.eufylife.com). Sign in once on the Pi. It remembers you.

Eufy’s website refuses to be shown inside another page, so the Pi opens it full screen instead. The Dalewood menu stays on the left edge (a small add-on in the browser). Click the white bar, or rest the mouse there, the same as on the home screen. The pointer still hides, and comes back when the mouse moves. If you leave that page alone, the slideshow comes back.

If the menu is ever missing, restart the Pi and you will land on the home screen again.

The home screen cannot read Eufy’s motion list (Eufy does not offer a simple feed for that). The three pictures on the home screen are shortcuts into Eufy. You can rename them in Settings.

## Birdy

**Birdy** opens a search screen, not the Birdy page straight away. Type a common name or a scientific name, such as Robin, Barn Owl or Tyto alba. **Clear** empties the box. While the box is empty the screen shows recent detections. **Open Birdy App** then opens the full Birdy page at `http://birdnetpi1.local:3001/` unless you change the address in Settings. **Back to Birdy Search** returns to the search screen. The menu stays on top of the Birdy page, the same way as Eufy. The same search screen rearranges on a tablet or phone. The Pi touch display still uses the original 1920×1200 landscape screen.

The latest-bird card asks Birdy for today’s detections (`/api/detections/today`) and updates on its own, newest first, with the bird’s name, the time and how sure Birdy was. Search asks this dashboard (`/api/birdy/search?q=…`). That looks up Birdy’s species list and each matching species, and BirdNET-Go’s search when that is the bird computer. If the bird computer has no search of its own, the dashboard filters the detections it already fetched. A clip plays through this Pi, so the screen does not need to open the bird computer’s audio address. If that computer is off, the card says so.

## Screen, Wi-Fi and updates

**Settings** has the brightness and the idle times. After 2 minutes with nobody touching the screen, the photo slideshow starts. From 10:00 until 21:00 the display switches fully off after 30 minutes. From 21:00 until 10:00 it switches off after 5 minutes. Type 0 in a box to leave that step off. Each of these can be changed, including to never. If the screen is already sitting idle when 21:00 arrives, the 5-minute night wait starts straight away. A touch, a key, or moving the mouse wakes the screen and returns to the same page. The touch that wakes it does not press whatever is underneath. Cameras and Eufy stay on and never start the slideshow or switch the screen off, unless you untick them under Settings → Screen. While the screen is off, the Pi stops asking the cameras, Spotify and Birdy for updates, and starts again as soon as the screen wakes. There is also an optional time to turn the screen off overnight (for example 22:00 until 06:30). Touching the screen in the night turns it back on until morning.

The Wi-Fi name and IP address are shown there. You can join a different network from the same page.

**Update** downloads the latest dashboard and restarts it. Your settings are kept.

## Take it off the Pi

```bash
bash /opt/dalewood-home-tab/uninstall.sh
```

That stops the dashboard and removes the program. Your settings, camera passwords and the Eufy login are kept.

- Add `--remove-settings` to delete the settings file as well.
- Add `--forget-logins` to forget the Eufy login.
- Add `--remove-speaker` to remove the Spotify speaker program too.

## If the Pi is too slow to use

This dashboard is made for a Pi 5 with 1 GB of memory. If the screen ignores touch and you cannot type over SSH, the Pi has run out of memory and is stuck swapping.

1. Pull the power, wait ten seconds, and plug it back in.
2. As soon as you can sign in from another computer (you have about half a minute), stop the dashboard before it fills the memory again:

```bash
sudo systemctl stop dalewood-home-tab.service dalewood-cameras.service
sudo pkill -u dalewoodpi -f 'kiosk/dalewood-kiosk.sh' || true
sudo pkill -u dalewoodpi -f 'dalewood-home-tab/chromium' || true
rm -f /home/dalewoodpi/.config/dalewood-home-tab/chromium/SingletonLock \
      /home/dalewoodpi/.config/dalewood-home-tab/chromium/SingletonCookie \
      /home/dalewoodpi/.config/dalewood-home-tab/chromium/SingletonSocket
```

3. Install the update. This is the command to use the first time, because it also turns on compressed memory and the new limits. Your settings and logins are kept:

```bash
curl -fsSL https://raw.githubusercontent.com/dalewooduk/dalewood-home-tab/main/install.sh | bash
```

4. If the screen does not come back, type `sudo reboot`.

After that, later updates are:

```bash
dalewood-home-tab update
```

If it is still unwell, this one line shows the recent messages:

```bash
journalctl -u dalewood-home-tab -u dalewood-cameras -n 80 --no-pager
```

The full-screen window is not one of those two services. Its notes are in `/tmp/dalewood-kiosk.log`. To see what is using the memory: `ps -eo pid,rss,cmd --sort=-rss | head`.

## If something is wrong

| What you see | What to try |
| --- | --- |
| The screen is black after a reboot | Wait a minute. Then press a key or move the mouse. If it stays black, power the Pi off and on. |
| Touch does nothing and SSH is slow | The Pi has run out of memory. Follow **If the Pi is too slow to use** above. |
| The menu will not open | Click the white bar at the left edge, or move the mouse onto it. It is not a swipe. |
| Settings will not scroll | Drag a finger up the page. Arrows on the right also move the page. If they are missing, run `dalewood-home-tab update`. |
| The pointer has vanished | Move the mouse. It is meant to hide when it sits still. |
| Weather says it is not set up | Settings → the three Ecowitt keys, or the gateway IP. Tap Save. |
| A camera fills the screen and will not go away | Tap **Exit** at the top right, or the white bar on the left. Filling the screen stays inside the dashboard, so the menu is still there. |
| A camera is black | Check the password, that the camera is on, and that its picture format is H.264. |
| Spotify buttons say sign in | Settings → Client ID, Save, then Sign in to Spotify. |
| No sound | Settings → Bluetooth speaker, or plug in a USB speaker. In the Spotify app, pick **Dalewood Farm**. |
| Eufy asks you to log in again | Log in once on this screen. It is remembered after that. |
| You want a closer look at messages | In Terminal: `journalctl -u dalewood-home-tab -n 40 --no-pager` |

## What the pictures in this project are

The photos shipped with the dashboard are only for the preview and the slideshow before you add your own. They are used under Creative Commons licences:

- Moor path: Martin Dawes, CC BY-SA 2.0
- Yorkshire dale: Kreuzschnabel, CC BY-SA 3.0
- Sheep pasture: John S Turner, CC BY-SA 2.0
- Stone barn: Lloyd Tudor, CC BY-SA 4.0
- Robin: Francis C. Franklin, CC BY-SA 3.0
- Blue tit: Luc Viatour, CC BY-SA 3.0
- Blackbird: Andreas Trepte, CC BY-SA 2.5
- Wren: Alexis Lours, CC BY 4.0
- Driveway: Michael Dibb, CC BY-SA 2.0
- Field gate: wfmillar, CC BY-SA 2.0
- Barn side: JThomas, CC BY-SA 2.0
- Cattle: Trish Steel, CC BY-SA 2.0

The typeface is Inter, under the SIL Open Font Licence.

## Other screens

![Menu open](docs/screenshots/home-menu-open.png)
![Slideshow](docs/screenshots/screensaver.png)
![Weather](docs/screenshots/weather.png)
![Cameras](docs/screenshots/cameras.png)
![All cameras](docs/screenshots/cameras-all.png)
![Spotify](docs/screenshots/spotify.png)
![Eufy, with the menu over the page](docs/screenshots/eufy-menu.png)
![Birdy](docs/screenshots/birds.png)
![Flight Radar map](docs/screenshots/radar-map.png)
![Settings](docs/screenshots/settings.png)
![First-time setup](docs/screenshots/setup.png)
![Bluetooth speaker](docs/screenshots/bluetooth.png)
