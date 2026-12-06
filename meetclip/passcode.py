"""Copy a passcode with wl-copy --sensitive and clear it 30 seconds later.

The secret is written to stdin. It is never a process argument. The clear
runs only when a fresh read still matches those bytes.
"""

from __future__ import annotations

import subprocess
from typing import Callable, Optional

from meetclip.notices import HOLD_SECONDS
from meetclip.platforms import PASSCODE_COPY_MAX
from meetclip.reader import cleared_env

COPY_ARGV = ["/usr/bin/wl-copy", "--sensitive", "--trim-newline"]

# Runs outside the plugin directory. The secret arrives on stdin.
# --sensitive offers the password-manager hint, which Omarchy's clipboard
# panel skips. The clear runs only when a fresh read still matches.
CLEAR_SCRIPT = r"""
import os
import signal
import subprocess
import sys

MAX = 128
WL_PASTE = "/usr/bin/wl-paste"
WL_COPY = "/usr/bin/wl-copy"
TIMEOUT = "/usr/bin/timeout"


def escalate(proc):
    # timeout leads its own group. SIGKILL of that pid leaves wl-paste's child.
    try:
        if proc.pid > 1 and os.getpgid(proc.pid) == proc.pid and proc.pid != os.getpgrp():
            os.killpg(proc.pid, signal.SIGKILL)
            return
    except OSError:
        pass
    try:
        proc.kill()
    except OSError:
        pass


def bounded(argv, cap):
    try:
        proc = subprocess.Popen(
            [TIMEOUT, "-k", "1", "3", *argv],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return None
    buf = b""
    try:
        assert proc.stdout is not None
        while len(buf) <= cap:
            chunk = proc.stdout.read(cap + 1 - len(buf))
            if not chunk:
                break
            buf += chunk
        if len(buf) > cap:
            escalate(proc)
            proc.wait(timeout=2)
            return None
        proc.wait(timeout=5)
    except Exception:
        escalate(proc)
        return None
    finally:
        if proc.stdout is not None:
            proc.stdout.close()
    return buf


secret = sys.stdin.buffer.read(MAX + 1)
if not secret or len(secret) > MAX or any(item in secret for item in b"\r\n\x00"):
    raise SystemExit(0)
wait = 30
if len(sys.argv) > 1 and sys.argv[1].isdigit() and 1 <= int(sys.argv[1]) <= 120:
    wait = int(sys.argv[1])
import time
time.sleep(wait)
current = bounded([WL_PASTE, "--no-newline", "--type", "text/plain"], MAX)
if current == secret:
    try:
        subprocess.run(
            [TIMEOUT, "-k", "1", "3", WL_COPY, "--clear"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass
"""


def clipboard_secret(value: str) -> Optional[bytes]:
    if not value or any(char in value for char in ("\r", "\n", "\x00", " ", "\t")):
        return None
    try:
        raw = value.encode("utf-8")
    except UnicodeEncodeError:
        return None
    if not raw or len(raw) > PASSCODE_COPY_MAX:
        return None
    return raw


def same_secret(current: Optional[bytes], secret: bytes) -> bool:
    return bool(secret) and current == secret


def passcode_copy_argv() -> list[str]:
    return list(COPY_ARGV)


def copy_passcode(secret: bytes, spawn: Optional[Callable[..., bool]] = None) -> bool:
    """Place secret on the clipboard. The process arguments do not contain it."""
    if not secret or len(secret) > PASSCODE_COPY_MAX:
        return False
    argv = passcode_copy_argv()
    if any(secret in part.encode("utf-8", "ignore") for part in argv):
        return False
    if spawn is not None:
        return spawn(argv, secret, cleared_env())
    try:
        proc = subprocess.Popen(
            argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=cleared_env(),
        )
    except OSError:
        return False
    try:
        assert proc.stdin is not None
        proc.stdin.write(secret)
        proc.stdin.close()
        code = proc.wait(timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        try:
            proc.kill()
        except OSError:
            pass
        return False
    return code == 0


def arm_clear(secret: bytes) -> bool:
    """Wait, then clear the clipboard if it still holds secret.

    The waiter is its own session. The join helper's deadline does not stop
    the 30 second compare, which is the reviewed clear.
    """
    try:
        proc = subprocess.Popen(
            ["/usr/bin/python3", "-I", "-S", "-c", CLEAR_SCRIPT, str(HOLD_SECONDS)],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            env=cleared_env(),
        )
    except OSError:
        return False
    try:
        assert proc.stdin is not None
        proc.stdin.write(secret)
        proc.stdin.close()
        code = proc.wait(timeout=0.5)
    except subprocess.TimeoutExpired:
        return True
    except OSError:
        code = 1
    if code != 0:
        try:
            proc.kill()
        except OSError:
            pass
    return False


def clear_now() -> None:
    from meetclip.launch import root_owned_executable

    if not root_owned_executable("/usr/bin/wl-copy") or not root_owned_executable("/usr/bin/timeout"):
        return
    run_clear = __import__("meetclip.reader", fromlist=["run_bounded"]).run_bounded
    run_clear(
        ["/usr/bin/timeout", "-k", "1", "3", "/usr/bin/wl-copy", "--clear"],
        3,
        64,
        cleared_env(),
        wrap_timeout=False,
    )


def offer_passcode(secret: bytes, spawn: Optional[Callable[..., bool]] = None) -> bool:
    if not copy_passcode(secret, spawn=spawn):
        return False
    if spawn is not None:
        return True
    if not arm_clear(secret):
        clear_now()
        return False
    return True
