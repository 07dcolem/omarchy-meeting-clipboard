"""Offline wrapper decoding. Nothing is fetched.

At most three layers. The inner URL is returned only as text; the caller
checks it against the platform allowlist. Mimecast and any wrapper we cannot
decode are refused.
"""

from __future__ import annotations

import base64
import binascii
import urllib.parse
from typing import Optional

from meetclip.platforms import host_is, split_https

_MAX_LAYERS = 3


def _param(query: str, name: str) -> Optional[str]:
    want = name.lower()
    for piece in query.split("&"):
        key, sep, value = piece.partition("=")
        if sep and key.lower() == want:
            return value
    return None


def _peel(value: str) -> str:
    current = value
    for _ in range(2):
        lower = current.lower()
        if lower.startswith(("https://", "http://", "/")):
            return current
        nxt = urllib.parse.unquote(current)
        if nxt == current:
            return current
        current = nxt
    return current


def wrapper_kind(url: str) -> Optional[str]:
    """Kind of wrapper, 'unknown' or 'mimecast' when we must refuse, else None."""
    parts = split_https(url)
    if parts is None:
        return None
    host = parts.host
    path = parts.path
    if host_is(host, "safelinks.protection.outlook.com"):
        return "safelinks"
    if host == "urldefense.proofpoint.com":
        if path.startswith("/v1/url"):
            return "pp1"
        if path.startswith("/v2/url"):
            return "pp2"
        return "unknown"
    if host == "urldefense.com":
        if "/v3/__" in url:
            return "pp3"
        return "unknown"
    if host == "linkprotect.cudasvc.com" and path.startswith("/url"):
        return "barracuda"
    if host_is(host, "mimecast.com") and (path == "/s" or path.startswith("/s/")):
        return "mimecast"
    if host in {"www.google.com", "google.com"} and path.rstrip("/") == "/url":
        return "google"
    if host == "teams.microsoft.com" and path.startswith("/dl/launcher/"):
        return "teams-launcher"
    return None


def _decode_safelinks(url: str) -> Optional[str]:
    parts = split_https(url)
    if parts is None:
        return None
    raw = _param(parts.query, "url")
    if raw is None:
        return None
    return _peel(urllib.parse.unquote(raw))


def _decode_google(url: str) -> Optional[str]:
    parts = split_https(url)
    if parts is None:
        return None
    raw = _param(parts.query, "q")
    if raw is None:
        return None
    return _peel(urllib.parse.unquote(raw))


def _decode_barracuda(url: str) -> Optional[str]:
    parts = split_https(url)
    if parts is None:
        return None
    raw = _param(parts.query, "a")
    if raw is None:
        return None
    return _peel(urllib.parse.unquote(raw))


def _decode_pp1(url: str) -> Optional[str]:
    parts = split_https(url)
    if parts is None:
        return None
    raw = _param(parts.query, "u")
    if raw is None:
        return None
    return _peel(urllib.parse.unquote(raw))


def _decode_pp2(url: str) -> Optional[str]:
    """Proofpoint v2: -XX becomes the byte XX, and _ becomes /."""
    parts = split_https(url)
    if parts is None:
        return None
    raw = _param(parts.query, "u")
    if not raw:
        return None
    out: list[str] = []
    index = 0
    while index < len(raw):
        char = raw[index]
        if char == "_":
            out.append("/")
            index += 1
            continue
        if (
            char == "-"
            and index + 2 < len(raw)
            and all(item in "0123456789abcdefABCDEF" for item in raw[index + 1 : index + 3])
        ):
            out.append(chr(int(raw[index + 1 : index + 3], 16)))
            index += 3
            continue
        out.append(char)
        index += 1
    return "".join(out)


def _b64(token: str) -> Optional[bytes]:
    if not token or len(token) > 4096:
        return b""
    if any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_+/" for char in token):
        return None
    padded = token + ("=" * ((4 - len(token) % 4) % 4))
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            return decoder(padded)
        except (ValueError, binascii.Error):
            continue
    return None


def _decode_pp3(url: str) -> Optional[str]:
    """Proofpoint v3: each * in the bracketed URL is one byte from the token."""
    marker = "/v3/__"
    start = url.find(marker)
    if start < 0:
        return None
    rest = url[start + len(marker) :]
    fence = rest.find("__;")
    if fence < 0:
        return None
    encoded = rest[:fence]
    tail = rest[fence + 3 :]
    token = tail.split("!!", 1)[0]
    if "*" in encoded:
        raw = _b64(token)
        if raw is None:
            return None
    else:
        raw = b""
    out: list[str] = []
    used = 0
    for char in encoded:
        if char == "*":
            if used >= len(raw):
                return None
            byte = raw[used]
            used += 1
            if byte < 32 or byte == 127 or byte > 126:
                return None
            out.append(chr(byte))
            continue
        out.append(char)
    return "".join(out)


def _decode_launcher(url: str) -> Optional[str]:
    parts = split_https(url)
    if parts is None:
        return None
    raw = _param(parts.query, "url")
    if raw is None:
        return None
    value = _peel(urllib.parse.unquote(raw))
    if value.lower().startswith(("https://", "http://")):
        return value
    if value.startswith("/") and "\\" not in value and ".." not in value.split("/"):
        return "https://teams.microsoft.com" + value
    return None


_DECODERS = {
    "safelinks": _decode_safelinks,
    "google": _decode_google,
    "barracuda": _decode_barracuda,
    "pp1": _decode_pp1,
    "pp2": _decode_pp2,
    "pp3": _decode_pp3,
    "teams-launcher": _decode_launcher,
}


def _usable(value: str) -> bool:
    if not value or len(value) > 4096:
        return False
    if any(char in value for char in ("\r", "\n", "\x00", " ", "\t", "\\")):
        return False
    lower = value.lower()
    return lower.startswith("https://") or lower.startswith("http://") or lower.startswith("/")


def unwrap(url: str) -> tuple[str, str]:
    """Return ('ok', url) or ('refuse', '').

    'ok' means the URL is not a wrapper (it may still fail the allowlist).
    'refuse' means a protected link we will not open.
    """
    current = url.strip()
    for _ in range(_MAX_LAYERS):
        kind = wrapper_kind(current)
        if kind is None:
            return "ok", current
        if kind in {"mimecast", "unknown"}:
            return "refuse", ""
        decoded = _DECODERS[kind](current)
        if not decoded or not _usable(decoded):
            return "refuse", ""
        current = decoded
    if wrapper_kind(current) is not None:
        return "refuse", ""
    return "ok", current
