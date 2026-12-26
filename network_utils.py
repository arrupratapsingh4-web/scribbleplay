"""Local network IPv4 detection and offline QR SVG helpers for Scribble LAN multiplayer."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse
import xml.etree.ElementTree as ET
from typing import Any

import qrcode
import qrcode.image.svg


def _is_usable_lan_ipv4(addr: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(addr)
    except ValueError:
        return False
    if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        return False
    return True


def _is_rfc1918(addr: str) -> bool:
    try:
        ip = ipaddress.IPv4Address(addr)
    except ValueError:
        return False
    return ip.is_private and not ip.is_loopback and not ip.is_link_local


def detect_lan_ipv4() -> str | None:
    """Detect the PC's primary local IPv4 address dynamically without hardcoding."""
    candidates: list[str] = []

    # Primary method: query the OS routing table via an unconnected-send UDP socket.
    # No packets are actually transmitted; works even when internet is offline on a LAN.
    for probe_ip in ("192.168.0.1", "10.0.0.1", "8.8.8.8"):
        sock: socket.socket | None = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(0.2)
            sock.connect((probe_ip, 80))
            local_ip = sock.getsockname()[0]
            if _is_usable_lan_ipv4(local_ip) and local_ip not in candidates:
                candidates.append(local_ip)
        except OSError:
            pass
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    # Fallback: enumerate host IPv4 addresses from DNS / interface bindings.
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip_str = info[4][0]
            if _is_usable_lan_ipv4(ip_str) and ip_str not in candidates:
                candidates.append(ip_str)
    except OSError:
        pass

    if not candidates:
        return None

    # Prefer RFC1918 private LAN IPv4 addresses (e.g. 192.168.x.x, 10.x.x.x, 172.16-31.x.x).
    for ip_str in candidates:
        if _is_rfc1918(ip_str):
            return ip_str
    return candidates[0]


def get_network_info(
    port: int,
    bind_host: str,
    public_url: str | None = None,
    fallback_url: str | None = None,
    is_cloud: bool = False,
    db_backend: str = "sqlite",
) -> dict[str, Any]:
    """Return dynamic local or public cloud URLs for the running ScribblePlay server."""
    if is_cloud and public_url:
        parsed = urlparse(public_url)
        host_only = parsed.hostname or public_url
        return {
            "ok": True,
            "status": "online",
            "mode": "public",
            "bind_host": bind_host,
            "port": port,
            "localhost_url": f"http://127.0.0.1:{port}",
            "lan_ip": host_only,
            "lan_url": public_url,
            "fallback_url": fallback_url or None,
            "lan_enabled": True,
            "db_backend": db_backend,
        }

    lan_ip = detect_lan_ipv4()
    localhost_url = f"http://127.0.0.1:{port}"
    lan_url = f"http://{lan_ip}:{port}" if lan_ip else None
    return {
        "ok": True,
        "status": "online",
        "mode": "lan",
        "bind_host": bind_host,
        "port": port,
        "localhost_url": localhost_url,
        "lan_ip": lan_ip,
        "lan_url": lan_url,
        "fallback_url": fallback_url or None,
        "lan_enabled": bind_host in {"0.0.0.0", "::"} and lan_url is not None,
        "db_backend": db_backend,
    }


def generate_qr_svg(data: str) -> str:
    """Generate a self-contained SVG QR code for the given URL (works offline)."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(data)
    qr.make(fit=True)
    img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
    svg_bytes = img.to_string(encoding="unicode")
    # Ensure crisp white background inside the SVG root so dark-mode cards stay scannable.
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    root = ET.fromstring(svg_bytes)
    bg = ET.Element(
        "{http://www.w3.org/2000/svg}rect",
        {"width": "100%", "height": "100%", "fill": "#ffffff", "rx": "8"},
    )
    root.insert(0, bg)
    return ET.tostring(root, encoding="unicode")
