"""Pin the destination independently of HTTP Host and TLS identity."""

from __future__ import annotations

import re
from dataclasses import dataclass
from ipaddress import IPv6Address, ip_address
from typing import Any
from urllib.parse import urlsplit


def _address(value: str) -> str:
    try:
        address = ip_address(value)
    except ValueError:
        raise ValueError("Supply a literal destination IP for a named host.") from None
    if isinstance(address, IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if (
        "%" in value
        or address.is_unspecified
        or address.is_multicast
        or address.is_link_local
        or str(address) == "255.255.255.255"
    ):
        raise ValueError("Use a unicast destination outside link-local ranges.")
    return str(address)


@dataclass(frozen=True, slots=True, repr=False)
class EndpointConfig:
    scheme: str
    host: str
    authority: str
    address: str
    port: int
    path: str

    @classmethod
    def parse(cls, settings: dict[str, Any]) -> EndpointConfig:
        if not isinstance(settings, dict):
            raise ValueError("Expected endpoint settings.")
        url = settings.get("url")
        pin = settings.get("address", "")
        if (
            not isinstance(url, str)
            or not isinstance(pin, str)
            or not re.fullmatch(r"[!-~]{1,2048}", url)
            or any(c in url for c in ("?", "#", "@", "%", "\\"))
        ):
            raise ValueError("Use a plain endpoint URL without credentials, query or fragment.")
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            raise ValueError("Invalid endpoint authority.") from None
        host = parts.hostname or ""
        if parts.scheme not in {"http", "https", "tcp", "tls"} or not host or port == 0:
            raise ValueError("Choose an HTTP, HTTPS, TCP or TLS endpoint.")
        if parts.scheme in {"tcp", "tls"} and (port is None or parts.path):
            raise ValueError("TCP and TLS require an explicit port and no path.")
        if (
            not re.fullmatch(r"[/a-zA-Z0-9._~-]*", parts.path)
            or "//" in parts.path
            or set(parts.path.split("/")) & {".", ".."}
        ):
            raise ValueError("Use a simple, absolute health path.")
        authority = f"[{host}]" if ":" in host else host
        if port is not None:
            authority += f":{port}"
        if parts.netloc.lower() != authority:
            raise ValueError("Invalid host or port.")
        try:
            ip_address(host)
        except ValueError:
            if (
                len(host) > 253
                or host.split(".")[-1].isdigit()
                or not all(
                    re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                    for part in host.split(".")
                )
            ):
                raise ValueError("Invalid hostname.") from None
            address = _address(pin)
        else:
            address = _address(host)
            if pin and _address(pin) != address:
                raise ValueError("URL address and pinned address disagree.")
        return cls(
            parts.scheme,
            host,
            authority,
            address,
            port or (443 if parts.scheme == "https" else 80),
            parts.path or "/",
        )
