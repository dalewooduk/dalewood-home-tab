"""Find an Ecowitt gateway on the home network without any cloud keys.

The gateway answers http://<its-ip>/get_livedata_info with the live readings.
The MAC address, if we have one, is looked up in the Pi's ARP table first.
Otherwise the local network is checked briefly.
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
import subprocess
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

_MAC = re.compile(r"([0-9a-f]{2}[:-]){5}[0-9a-f]{2}", re.I)
_IP = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")

_cache: dict[str, tuple[float, str]] = {}
CACHE_SECONDS = 600


def norm_mac(text: str) -> str:
    hexes = re.sub(r"[^0-9A-Fa-f]", "", text or "")
    if len(hexes) != 12:
        return ""
    return ":".join(hexes[i : i + 2] for i in range(0, 12, 2)).upper()


def parse_arp(text: str, mac: str) -> str:
    """Return the IPv4 address listed next to this MAC, or ""."""
    want = norm_mac(mac)
    if not want or not text:
        return ""
    for line in text.splitlines():
        found = _MAC.search(line)
        ip = _IP.search(line)
        if found and ip and norm_mac(found.group(0)) == want:
            return ip.group(1)
    return ""


def is_private(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_private
    except ValueError:
        return False


def hosts_on_same_lan(ip: str) -> list[str]:
    """The other addresses in a /24, skipping the address we were given."""
    try:
        network = ipaddress.ip_network(ip + "/24", strict=False)
    except ValueError:
        return []
    if not network.is_private:
        return []
    return [str(host) for host in network.hosts() if str(host) != ip]


def looks_like_gateway(payload) -> bool:
    if not isinstance(payload, dict):
        return False
    return any(key in payload for key in ("common_list", "wh25", "rain", "piezoRain", "ch_aisle"))


def _probe_ok(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return addr.is_private or addr.is_loopback


def probe_gateway(ip: str, timeout: float = 0.8, port: int = 80) -> bool:
    if not _probe_ok(ip):
        return False
    url = f"http://{ip}:{port}/get_livedata_info?"
    req = urllib.request.Request(url, headers={"User-Agent": "DalewoodHomeTab/1.0", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            body = res.read(300_000)
        return looks_like_gateway(json.loads(body.decode("utf-8", "replace")))
    except Exception:
        return False


def read_arp() -> str:
    chunks = []
    for cmd in (["ip", "neigh"], ["arp", "-an"]):
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3, check=False)
        except (OSError, subprocess.TimeoutExpired):
            continue
        chunks.append(proc.stdout or "")
    return "\n".join(chunks)


def local_addresses() -> list[str]:
    found = []
    try:
        proc = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=2, check=False)
        for part in (proc.stdout or "").split():
            if is_private(part) and part not in found:
                found.append(part)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if found:
        return found
    try:
        hostname = socket.gethostname()
        for item in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = item[4][0]
            if is_private(ip) and ip not in found:
                found.append(ip)
    except OSError:
        pass
    return found


def scan_lan(timeout: float = 0.45, budget: float = 4.0) -> str:
    """Return the first gateway found on the local network, or ""."""
    addresses = local_addresses()
    if not addresses:
        return ""
    hosts = []
    for ip in addresses:
        for host in hosts_on_same_lan(ip):
            if host not in hosts:
                hosts.append(host)
    if not hosts:
        return ""
    deadline = time.time() + budget
    with ThreadPoolExecutor(max_workers=32) as pool:
        futures = {pool.submit(probe_gateway, host, timeout): host for host in hosts}
        try:
            for future in as_completed(futures, timeout=budget):
                if time.time() > deadline:
                    break
                try:
                    if future.result():
                        return futures[future]
                except Exception:
                    continue
        except TimeoutError:
            # as_completed raises TimeoutError when the budget expires.
            pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    return ""


def find_gateway(mac: str = "", hint_ip: str = "", *, use_cache: bool = True) -> str:
    """A working gateway IP, or "" if none answers."""
    key = norm_mac(mac) + "|" + (hint_ip or "")
    if use_cache:
        cached = _cache.get(key)
        if cached and time.time() - cached[0] < CACHE_SECONDS:
            return cached[1]
    found = ""
    if hint_ip and probe_gateway(hint_ip, 1.2):
        found = hint_ip
    if not found and mac:
        ip = parse_arp(read_arp(), mac)
        if ip and probe_gateway(ip, 1.2):
            found = ip
    if not found:
        found = scan_lan()
    if use_cache:
        _cache[key] = (time.time(), found)
    return found
