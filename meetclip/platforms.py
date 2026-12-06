"""Platform table, URL checks, and secret stripping.

Hosts are ASCII only. A label-boundary suffix is the whole host or a dot
plus the suffix, so zoom.us.evil.com and evilzoom.us do not match.
"""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from typing import Optional

URL_MAX = 4096
PASSCODE_COPY_MAX = 128

# Query keys removed before anything is launched. Teams calls the passcode
# p. Zoom's join token is pwd. tk, zak, and uname are stripped the same way.
SECRET_KEYS = frozenset({"p", "pwd", "tk", "zak", "uname"})

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_ENCODED_BAD = re.compile(r"%(?:0[0-9a-fA-F]|1[0-9a-fA-F]|7[fF]|5[cC])")
_ZOOM_ID = re.compile(r"\d{9,11}")
_TEAMS_ID = re.compile(r"\d{9,16}")
_ROOM = r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,79})"
_MEET_CODE = re.compile(r"(?:[a-z]{3}-[a-z]{4}-[a-z]{3}|[a-z]{10})")

PLATFORM_NAMES = {
    "teams": "Teams",
    "zoom": "Zoom",
    "meet": "Google Meet",
    "webex": "Webex",
    "goto": "GoTo",
    "jitsi": "Jitsi",
    "whereby": "Whereby",
    "chime": "Amazon Chime",
    "ringcentral": "RingCentral",
}

TEAMS_HOSTS = frozenset(
    {
        "teams.microsoft.com",
        "teams.live.com",
        "teams.cloud.microsoft",
        "gov.teams.microsoft.us",
        "dod.teams.microsoft.us",
    }
)

# Fixed binaries. root_owned_executable refuses anything outside this set.
TEAMS_BINS = (
    "/usr/bin/teams-for-linux",
    "/usr/local/bin/teams-for-linux",
    "/opt/teams-for-linux/teams-for-linux",
)
ZOOM_BINS = (
    "/usr/bin/zoom",
    "/opt/zoom/ZoomLauncher",
)
FLATPAK_BIN = "/usr/bin/flatpak"
BROWSER_BIN = "/usr/bin/omarchy-launch-browser"
WEBAPP_BIN = "/usr/bin/omarchy-launch-webapp"
TEAMS_FLATPAK = "com.github.IsmaelMartinez.teams_for_linux"
ZOOM_FLATPAK = "us.zoom.Zoom"

DESKTOP_PLATFORMS = frozenset({"teams", "zoom"})
BARE_PLATFORMS = frozenset({"zoom", "teams", "goto"})

DEFAULT_MODES = {
    "teams": "desktop",
    "zoom": "desktop",
    "meet": "browser",
    "webex": "browser",
    "goto": "browser",
    "jitsi": "browser",
    "whereby": "browser",
    "chime": "browser",
    "ringcentral": "browser",
    "bare": "ask",
}


@dataclass
class Parts:
    host: str
    path: str
    query: str
    fragment: str


@dataclass
class Found:
    """One meeting. launch_url, meeting_id, and passcode stay inside the helper."""

    platform: str
    host: str
    launch_url: str
    meeting_id: str = ""
    numeric_id: str = ""
    passcode: str = ""
    personal: bool = False
    needs_choice: bool = False
    source: str = ""

    @property
    def name(self) -> str:
        if self.needs_choice:
            return ""
        return PLATFORM_NAMES.get(self.platform, "")


def host_ok(host: str) -> bool:
    if not host or len(host) > 253 or not host.isascii():
        return False
    labels = host.split(".")
    if len(labels) < 2:
        return False
    if any(label.startswith("xn--") for label in labels):
        return False
    return all(_LABEL.fullmatch(label) for label in labels)


def host_is(host: str, suffix: str) -> bool:
    """Exact host, or a dot plus the suffix on a label boundary."""
    return host == suffix or host.endswith("." + suffix)


def split_https(url: str) -> Optional[Parts]:
    """https URL with no userinfo, no non-443 port, and an ASCII host.

    The fragment is preserved. A question mark inside the fragment is not
    treated as the URL query. Control characters, whitespace, backslash,
    and percent-encoded forms of those are rejected.
    """
    if not url or len(url) > URL_MAX:
        return None
    if any(char in url for char in ("\r", "\n", "\x00", " ", "\t", "\\")):
        return None
    if _ENCODED_BAD.search(url):
        return None
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() != "https":
        return None
    if parts.username is not None or parts.password is not None:
        return None
    netloc = parts.netloc
    if not netloc or "@" in netloc or "\\" in netloc or netloc.startswith("["):
        return None
    host = netloc
    if host.count(":") > 1:
        return None
    if ":" in host:
        host, port = host.rsplit(":", 1)
        if port != "443":
            return None
    host = host.lower().rstrip(".")
    if not host_ok(host):
        return None
    path = parts.path or ""
    if any(segment == ".." for segment in path.split("/")):
        return None
    return Parts(host=host, path=path, query=parts.query or "", fragment=parts.fragment or "")


def _query_key(name: str) -> str:
    """Decode a query name twice, so %70 and %2570 both resolve to p."""
    current = name
    for _ in range(2):
        decoded = urllib.parse.unquote_plus(current)
        if decoded == current:
            break
        current = decoded
    return current.lower()


def filter_query(query: str) -> tuple[str, dict[str, str]]:
    found: dict[str, str] = {}
    kept: list[str] = []
    if not query:
        return "", found
    for piece in query.split("&"):
        if not piece:
            continue
        name, sep, value = piece.partition("=")
        key = _query_key(name)
        if key in SECRET_KEYS:
            if key == "p" and sep and "p" not in found:
                decoded = urllib.parse.unquote(value)
                if _secret_ok(decoded):
                    found["p"] = decoded
            continue
        kept.append(piece)
    return "&".join(kept), found


def filter_fragment(fragment: str) -> tuple[str, dict[str, str]]:
    if "?" not in fragment:
        return fragment, {}
    head, query = fragment.split("?", 1)
    new_query, found = filter_query(query)
    if new_query:
        return head + "?" + new_query, found
    return head, found


def _secret_ok(value: str) -> bool:
    if not value or len(value) > PASSCODE_COPY_MAX:
        return False
    if any(char in value for char in ("\r", "\n", "\x00", " ", "\t")):
        return False
    return True


def strip_secrets(parts: Parts) -> tuple[str, str]:
    """Return (url, teams p value). pwd, tk, zak, and uname are dropped."""
    query, from_query = filter_query(parts.query)
    fragment, from_frag = filter_fragment(parts.fragment)
    url = urllib.parse.urlunsplit(("https", parts.host, parts.path, query, fragment))
    passcode = from_query.get("p") or from_frag.get("p") or ""
    return url, passcode


_SECRET_ARG = re.compile(
    r"(?:^|[?&#]|%3f|%26|%23)(?:p|pwd|tk|zak|uname)(?:=|%3d)",
    re.IGNORECASE,
)


def command_exposes_secret(argv: list[str]) -> bool:
    """True when a secret query key would be visible in a process argument."""
    for item in argv:
        if _SECRET_ARG.search(item):
            return True
    return False


def _teams_id(parts: Parts) -> str:
    for blob in (parts.path, parts.fragment):
        match = re.search(r"/meet/(\d{9,16})(?:/|$|\?)", blob + "/")
        if match:
            return match.group(1)
    return ""


def _teams_hit(parts: Parts) -> bool:
    path = parts.path
    frag = parts.fragment
    if "/l/meetup-join/" in path.lower() and len(path) > len("/l/meetup-join/"):
        return True
    if re.fullmatch(r"/meet/\d{9,16}/?", path):
        return True
    low = frag.lower()
    if "/l/meetup-join/" in low:
        return True
    if re.search(r"/meet/\d{9,16}(?:/|$|\?)", frag):
        return True
    return False


def _zoom_https(parts: Parts) -> Optional[Found]:
    if not (host_is(parts.host, "zoom.us") or host_is(parts.host, "zoom.com")):
        return None
    path = parts.path
    join = re.fullmatch(r"/(?:j|s|w)/(\d{9,11})/?", path)
    web = re.fullmatch(r"/wc/join/(\d{9,11})/?", path)
    personal = re.fullmatch(r"/my/([A-Za-z0-9](?:[A-Za-z0-9._-]{0,39}))/?", path)
    if join or web:
        digits = (join or web).group(1)  # type: ignore[union-attr]
        return Found(
            platform="zoom",
            host=parts.host,
            launch_url=f"https://app.zoom.us/wc/join/{digits}",
            meeting_id=digits,
            numeric_id=digits,
            source="zoom-url",
        )
    if personal:
        # Desktop Zoom has no verified path for /my/. The browser gets this URL.
        stripped, _ignored = strip_secrets(parts)
        kept = urllib.parse.urlsplit(stripped)
        personal_url = urllib.parse.urlunsplit(
            ("https", parts.host, f"/my/{personal.group(1)}", kept.query, "")
        )
        return Found(
            platform="zoom",
            host=parts.host,
            launch_url=personal_url,
            personal=True,
            source="zoom-personal",
        )
    return None


def zoom_scheme(raw: str) -> Optional[Found]:
    if not raw or len(raw) > URL_MAX:
        return None
    if any(char in raw for char in ("\r", "\n", "\x00", " ", "\t", "\\")):
        return None
    if _ENCODED_BAD.search(raw):
        return None
    parts = urllib.parse.urlsplit(raw)
    if parts.scheme.lower() not in {"zoommtg", "zoomus"}:
        return None
    netloc = parts.netloc or ""
    if parts.username or parts.password or "@" in netloc or ":" in netloc:
        return None
    # Raw netloc, not hostname: hostname decodes IDNA and would hide a punycode host.
    host = netloc.lower().rstrip(".")
    if not host.isascii() or host != "zoom.us":
        return None
    if (parts.path or "").rstrip("/") != "/join":
        return None
    parsed = urllib.parse.parse_qs(parts.query, keep_blank_values=False)
    confno = parsed.get("confno", [])
    if len(confno) != 1 or not _ZOOM_ID.fullmatch(confno[0]):
        return None
    digits = confno[0]
    return Found(
        platform="zoom",
        host="zoom.us",
        launch_url=f"https://app.zoom.us/wc/join/{digits}",
        meeting_id=digits,
        numeric_id=digits,
        source="zoom-scheme",
    )


def _meet(parts: Parts) -> Optional[Found]:
    if parts.host != "meet.google.com":
        return None
    match = re.fullmatch(r"/(?:meet/)?([A-Za-z]{3}-[A-Za-z]{4}-[A-Za-z]{3}|[A-Za-z]{10})/?", parts.path)
    if not match or not _MEET_CODE.fullmatch(match.group(1).lower()):
        return None
    code = match.group(1).lower()
    url, _ignored = strip_secrets(parts)
    parsed = urllib.parse.urlsplit(url)
    url = urllib.parse.urlunsplit(("https", "meet.google.com", f"/{code}", parsed.query, parsed.fragment))
    return Found(
        platform="meet",
        host="meet.google.com",
        launch_url=url,
        meeting_id=code,
        source="meet",
    )


def _webex(parts: Parts) -> Optional[Found]:
    if not host_is(parts.host, "webex.com"):
        return None
    path = parts.path
    room = re.fullmatch(rf"/(?:meet|join)/({_ROOM})/?", path)
    site = re.fullmatch(rf"/({_ROOM})/j\.php", path)
    mtid = False
    if site:
        for piece in parts.query.split("&"):
            if _query_key(piece.split("=", 1)[0]) == "mtid" and "=" in piece:
                mtid = True
                break
    joinservice = "/wbxmjs/joinservice/" in path
    collabs = parts.host == "meetings.webex.com" and path.startswith("/collabs/")
    if not (room or (site and mtid) or joinservice or collabs):
        return None
    url, _pass = strip_secrets(parts)
    return Found(platform="webex", host=parts.host, launch_url=url, source="webex")


def _goto(parts: Parts) -> Optional[Found]:
    path = parts.path
    ident = ""
    if parts.host == "meet.goto.com":
        match = re.fullmatch(rf"/({_ROOM})/?", path)
        ident = match.group(1) if match else ""
    elif parts.host == "app.goto.com":
        match = re.fullmatch(rf"/meeting/({_ROOM})/?", path)
        ident = match.group(1) if match else ""
    elif parts.host == "global.gotomeeting.com":
        match = re.fullmatch(rf"/join/({_ROOM})/?", path)
        ident = match.group(1) if match else ""
    elif parts.host == "gotomeet.me":
        match = re.fullmatch(rf"/({_ROOM})/?", path)
        ident = match.group(1) if match else ""
    if not ident:
        return None
    url, _pass = strip_secrets(parts)
    meeting_id = ident if ident.isdigit() else ""
    return Found(
        platform="goto",
        host=parts.host,
        launch_url=url,
        meeting_id=meeting_id,
        source="goto",
    )


def _one_segment(path: str) -> str:
    match = re.fullmatch(rf"/({_ROOM})/?", path)
    return match.group(1) if match else ""


def _simple(parts: Parts) -> Optional[Found]:
    segment = _one_segment(parts.path)
    if not segment:
        return None
    url, _pass = strip_secrets(parts)
    if parts.host == "meet.jit.si":
        return Found(platform="jitsi", host=parts.host, launch_url=url, source="jitsi")
    if host_is(parts.host, "whereby.com"):
        return Found(platform="whereby", host=parts.host, launch_url=url, source="whereby")
    if parts.host == "chime.aws" and re.fullmatch(r"[A-Za-z0-9-]{4,80}", segment):
        return Found(platform="chime", host=parts.host, launch_url=url, source="chime")
    return None


def _ringcentral(parts: Parts) -> Optional[Found]:
    if parts.host != "meetings.ringcentral.com":
        return None
    match = re.fullmatch(r"/j/([A-Za-z0-9]{4,40})/?", parts.path)
    if not match:
        return None
    url, _pass = strip_secrets(parts)
    return Found(
        platform="ringcentral",
        host=parts.host,
        launch_url=url,
        meeting_id=match.group(1) if match.group(1).isdigit() else "",
        source="ringcentral",
    )


def _teams(parts: Parts) -> Optional[Found]:
    if parts.host not in TEAMS_HOSTS:
        return None
    if not _teams_hit(parts):
        return None
    url, passcode = strip_secrets(parts)
    meeting_id = _teams_id(parts)
    source = "meetup-join" if "meetup-join" in (parts.path + parts.fragment).lower() else "short-meet"
    return Found(
        platform="teams",
        host=parts.host,
        launch_url=url,
        meeting_id=meeting_id,
        passcode=passcode,
        source=source,
    )


def match_https(url: str) -> Optional[Found]:
    parts = split_https(url)
    if parts is None:
        return None
    for matcher in (_teams, _zoom_https, _meet, _webex, _goto, _ringcentral, _simple):
        found = matcher(parts)
        if found is not None:
            return found
    return None


def bare_meeting(digits: str, platform: str, passcode: str = "") -> Optional[Found]:
    """Build a join target from a labeled id. No inference about the platform."""
    if platform == "zoom" and _ZOOM_ID.fullmatch(digits):
        return Found(
            platform="zoom",
            host="zoom.us",
            launch_url=f"https://app.zoom.us/wc/join/{digits}",
            meeting_id=digits,
            numeric_id=digits,
            passcode=passcode,
            source="bare",
        )
    if platform == "teams" and _TEAMS_ID.fullmatch(digits):
        return Found(
            platform="teams",
            host="teams.microsoft.com",
            launch_url=f"https://teams.microsoft.com/meet/{digits}",
            meeting_id=digits,
            passcode=passcode,
            source="bare",
        )
    if platform == "goto" and re.fullmatch(r"\d{9}", digits):
        return Found(
            platform="goto",
            host="meet.goto.com",
            launch_url=f"https://meet.goto.com/{digits}",
            meeting_id=digits,
            passcode=passcode,
            source="bare",
        )
    return None


def mode_label(platform: str, mode: str) -> str:
    if mode == "desktop" and platform == "zoom":
        return "Zoom app"
    if mode == "desktop" and platform == "teams":
        return "Teams app"
    if mode == "webapp":
        return "Web app"
    if mode == "browser":
        return "Browser"
    return ""


def allowed_modes(platform: str) -> tuple[str, ...]:
    if platform in DESKTOP_PLATFORMS:
        return ("desktop", "browser", "webapp")
    return ("browser", "webapp")


def parse_settings(tokens: list[str], bare: Optional[str]) -> dict[str, str]:
    """Validate enum tokens. Unknown or injection-shaped values stay at the default."""
    settings = dict(DEFAULT_MODES)
    for token in tokens:
        if not isinstance(token, str) or token.count("=") != 1:
            continue
        key, value = token.split("=", 1)
        if key not in DEFAULT_MODES or key == "bare":
            continue
        if value in allowed_modes(key):
            settings[key] = value
    if bare in {"ask", "zoom", "teams", "goto"}:
        settings["bare"] = bare
    return settings
