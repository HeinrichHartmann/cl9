"""Where cl9d serves the web UI: the owner's `$CL9_HOME/daemon.toml` (ADR 0018). cl9 only reads it."""

from __future__ import annotations

import ipaddress
import socket
import tomllib
from dataclasses import dataclass
from pathlib import Path

import click

from . import env


@dataclass(frozen=True)
class Listen:
    port: int = 8790
    addresses: tuple[str, ...] = ("127.0.0.1",)

    def urls(self) -> list[str]:
        return [url(a, self.port) for a in self.addresses]


def url(address: str, port: int) -> str:
    return f"http://{f'[{address}]' if ':' in address else address}:{port}/"


def file() -> Path:
    return env.home() / "daemon.toml"


def _address(value: object) -> str:
    """ValueError says what is wrong."""
    if not isinstance(value, str):
        raise ValueError(f"`listen`: {value!r} is not an IP address")  # noqa: TRY004 - `load` reports it like the others
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        raise ValueError(f"`listen`: {value!r} is not an IP address") from None
    if ip.is_unspecified or (isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped and ip.ipv4_mapped.is_unspecified):
        raise ValueError(f"`listen`: {value!r} means every network this machine is in, and the UI has no login; "
                         "list the addresses, e.g. 127.0.0.1 and the one in your private network")
    return str(ip)


def parse(text: str) -> Listen:
    data = tomllib.loads(text)
    if unknown := sorted(set(data) - {"port", "listen"}):
        raise ValueError(f"unknown key: {', '.join(unknown)}")
    port, listed = data.get("port", Listen.port), data.get("listen", list(Listen.addresses))
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError(f"`port`: {port!r} is not a port")
    if not isinstance(listed, list) or not listed:
        raise ValueError("`listen` must be a list of IP addresses")
    return Listen(port, tuple(dict.fromkeys(_address(a) for a in listed)))


def load() -> Listen:
    """Without a file: this machine only."""
    try:
        return parse(file().read_text())
    except FileNotFoundError:
        return Listen()
    except (OSError, ValueError) as e:  # also what is no TOML or no text
        raise click.ClickException(f"{file()}: {e}") from None


def taken(address: str, port: int) -> bool:
    """Somebody answers there already. Asked by connecting: with address reuse an address can be bound while another server
    has the port on all of them."""
    if not port:  # any free one
        return False
    try:
        with socket.create_connection((address, port), timeout=1):
            return True
    except OSError:
        return False
