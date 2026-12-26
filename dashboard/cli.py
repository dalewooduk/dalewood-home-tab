"""Commands for the Pi's terminal.

    dalewood-home-tab set weather --api-key KEY --mac MAC [--app-key KEY]
    dalewood-home-tab set photos --drive-url "https://drive.google.com/drive/folders/ID?usp=sharing"
    dalewood-home-tab set spotify --client-id CLIENT_ID
    dalewood-home-tab update

Settings and the browser profile are never deleted by these commands.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

from .configstore import Store
from .discover import norm_mac
from .hostops import git_update, install_units, restart_services
from .photos import folder_id

ROOT = Path(__file__).resolve().parent.parent

# These live in the home folder, outside the installed copy of the program.
PRESERVED = (
    "config.json",
    "cameras.json",
    "weather-history.json",
    "chromium",
)


def _is_root() -> bool:
    geteuid = getattr(os, "geteuid", None)
    return bool(geteuid and geteuid() == 0)


def config_path(explicit: str = "") -> Path:
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("DALEWOOD_CONFIG", "").strip()
    if env:
        return Path(env).expanduser()
    home = Path.home()
    if _is_root() and os.environ.get("SUDO_USER"):
        try:
            import pwd

            home = Path(pwd.getpwnam(os.environ["SUDO_USER"]).pw_dir)
        except (ImportError, KeyError):
            pass
    return home / ".config" / "dalewood-home-tab" / "config.json"


def _own_config(target: Path) -> None:
    if not _is_root() or not os.environ.get("SUDO_USER"):
        return
    try:
        import pwd

        user = pwd.getpwnam(os.environ["SUDO_USER"])
        os.chown(target, user.pw_uid, user.pw_gid)
        os.chown(target.parent, user.pw_uid, user.pw_gid)
    except (ImportError, KeyError, OSError):
        pass


def drive_folder_value(text: str) -> str:
    """Turn a shared Drive link, or a bare folder id, into the folder link we store."""
    ident = folder_id(text)
    if not ident or len(ident) < 10 or not re.fullmatch(r"[A-Za-z0-9_-]+", ident):
        raise SystemExit(
            "That is not a Google Drive folder link. Paste the sharing link "
            "(it can end with ?usp=sharing), or just the folder id."
        )
    return "https://drive.google.com/drive/folders/" + ident


def spotify_client_value(text: str) -> str:
    ident = (text or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9]{16,64}", ident):
        raise SystemExit("That does not look like a Spotify Client ID. Copy it from developer.spotify.com.")
    return ident


def set_weather(*, api_key: str, mac: str, app_key: str = "", gateway: str = "", path: Path | None = None) -> Path:
    target = path or config_path()
    cleaned_mac = norm_mac(mac)
    if not api_key.strip():
        raise SystemExit("Type the Ecowitt API key after --api-key.")
    if not cleaned_mac:
        raise SystemExit("Type the station MAC after --mac. It looks like AA:BB:CC:DD:EE:FF.")
    store = Store(target)
    eco = {"apiKey": api_key.strip(), "mac": cleaned_mac}
    if app_key.strip():
        eco["applicationKey"] = app_key.strip()
    if gateway.strip():
        eco["gatewayIp"] = gateway.strip()
    store.save({"ecowitt": eco})
    _own_config(target)
    return target


def set_photos(*, drive_url: str, path: Path | None = None) -> Path:
    target = path or config_path()
    link = drive_folder_value(drive_url)
    store = Store(target)
    store.save({"drive": {"folder": link}})
    _own_config(target)
    return target


def set_spotify(*, client_id: str, path: Path | None = None) -> Path:
    target = path or config_path()
    ident = spotify_client_value(client_id)
    store = Store(target)
    store.save({"spotify": {"clientId": ident}})
    _own_config(target)
    return target


def restart_kiosk(root: Path) -> None:
    script = root / "scripts" / "restart-kiosk.sh"
    if script.is_file():
        subprocess.run(["bash", str(script)], check=False)


def do_update(root: Path = ROOT) -> str:
    """Download the latest dashboard and restart it. Settings are not opened."""
    message = git_update(root)
    install_units(root)
    splash = root / "scripts" / "install-splash.sh"
    if splash.is_file():
        subprocess.run(["bash", str(splash)], check=False)
    restart_services()
    restart_kiosk(root)
    return message


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dalewood-home-tab")
    sub = parser.add_subparsers(dest="command", required=True)

    update = sub.add_parser("update", help="Download the latest version and restart. Settings stay put.")
    update.add_argument("--root", default=str(ROOT))

    set_cmd = sub.add_parser("set")
    set_sub = set_cmd.add_subparsers(dest="what", required=True)
    weather = set_sub.add_parser("weather")
    weather.add_argument("--api-key", required=True)
    weather.add_argument("--mac", required=True)
    weather.add_argument("--app-key", default="")
    weather.add_argument("--gateway", default="")
    weather.add_argument("--config", default="")
    weather.add_argument("--no-restart", action="store_true")

    photos_cmd = set_sub.add_parser("photos")
    photos_cmd.add_argument("--drive-url", required=True)
    photos_cmd.add_argument("--config", default="")
    photos_cmd.add_argument("--no-restart", action="store_true")

    spotify = set_sub.add_parser("spotify")
    spotify.add_argument("--client-id", required=True)
    spotify.add_argument("--config", default="")
    spotify.add_argument("--no-restart", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "update":
        print(do_update(Path(args.root)))
        print("Your settings and the browser logins were left as they are.")
        return 0
    if args.command == "set" and args.what == "weather":
        path = set_weather(
            api_key=args.api_key,
            mac=args.mac,
            app_key=args.app_key,
            gateway=args.gateway,
            path=config_path(args.config),
        )
        print(f"Weather settings saved in {path}.")
        print("The API key is stored on this Pi only.")
        if not args.no_restart:
            restart_services()
            print("The dashboard is restarting so the weather can show straight away.")
        return 0
    if args.command == "set" and args.what == "photos":
        path = set_photos(drive_url=args.drive_url, path=config_path(args.config))
        print(f"Slideshow folder saved in {path}.")
        print("Share the folder as anyone with the link can view. The link itself is not repeated here.")
        if not args.no_restart:
            restart_services()
            print("The dashboard is restarting so the photos can load straight away.")
        return 0
    if args.command == "set" and args.what == "spotify":
        path = set_spotify(client_id=args.client_id, path=config_path(args.config))
        print(f"Spotify Client ID saved in {path}.")
        print("The Client ID is stored on this Pi only. Sign in to Spotify from Settings on the screen.")
        if not args.no_restart:
            restart_services()
            print("The dashboard is restarting.")
        return 0
    parser.error("That command is not recognised.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
