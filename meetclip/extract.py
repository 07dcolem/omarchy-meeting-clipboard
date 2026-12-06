"""Turn plain text, HTML, or an iCalendar body into meeting candidates."""

from __future__ import annotations

import hashlib
import re
from html.parser import HTMLParser
from typing import Optional

from meetclip.platforms import (
    BARE_PLATFORMS,
    DEFAULT_MODES,
    Found,
    allowed_modes,
    bare_meeting,
    match_https,
    mode_label,
    zoom_scheme,
)
from meetclip.unwrap import unwrap

# Labeled meeting id. Digit count is checked after separators are removed.
ID_LABEL = re.compile(
    r"(?:"
    r"meeting\s*id|konferenz[- ]?id|id\s*(?:de\s*la\s*r[eé]union|de\s*r[eé]union)"
    r"|meeting[- ]?nummer|teilnehmer[- ]?id|conference\s*id"
    r")"
    r"\s*[:#]?\s*"
    r"([0-9][0-9 \t.\-]{7,30}[0-9])",
    re.IGNORECASE,
)
PASS_LABEL = re.compile(
    r"(?:"
    r"pass\s*code|passcode|password|kennwort|passwort|code\s*d['’]acc[eè]s"
    r"|c[oó]digo(?:\s*de)?\s*acceso|pin(?:\s*code)?"
    r")"
    r"\s*[:#]?\s*"
    r"([A-Za-z0-9][A-Za-z0-9._-]{3,31})",
    re.IGNORECASE,
)
_ANGLE = re.compile(r"<(https?://[^>\s]+)>", re.IGNORECASE)
# A link has to start at the beginning of a token. That keeps an https URL
# embedded in javascript:, data:, or userinfo from becoming its own meeting.
_BOUNDARY = r"(?:(?<=^)|(?<=[\s<(\"'\[]))"
_BARE = re.compile(_BOUNDARY + r"(https?://[^\s<>\"']+)", re.IGNORECASE)
_SCHEME = re.compile(_BOUNDARY + r"((?:zoommtg|zoomus)://[^\s<>\"']+)", re.IGNORECASE)
# Hosts written without a scheme, as a browser selection sometimes does.
_SCHEMELESS = re.compile(
    _BOUNDARY + r"("
    r"(?:[A-Za-z0-9-]+\.)*(?:zoom\.us|zoom\.com)"
    r"|meet\.google\.com"
    r"|(?:[A-Za-z0-9-]+\.)*webex\.com"
    r"|meet\.goto\.com|app\.goto\.com|global\.gotomeeting\.com|gotomeet\.me"
    r"|meet\.jit\.si"
    r"|(?:[A-Za-z0-9-]+\.)*whereby\.com"
    r"|chime\.aws"
    r"|meetings\.ringcentral\.com"
    r"|teams\.microsoft\.com|teams\.live\.com|teams\.cloud\.microsoft"
    r"|gov\.teams\.microsoft\.us|dod\.teams\.microsoft\.us"
    r")(/[^\s<>\"']+)",
    re.IGNORECASE,
)
_ZERO_WIDTH = ("\u200b", "\u200c", "\u200d", "\ufeff", "\u2060")
_ICS_PROPS = frozenset(
    {
        "x-google-conference",
        "x-microsoft-skypeteamsmeetingurl",
        "x-microsoft-onlinemeetingexternallink",
        "url",
        "location",
        "description",
    }
)
_RANK = {
    "meetup-join": 0,
    "zoom-url": 0,
    "zoom-scheme": 0,
    "short-meet": 1,
    "zoom-personal": 2,
    "bare": 5,
}
_MAX_CANDIDATES = 4
_MAX_URLS = 32


def normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    for mark in _ZERO_WIDTH:
        text = text.replace(mark, "")
    lines = text.split("\n")
    joined: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if index + 1 < len(lines):
            nxt = lines[index + 1]
            if (
                nxt
                and " " not in nxt
                and "\t" not in nxt
                and re.search(r"https?://\S+$", line, re.IGNORECASE)
                and not re.match(r"(?:https?://|zoommtg:|zoomus:)", nxt, re.IGNORECASE)
            ):
                joined.append(line + nxt)
                index += 2
                continue
        joined.append(line)
        index += 1
    return "\n".join(joined)


def _clean(raw: str) -> str:
    raw = raw.strip().rstrip(").,;]>\"'")
    return (
        raw.replace("&amp;", "&")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
    )


def _collect_raw(text: str) -> list[str]:
    found: list[tuple[int, str]] = []
    for pattern in (_ANGLE, _BARE, _SCHEME):
        for match in pattern.finditer(text):
            found.append((match.start(), _clean(match.group(1))))
    for match in _SCHEMELESS.finditer(text):
        found.append((match.start(), _clean("https://" + match.group(1) + match.group(2))))
    found.sort(key=lambda item: item[0])
    unique: list[str] = []
    for _pos, url in found:
        if url not in unique:
            unique.append(url)
        if len(unique) >= _MAX_URLS:
            break
    return unique


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def labeled_id(text: str) -> str:
    match = ID_LABEL.search(text)
    if not match:
        return ""
    digits = _digits(match.group(1))
    if re.fullmatch(r"\d{9,16}", digits):
        return digits
    return ""


def labeled_passcode(text: str) -> str:
    match = PASS_LABEL.search(text)
    if not match:
        return ""
    return match.group(1).strip().rstrip(".,;)]}")


class _HrefParser(HTMLParser):
    """Collect anchor hrefs and visible text. Does not fetch or render."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        if tag in {"script", "style"}:
            self._skip += 1
            return
        if self._skip or tag != "a":
            return
        for key, value in attrs:
            if key.lower() == "href" and value and len(self.hrefs) < _MAX_URLS:
                self.hrefs.append(value.strip())

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip and data:
            self.parts.append(data)


def html_pieces(html: str) -> tuple[list[str], str]:
    parser = _HrefParser()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return [], ""
    return parser.hrefs, "".join(parser.parts)


def unfold_ics(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"\n[ \t]", "", text)


def _unescape_ics(value: str) -> str:
    out: list[str] = []
    index = 0
    while index < len(value):
        if value[index] == "\\" and index + 1 < len(value):
            nxt = value[index + 1]
            out.append({"n": "\n", "N": "\n", "\\": "\\", ",": ",", ";": ";"}.get(nxt, nxt))
            index += 2
            continue
        out.append(value[index])
        index += 1
    return "".join(out)


def ics_text(text: str) -> str:
    chunks: list[str] = []
    for line in unfold_ics(text).split("\n"):
        if ":" not in line:
            continue
        name, value = line.split(":", 1)
        name = name.split(";", 1)[0].strip().lower()
        if name in _ICS_PROPS:
            chunks.append(_unescape_ics(value))
    return "\n".join(chunks)


def _consider(raw: str) -> tuple[str, Optional[Found]]:
    """Return ('ok', found-or-none) or ('refuse', None)."""
    cleaned = _clean(raw)
    if cleaned.lower().startswith(("zoommtg:", "zoomus:")):
        return "ok", zoom_scheme(cleaned)
    status, inner = unwrap(cleaned)
    if status == "refuse":
        return "refuse", None
    if inner.lower().startswith(("zoommtg:", "zoomus:")):
        return "ok", zoom_scheme(inner)
    if not inner.lower().startswith("https://"):
        return "ok", None
    return "ok", match_https(inner)


def _key(item: Found) -> tuple[str, ...]:
    if item.needs_choice:
        return ("bare", item.meeting_id)
    if item.meeting_id and item.platform in {"zoom", "teams", "meet", "goto", "ringcentral"}:
        return (item.platform, "id", item.meeting_id)
    return (item.platform, "url", item.launch_url)


def _better(old: Found, new: Found) -> Found:
    old_rank = _RANK.get(old.source, 3)
    new_rank = _RANK.get(new.source, 3)
    keep, other = (new, old) if new_rank < old_rank else (old, new)
    if not keep.passcode and other.passcode:
        keep.passcode = other.passcode
    if not keep.meeting_id and other.meeting_id:
        keep.meeting_id = other.meeting_id
    if not keep.numeric_id and other.numeric_id:
        keep.numeric_id = other.numeric_id
    return keep


def _prefer_long_teams(ordered: list[Found], digits: str) -> None:
    """Drop a short /meet/ link when the same invite also has meetup-join.

    The labeled meeting id is what ties the two links together. A short link
    for a different id stays, so two real meetings are not collapsed.
    """
    if not digits:
        return
    meetups = [item for item in ordered if item.source == "meetup-join"]
    if len(meetups) != 1:
        return
    meetup = meetups[0]
    if meetup.meeting_id and meetup.meeting_id != digits:
        return
    drop = [
        item
        for item in ordered
        if item.source == "short-meet" and item.meeting_id == digits
    ]
    if not drop:
        return
    meetup.meeting_id = digits
    for item in drop:
        if not meetup.passcode and item.passcode:
            meetup.passcode = item.passcode
    ordered[:] = [item for item in ordered if item not in drop]


def assemble(
    text: str, settings: dict[str, str], *, extra_urls: Optional[list[str]] = None
) -> tuple[list[Found], bool, bool]:
    """Return candidates, whether a protected link was refused, and whether some were past the cap.

    Candidates are capped at four. Duplicates of the same meeting collapse.
    """
    if "\x00" in text:
        return [], False, False
    body = text
    if body.lstrip().startswith("BEGIN:VCALENDAR"):
        body = ics_text(body)
    body = normalize(body)
    refused = False
    ordered: list[Found] = []
    index: dict[tuple[str, ...], int] = {}
    raws = _collect_raw(body)
    if extra_urls:
        for href in extra_urls:
            if href not in raws:
                raws.append(href)
    for raw in raws[:_MAX_URLS]:
        status, found = _consider(raw)
        if status == "refuse":
            refused = True
            continue
        if found is None:
            continue
        key = _key(found)
        if key in index:
            slot = index[key]
            ordered[slot] = _better(ordered[slot], found)
            continue
        index[key] = len(ordered)
        ordered.append(found)

    digits = labeled_id(body)
    passcode = labeled_passcode(body)
    _prefer_long_teams(ordered, digits)
    if digits:
        owned = [
            item
            for item in ordered
            if item.meeting_id == digits or (item.platform == "teams" and not item.meeting_id)
        ]
        if len([item for item in ordered if item.platform == "teams"]) == 1 and owned:
            teams = next(item for item in ordered if item.platform == "teams")
            if not teams.meeting_id or teams.meeting_id == digits:
                teams.meeting_id = digits
                if passcode:
                    teams.passcode = passcode
                digits = ""
        elif any(item.meeting_id == digits for item in ordered):
            digits = ""
    if digits:
        bare_choice = settings.get("bare", DEFAULT_MODES["bare"])
        if bare_choice in BARE_PLATFORMS:
            built = bare_meeting(digits, bare_choice, passcode)
            if built is not None and _key(built) not in index:
                ordered.append(built)
            elif built is None and not ordered:
                # The chosen platform cannot use this id. Caller shows `fit`.
                ordered.append(
                    Found(
                        platform=bare_choice,
                        host="",
                        launch_url="",
                        meeting_id=digits,
                        needs_choice=False,
                        source="bare-unfit",
                    )
                )
        else:
            ordered.append(
                Found(
                    platform="",
                    host="",
                    launch_url="",
                    meeting_id=digits,
                    passcode=passcode,
                    needs_choice=True,
                    source="bare",
                )
            )
    if passcode and len(ordered) == 1 and ordered[0].platform in {"teams", "zoom", "goto"}:
        ordered[0].passcode = passcode

    # A Teams p= value is the passcode when the invite did not label one.
    for item in ordered:
        if item.platform not in {"teams", "zoom", "goto"} and not item.needs_choice:
            item.passcode = ""

    trimmed = ordered[:_MAX_CANDIDATES]
    return trimmed, refused, len(ordered) > _MAX_CANDIDATES


def apply_modes(
    items: list[Found],
    settings: dict[str, str],
    *,
    desktop_ready,
) -> tuple[list[Found], str]:
    """Fill mode fields the panel can show. Returns a fixed notice code, or ''."""
    notice = ""
    personal_forced = False
    missing = ""
    if len(items) > _MAX_CANDIDATES:
        notice = "more"
    for item in items:
        if item.needs_choice or item.source == "bare-unfit":
            continue
        requested = settings.get(item.platform, DEFAULT_MODES.get(item.platform, "browser"))
        if requested not in allowed_modes(item.platform):
            requested = DEFAULT_MODES.get(item.platform, "browser")
        if item.personal or (item.platform == "zoom" and not item.numeric_id and item.source != "bare"):
            requested = "browser"
            personal_forced = True
        elif requested == "desktop" and not desktop_ready(item.platform):
            requested = "browser"
            missing = item.platform
        item._mode = requested  # type: ignore[attr-defined]
    if len(items) == 1 and not notice:
        if personal_forced:
            notice = "zoom-personal"
        elif missing == "zoom":
            notice = "zoom-missing-pending"
        elif missing == "teams":
            notice = "teams-missing-pending"
    return items, notice


def content_digest(plain: bytes, html: Optional[bytes]) -> str:
    digest = hashlib.sha256()
    digest.update(b"mc1\0")
    digest.update(len(plain).to_bytes(8, "big"))
    digest.update(plain)
    if html is None:
        digest.update(b"\0none")
    else:
        digest.update(b"\0html")
        digest.update(len(html).to_bytes(8, "big"))
        digest.update(html)
    return digest.hexdigest()


def public_candidate(item: Found, index: int) -> dict[str, object]:
    if item.needs_choice:
        return {
            "index": index,
            "platform": "",
            "name": "",
            "host": "",
            "modeLabel": "",
            "needsPlatformChoice": True,
        }
    mode = getattr(item, "_mode", "browser")
    return {
        "index": index,
        "platform": item.platform,
        "name": item.name,
        "host": item.host,
        "modeLabel": mode_label(item.platform, mode),
        "needsPlatformChoice": False,
    }
