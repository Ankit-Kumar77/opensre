"""Filesystem-only stream sockets, including Windows Python without AF_UNIX."""

from __future__ import annotations

import select
import socket
import sys
from pathlib import Path

_NATIVE = hasattr(socket, "AF_UNIX")
_FAMILY = getattr(socket, "AF_UNIX", 1)  # Winsock AF_UNIX


def stream() -> socket.socket:
    return socket.socket(_FAMILY, socket.SOCK_STREAM)


if sys.platform == "win32" and not _NATIVE:
    import ctypes

    _ws = ctypes.WinDLL("Ws2_32")
    _ws.accept.restype = ctypes.c_size_t
    _invalid = ctypes.c_size_t(-1).value

    def _address(path: Path) -> bytes:
        """Winsock uses a two-byte family followed by a NUL-terminated UTF-8 path."""
        name = str(path.absolute()).encode("utf-8")
        if len(name) >= 108 or b"\0" in name:
            raise OSError("Invalid local socket path or path exceeds 107 bytes")
        return b"\x01\x00" + name + b"\0"

    def bind(sock: socket.socket, path: Path) -> None:
        address = _address(path)
        if _ws.bind(ctypes.c_size_t(sock.fileno()), address, len(address)):
            raise ctypes.WinError(_ws.WSAGetLastError())

    def connect(sock: socket.socket, path: Path) -> None:
        address = _address(path)
        if not _ws.connect(ctypes.c_size_t(sock.fileno()), address, len(address)):
            return
        code = _ws.WSAGetLastError()
        if code != 10035:  # WSAEWOULDBLOCK for a socket with a Python timeout
            raise ctypes.WinError(code)
        _, writable, failed = select.select([], [sock], [sock], sock.gettimeout())
        if not writable and not failed:
            raise TimeoutError("Local socket connection timed out")
        if error := sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
            raise ctypes.WinError(error)

    def accept(listener: socket.socket) -> socket.socket:
        # CPython cannot decode the peer address on these builds. No address is needed.
        handle = _ws.accept(ctypes.c_size_t(listener.fileno()), None, None)
        if handle == _invalid:
            raise ctypes.WinError(_ws.WSAGetLastError())
        try:
            return socket.socket(_FAMILY, socket.SOCK_STREAM, fileno=handle)
        except OSError:
            socket.close(handle)
            raise

else:

    def bind(sock: socket.socket, path: Path) -> None:
        sock.bind(str(path))

    def connect(sock: socket.socket, path: Path) -> None:
        sock.connect(str(path))

    def accept(listener: socket.socket) -> socket.socket:
        return listener.accept()[0]
