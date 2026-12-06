#!/usr/bin/python3
"""Read a meeting from the clipboard and open it after the panel confirms.

    python3 -I -S meeting_clipboard.py scan --file tests/fixtures/outlook-angle.txt
    python3 -I -S meeting_clipboard.py join --index 0 --dry-run --file tests/fixtures/outlook-angle.txt

scan prints one JSON object. It has no meeting URL, id, or passcode.
join reads a content digest on stdin and refuses when the clipboard changed.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

# python3 -I does not put the script directory on sys.path. The package sits
# beside this file. Insert that directory only, never the process cwd.
_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from meetclip.launch import root_owned_executable, spawn_detached
from meetclip.notices import join_message, notice
from meetclip.passcode import clipboard_secret, offer_passcode
from meetclip.reader import gui_env, install_stop_handlers, run_bounded, stopping
from meetclip.scan import (
    analyze_text,
    digest_matches,
    plan_for,
    resolve_index,
    scan_clipboard,
    scan_files,
    settings_from,
)


def _emit(payload: dict[str, object]) -> None:
    sys.stdout.write(json.dumps(payload, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _notify(body: str) -> None:
    if not body or not root_owned_executable("/usr/bin/notify-send"):
        return
    run_bounded(
        ["/usr/bin/notify-send", "-a", "meeting-clipboard", "-u", "normal", "Meeting clipboard", body],
        2,
        1024,
        gui_env(),
    )


def _read_digest() -> str:
    try:
        raw = sys.stdin.buffer.read(80)
    except OSError:
        return ""
    if len(raw) > 80 or b"\x00" in raw:
        return ""
    text = raw.decode("utf-8", "strict").strip()
    if "\n" in text or len(text) != 64:
        return ""
    return text


def _do_scan(args: argparse.Namespace) -> int:
    settings = settings_from(args.mode or [], args.bare)
    if args.file:
        analysis = scan_files(args.file, settings, html_path=args.html_file or "")
    else:
        analysis = scan_clipboard(settings)
    _emit(analysis.public)
    if not args.no_notify and analysis.error in {"too-large", "unavailable", "timed-out", "sensitive", "protected"}:
        _notify(notice(analysis.error))
    return 0 if analysis.public.get("ok") else 1


def _do_join(args: argparse.Namespace) -> int:
    offered = _read_digest()
    settings = settings_from(args.mode or [], args.bare)
    if args.file:
        analysis = scan_files(args.file, settings, html_path=args.html_file or "")
    else:
        analysis = scan_clipboard(settings)
    if analysis.error in {"too-large", "unavailable", "timed-out", "sensitive"}:
        payload = {"ok": False, "error": analysis.error, "notice": notice(analysis.error)}
        _emit(payload)
        if not args.no_notify:
            _notify(payload["notice"])
        return 1
    if not digest_matches(offered, analysis.digest):
        payload = {"ok": False, "error": "changed", "notice": notice("changed")}
        _emit(payload)
        if not args.no_notify:
            _notify(payload["notice"])
        return 1
    item, problem = resolve_index(analysis, args.index, args.platform or "", settings)
    if item is None:
        payload = {"ok": False, "error": problem, "notice": notice(problem)}
        _emit(payload)
        if not args.no_notify:
            _notify(payload["notice"])
        return 1
    plan = plan_for(item, root_owned_executable, None)
    if not plan.argv:
        payload = {"ok": False, "error": plan.notice or "launch-failed", "notice": notice(plan.notice or "launch-failed")}
        _emit(payload)
        if not args.no_notify:
            _notify(payload["notice"])
        return 1
    secret = clipboard_secret(item.passcode)
    copied = False
    failed_copy = False
    if secret and not args.dry_run:
        copied = offer_passcode(secret)
        failed_copy = not copied
    message = join_message(
        item.platform,
        copied=copied,
        fallback=plan.fallback,
        personal=plan.personal,
        passcode_failed=failed_copy,
    )
    if args.dry_run:
        _emit(
            {
                "ok": True,
                "argv": plan.argv,
                "notice": message if not secret else join_message(
                    item.platform,
                    copied=True,
                    fallback=plan.fallback,
                    personal=plan.personal,
                ),
                "copied": bool(secret),
                "fallback": plan.fallback,
            }
        )
        return 0
    if stopping():
        _emit({"ok": False, "error": "failed", "notice": notice("failed")})
        return 1
    if not spawn_detached(plan.argv):
        payload = {"ok": False, "error": "launch-failed", "notice": notice("launch-failed")}
        _emit(payload)
        if not args.no_notify:
            _notify(payload["notice"])
        return 1
    _emit({"ok": True, "notice": message})
    if not args.no_notify:
        _notify(message)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Open a meeting from the clipboard after confirmation.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("scan", "join"):
        command = sub.add_parser(name)
        command.add_argument("--file", default="", help="read plain text from a file instead of the clipboard")
        command.add_argument("--html-file", default="", help="HTML fixture, used only when plain text has no meeting")
        command.add_argument("--mode", action="append", default=[], help="platform=mode token, for example zoom=desktop")
        command.add_argument("--bare", default="ask", help="ask, zoom, teams, or goto")
        command.add_argument("--no-notify", action="store_true")
        command.add_argument("--dry-run", action="store_true", help="print the launch plan and do not start it")
        if name == "join":
            command.add_argument("--index", type=int, required=True)
            command.add_argument("--platform", default="", help="zoom, teams, or goto when the candidate needs a choice")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    install_stop_handlers()
    args = build_parser().parse_args(argv)
    if args.command == "scan":
        return _do_scan(args)
    if args.command == "join":
        return _do_join(args)
    return 1


if __name__ == "__main__":
    sys.exit(main())
