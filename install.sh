#!/bin/bash
# Dalewood Home Tab
# Installs the farm dashboard on a Raspberry Pi 5.
# Safe to run again. It will not wipe the settings you type on the screen.

set -euo pipefail

REPO_URL="https://github.com/dalewooduk/dalewood-home-tab.git"
DEST="/opt/dalewood-home-tab"
GO_VERSION="1.22.12"

if [ -z "${DALEWOOD_INSTALL_INNER:-}" ]; then
  tmp="$(mktemp /tmp/dalewood-install.XXXXXX.sh)"
  if ! curl -fsSL "https://raw.githubusercontent.com/dalewooduk/dalewood-home-tab/main/install.sh" -o "$tmp"; then
    echo "Could not download the installer."
    echo "Check that this Pi is on the internet, then try the same command again."
    exit 1
  fi
  chmod 700 "$tmp"
  export DALEWOOD_INSTALL_INNER=1
  if [ -e /dev/tty ]; then
    exec bash "$tmp" "$@" < /dev/tty
  fi
  exec bash "$tmp" "$@"
fi

if [ "$(id -u)" -ne 0 ]; then
  echo "Dalewood Home Tab needs to install a few things."
  echo "If the Pi asks for a password, type the password you use to log in."
  target_user="${SUDO_USER:-$USER}"
  target_home="${HOME}"
  if [ -e /dev/tty ]; then
    exec sudo DALEWOOD_INSTALL_INNER=1 DALEWOOD_USER="$target_user" DALEWOOD_HOME="$target_home" bash "$0" "$@" < /dev/tty
  fi
  echo "The installer could not ask for your password."
  echo "Open Terminal and run:  bash $0"
  exit 1
fi

TARGET_USER="${DALEWOOD_USER:-${SUDO_USER:-}}"
if [ -z "$TARGET_USER" ] || [ "$TARGET_USER" = "root" ]; then
  echo "Run this from the normal account you log in to on the Pi, not as root on its own."
  exit 1
fi
TARGET_HOME="${DALEWOOD_HOME:-}"
if [ -z "$TARGET_HOME" ] || [ ! -d "$TARGET_HOME" ]; then
  TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
fi

say() { echo ""; echo "== $*"; }

say "Closing the old dashboard window so this Pi has memory free"
pkill -u "$TARGET_USER" -f 'kiosk/dalewood-kiosk.sh' 2>/dev/null || true
pkill -u "$TARGET_USER" -f 'dalewood-home-tab/chromium' 2>/dev/null || true
profile="$TARGET_HOME/.config/dalewood-home-tab/chromium"
rm -f "$profile/SingletonLock" "$profile/SingletonCookie" "$profile/SingletonSocket"

say "Checking this is a Raspberry Pi 5"
model="$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || true)"
echo "This computer says: ${model:-unknown}"
case "$model" in
  *"Raspberry Pi 5"*) ;;
  *)
    echo "This installer is only for a Raspberry Pi 5."
    echo "Dalewood Home Tab is built for the Pi 5 and the official touch display."
    exit 1
    ;;
esac
if [ "$(uname -m)" != "aarch64" ]; then
  echo "This needs the 64-bit Raspberry Pi OS. This Pi is running a 32-bit system."
  exit 1
fi
if [ -f /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
fi
case "${VERSION_CODENAME:-}" in
  bookworm|trixie) echo "System: ${PRETTY_NAME:-$VERSION_CODENAME}" ;;
  *)
    echo "This Pi is running ${PRETTY_NAME:-an unexpected system}."
    echo "Dalewood Home Tab is made for Raspberry Pi OS Bookworm, and also runs on Trixie."
    exit 1
    ;;
esac

say "Installing the small set of programs the dashboard needs"
export DEBIAN_FRONTEND=noninteractive
apt-get update
packages=(
  python3 python3-pil ca-certificates curl git unzip
  bluez bluetooth
  brightnessctl
  wlr-randr
  network-manager
  fonts-noto-core
)
if apt-cache show chromium >/dev/null 2>&1; then
  packages+=(chromium)
elif apt-cache show chromium-browser >/dev/null 2>&1; then
  packages+=(chromium-browser)
else
  echo "Could not find Chromium in the Pi's software list."
  echo "The dashboard files will still be installed, but the full-screen window needs Chromium."
fi
apt-get install -y --no-install-recommends "${packages[@]}"
if apt-cache show zram-tools >/dev/null 2>&1; then
  apt-get install -y --no-install-recommends zram-tools || true
fi

say "Adding compressed memory, so a 1 GB Pi has room to breathe"
if [ -f /etc/default/zramswap ] || [ -d /usr/share/doc/zram-tools ]; then
  printf '%s\n' 'ALGO=lz4' 'SIZE=1024' 'PRIORITY=100' > /etc/default/zramswap
  systemctl enable zramswap >/dev/null 2>&1 || true
  systemctl restart zramswap >/dev/null 2>&1 || true
fi
printf '%s\n' 'vm.swappiness=100' 'vm.page-cluster=0' > /etc/sysctl.d/99-dalewood-memory.conf
sysctl -p /etc/sysctl.d/99-dalewood-memory.conf >/dev/null 2>&1 || true

say "Turning off the Pi's own screen blanking, so the farm slideshow can show instead"
if command -v raspi-config >/dev/null 2>&1; then
  raspi-config nonint do_blanking 1 || true
fi

say "Getting the dashboard files"
if [ -d "$DEST/.git" ]; then
  echo "This Pi already has Dalewood Home Tab. Updating it."
  git -C "$DEST" fetch origin main
  git -C "$DEST" checkout main
  git -C "$DEST" pull --ff-only origin main
else
  if [ -e "$DEST" ]; then
    echo "There is already a folder at $DEST that is not this dashboard."
    echo "Rename it, then run the installer again."
    exit 1
  fi
  git clone --branch main --depth 1 "$REPO_URL" "$DEST"
fi
chown -R "$TARGET_USER:$TARGET_USER" "$DEST"
sudo -u "$TARGET_USER" git config --global --add safe.directory "$DEST" || true

say "Installing Go, which builds the camera program"
need_go=1
if command -v go >/dev/null 2>&1; then
  gover="$(go env GOVERSION 2>/dev/null || true)"
  case "$gover" in
    go1.2[2-9]*|go1.[3-9]*|go[2-9]*) need_go=0 ;;
  esac
fi
if [ "$need_go" -eq 1 ]; then
  echo "Downloading Go ${GO_VERSION}. This is only used to build the camera program."
  tmpgo="$(mktemp /tmp/go.XXXXXX.tar.gz)"
  curl -fsSL "https://go.dev/dl/go${GO_VERSION}.linux-arm64.tar.gz" -o "$tmpgo"
  rm -rf /usr/local/go
  tar -C /usr/local -xzf "$tmpgo"
  ln -sfn /usr/local/go/bin/go /usr/local/bin/go
  rm -f "$tmpgo"
fi
export PATH="/usr/local/go/bin:/usr/local/bin:$PATH"

say "Building the camera program"
mkdir -p "$DEST/camera/dist"
if ! (cd "$DEST/camera" && go build -o "$DEST/camera/dist/dalewood-cameras" ./cmd/dalewood); then
  echo "The camera program did not build."
  echo "The rest of the dashboard will still run. You can run this installer again later."
  CAMERA_BUILT=0
else
  CAMERA_BUILT=1
  echo "Camera program is ready. The video helper downloads the first time the cameras start."
fi
chown -R "$TARGET_USER:$TARGET_USER" "$DEST"

say "Making Spotify on this Pi show up as a speaker called Dalewood Farm"
if ! systemctl list-unit-files 2>/dev/null | grep -q '^raspotify'; then
  if curl -fsSL https://dtcooper.github.io/raspotify/install.sh -o /tmp/raspotify-install.sh; then
    bash /tmp/raspotify-install.sh || echo "Spotify Connect did not install. The on-screen buttons can still work. You can run this installer again."
  else
    echo "Could not download Spotify Connect. The rest of the dashboard is fine."
  fi
fi
if [ -f /etc/raspotify/conf ] && ! grep -q '^LIBRESPOT_NAME=' /etc/raspotify/conf; then
  printf '\nLIBRESPOT_NAME="Dalewood Farm"\nLIBRESPOT_DEVICE_TYPE="speaker"\nLIBRESPOT_BITRATE="320"\n' >> /etc/raspotify/conf
  systemctl try-restart raspotify || true
fi
systemctl enable raspotify >/dev/null 2>&1 || true

say "Letting the dashboard change brightness, Wi-Fi and its own restart, without asking every time"
cat > /etc/sudoers.d/dalewood-home-tab << EOF
${TARGET_USER} ALL=(root) NOPASSWD: /bin/systemctl restart dalewood-home-tab.service, /bin/systemctl restart dalewood-cameras.service, /bin/systemctl start --no-block dalewood-update.service, /usr/bin/systemctl start --no-block dalewood-update.service, /usr/bin/brightnessctl, /usr/bin/nmcli, /opt/dalewood-home-tab/scripts/install-splash.sh
EOF
chmod 440 /etc/sudoers.d/dalewood-home-tab
if command -v visudo >/dev/null 2>&1; then
  visudo -cf /etc/sudoers.d/dalewood-home-tab
fi

cat > /etc/udev/rules.d/99-dalewood-backlight.rules << 'EOF'
ACTION=="add", SUBSYSTEM=="backlight", RUN+="/bin/chmod 0666 /sys/class/backlight/%k/brightness"
EOF
if [ -d /sys/class/backlight ]; then
  chmod 0666 /sys/class/backlight/*/brightness 2>/dev/null || true
fi
udevadm control --reload-rules >/dev/null 2>&1 || true

# input lets the dashboard read the touch screen while the backlight is off.
# video lets it restore the panel if brightnessctl is missing.
for group in bluetooth netdev video audio render input; do
  if getent group "$group" >/dev/null; then
    usermod -aG "$group" "$TARGET_USER" || true
  fi
done

say "Saving a place for your settings"
# The settings file and the browser profile are never replaced by this installer.
# Re-running it, or dalewood-home-tab update, leaves logins where they are.
sudo -u "$TARGET_USER" mkdir -p \
  "$TARGET_HOME/.config/dalewood-home-tab" \
  "$TARGET_HOME/.config/dalewood-home-tab/chromium" \
  "$TARGET_HOME/Pictures/Dalewood" \
  "$TARGET_HOME/.config/labwc" \
  "$TARGET_HOME/.config/autostart"
chmod 700 "$TARGET_HOME/.config/dalewood-home-tab"
chown -R "$TARGET_USER:$TARGET_USER" "$TARGET_HOME/.config/dalewood-home-tab" "$TARGET_HOME/Pictures/Dalewood"
if [ -f "$TARGET_HOME/.config/dalewood-home-tab/config.json" ]; then
  echo "Your settings are already on this Pi. They have been left as they are."
  chmod 600 "$TARGET_HOME/.config/dalewood-home-tab/config.json" || true
else
  echo "Settings will be saved on this Pi the first time you fill them in."
fi
install -m 755 "$DEST/bin/dalewood-home-tab" /usr/local/bin/dalewood-home-tab

say "Starting the dashboard each time the Pi turns on"
sed -e "s|@USER@|${TARGET_USER}|g" -e "s|@HOME@|${TARGET_HOME}|g" "$DEST/systemd/dalewood-home-tab.service" > /etc/systemd/system/dalewood-home-tab.service
sed -e "s|@USER@|${TARGET_USER}|g" -e "s|@HOME@|${TARGET_HOME}|g" "$DEST/systemd/dalewood-cameras.service" > /etc/systemd/system/dalewood-cameras.service
sed -e "s|@USER@|${TARGET_USER}|g" -e "s|@HOME@|${TARGET_HOME}|g" "$DEST/systemd/dalewood-update.service" > /etc/systemd/system/dalewood-update.service
systemctl daemon-reload
systemctl enable --now dalewood-home-tab.service
if [ "${CAMERA_BUILT:-0}" -eq 1 ]; then
  systemctl enable --now dalewood-cameras.service || echo "The camera service did not start. The home screen will still open."
fi

say "Opening the dashboard full screen when you log in"
auto="$TARGET_HOME/.config/labwc/autostart"
if [ ! -s "$auto" ] && [ -f /etc/xdg/labwc/autostart ]; then
  cp /etc/xdg/labwc/autostart "$auto"
fi
touch "$auto"
if grep -q 'swayidle' "$auto"; then
  sed -i 's/^\([^#].*swayidle.*\)$/# Dalewood Home Tab turned this off so the slideshow can run: \1/' "$auto" || true
fi
if ! grep -q 'dalewood-kiosk.sh' "$auto"; then
  echo '/opt/dalewood-home-tab/kiosk/dalewood-kiosk.sh &' >> "$auto"
fi
cat > "$TARGET_HOME/.config/autostart/dalewood-kiosk.desktop" << EOF
[Desktop Entry]
Type=Application
Name=Dalewood Home Tab
Comment=Farm dashboard
Exec=/opt/dalewood-home-tab/kiosk/dalewood-kiosk.sh
X-GNOME-Autostart-enabled=true
EOF
chmod 755 "$DEST/kiosk/dalewood-kiosk.sh" "$DEST/scripts/restart-kiosk.sh" "$DEST/scripts/apply-update.sh" "$DEST/scripts/install-splash.sh" "$DEST/install.sh" "$DEST/uninstall.sh"
if [ -x "$DEST/scripts/install-splash.sh" ]; then
  bash "$DEST/scripts/install-splash.sh" || echo "The boot splash could not be installed. The dashboard will still run."
fi
chown -R "$TARGET_USER:$TARGET_USER" "$TARGET_HOME/.config/labwc" "$TARGET_HOME/.config/autostart"
DALEWOOD_USER="$TARGET_USER" bash "$DEST/scripts/restart-kiosk.sh" || true

say "Dalewood Home Tab is installed"
echo "What to do next:"
echo "  1. Restart the Pi.  You can type:  sudo reboot"
echo "  2. The screen should open on the dashboard by itself."
echo "  3. Follow the setup pages. You can skip anything you do not have yet."
echo "  4. The white bar on the left is the menu. Click it, or rest the mouse there."
echo "     The pointer hides after a few seconds and comes back when the mouse moves."
echo ""
echo "Your passwords stay on this Pi. They are not sent to GitHub."
echo "An update keeps those settings and the Eufy, Spotify and Google logins."
echo "To update later, type:  dalewood-home-tab update"
echo "Or run this installer again. Either way your settings stay put."
echo "To remove it:  bash /opt/dalewood-home-tab/uninstall.sh"
echo ""
echo "A short guide is in the README on the project page, and at"
echo "  $DEST/README.md"
