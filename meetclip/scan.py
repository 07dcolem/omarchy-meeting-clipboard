"""Scan text and join one candidate. The public result has no URL, id, or passcode."""

from __future__ import annotations

import hmac
import os
import stat
from dataclasses import dataclass, field
from typing import Callable, Optional

from meetclip.extract import (
    _MAX_CANDIDATES,
    apply_modes,
    assemble,
    content_digest,
    html_pieces,
    public_candidate,
)
from meetclip.launch import Plan, build_argv, desktop_ready, root_owned_executable
from meetclip.notices import notice
from meetclip.platforms import BARE_PLATFORMS, Found, bare_meeting, parse_settings
from meetclip.reader import (
    HTML_MAX,
    PLAIN_MAX,
    Body,
    Offer,
    is_sensitive,
    list_types,
    offer_has,
    read_html,
    read_plain,
)

_ERROR_STATUS = {
    "oversized": "too-large",
    "timed-out": "timed-out",
    "failed": "unavailable",
    "spawn": "unavailable",
    "sensitive": "sensitive",
    "empty": "not-found",
}


@dataclass
class Analysis:
    items: list[Found] = field(default_factory=list)
    digest: str = ""
    error: str = ""
    notice_code: str = ""
    refused: bool = False
    used_html: bool = False
    public: dict[str, object] = field(default_factory=dict)


def _public(analysis: Analysis) -> dict[str, object]:
    code = analysis.error or analysis.notice_code
    text = notice(code) if code else ""
    visible = [item for item in analysis.items if item.source != "bare-unfit"][:_MAX_CANDIDATES]
    unfit = bool(analysis.items) and all(item.source == "bare-unfit" for item in analysis.items)
    if unfit:
        code = "fit"
        text = notice("fit")
    ok = not analysis.error and not unfit and bool(visible)
    return {
        "ok": ok,
        "digest": analysis.digest,
        "error": code if not ok else "",
        "noticeCode": code,
        "notice": text,
        "candidates": [public_candidate(item, index) for index, item in enumerate(visible)],
    }


def _finish(
    items: list[Found],
    refused: bool,
    clipped: bool,
    settings: dict[str, str],
    executable: Callable[[str], bool],
    flatpak_ready: Optional[Callable[[str], bool]],
    plain_bytes: bytes,
    html_bytes: Optional[bytes],
    used_html: bool,
) -> Analysis:
    ready = lambda platform: desktop_ready(platform, executable, flatpak_ready)
    items, mode_notice = apply_modes(items, settings, desktop_ready=ready)
    if clipped:
        mode_notice = "more"
    analysis = Analysis(
        items=items,
        refused=refused,
        notice_code=mode_notice,
        used_html=used_html,
        digest=content_digest(plain_bytes, html_bytes),
    )
    if not items and refused:
        analysis.error = "protected"
    elif not items:
        analysis.error = "not-found"
    elif all(item.source == "bare-unfit" for item in items):
        analysis.error = "fit"
    analysis.public = _public(analysis)
    return analysis


def analyze_text(
    plain: str,
    settings: dict[str, str],
    *,
    html: Optional[str] = None,
    html_offered: bool = False,
    executable: Callable[[str], bool] = root_owned_executable,
    flatpak_ready: Optional[Callable[[str], bool]] = None,
) -> Analysis:
    """Pure scan of already-read text. HTML is used only when plain has no meeting."""
    plain_bytes = plain.encode("utf-8")
    items, refused, clipped = assemble(plain, settings)
    if items:
        return _finish(
            items, refused, clipped, settings, executable, flatpak_ready, plain_bytes, None, False
        )
    if html is not None and (html_offered or html):
        html_bytes = html.encode("utf-8")
        hrefs, visible = html_pieces(html)
        combined = plain
        if visible:
            combined = (plain + "\n" + visible) if plain else visible
        items, refused_html, clipped = assemble(combined, settings, extra_urls=hrefs)
        return _finish(
            items,
            refused or refused_html,
            clipped,
            settings,
            executable,
            flatpak_ready,
            plain_bytes,
            html_bytes,
            True,
        )
    return _finish(
        [], refused, False, settings, executable, flatpak_ready, plain_bytes, None, False
    )


def _from_body(
    offer: Offer,
    plain: Body,
    html: Optional[Body],
    settings: dict[str, str],
    executable: Callable[[str], bool],
    flatpak_ready: Optional[Callable[[str], bool]],
) -> Analysis:
    if offer.status == "empty":
        analysis = Analysis(error="not-found", digest=content_digest(b"", None))
        analysis.public = _public(analysis)
        return analysis
    if offer.status != "complete":
        code = "sensitive" if offer.status == "sensitive" else _ERROR_STATUS.get(offer.status, "unavailable")
        analysis = Analysis(error=code, digest=content_digest(b"", None))
        analysis.public = _public(analysis)
        return analysis
    if is_sensitive(offer.types):
        analysis = Analysis(error="sensitive", digest=content_digest(b"", None))
        analysis.public = _public(analysis)
        return analysis
    if plain.status not in {"complete", "empty"}:
        code = _ERROR_STATUS.get(plain.status, "unavailable")
        analysis = Analysis(error=code, digest=content_digest(b"", None))
        analysis.public = _public(analysis)
        return analysis
    text = plain.text if plain.status == "complete" else ""
    html_text = None
    html_bytes = None
    used_html = False
    probe, refused, _clipped = assemble(text, settings)
    if not probe and html is not None and html.status == "oversized":
        analysis = Analysis(error="too-large", digest=content_digest(plain.data, None))
        analysis.public = _public(analysis)
        return analysis
    if not probe and html is not None and html.status == "complete":
        html_text = html.text
        html_bytes = html.data
        used_html = True
    elif not probe and html is not None and html.status in {"timed-out", "failed"}:
        code = _ERROR_STATUS.get(html.status, "unavailable")
        analysis = Analysis(error=code, digest=content_digest(plain.data, None))
        analysis.public = _public(analysis)
        return analysis
    if used_html and html_text is not None:
        result = analyze_text(
            text,
            settings,
            html=html_text,
            html_offered=True,
            executable=executable,
            flatpak_ready=flatpak_ready,
        )
        # Digest must cover the plain bytes the click actually read.
        result.digest = content_digest(plain.data, html_bytes)
        result.public["digest"] = result.digest
        result.used_html = True  # type: ignore[attr-defined]
        return result
    result = analyze_text(
        text,
        settings,
        executable=executable,
        flatpak_ready=flatpak_ready,
    )
    result.digest = content_digest(plain.data, None)
    result.public["digest"] = result.digest
    if refused and not result.items:
        result.error = "protected"
        result.refused = True
        result.public = _public(result)
    result.used_html = False  # type: ignore[attr-defined]
    return result


def scan_clipboard(
    settings: dict[str, str],
    *,
    paste_bin: str = "/usr/bin/wl-paste",
    timeout_s: int = 3,
    executable: Callable[[str], bool] = root_owned_executable,
    flatpak_ready: Optional[Callable[[str], bool]] = None,
) -> Analysis:
    offer = list_types(paste_bin, timeout_s)
    if offer.status == "complete" and is_sensitive(offer.types):
        offer.status = "sensitive"
    plain = Body("empty")
    html: Optional[Body] = None
    if offer.status == "complete":
        plain = read_plain(offer.types, paste_bin, timeout_s)
        if plain.status in {"complete", "empty"}:
            items, _refused, _clipped = assemble(plain.text if plain.status == "complete" else "", settings)
            if not items and offer_has(offer.types, "text/html"):
                html = read_html(paste_bin, timeout_s)
    return _from_body(offer, plain, html, settings, executable, flatpak_ready)


def read_capped_file(path: str, cap: int) -> Body:
    """Read a regular file, rejecting anything over the cap. Symlinks are refused."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return Body("failed")
    try:
        metadata = os.fstat(fd)
        if not stat.S_ISREG(metadata.st_mode):
            return Body("failed")
        buf = bytearray()
        while len(buf) <= cap:
            chunk = os.read(fd, min(65536, cap + 1 - len(buf)))
            if not chunk:
                break
            buf.extend(chunk)
        if len(buf) > cap:
            return Body("oversized")
        data = bytes(buf)
    finally:
        os.close(fd)
    if b"\x00" in data:
        return Body("failed")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return Body("failed")
    if not text:
        return Body("empty")
    return Body("complete", data, text)


def scan_files(
    plain_path: str,
    settings: dict[str, str],
    *,
    html_path: str = "",
    executable: Callable[[str], bool] = root_owned_executable,
    flatpak_ready: Optional[Callable[[str], bool]] = None,
) -> Analysis:
    plain = read_capped_file(plain_path, PLAIN_MAX)
    offer = Offer("complete", ["text/plain"])
    html: Optional[Body] = None
    if plain.status in {"complete", "empty"}:
        items, _refused, _clipped = assemble(plain.text if plain.status == "complete" else "", settings)
        if not items and html_path:
            offer.types.append("text/html")
            html = read_capped_file(html_path, HTML_MAX)
    return _from_body(offer, plain, html, settings, executable, flatpak_ready)


def digest_matches(offered: str, actual: str) -> bool:
    if len(offered) != 64 or len(actual) != 64:
        return False
    try:
        left = bytes.fromhex(offered)
        right = bytes.fromhex(actual)
    except ValueError:
        return False
    if len(left) != 32 or len(right) != 32:
        return False
    return hmac.compare_digest(left, right)


def resolve_index(
    analysis: Analysis,
    index: int,
    platform: str,
    settings: dict[str, str],
) -> tuple[Optional[Found], str]:
    visible = [item for item in analysis.items if item.source != "bare-unfit"]
    if index < 0 or index >= len(visible):
        return None, "failed"
    item = visible[index]
    if item.needs_choice:
        if platform not in BARE_PLATFORMS:
            return None, "failed"
        built = bare_meeting(item.meeting_id, platform, item.passcode)
        if built is None:
            return None, "fit"
        ready = lambda name: desktop_ready(name, root_owned_executable, None)
        # Mode is applied by the caller via apply_modes on a one-item list.
        applied, _notice = apply_modes([built], settings, desktop_ready=ready)
        return applied[0], ""
    if item.source == "bare-unfit":
        return None, "fit"
    return item, ""


def plan_for(item: Found, executable: Callable[[str], bool], flatpak_ready: Optional[Callable[[str], bool]]) -> Plan:
    return build_argv(item, executable=executable, flatpak_ready=flatpak_ready)


def settings_from(tokens: list[str], bare: Optional[str]) -> dict[str, str]:
    return parse_settings(tokens, bare)
