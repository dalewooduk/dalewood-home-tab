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
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

_MAC = re.compile(r"([0-9a-f]{2}[:-]){5}[0-9a-f]{2}", re.I)
_IP = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")

_cache: dict[str, tuple[float, str]] = {}
CACHE_SECONDS = 600
# Never open more than this many probes at once. A wider search can stall the Pi.
MAX_WORKERS = 16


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


def _ipv4(ip: str) -> ipaddress.IPv4Address | None:
    """Parse an IPv4 address. IPv6, including ULA and link-local, is ignored."""
    text = (ip or "").split("%", 1)[0].strip()
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv4Address):
        return addr
    return None


def is_private(ip: str) -> bool:
    addr = _ipv4(ip)
    return bool(addr and addr.is_private)


def hosts_on_same_lan(ip: str) -> list[str]:
    """The other addresses in a /24, skipping the address we were given."""
    addr = _ipv4(ip)
    if addr is None:
        return []
    try:
        network = ipaddress.ip_network(str(addr) + "/24", strict=False)
    except ValueError:
        return []
    if not isinstance(network, ipaddress.IPv4Network):
        return []
    if not network.is_private:
        return []
    # A /24 has 256 addresses. Anything larger must never be expanded.
    if network.num_addresses > 512:
        return []
    return [str(host) for host in network.hosts() if str(host) != str(addr)]


def looks_like_gateway(payload) -> bool:
    if not isinstance(payload, dict):
        return False
    return any(key in payload for key in ("common_list", "wh25", "rain", "piezoRain", "ch_aisle"))


def _probe_ok(ip: str) -> bool:
    addr = _ipv4(ip)
    if addr is None:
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
            addr = _ipv4(part)
            if addr and addr.is_private:
                text = str(addr)
                if text not in found:
                    found.append(text)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if found:
        return found
    try:
        hostname = socket.gethostname()
        for item in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = item[4][0]
            addr = _ipv4(ip)
            if addr and addr.is_private:
                text = str(addr)
                if text not in found:
                    found.append(text)
    except OSError:
        pass
    return found


def scan_lan(timeout: float = 0.3, budget: float = 2.5) -> str:
    """One short look around the local network. At most MAX_WORKERS probes at once.

    This must not be called from a web request. It returns as soon as the time
    budget ends and does not wait for the rest of the subnet.
    """
    addresses = local_addresses()
    if not addresses:
        return ""
    hosts: list[str] = []
    for ip in addresses:
        for host in hosts_on_same_lan(ip):
            if host not in hosts:
                hosts.append(host)
    if not hosts:
        return ""
    deadline = time.time() + budget
    pool = ThreadPoolExecutor(max_workers=MAX_WORKERS)
    inflight: dict = {}
    index = 0
    found = ""
    try:
        while time.time() < deadline and not found:
            while index < len(hosts) and len(inflight) < MAX_WORKERS and time.time() < deadline:
                host = hosts[index]
                index += 1
                inflight[pool.submit(probe_gateway, host, timeout)] = host
            if not inflight:
                break
            done, _pending = wait(set(inflight), timeout=0.35, return_when=FIRST_COMPLETED)
            if not done:
                continue
            for future in done:
                host = inflight.pop(future)
                try:
                    if future.result():
                        found = host
                        break
                except Exception:
                    continue
    finally:
        for future in list(inflight):
            future.cancel()
        pool.shutdown(wait=False, cancel_futures=True)
    return found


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
