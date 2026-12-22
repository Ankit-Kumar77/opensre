"""Normalize a single operator-selected DNS check."""

from __future__ import annotations

import re
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import Any


def hostname(value: str) -> str:
    name = value.removesuffix(".").lower()
    if (
        not value.isascii()
        or len(name) > 253
        or "." not in name
        or name.split(".")[-1].isdigit()
        or not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in name.split(".")
        )
    ):
        raise ValueError("Use an exact fully qualified ASCII hostname.")
    return name + "."


def _server(value: str) -> str:
    try:
        address = ip_address(value)
    except ValueError:
        raise ValueError("Use literal resolver IP addresses.") from None
    if isinstance(address, IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if (
        "%" in value
        or address.is_multicast
        or address.is_unspecified
        or str(address) == "255.255.255.255"
    ):
        raise ValueError("Use unicast resolver IP addresses.")
    return str(address)


@dataclass(frozen=True, slots=True)
class DNSConfig:
    name: str
    resolvers: tuple[str, ...]
    record_type: str
    expected: tuple[str, ...]

    @classmethod
    def parse(cls, settings: dict[str, Any]) -> DNSConfig:
        if not isinstance(settings, dict):
            raise ValueError("Expected DNS settings.")

        def field(key: str) -> str:
            value = settings.get(key, "")
            if not isinstance(value, str) or len(value) > 4096:
                raise ValueError("Invalid DNS setting.")
            return value.strip()

        name = hostname(field("hostname"))
        kind = field("record_type").upper() or "A"
        if kind not in {"A", "AAAA", "CNAME"}:
            raise ValueError("Choose A, AAAA or CNAME.")
        servers = tuple(_server(s.strip()) for s in field("resolvers").split(","))
        if not 1 <= len(servers) <= 3 or len(set(servers)) != len(servers):
            raise ValueError("Specify one to three distinct DNS resolvers.")
        raw = field("expected")
        values = [s.strip() for s in raw.split(",")] if raw else []
        if len(values) > (1 if kind == "CNAME" else 16) or "%" in raw:
            raise ValueError("Invalid expected DNS record set.")
        try:
            expected = tuple(
                sorted(
                    hostname(v)
                    if kind == "CNAME"
                    else str(IPv4Address(v) if kind == "A" else IPv6Address(v))
                    for v in values
                )
            )
        except ValueError:
            raise ValueError("Expected values must match the DNS record type.") from None
        if len(expected) != len(set(expected)):
            raise ValueError("Use distinct expected answers.")
        return cls(name, servers, kind, expected)
