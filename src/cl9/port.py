"""Whether a port is in use, for the daemon and for `cl9 daemon install` (ADR 0018)."""

from __future__ import annotations

import socket

LOCAL = {"": "127.0.0.1", "0.0.0.0": "127.0.0.1", "::": "::1"}  # where "all addresses" can be reached


def taken(host: str, port: int) -> bool:
    """Somebody answers there already. Asked by connecting: with address reuse `0.0.0.0` can be bound while another server
    has the port on `127.0.0.1`."""
    if not port:  # any free one
        return False
    try:
        with socket.create_connection((LOCAL.get(host, host), port), timeout=1):
            return True
    except OSError:
        return False
