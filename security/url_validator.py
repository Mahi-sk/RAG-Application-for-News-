"""
SSRF (Server-Side Request Forgery) protection for outbound URL fetching.

Before scraping any resolved news URL or external link, we verify that:
- Scheme is strictly http or https
- Hostname is not localhost / internal / metadata host
- Resolved IP addresses are globally routable (not loopback, private,
  link-local, multicast, or reserved)
"""

import ipaddress
import socket
from urllib.parse import urlparse

_BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "metadata.google.internal",
    "metadata",
}

_BLOCKED_SUFFIXES = (".local", ".internal", ".localhost", ".lan", ".home")


def _is_public_ip(ip_str: str) -> bool:
    try:
        ip_obj = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_external_url(url: str, resolve_dns: bool = True) -> tuple[bool, str | None]:
    """
    Validate that `url` is safe to fetch from the backend.
    Returns (True, None) if safe, or (False, reason) if blocked.
    """
    if not url or not isinstance(url, str):
        return False, "Empty or invalid URL"

    if len(url) > 2048:
        return False, "URL exceeds maximum allowed length"

    parsed = urlparse(url.strip())
    if parsed.scheme.lower() not in ("http", "https"):
        return False, f"Blocked URL scheme: {parsed.scheme}"

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname:
        return False, "Missing URL hostname"

    if hostname in _BLOCKED_HOSTNAMES or any(hostname.endswith(sfx) for sfx in _BLOCKED_SUFFIXES):
        return False, f"Blocked internal hostname: {hostname}"

    # Direct IP literal check
    try:
        ipaddress.ip_address(hostname)
        if not _is_public_ip(hostname):
            return False, f"Blocked non-public IP address: {hostname}"
        return True, None
    except ValueError:
        pass

    if resolve_dns:
        try:
            addr_info = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
            for family, _, _, _, sockaddr in addr_info:
                if family in (socket.AF_INET, socket.AF_INET6):
                    ip_addr = sockaddr[0]
                    if not _is_public_ip(ip_addr):
                        return False, f"Hostname {hostname} resolved to non-public IP {ip_addr}"
        except socket.gaierror:
            return False, f"Could not resolve hostname: {hostname}"

    return True, None
