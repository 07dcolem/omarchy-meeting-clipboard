"""Build and start meeting commands. Arguments are a fixed argv list."""

from __future__ import annotations

import os
import stat
import subprocess
from dataclasses import dataclass
from typing import Callable, Optional

from meetclip.platforms import (
    BROWSER_BIN,
    FLATPAK_BIN,
    TEAMS_BINS,
    TEAMS_FLATPAK,
    WEBAPP_BIN,
    ZOOM_BINS,
    ZOOM_FLATPAK,
    Found,
    command_exposes_secret,
)
from meetclip.reader import gui_env, run_bounded

FLATPAK_TIMEOUT = 5

SYSTEM_BINS = frozenset(
    TEAMS_BINS
    + ZOOM_BINS
    + (
        FLATPAK_BIN,
        BROWSER_BIN,
        WEBAPP_BIN,
        "/usr/bin/python3",
        "/usr/bin/wl-paste",
        "/usr/bin/wl-copy",
        "/usr/bin/timeout",
        "/usr/bin/notify-send",
    )
)


def root_owned_executable(path: str) -> bool:
    """True for a fixed system binary, following one root-owned link under /usr or /opt."""
    if path not in SYSTEM_BINS:
        return False
    try:
        metadata = os.lstat(path)
    except OSError:
        return False
    if metadata.st_uid != 0:
        return False
    if stat.S_ISLNK(metadata.st_mode):
        try:
            target = os.readlink(path)
        except OSError:
            return False
        if not target.startswith("/"):
            target = os.path.join(os.path.dirname(path), target)
        parts = target.split("/")
        if ".." in parts or not target.startswith(("/usr/", "/opt/")):
            return False
        try:
            target_meta = os.lstat(target)
        except OSError:
            return False
        if (
            not stat.S_ISREG(target_meta.st_mode)
            or target_meta.st_uid != 0
            or target_meta.st_mode & 0o022
            or not target_meta.st_mode & stat.S_IXUSR
        ):
            return False
        return True
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o022:
        return False
    return bool(metadata.st_mode & stat.S_IXUSR)


def _first(paths: tuple[str, ...], executable: Callable[[str], bool]) -> Optional[str]:
    for path in paths:
        if executable(path):
            return path
    return None


def flatpak_installed(
    app_id: str,
    executable: Callable[[str], bool] = root_owned_executable,
) -> bool:
    if app_id not in {TEAMS_FLATPAK, ZOOM_FLATPAK} or not executable(FLATPAK_BIN):
        return False
    status, _data = run_bounded(
        [FLATPAK_BIN, "info", "--", app_id],
        FLATPAK_TIMEOUT,
        65536,
        gui_env(),
    )
    return status == "complete"


@dataclass
class Plan:
    argv: Optional[list[str]]
    fallback: str = ""
    personal: bool = False
    notice: str = ""


def desktop_ready(
    platform: str,
    executable: Callable[[str], bool] = root_owned_executable,
    flatpak_ready: Optional[Callable[[str], bool]] = None,
) -> bool:
    ready = flatpak_installed if flatpak_ready is None else flatpak_ready
    if platform == "teams":
        return _first(TEAMS_BINS, executable) is not None or ready(TEAMS_FLATPAK)
    if platform == "zoom":
        return _first(ZOOM_BINS, executable) is not None or ready(ZOOM_FLATPAK)
    return False


def _browser_url(item: Found) -> str:
    if item.platform == "zoom" and item.numeric_id:
        return f"https://app.zoom.us/wc/join/{item.numeric_id}"
    return item.launch_url


def _desktop_argv(
    item: Found,
    executable: Callable[[str], bool],
    flatpak_ready: Callable[[str], bool],
) -> Optional[list[str]]:
    if item.platform == "teams":
        binary = _first(TEAMS_BINS, executable)
        if binary:
            return [binary, "--app.url", item.launch_url]
        if flatpak_ready(TEAMS_FLATPAK):
            return [FLATPAK_BIN, "run", "--", TEAMS_FLATPAK, "--app.url", item.launch_url]
        return None
    if item.platform == "zoom" and item.numeric_id:
        flag = f"--url=zoommtg://zoom.us/join?action=join&confno={item.numeric_id}"
        binary = _first(ZOOM_BINS, executable)
        if binary:
            return [binary, flag]
        if flatpak_ready(ZOOM_FLATPAK):
            return [FLATPAK_BIN, "run", "--", ZOOM_FLATPAK, flag]
    return None


def build_argv(
    item: Found,
    *,
    executable: Callable[[str], bool] = root_owned_executable,
    flatpak_ready: Optional[Callable[[str], bool]] = None,
) -> Plan:
    ready = flatpak_installed if flatpak_ready is None else flatpak_ready
    if item.needs_choice or not item.launch_url or item.source == "bare-unfit":
        return Plan(None, notice="fit" if item.source == "bare-unfit" else "failed")
    mode = getattr(item, "_mode", "browser")
    personal = bool(item.personal or (item.platform == "zoom" and not item.numeric_id))
    fallback = ""
    argv: Optional[list[str]] = None
    if personal:
        mode = "browser"
    elif mode == "desktop":
        argv = _desktop_argv(item, executable, ready)
        if argv is None:
            mode = "browser"
            fallback = item.platform if item.platform in {"zoom", "teams"} else ""
    if argv is None:
        binary = BROWSER_BIN if mode != "webapp" else WEBAPP_BIN
        if mode == "webapp" and not executable(WEBAPP_BIN):
            return Plan(None, notice="launch-failed")
        if mode != "webapp" and not executable(BROWSER_BIN):
            return Plan(None, notice="launch-failed")
        argv = [binary, _browser_url(item)]
    if command_exposes_secret(argv):
        return Plan(None, notice="launch-failed")
    notice = ""
    if fallback == "zoom":
        notice = "zoom-missing"
    elif fallback == "teams":
        notice = "teams-missing"
    elif personal:
        notice = "zoom-personal"
    return Plan(argv, fallback=fallback, personal=personal, notice=notice)


def spawn_detached(argv: list[str]) -> bool:
    try:
        subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=gui_env(),
        )
    except OSError:
        return False
    return True
