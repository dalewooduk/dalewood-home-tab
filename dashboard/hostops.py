"""Things the Pi itself can do: brightness, Wi-Fi, Bluetooth, updates.

Every command is a fixed program plus checked arguments. Nothing the screen
sends is passed to a shell.
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import stat
import subprocess
from pathlib import Path

MAC_RE = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _run(args: list[str], timeout: float = 12) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def which(name: str) -> str | None:
    return shutil.which(name)


def docker_mode() -> bool:
    """True when this copy is running in Docker on a NAS or other computer."""
    flag = os.environ.get("DALEWOOD_DOCKER", "").strip().lower()
    if flag in {"1", "true", "yes", "on"}:
        return True
    if flag in {"0", "false", "no", "off"}:
        return False
    return Path("/.dockerenv").is_file()


def listen_host() -> str:
    """Bind address. The Pi stays on localhost. Docker sets 0.0.0.0."""
    raw = (os.environ.get("DALEWOOD_HOST") or os.environ.get("HOST") or "").strip()
    if raw:
        return raw
    if docker_mode():
        return "0.0.0.0"
    return "127.0.0.1"


def pi_hardware() -> bool:
    """Brightness, Wi-Fi join, Bluetooth speakers and systemd updates belong on the Pi."""
    return not docker_mode()


def wifi_status() -> dict:
    ip = ""
    try:
        hostname = socket.gethostname()
        ip = socket.gethostbyname(hostname)
    except OSError:
        ip = ""
    # Prefer a real LAN address over the hostname lookup.
    proc = _run(["hostname", "-I"])
    if proc.returncode == 0:
        parts = [part for part in proc.stdout.split() if not part.startswith("127.")]
        if parts:
            ip = parts[0]
    ssid = ""
    signal = None
    if which("nmcli"):
        active = _run(["nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL", "dev", "wifi"])
        if active.returncode == 0:
            for line in active.stdout.splitlines():
                bits = line.split(":")
                if len(bits) >= 3 and bits[0] == "yes":
                    ssid = bits[1]
                    try:
                        signal = int(bits[2])
                    except ValueError:
                        signal = None
                    break
    return {"ssid": ssid, "signal": signal, "ip": ip, "connected": bool(ssid or ip)}


def wifi_networks() -> list[dict]:
    if not which("nmcli"):
        return []
    proc = _run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list", "--rescan", "no"], timeout=20)
    if proc.returncode != 0:
        return []
    rows = []
    seen = set()
    for line in proc.stdout.splitlines():
        bits = line.split(":")
        if len(bits) < 4 or not bits[1] or bits[1] in seen:
            continue
        seen.add(bits[1])
        try:
            signal = int(bits[2])
        except ValueError:
            signal = 0
        rows.append({"ssid": bits[1], "signal": signal, "security": bits[3], "inUse": bits[0] == "*"})
    rows.sort(key=lambda item: item["signal"], reverse=True)
    return rows[:12]


def wifi_connect(ssid: str, password: str) -> str:
    ssid = (ssid or "").strip()
    if not ssid or len(ssid) > 64:
        raise RuntimeError("Type the Wi-Fi name.")
    if not which("nmcli"):
        raise RuntimeError("This computer cannot change Wi-Fi from the screen.")
    args = ["nmcli", "device", "wifi", "connect", ssid]
    if password:
        args += ["password", password]
    proc = _run(args, timeout=40)
    if proc.returncode != 0:
        # A desktop user on the Pi can usually do this. If not, try the
        # passwordless rule the installer adds.
        if which("sudo"):
            proc = _run(["sudo", "-n", *args], timeout=40)
    if proc.returncode != 0:
        message = (proc.stderr or proc.stdout or "").strip().splitlines()
        detail = message[-1] if message else "The Pi could not join that network."
        raise RuntimeError(detail[:180])
    return f"Joined {ssid}."


def brightness_get() -> tuple[int | None, bool]:
    if not which("brightnessctl"):
        return None, False
    proc = _run(["brightnessctl", "-m", "info"])
    # brightnessctl -m: device,class,current,percent,max
    if proc.returncode != 0 or "," not in proc.stdout:
        proc = _run(["brightnessctl", "g"])
        if proc.returncode != 0:
            return None, False
        return None, True
    parts = proc.stdout.strip().split(",")
    if len(parts) >= 4 and parts[3].endswith("%"):
        try:
            return int(parts[3].rstrip("%")), True
        except ValueError:
            return None, True
    return None, True


def clamp_brightness(percent: int, allow_off: bool = False) -> int:
    """Keep a chosen brightness in range. Normal use never goes fully black."""
    low = 0 if allow_off else 5
    try:
        value = int(percent)
    except (TypeError, ValueError):
        value = 80
    return max(low, min(100, value))


def _sysfs_brightness(percent: int) -> bool:
    """Write the Touch Display backlight directly when brightnessctl is missing."""
    root = Path("/sys/class/backlight")
    if not root.is_dir():
        return False
    wrote = False
    for device in sorted(root.iterdir()):
        path = device / "brightness"
        maximum = device / "max_brightness"
        try:
            top = int(maximum.read_text(encoding="utf-8").strip()) if maximum.is_file() else 255
            level = 0 if percent <= 0 else max(1, round(top * percent / 100))
            path.write_text(str(level), encoding="utf-8")
            wrote = True
        except (OSError, ValueError):
            continue
    return wrote


def input_root() -> Path:
    override = os.environ.get("DALEWOOD_INPUT_DIR", "").strip()
    return Path(override) if override else Path("/dev/input")


def input_event_paths(root: Path | None = None) -> list[Path]:
    """Readable touch/mouse event nodes. Empty when the folder is missing."""
    folder = Path(root) if root is not None else input_root()
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        return []
    found = []
    for path in entries:
        if not path.name.startswith("event"):
            continue
        try:
            mode = path.stat().st_mode
        except OSError:
            continue
        if stat.S_ISCHR(mode) or stat.S_ISFIFO(mode):
            found.append(path)
    return found


def open_input_devices(root: Path | None = None) -> list[int]:
    """Open event nodes non-blocking. Skip anything this account cannot read."""
    handles = []
    for path in input_event_paths(root):
        try:
            handles.append(os.open(str(path), os.O_RDONLY | os.O_NONBLOCK))
        except OSError:
            continue
    return handles


def close_input_devices(handles: list[int]) -> None:
    for handle in handles:
        try:
            os.close(handle)
        except OSError:
            continue


def drain_input_devices(handles: list[int]) -> bool:
    """Return True if any watched device produced bytes."""
    saw = False
    for handle in handles:
        while True:
            try:
                chunk = os.read(handle, 4096)
            except BlockingIOError:
                break
            except OSError:
                break
            if not chunk:
                break
            saw = True
    return saw


def brightness_set(percent: int, allow_off: bool = False) -> str:
    percent = clamp_brightness(percent, allow_off=allow_off)
    if not which("brightnessctl"):
        if _sysfs_brightness(percent):
            return "The screen is off." if percent == 0 else f"Brightness is {percent}%."
        raise RuntimeError("Brightness control is not available on this computer. It works on the Pi touch display.")
    proc = _run(["brightnessctl", "set", f"{percent}%"])
    if proc.returncode != 0 and which("sudo"):
        proc = _run(["sudo", "-n", "brightnessctl", "set", f"{percent}%"])
    if proc.returncode != 0 and not _sysfs_brightness(percent):
        raise RuntimeError("The screen brightness could not be changed.")
    if percent == 0:
        return "The screen is off."
    return f"Brightness is {percent}%."


def bluetooth_devices() -> tuple[list[dict], str]:
    if not which("bluetoothctl"):
        return [], "Bluetooth tools are not installed. Plug in a USB speaker, or see Settings for what to ask a helper to install."
    proc = _run(["bluetoothctl", "devices"], timeout=8)
    if proc.returncode != 0:
        return [], "Bluetooth is not available on this computer."
    connected = set()
    info = _run(["bluetoothctl", "devices", "Connected"], timeout=8)
    for line in info.stdout.splitlines():
        match = re.search(r"([0-9A-Fa-f:]{17})", line)
        if match:
            connected.add(match.group(1).upper())
    paired = set()
    paired_proc = _run(["bluetoothctl", "devices", "Paired"], timeout=8)
    for line in paired_proc.stdout.splitlines():
        match = re.search(r"([0-9A-Fa-f:]{17})", line)
        if match:
            paired.add(match.group(1).upper())
    rows = []
    seen = set()
    for line in proc.stdout.splitlines():
        match = re.search(r"Device\s+([0-9A-Fa-f:]{17})\s+(.*)$", line.strip())
        if not match:
            continue
        mac = match.group(1).upper()
        if mac in seen:
            continue
        seen.add(mac)
        rows.append({"mac": mac, "name": match.group(2).strip() or mac, "connected": mac in connected, "paired": mac in paired})
    return rows, ""


def bluetooth_scan() -> tuple[list[dict], str]:
    if not which("bluetoothctl"):
        return [], "Bluetooth tools are not installed."
    _run(["bluetoothctl", "--timeout", "8", "scan", "on"], timeout=14)
    return bluetooth_devices()


def _bt(mac: str, *actions: str) -> None:
    if not MAC_RE.match(mac or ""):
        raise RuntimeError("That device address does not look right.")
    if not which("bluetoothctl"):
        raise RuntimeError("Bluetooth tools are not installed.")
    for action in actions:
        proc = _run(["bluetoothctl", action, mac], timeout=25)
        if proc.returncode != 0:
            text = (proc.stderr or proc.stdout or "").strip()
            if "already" in text.lower():
                continue
            raise RuntimeError(text.splitlines()[-1][:180] if text else f"Could not {action} that device.")


def bluetooth_use(mac: str) -> str:
    _bt(mac, "pair", "trust", "connect")
    _prefer_audio_sink(mac)
    return "Connected. If the music is quiet, turn the speaker up, then use the volume slider."


def _prefer_audio_sink(mac: str) -> None:
    """Point PipeWire at the Bluetooth speaker when one is connected."""
    if not which("wpctl"):
        return
    proc = _run(["wpctl", "status"], timeout=8)
    if proc.returncode != 0:
        return
    # wpctl prints sinks. A bluez sink contains the MAC without colons, lower case.
    token = mac.replace(":", "_").lower()
    sink_id = ""
    in_sinks = False
    for line in proc.stdout.splitlines():
        if "Sinks:" in line:
            in_sinks = True
            continue
        if in_sinks and line.strip().endswith(":") and "Sinks" not in line:
            if line.startswith(" ├") or line.startswith(" │"):
                continue
            if not line.startswith((" ", "│", "├", "└", "─")):
                break
        if in_sinks and ("bluez" in line.lower() or token in line.lower()):
            match = re.search(r"(\d+)\.", line)
            if match:
                sink_id = match.group(1)
                break
    if sink_id:
        _run(["wpctl", "set-default", sink_id])


def valid_clock(text: str) -> bool:
    return bool(_TIME_RE.match(text or ""))


def git_update(root: Path) -> str:
    root = root.resolve()
    if not (root / ".git").is_dir():
        raise RuntimeError("This copy was not installed from the internet, so Update cannot download a new one.")
    if not which("git"):
        raise RuntimeError("Git is not installed, so Update cannot run.")
    proc = _run(["git", "-C", str(root), "pull", "--ff-only", "origin", "main"], timeout=120)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise RuntimeError(detail[-1][:200] if detail else "The update could not be downloaded.")
    go = which("go")
    camera = root / "camera"
    if go and (camera / "go.mod").is_file():
        built = subprocess.run(
            [go, "build", "-o", str(camera / "dist" / "dalewood-cameras"), "./cmd/dalewood"],
            cwd=str(camera),
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        if built.returncode != 0:
            raise RuntimeError("The new dashboard downloaded, but the camera program did not rebuild. Try the installer again.")
    return "Update downloaded. The dashboard will restart in a moment."


def install_units(root: Path) -> None:
    """Copy the service files into place. Needs passwordless sudo, which the installer sets up."""
    if not which("systemctl") or not which("sudo"):
        return
    user = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
    if not user or user == "root":
        return
    try:
        import pwd
        home = pwd.getpwnam(user).pw_dir
    except (ImportError, KeyError):
        home = str(Path.home())
    for name in ("dalewood-home-tab.service", "dalewood-cameras.service", "dalewood-update.service"):
        src = root / "systemd" / name
        if not src.is_file():
            continue
        text = src.read_text(encoding="utf-8").replace("@USER@", user).replace("@HOME@", home)
        proc = subprocess.run(
            ["sudo", "-n", "tee", f"/etc/systemd/system/{name}"],
            input=text,
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
        if proc.returncode != 0:
            return
    _run(["sudo", "-n", "systemctl", "daemon-reload"], timeout=20)


def start_detached_update() -> str:
    """Start the update outside this process, so a restart cannot cancel it."""
    fake = os.environ.get("DALEWOOD_UPDATE_FAKE", "").strip()
    if fake:
        Path(fake).write_text("started", encoding="utf-8")
        return "Updating. The screen will reload."
    if docker_mode():
        raise RuntimeError("On the NAS, pull a new Docker image to update. Settings in the config folder are kept.")
    if not which("sudo") or not which("systemctl"):
        raise RuntimeError("Update now works on the Pi. From another computer you can run: dalewood-home-tab update")
    proc = _run(["sudo", "-n", "systemctl", "start", "--no-block", "dalewood-update.service"], timeout=8)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise RuntimeError(detail[-1][:200] if detail else "The update could not be started.")
    return "Updating. The screen will reload."


def restart_services() -> None:
    if not which("systemctl"):
        return
    _run(["sudo", "-n", "systemctl", "restart", "dalewood-cameras.service", "dalewood-home-tab.service"], timeout=20)


def service_active(name: str) -> bool:
    if not which("systemctl"):
        return False
    proc = _run(["systemctl", "is-active", name], timeout=6)
    return proc.stdout.strip() == "active"
