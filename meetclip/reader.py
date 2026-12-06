"""Bounded clipboard reads.

Every wl-paste is started under /usr/bin/timeout -k 1, which gives the
transfer child its own lifetime. The helper also stops that process on its
own deadline. Production always uses the absolute wl-paste path. Tests pass
a different absolute path into these functions. The command line does not.
"""

from __future__ import annotations

import os
import select
import signal
import subprocess
import time
from dataclasses import dataclass, field
from typing import Optional

PLAIN_MAX = 64 * 1024
HTML_MAX = 256 * 1024
LIST_MAX = 16 * 1024
STDERR_MAX = 4 * 1024
PASTE_BIN = "/usr/bin/wl-paste"
TIMEOUT_BIN = "/usr/bin/timeout"
DEFAULT_TIMEOUT = 3

_OWNED: list[int] = []
_STOP = False

_KEEP_GUI = (
    "HOME",
    "USER",
    "LOGNAME",
    "LANG",
    "LC_ALL",
    "LC_MESSAGES",
    "DISPLAY",
    "WAYLAND_DISPLAY",
    "XDG_RUNTIME_DIR",
    "XDG_SESSION_TYPE",
    "XDG_CURRENT_DESKTOP",
    "DBUS_SESSION_BUS_ADDRESS",
    "XDG_DATA_DIRS",
    "XDG_CONFIG_DIRS",
)


def request_stop() -> None:
    global _STOP
    _STOP = True


def stopping() -> bool:
    return _STOP


def install_stop_handlers() -> None:
    signal.signal(signal.SIGTERM, _on_stop)
    signal.signal(signal.SIGINT, _on_stop)


def _on_stop(signum: int, _frame: object) -> None:
    # Record the cancel only. Waiting on a child here is not signal-safe.
    request_stop()


def _env_value(key: str) -> str:
    value = os.environ.get(key, "")
    if not value or any(char in value for char in ("\n", "\r", "\x00")):
        return ""
    return value


def cleared_env() -> dict[str, str]:
    """Environment for wl-paste and wl-copy. Only the Wayland socket stays."""
    env = {"PATH": "/usr/bin:/bin"}
    for key in ("WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"):
        value = _env_value(key)
        if value:
            env[key] = value
    return env


def gui_env() -> dict[str, str]:
    """Environment for a meeting app or a notification. PATH is fixed."""
    env = {"PATH": "/usr/bin:/bin"}
    for key in _KEEP_GUI:
        value = _env_value(key)
        if value:
            env[key] = value
    return env


def _command_pids(proc: subprocess.Popen[bytes]) -> list[int]:
    """Pids of the timeout command. They sit in their own process group."""
    path = f"/proc/{proc.pid}/task/{proc.pid}/children"
    try:
        with open(path, "r", encoding="ascii") as handle:
            text = handle.read()
    except OSError:
        return []
    pids: list[int] = []
    for piece in text.split():
        if piece.isdigit():
            pids.append(int(piece))
    return pids


def _signal_group(pid: int, sig: int) -> None:
    """Signal a command group. Never the helper's own group."""
    try:
        group = os.getpgid(pid)
    except OSError:
        return
    if group <= 1 or group == os.getpgrp():
        return
    try:
        os.killpg(group, sig)
    except OSError:
        return


def _kill_leader_group(proc: subprocess.Popen[bytes]) -> None:
    """SIGKILL the group when this pid leads it. A single kill leaves children.

    coreutils timeout calls setpgid(0, 0), so wl-paste and its cat stay in
    timeout's group. SIGKILL of the timeout pid alone does not signal them.
    """
    pid = proc.pid
    try:
        if pid > 1 and os.getpgid(pid) == pid and pid != os.getpgrp():
            os.killpg(pid, signal.SIGKILL)
            return
    except OSError:
        pass
    try:
        proc.kill()
    except OSError:
        pass


def _stop_proc(proc: subprocess.Popen[bytes]) -> None:
    # Recorded before the signal: a dying timeout drops out of /proc.
    children = _command_pids(proc)
    for pid in children:
        _signal_group(pid, signal.SIGTERM)
    if proc.poll() is None:
        try:
            proc.send_signal(signal.SIGTERM)
        except OSError:
            pass
        try:
            proc.wait(timeout=1.2)
        except subprocess.TimeoutExpired:
            for pid in children:
                _signal_group(pid, signal.SIGKILL)
            _kill_leader_group(proc)
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                return
    for pid in children:
        _signal_group(pid, signal.SIGKILL)


def run_bounded(
    argv: list[str],
    timeout_s: int,
    max_bytes: int,
    env: dict[str, str],
    *,
    stdin: Optional[bytes] = None,
    wrap_timeout: bool = True,
) -> tuple[str, bytes]:
    """Run argv. Return (status, stdout). Stdout over max_bytes is dropped.

    status is complete, empty, oversized, failed, timed-out, or spawn.
    timeout wraps the command so a forked child dies even if this process
    is killed first. Exit 124 from timeout, and exit 1 with an empty body,
    are timed-out and empty respectively.
    """
    if timeout_s < 1 or timeout_s > 30:
        return "failed", b""
    command = list(argv)
    if wrap_timeout:
        # KILL is the deadline signal. GNU timeout skips --kill-after when the
        # direct child has already exited, so a grandchild that ignores TERM
        # would survive. KILL cannot be caught, and timeout still delivers it
        # to the group if this process is killed first.
        command = [TIMEOUT_BIN, "-k", "1", "-s", "KILL", str(timeout_s), *command]
    try:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
    except OSError:
        return "spawn", b""
    assert proc.stdout is not None and proc.stderr is not None
    _OWNED.append(proc.pid)
    if stdin is not None and proc.stdin is not None:
        try:
            proc.stdin.write(stdin)
            proc.stdin.close()
        except OSError:
            _stop_proc(proc)
            _discard(proc)
            return "failed", b""
    stdout = bytearray()
    stderr = bytearray()
    streams = {
        proc.stdout.fileno(): stdout,
        proc.stderr.fileno(): stderr,
    }
    status = ""
    groups: list[int] = []
    deadline = time.monotonic() + timeout_s + 2

    def note_groups() -> None:
        for pid in _command_pids(proc):
            try:
                group = os.getpgid(pid)
            except OSError:
                continue
            if group > 1 and group != os.getpgrp() and group not in groups:
                groups.append(group)

    def reap_groups() -> None:
        note_groups()
        for group in groups:
            if group <= 1 or group == os.getpgrp():
                continue
            try:
                os.killpg(group, signal.SIGKILL)
            except OSError:
                pass

    try:
        while streams:
            note_groups()
            if stopping():
                status = "timed-out"
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                status = "timed-out"
                break
            try:
                readable, _, _ = select.select(list(streams), [], [], min(remaining, 0.2))
            except InterruptedError:
                continue
            if not readable:
                continue
            for descriptor in readable:
                buf = streams[descriptor]
                cap = max_bytes if buf is stdout else STDERR_MAX
                try:
                    chunk = os.read(descriptor, 65536)
                except OSError:
                    streams.pop(descriptor, None)
                    continue
                if not chunk:
                    streams.pop(descriptor, None)
                    continue
                if buf is stdout and len(buf) + len(chunk) > cap:
                    status = "oversized"
                    break
                if buf is stderr and len(buf) >= cap:
                    continue
                buf.extend(chunk)
            if status:
                break
        if status:
            _stop_proc(proc)
            reap_groups()
            return status, b""
        try:
            code = proc.wait(timeout=max(0.2, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            _stop_proc(proc)
            reap_groups()
            return "timed-out", b""
        # timeout dies with KILL (137 or -9) when that signal hits its own group.
        if code in {124, 137} or code < 0:
            reap_groups()
            return "timed-out", b""
        body = bytes(stdout)
        if len(body) > max_bytes:
            return "oversized", b""
        if code == 0:
            return ("empty", b"") if not body else ("complete", body)
        if code == 1 and not body:
            return "empty", b""
        return "failed", b""
    finally:
        try:
            _OWNED.remove(proc.pid)
        except ValueError:
            pass
        for pipe in (proc.stdout, proc.stderr):
            try:
                pipe.close()
            except OSError:
                pass


def _discard(proc: subprocess.Popen[bytes]) -> None:
    try:
        _OWNED.remove(proc.pid)
    except ValueError:
        pass


def _decode(data: bytes) -> tuple[str, str]:
    if b"\x00" in data:
        return "", "failed"
    try:
        return data.decode("utf-8"), ""
    except UnicodeDecodeError:
        return "", "failed"


@dataclass
class Offer:
    status: str
    types: list[str] = field(default_factory=list)


@dataclass
class Body:
    status: str
    data: bytes = b""
    text: str = ""


def _paste(
    paste_bin: str,
    args: list[str],
    cap: int,
    timeout_s: int,
) -> tuple[str, bytes]:
    return run_bounded([paste_bin, *args], timeout_s, cap, cleared_env())


def list_types(paste_bin: str = PASTE_BIN, timeout_s: int = DEFAULT_TIMEOUT) -> Offer:
    status, data = _paste(paste_bin, ["--list-types"], LIST_MAX, timeout_s)
    if status != "complete":
        return Offer(status if status != "spawn" else "failed")
    text, problem = _decode(data)
    if problem:
        return Offer("failed")
    types: list[str] = []
    for line in text.splitlines():
        item = line.strip()
        if item and len(item) <= 200:
            types.append(item)
    return Offer("complete", types)


def offer_has(types: list[str], mime: str) -> bool:
    want = mime.lower()
    for line in types:
        base = line.split(";", 1)[0].strip().lower()
        if base == want:
            return True
    return False


def is_sensitive(types: list[str]) -> bool:
    return offer_has(types, "x-kde-passwordManagerHint")


def read_paste(
    args: list[str],
    cap: int,
    paste_bin: str = PASTE_BIN,
    timeout_s: int = DEFAULT_TIMEOUT,
) -> Body:
    status, data = _paste(paste_bin, args, cap, timeout_s)
    if status != "complete":
        return Body("failed" if status == "spawn" else status)
    text, problem = _decode(data)
    if problem:
        return Body("failed")
    return Body("complete", data, text)


# Used only when text/plain itself is not offered. Each value is one wl-paste --type.
_TEXT_FALLBACKS = (
    "text/plain;charset=utf-8",
    "UTF8_STRING",
    "TEXT",
    "STRING",
)


def _matching_type(types: list[str], mime: str) -> str:
    """Offered spelling of mime, or empty. Parameters are part of the match."""
    want = mime.casefold()
    for line in types:
        item = line.strip()
        if item.casefold() == want:
            return item
    return ""


def read_plain(
    types: list[str],
    paste_bin: str = PASTE_BIN,
    timeout_s: int = DEFAULT_TIMEOUT,
) -> Body:
    """Read one offered text type. An empty text/plain is not read again untyped."""
    if _matching_type(types, "text/plain"):
        return read_paste(["--no-newline", "--type", "text/plain"], PLAIN_MAX, paste_bin, timeout_s)
    for mime in _TEXT_FALLBACKS:
        offered = _matching_type(types, mime)
        if offered:
            return read_paste(["--no-newline", "--type", offered], PLAIN_MAX, paste_bin, timeout_s)
    return Body("empty")


def read_html(
    paste_bin: str = PASTE_BIN,
    timeout_s: int = DEFAULT_TIMEOUT,
) -> Body:
    return read_paste(["--no-newline", "--type", "text/html"], HTML_MAX, paste_bin, timeout_s)
