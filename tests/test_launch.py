"""Exact launch arguments. Nothing is started and no secret is an argument."""

import unittest

from meetclip.launch import build_argv
from meetclip.notices import join_message
from meetclip.passcode import clipboard_secret, copy_passcode, passcode_copy_argv
from meetclip.platforms import Found, bare_meeting, command_exposes_secret, match_https, zoom_scheme
from meetclip.scan import analyze_text, settings_from


def present(path: str) -> bool:
    names = (
        "/usr/bin/teams-for-linux",
        "/usr/local/bin/teams-for-linux",
        "/opt/teams-for-linux/teams-for-linux",
        "/usr/bin/zoom",
        "/opt/zoom/ZoomLauncher",
        "/usr/bin/flatpak",
        "/usr/bin/omarchy-launch-browser",
        "/usr/bin/omarchy-launch-webapp",
    )
    return path in names


def nowhere(_path: str) -> bool:
    return False


def plan(item: Found, mode: str, executable=present, flatpak=None):
    item._mode = mode
    return build_argv(
        item,
        executable=executable,
        flatpak_ready=(lambda _app: False) if flatpak is None else flatpak,
    )


class LaunchTests(unittest.TestCase):
    def test_every_platform_and_mode(self):
        zoom = match_https("https://us02web.zoom.us/j/81234567890?pwd=TokenOnly")
        teams = match_https("https://teams.microsoft.com/meet/31827829071516?p=AbCdEf12")
        meet = match_https("https://meet.google.com/abc-defg-hij")
        webex = match_https("https://example.webex.com/meet/roomname")
        goto = match_https("https://meet.goto.com/123456789")
        jitsi = match_https("https://meet.jit.si/design-room")
        whereby = match_https("https://team.whereby.com/design-room")
        chime = match_https("https://chime.aws/1234-abcd")
        ring = match_https("https://meetings.ringcentral.com/j/148273654")
        secret_bits = ("TokenOnly", "AbCdEf12", "p=", "pwd=", "tk=", "zak=", "uname=")

        cases = [
            (zoom, "desktop", ["/usr/bin/zoom", "--url=zoommtg://zoom.us/join?action=join&confno=81234567890"]),
            (zoom, "browser", ["/usr/bin/omarchy-launch-browser", "https://app.zoom.us/wc/join/81234567890"]),
            (zoom, "webapp", ["/usr/bin/omarchy-launch-webapp", "https://app.zoom.us/wc/join/81234567890"]),
            (teams, "desktop", ["/usr/bin/teams-for-linux", "--app.url", "https://teams.microsoft.com/meet/31827829071516"]),
            (teams, "browser", ["/usr/bin/omarchy-launch-browser", "https://teams.microsoft.com/meet/31827829071516"]),
            (teams, "webapp", ["/usr/bin/omarchy-launch-webapp", "https://teams.microsoft.com/meet/31827829071516"]),
            (meet, "browser", ["/usr/bin/omarchy-launch-browser", "https://meet.google.com/abc-defg-hij"]),
            (meet, "webapp", ["/usr/bin/omarchy-launch-webapp", "https://meet.google.com/abc-defg-hij"]),
            (webex, "browser", ["/usr/bin/omarchy-launch-browser", "https://example.webex.com/meet/roomname"]),
            (webex, "webapp", ["/usr/bin/omarchy-launch-webapp", "https://example.webex.com/meet/roomname"]),
            (goto, "browser", ["/usr/bin/omarchy-launch-browser", "https://meet.goto.com/123456789"]),
            (goto, "webapp", ["/usr/bin/omarchy-launch-webapp", "https://meet.goto.com/123456789"]),
            (jitsi, "browser", ["/usr/bin/omarchy-launch-browser", "https://meet.jit.si/design-room"]),
            (jitsi, "webapp", ["/usr/bin/omarchy-launch-webapp", "https://meet.jit.si/design-room"]),
            (whereby, "browser", ["/usr/bin/omarchy-launch-browser", "https://team.whereby.com/design-room"]),
            (whereby, "webapp", ["/usr/bin/omarchy-launch-webapp", "https://team.whereby.com/design-room"]),
            (chime, "browser", ["/usr/bin/omarchy-launch-browser", "https://chime.aws/1234-abcd"]),
            (chime, "webapp", ["/usr/bin/omarchy-launch-webapp", "https://chime.aws/1234-abcd"]),
            (ring, "browser", ["/usr/bin/omarchy-launch-browser", "https://meetings.ringcentral.com/j/148273654"]),
            (ring, "webapp", ["/usr/bin/omarchy-launch-webapp", "https://meetings.ringcentral.com/j/148273654"]),
        ]
        for item, mode, argv in cases:
            built = plan(item, mode)
            self.assertEqual(built.argv, argv, (item.platform, mode))
            self.assertTrue(all(part.startswith("/") for part in (built.argv or [])[:1]))
            self.assertNotIn("shell", " ".join(built.argv or []).lower())
            blob = "\n".join(built.argv or [])
            for bit in secret_bits:
                self.assertNotIn(bit, blob)
            self.assertFalse(command_exposes_secret(built.argv or []))

    def test_zoom_flatpak_and_missing_desktop(self):
        zoom = match_https("https://zoom.us/j/81234567890")
        assert zoom is not None
        flat = plan(zoom, "desktop", executable=lambda path: path == "/usr/bin/flatpak", flatpak=lambda app: app == "us.zoom.Zoom")
        self.assertEqual(
            flat.argv,
            ["/usr/bin/flatpak", "run", "--", "us.zoom.Zoom", "--url=zoommtg://zoom.us/join?action=join&confno=81234567890"],
        )
        teams_link = match_https("https://teams.microsoft.com/meet/31827829071516")
        assert teams_link is not None
        teams_flat = plan(
            teams_link,
            "desktop",
            executable=lambda path: path == "/usr/bin/flatpak",
            flatpak=lambda app: app == "com.github.IsmaelMartinez.teams_for_linux",
        )
        self.assertEqual(
            teams_flat.argv,
            [
                "/usr/bin/flatpak",
                "run",
                "--",
                "com.github.IsmaelMartinez.teams_for_linux",
                "--app.url",
                "https://teams.microsoft.com/meet/31827829071516",
            ],
        )
        self.assertFalse(command_exposes_secret(teams_flat.argv or []))
        missing = plan(zoom, "desktop", executable=lambda path: path == "/usr/bin/omarchy-launch-browser")
        self.assertEqual(missing.argv, ["/usr/bin/omarchy-launch-browser", "https://app.zoom.us/wc/join/81234567890"])
        self.assertEqual(missing.notice, "zoom-missing")
        self.assertEqual(missing.fallback, "zoom")
        teams = match_https("https://teams.microsoft.com/meet/31827829071516")
        assert teams is not None
        gone = plan(teams, "desktop", executable=lambda path: path == "/usr/bin/omarchy-launch-browser")
        self.assertEqual(gone.notice, "teams-missing")
        self.assertEqual(gone.argv[0], "/usr/bin/omarchy-launch-browser")

    def test_personal_zoom_stays_in_the_browser(self):
        item = match_https("https://company.zoom.us/my/alex.smith?pwd=TokenOnly")
        assert item is not None
        built = plan(item, "desktop")
        self.assertEqual(built.argv, ["/usr/bin/omarchy-launch-browser", "https://company.zoom.us/my/alex.smith"])
        self.assertTrue(built.personal)
        self.assertNotIn("TokenOnly", built.argv[1])

    def test_zoom_scheme_desktop(self):
        item = zoom_scheme("zoommtg://zoom.us/join?confno=81234567890&pwd=TokenOnly")
        assert item is not None
        built = plan(item, "desktop")
        self.assertEqual(
            built.argv,
            ["/usr/bin/zoom", "--url=zoommtg://zoom.us/join?action=join&confno=81234567890"],
        )

    def test_bare_targets(self):
        zoom = bare_meeting("85739293562", "zoom", "248638")
        teams = bare_meeting("31827829071516", "teams", "AbCdEf12")
        goto = bare_meeting("123456789", "goto", "AbCdEf12")
        self.assertIsNone(bare_meeting("1234567890123", "zoom", ""))
        self.assertIsNone(bare_meeting("1234567890123", "goto", ""))
        assert zoom and teams and goto
        self.assertEqual(plan(zoom, "desktop").argv[1], "--url=zoommtg://zoom.us/join?action=join&confno=85739293562")
        self.assertNotIn("p=", plan(teams, "browser").argv[1])
        self.assertEqual(plan(goto, "webapp").argv[1], "https://meet.goto.com/123456789")

    def test_passcode_is_stdin_only(self):
        seen = {}

        def spawn(argv, secret, env):
            seen["argv"] = argv
            seen["secret"] = secret
            seen["env"] = env
            return True

        secret = clipboard_secret("248638")
        self.assertIsNotNone(secret)
        self.assertTrue(copy_passcode(secret, spawn=spawn))
        self.assertEqual(seen["argv"], ["/usr/bin/wl-copy", "--sensitive", "--trim-newline"])
        self.assertEqual(passcode_copy_argv(), seen["argv"])
        self.assertEqual(seen["secret"], b"248638")
        self.assertNotIn(b"248638", b" ".join(part.encode() for part in seen["argv"]))
        self.assertEqual(seen["env"]["PATH"], "/usr/bin:/bin")
        self.assertNotIn("248638", join_message("zoom", copied=True))
        self.assertIn("30 seconds", join_message("zoom", copied=True))
        self.assertNotIn("https://", join_message("teams", copied=False, fallback="teams"))

    def test_settings_tokens_do_not_become_commands(self):
        settings = settings_from(["zoom=/bin/sh", "teams=browser", "meet=desktop", "nope=webapp"], "/bin/sh")
        self.assertEqual(settings["zoom"], "desktop")
        self.assertEqual(settings["teams"], "browser")
        self.assertEqual(settings["meet"], "browser")
        self.assertEqual(settings["bare"], "ask")
        text = "Meeting ID: 81234567890\nPasscode: 248638\n"
        ask = analyze_text(text, settings, executable=present, flatpak_ready=lambda _app: False)
        self.assertTrue(ask.items[0].needs_choice)
        chosen = analyze_text(text, settings_from([], "zoom"), executable=present, flatpak_ready=lambda _app: False)
        self.assertEqual(chosen.items[0].platform, "zoom")
        self.assertEqual(len(chosen.public["candidates"]), 1)


if __name__ == "__main__":
    unittest.main()
