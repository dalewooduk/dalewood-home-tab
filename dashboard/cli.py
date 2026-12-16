"""Commands for the Pi's terminal.

    dalewood-home-tab set weather --api-key KEY --mac MAC [--app-key KEY]
    dalewood-home-tab update

Settings and the browser profile are never deleted by these commands.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from .configstore import Store
from .discover import norm_mac
from .hostops import git_update, install_units, restart_services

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
    if _is_root() and os.environ.get("SUDO_USER"):
        try:
            import pwd

            user = pwd.getpwnam(os.environ["SUDO_USER"])
            os.chown(target, user.pw_uid, user.pw_gid)
            os.chown(target.parent, user.pw_uid, user.pw_gid)
        except (ImportError, KeyError, OSError):
            pass
    return target


def restart_kiosk(root: Path) -> None:
    script = root / "scripts" / "restart-kiosk.sh"
    if script.is_file():
        subprocess.run(["bash", str(script)], check=False)


def do_update(root: Path = ROOT) -> str:
    """Download the latest dashboard and restart it. Settings are not opened."""
    message = git_update(root)
    install_units(root)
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
    parser.error("That command is not recognised.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
