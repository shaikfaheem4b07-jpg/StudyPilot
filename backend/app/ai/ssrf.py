"""SSRF protection for user-supplied provider base URLs.

Rules: HTTPS is required in production; URLs with credentials are rejected;
the host is resolved and private, loopback, link-local, metadata, multicast and
reserved addresses are blocked unless ALLOW_PRIVATE_PROVIDER_URLS is true.
Adapters never follow redirects and base URLs are re-validated on every use,
which also covers DNS rebinding between profile save and request time.
"""
from __future__ import annotations

import ipaddress
import socket
from typing import Callable
from urllib.parse import urlsplit

from app.ai.errors import ProviderBadRequest
from app.config import Settings

Resolver = Callable[[str, int], list[str]]

_BLOCKED_V4 = [
    ipaddress.ip_network(net)
    for net in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "224.0.0.0/4",
        "240.0.0.0/4",
    )
]
_BLOCKED_V6 = [
    ipaddress.ip_network(net)
    for net in ("::/128", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8", "2001:db8::/32")
]


def _resolve_host(host: str, port: int) -> list[str]:
    """Resolve a hostname to IP address strings. Tests monkeypatch this."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if sockaddr[0] not in addresses:
            addresses.append(sockaddr[0])
    return addresses


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        mapped = ip.ipv4_mapped
        if mapped is not None:
            return _is_blocked_ip(mapped)
        if any(ip in net for net in _BLOCKED_V6):
            return True
    else:
        if any(ip in net for net in _BLOCKED_V4):
            return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    )


def _parse_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def validate_provider_url(
    url: str,
    settings: Settings,
    *,
    resolver: Resolver | None = None,
) -> str:
    """Validate and normalise a provider base URL. Raises ProviderBadRequest."""
    raw = (url or "").strip()
    if not raw:
        raise ProviderBadRequest("A provider base URL is required.")
    parsed = urlsplit(raw)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ProviderBadRequest("The provider URL must start with http:// or https://.")
    if settings.is_production and scheme != "https":
        raise ProviderBadRequest("Provider URLs must use HTTPS in production.")
    if parsed.username or parsed.password:
        raise ProviderBadRequest("The provider URL must not contain credentials.")
    if not parsed.hostname:
        raise ProviderBadRequest("The provider URL is not valid.")

    allow_private = settings.allow_private_provider_urls
    host = parsed.hostname
    port = parsed.port or (443 if scheme == "https" else 80)

    literal = _parse_ip(host)
    if literal is not None:
        addresses = [literal]
    else:
        lookup = resolver or _resolve_host
        try:
            resolved = lookup(host, port)
        except (socket.gaierror, OSError) as exc:
            raise ProviderBadRequest("The provider host could not be resolved.") from exc
        addresses = []
        for value in resolved:
            ip = _parse_ip(value)
            if ip is not None:
                addresses.append(ip)
        if not addresses:
            raise ProviderBadRequest("The provider host could not be resolved.")

    if not allow_private:
        for ip in addresses:
            if _is_blocked_ip(ip):
                raise ProviderBadRequest(
                    "The provider URL points to a private or local network address, which is blocked."
                )
    return raw.rstrip("/")
