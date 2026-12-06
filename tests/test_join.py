"""Scan and join stay free of meeting secrets. Join refuses a stale digest."""

import json
import subprocess
import sys
import unittest
from pathlib import Path

from meetclip.scan import digest_matches, resolve_index, scan_files, settings_from

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures" / "outlook-angle" / "plain.txt"
HELPER = ROOT / "meeting_clipboard.py"


def cli(args, stdin: str = ""):
    return subprocess.run(
        [sys.executable, "-I", "-S", str(HELPER), *args, "--no-notify"],
        input=stdin.encode(),
        capture_output=True,
        cwd=str(ROOT),
        timeout=20,
        check=False,
    )


class JoinTests(unittest.TestCase):
    def test_scan_json_has_no_meeting_material(self):
        result = cli(["scan", "--file", str(FIX), "--bare", "ask"])
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        payload = json.loads(result.stdout.decode())
        shown = dict(payload)
        digest = shown.pop("digest")
        blob = json.dumps(shown)
        for secret in ("4128290799753", "Sd94S45U", "https://", "meetup-join", "89522aa1"):
            self.assertNotIn(secret, blob)
        self.assertEqual(len(digest), 64)
        self.assertEqual(payload["candidates"][0]["platform"], "teams")
        self.assertEqual(payload["candidates"][0]["host"], "teams.microsoft.com")
        self.assertNotIn("launch_url", blob)
        self.assertNotIn("passcode", blob)

    def test_join_refuses_a_different_digest(self):
        scanned = json.loads(cli(["scan", "--file", str(FIX)]).stdout.decode())
        wrong = "0" * 64
        if wrong == scanned["digest"]:
            wrong = "1" * 64
        result = cli(["join", "--index", "0", "--file", str(FIX), "--dry-run"], wrong)
        payload = json.loads(result.stdout.decode())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["error"], "changed")
        self.assertIn("click again", payload["notice"])
        self.assertNotIn("https://", result.stdout.decode())
        self.assertNotIn("Sd94S45U", result.stdout.decode())
        self.assertFalse(digest_matches(wrong, scanned["digest"]))
        self.assertTrue(digest_matches(scanned["digest"], scanned["digest"]))

    def test_dry_run_keeps_the_passcode_off_argv(self):
        scanned = json.loads(cli(["scan", "--file", str(FIX)]).stdout.decode())
        result = cli(
            ["join", "--index", "0", "--file", str(FIX), "--dry-run", "--mode", "teams=desktop"],
            scanned["digest"],
        )
        payload = json.loads(result.stdout.decode())
        blob = result.stdout.decode()
        self.assertNotIn("Sd94S45U", blob)
        self.assertNotIn("pwd=", blob)
        self.assertNotIn("?p=", blob)
        self.assertNotIn("&p=", blob)
        if payload.get("ok"):
            argv = payload["argv"]
            self.assertTrue(argv[0].startswith("/"))
            self.assertNotIn("sh", argv[0])
            self.assertTrue(payload["copied"])
            self.assertNotIn("Sd94S45U", " ".join(argv))
        else:
            self.assertEqual(payload["error"], "launch-failed")

    def test_choice_platform_is_the_setting(self):
        path = ROOT / "tests" / "fixtures" / "zoom-id" / "plain.txt"

        def ready(path_text: str) -> bool:
            return path_text.endswith(("omarchy-launch-browser", "omarchy-launch-webapp", "/zoom"))

        ask = scan_files(str(path), settings_from(["zoom=/bin/sh"], "ask"), executable=ready, flatpak_ready=lambda _app: False)
        self.assertTrue(ask.items[0].needs_choice)
        item, problem = resolve_index(ask, 0, "zoom", settings_from([], "ask"))
        self.assertEqual(problem, "")
        self.assertIsNotNone(item)
        self.assertEqual(item.platform, "zoom")
        self.assertTrue(item.launch_url.endswith("/85739293562"))
        bad, problem = resolve_index(ask, 0, "/bin/sh", settings_from([], "ask"))
        self.assertIsNone(bad)
        self.assertEqual(problem, "failed")
        picked = scan_files(str(path), settings_from([], "zoom"), executable=ready, flatpak_ready=lambda _app: False)
        self.assertEqual(picked.items[0].platform, "zoom")
        self.assertEqual(len(picked.public["candidates"]), 1)
        self.assertEqual(picked.public["candidates"][0]["name"], "Zoom")


if __name__ == "__main__":
    unittest.main()
