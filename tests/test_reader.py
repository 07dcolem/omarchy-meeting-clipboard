"""Bounded reads against fake wl-paste programs. The real clipboard is never opened."""

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from meetclip.reader import PLAIN_MAX, HTML_MAX, cleared_env, read_paste, run_bounded
from meetclip.scan import scan_clipboard, scan_files, settings_from

ROOT = Path(__file__).resolve().parents[1]


def script(folder: Path, name: str, body: str) -> str:
    path = folder / name
    path.write_text(body, encoding="utf-8")
    path.chmod(0o700)
    return str(path)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def running(pid: int) -> bool:
    """True when pid is still executing. A reaped or zombie process is not."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_bytes()
    except OSError:
        return False
    end = stat.rfind(b")")
    if end < 0 or end + 2 >= len(stat):
        return True
    return stat[end + 2 : end + 3] not in b"ZX"


class ReaderTests(unittest.TestCase):
    def test_timeout_reaps_a_child_that_ignores_term(self):
        with tempfile.TemporaryDirectory() as folder:
            pidfile = str(Path(folder) / "child.pid")
            fake = script(
                Path(folder),
                "wl-paste",
                "#!/bin/sh\n"
                "python3 -c 'import os,signal,sys,time\n"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                "open(sys.argv[1], \"w\").write(str(os.getpid()))\n"
                "time.sleep(120)' "
                + "'"
                + pidfile
                + "' &\nwait\n",
            )
            started = time.monotonic()
            body = read_paste(["--no-newline"], 1024, paste_bin=fake, timeout_s=1)
            elapsed = time.monotonic() - started
            self.assertEqual(body.status, "timed-out")
            self.assertLess(elapsed, 6)
            self.assertTrue(Path(pidfile).is_file())
            child = int(Path(pidfile).read_text())
            deadline = time.monotonic() + 2
            while alive(child) and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertFalse(alive(child))

    def test_sigkill_of_the_helper_still_reaps_the_child(self):
        with tempfile.TemporaryDirectory() as folder:
            pidfile = str(Path(folder) / "child.pid")
            fake = script(
                Path(folder),
                "wl-paste",
                "#!/bin/sh\n"
                "python3 -c 'import os,signal,sys,time\n"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                "open(sys.argv[1], \"w\").write(str(os.getpid()))\n"
                "time.sleep(120)' "
                + "'"
                + pidfile
                + "' &\nwait\n",
            )
            code = (
                "import sys\n"
                f"sys.path.insert(0, {str(ROOT)!r})\n"
                "from meetclip.reader import read_paste\n"
                f"read_paste(['--no-newline'], 1024, paste_bin={fake!r}, timeout_s=3)\n"
            )
            proc = subprocess.Popen([sys.executable, "-I", "-S", "-c", code])
            deadline = time.monotonic() + 2
            child = 0
            while time.monotonic() < deadline:
                if Path(pidfile).is_file() and Path(pidfile).read_text().strip().isdigit():
                    child = int(Path(pidfile).read_text())
                    break
                time.sleep(0.05)
            self.assertGreater(child, 0)
            os.kill(proc.pid, signal.SIGKILL)
            proc.wait(timeout=2)
            end = time.monotonic() + 6
            while alive(child) and time.monotonic() < end:
                time.sleep(0.1)
            self.assertFalse(alive(child))
            self.assertFalse(alive(proc.pid))

    def test_escalation_reaps_a_child_that_ignores_term(self):
        """A child forked into the leader's group dies when the helper escalates.

        The child is created after the stop snapshot, ignores SIGTERM, and would
        survive SIGKILL of the leader pid alone.
        """
        with tempfile.TemporaryDirectory() as folder:
            pidfile = str(Path(folder) / "child.pid")
            fake = script(
                Path(folder),
                "wl-paste",
                "#!/usr/bin/python3\n"
                "import os, signal, sys, time\n"
                "os.setpgid(0, 0)\n"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                "sys.stdout.buffer.write(b'x' * 5000)\n"
                "sys.stdout.flush()\n"
                "time.sleep(0.4)\n"
                "pid = os.fork()\n"
                "if pid == 0:\n"
                "    signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                "    time.sleep(120)\n"
                "    os._exit(0)\n"
                f"open({pidfile!r}, 'w').write(str(pid))\n"
                "time.sleep(120)\n",
            )
            child = 0
            try:
                started = time.monotonic()
                status, data = run_bounded([fake], 5, 100, cleared_env(), wrap_timeout=False)
                self.assertEqual(status, "oversized")
                self.assertEqual(data, b"")
                self.assertLess(time.monotonic() - started, 8)
                self.assertTrue(Path(pidfile).is_file())
                child = int(Path(pidfile).read_text())
                self.assertGreater(child, 1)
                deadline = time.monotonic() + 2
                while running(child) and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertFalse(running(child))
            finally:
                if child and running(child):
                    try:
                        os.kill(child, signal.SIGKILL)
                    except OSError:
                        pass

    def test_clear_oversize_reaps_a_child_that_ignores_term(self):
        from meetclip.passcode import CLEAR_SCRIPT

        head, _rest = CLEAR_SCRIPT.split("\nsecret = ", 1)
        namespace: dict[str, object] = {}
        exec(head, namespace)
        bounded = namespace["bounded"]
        assert callable(bounded)
        with tempfile.TemporaryDirectory() as folder:
            pidfile = str(Path(folder) / "child.pid")
            fake = script(
                Path(folder),
                "wl-paste",
                "#!/bin/sh\n"
                "python3 -c 'import os,signal,sys,time\n"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                "open(sys.argv[1], \"w\").write(str(os.getpid()))\n"
                "time.sleep(120)' "
                + "'"
                + pidfile
                + "' &\n"
                "i=0\n"
                f'while [ ! -s "{pidfile}" ]; do\n'
                "  i=$((i+1))\n"
                '  if [ "$i" -gt 300 ]; then exit 1; fi\n'
                "  sleep 0.01\n"
                "done\n"
                "python3 -c 'import sys; sys.stdout.buffer.write(b\"x\"*400)'\n"
                "wait\n",
            )
            child = 0
            try:
                self.assertIsNone(bounded([fake, pidfile], 128))
                self.assertTrue(Path(pidfile).is_file())
                child = int(Path(pidfile).read_text())
                deadline = time.monotonic() + 2
                while running(child) and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertFalse(running(child))
            finally:
                if child and running(child):
                    try:
                        os.kill(child, signal.SIGKILL)
                    except OSError:
                        pass

    def test_parent_is_timeout_and_env_is_cleared(self):
        with tempfile.TemporaryDirectory() as folder:
            out = str(Path(folder) / "env.txt")
            fake = script(
                Path(folder),
                "wl-paste",
                "#!/bin/sh\n"
                f"cat /proc/$PPID/comm > {out}.parent\n"
                f"env > {out}\n"
                "printf 'hello'\n",
            )
            previous = {key: os.environ.get(key) for key in ("WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "HOME")}
            os.environ["WAYLAND_DISPLAY"] = "mc-test-display"
            os.environ["XDG_RUNTIME_DIR"] = "/tmp/mc-xdg"
            os.environ["MC_CANARY"] = "nope"
            os.environ["HOME"] = "/tmp/should-drop"
            try:
                body = read_paste(["--no-newline"], 1024, paste_bin=fake, timeout_s=3)
                sample = dict(cleared_env())
            finally:
                os.environ.pop("MC_CANARY", None)
                for key, value in previous.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value
            self.assertEqual(body.status, "complete")
            self.assertEqual(body.text, "hello")
            parent = Path(out + ".parent").read_text().strip()
            self.assertEqual(parent, "timeout")
            env = {}
            for line in Path(out).read_text().splitlines():
                if "=" in line:
                    key, value = line.split("=", 1)
                    env[key] = value
            self.assertEqual(env.get("WAYLAND_DISPLAY"), "mc-test-display")
            self.assertEqual(env.get("XDG_RUNTIME_DIR"), "/tmp/mc-xdg")
            self.assertEqual(env.get("PATH"), "/usr/bin:/bin")
            self.assertNotIn("MC_CANARY", env)
            self.assertNotIn("HOME", env)
            self.assertEqual(sample.get("WAYLAND_DISPLAY"), "mc-test-display")
            self.assertEqual(sample.get("XDG_RUNTIME_DIR"), "/tmp/mc-xdg")
            self.assertNotIn("MC_CANARY", sample)

    def test_trickle_oversized_and_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            trickle = script(
                Path(folder),
                "trickle",
                "#!/bin/sh\nprintf a\nsleep 0.2\nprintf b\nsleep 0.2\nprintf c\n",
            )
            body = read_paste(["--no-newline"], 10, paste_bin=trickle, timeout_s=3)
            self.assertEqual(body.status, "complete")
            self.assertEqual(body.text, "abc")
            huge = script(
                Path(folder),
                "huge",
                "#!/bin/sh\npython3 -c 'import sys; sys.stdout.buffer.write(b\"x\"*5000)'\n",
            )
            over = read_paste(["--no-newline"], 100, paste_bin=huge, timeout_s=3)
            self.assertEqual(over.status, "oversized")
            self.assertEqual(over.text, "")
            bad = script(
                Path(folder),
                "bad",
                "#!/bin/sh\nprintf 'https://zoom.us/j/81234567890'\nexit 2\n",
            )
            failed = read_paste(["--no-newline"], 1000, paste_bin=bad, timeout_s=3)
            self.assertEqual(failed.status, "failed")
            self.assertEqual(failed.text, "")

    def test_sensitive_hint_skips_the_body(self):
        with tempfile.TemporaryDirectory() as folder:
            leak = str(Path(folder) / "leak")
            fake = script(
                Path(folder),
                "wl-paste",
                "#!/bin/sh\n"
                'if [ "$1" = "--list-types" ]; then\n'
                "  printf '%s\\n' text/plain x-kde-passwordManagerHint\n"
                "  exit 0\n"
                "fi\n"
                f"printf leaked > {leak}\n"
                "printf 'https://zoom.us/j/81234567890'\n",
            )
            found = scan_clipboard(settings_from([], "ask"), paste_bin=fake, timeout_s=3)
            self.assertEqual(found.public["error"], "sensitive")
            self.assertEqual(found.public["candidates"], [])
            self.assertFalse(Path(leak).exists())

    def test_html_is_read_only_when_plain_has_no_meeting(self):
        with tempfile.TemporaryDirectory() as folder:
            log = str(Path(folder) / "log")
            label = script(
                Path(folder),
                "label",
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$*\" >> {log}\n"
                'if [ "$1" = "--list-types" ]; then\n'
                "  printf '%s\\n' text/plain text/html\n"
                "  exit 0\n"
                "fi\n"
                'if [ "$3" = "text/html" ]; then\n'
                "  printf '%s' '<a href=\"https://teams.microsoft.com/meet/111122223333?p=TestPass1\">Join</a>'\n"
                "  exit 0\n"
                "fi\n"
                "printf '%s' 'Join the meeting now'\n",
            )
            found = scan_clipboard(settings_from([], "ask"), paste_bin=label, timeout_s=3, executable=lambda _path: False, flatpak_ready=lambda _app: False)
            self.assertTrue(found.used_html)
            self.assertEqual(found.items[0].platform, "teams")
            calls = Path(log).read_text()
            self.assertIn("text/html", calls)
            linked = script(
                Path(folder),
                "linked",
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$*\" >> {log}.2\n"
                'if [ "$1" = "--list-types" ]; then\n'
                "  printf '%s\\n' text/plain text/html\n"
                "  exit 0\n"
                "fi\n"
                'if [ "$3" = "text/html" ]; then\n'
                "  printf '%s' '<a href=\"https://teams.microsoft.com/meet/111122223333\">x</a>'\n"
                "  exit 0\n"
                "fi\n"
                "printf '%s' 'https://zoom.us/j/81234567890'\n",
            )
            zoom = scan_clipboard(settings_from([], "ask"), paste_bin=linked, timeout_s=3, executable=lambda _path: True, flatpak_ready=lambda _app: False)
            self.assertFalse(zoom.used_html)
            self.assertEqual([item.platform for item in zoom.items], ["zoom"])
            self.assertNotIn("text/html", Path(log + ".2").read_text())

    def test_non_text_offers_are_not_read(self):
        for mime in ("image/png", "text/uri-list", "chromium/x-source-url"):
            with tempfile.TemporaryDirectory() as folder:
                log = Path(folder) / "log"
                fake = script(
                    Path(folder),
                    "wl-paste",
                    "#!/bin/sh\n"
                    f"printf '%s\\n' \"$*\" >> {log}\n"
                    'if [ "$1" = "--list-types" ]; then\n'
                    f"  printf '%s\\n' '{mime}'\n"
                    "  exit 0\n"
                    "fi\n"
                    "printf 'https://zoom.us/j/81234567890'\n",
                )
                found = scan_clipboard(
                    settings_from([], "ask"),
                    paste_bin=fake,
                    timeout_s=3,
                    executable=lambda _path: False,
                    flatpak_ready=lambda _app: False,
                )
                lines = log.read_text(encoding="utf-8").splitlines()
                self.assertTrue(lines, mime)
                self.assertTrue(all("--list-types" in line for line in lines), (mime, lines))
                self.assertNotIn("--type", "\n".join(lines))
                self.assertEqual(found.public["candidates"], [])
                self.assertEqual(found.public["error"], "not-found")

    def test_empty_text_plain_is_not_reread_untyped(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "log"
            fake = script(
                Path(folder),
                "wl-paste",
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$*\" >> {log}\n"
                'if [ "$1" = "--list-types" ]; then\n'
                "  printf '%s\\n' text/plain UTF8_STRING\n"
                "  exit 0\n"
                "fi\n"
                "exit 0\n",
            )
            found = scan_clipboard(
                settings_from([], "ask"),
                paste_bin=fake,
                timeout_s=3,
                executable=lambda _path: False,
                flatpak_ready=lambda _app: False,
            )
            lines = log.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines, ["--list-types", "--no-newline --type text/plain"])
            self.assertEqual(found.public["error"], "not-found")

    def test_secondary_text_type_is_read_exactly(self):
        samples = (
            "text/plain;charset=utf-8",
            "UTF8_STRING",
            "TEXT",
            "STRING",
        )
        for mime in samples:
            with tempfile.TemporaryDirectory() as folder:
                log = Path(folder) / "log"
                fake = script(
                    Path(folder),
                    "wl-paste",
                    "#!/bin/sh\n"
                    f"printf '%s\\n' \"$*\" >> {log}\n"
                    'if [ "$1" = "--list-types" ]; then\n'
                    f"  printf '%s\\n' '{mime}'\n"
                    "  exit 0\n"
                    "fi\n"
                    "printf 'https://zoom.us/j/81234567890'\n",
                )
                found = scan_clipboard(
                    settings_from([], "ask"),
                    paste_bin=fake,
                    timeout_s=3,
                    executable=lambda _path: True,
                    flatpak_ready=lambda _app: False,
                )
                lines = log.read_text(encoding="utf-8").splitlines()
                self.assertEqual(lines[0], "--list-types", mime)
                self.assertEqual(lines[1], f"--no-newline --type {mime}", mime)
                self.assertEqual(len(lines), 2, mime)
                self.assertEqual([item.platform for item in found.items], ["zoom"])

    def test_file_caps_reject_instead_of_parsing_a_prefix(self):
        with tempfile.TemporaryDirectory() as folder:
            plain = Path(folder) / "plain.txt"
            plain.write_bytes(b"https://zoom.us/j/81234567890\n" + b"A" * (PLAIN_MAX + 1))
            found = scan_files(str(plain), settings_from([], "ask"))
            self.assertEqual(found.public["error"], "too-large")
            self.assertEqual(found.public["candidates"], [])
            short = Path(folder) / "short.txt"
            short.write_text("Join the meeting now\n", encoding="utf-8")
            html = Path(folder) / "page.html"
            html.write_bytes(b'<a href="https://zoom.us/j/81234567890">Join</a>' + b"B" * (HTML_MAX + 1))
            html_found = scan_files(str(short), settings_from([], "ask"), html_path=str(html))
            self.assertEqual(html_found.public["error"], "too-large")
            self.assertEqual(html_found.public["candidates"], [])
            nul = Path(folder) / "nul.txt"
            nul.write_bytes(b"https://zoom.us/j/81234567890\x00")
            bad = scan_files(str(nul), settings_from([], "ask"))
            self.assertEqual(bad.public["error"], "unavailable")
            self.assertEqual(bad.public["candidates"], [])
            raw = Path(folder) / "raw.txt"
            raw.write_bytes(b"https://zoom.us/\xff\xfe")
            utf = scan_files(str(raw), settings_from([], "ask"))
            self.assertEqual(utf.public["error"], "unavailable")
            self.assertEqual(utf.public["candidates"], [])


if __name__ == "__main__":
    unittest.main()
