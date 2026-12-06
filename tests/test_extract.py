"""Fixture and hostile-input checks. No network, no clipboard, no launch."""

import json
import unittest
from pathlib import Path

from meetclip.platforms import match_https
from meetclip.scan import analyze_text, scan_files, settings_from

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"


def present(path: str) -> bool:
    return path.endswith(
        ("teams-for-linux", "/zoom", "omarchy-launch-browser", "omarchy-launch-webapp")
    )


def absent(_app: str) -> bool:
    return False


def scan(name: str, bare: str = "ask"):
    folder = FIX / name
    html = folder / "html.html"
    return scan_files(
        str(folder / "plain.txt"),
        settings_from([], bare),
        html_path=str(html) if html.is_file() else "",
        executable=present,
        flatpak_ready=absent,
    )


class ExtractTests(unittest.TestCase):
    def assert_case(self, name, **expect):
        found = scan(name, expect.get("bare", "ask"))
        shown = dict(found.public)
        shown.pop("digest", None)
        public = json.dumps(shown)
        self.assertEqual(found.public["error"], expect.get("error", ""), public)
        self.assertEqual(found.used_html, expect.get("html", False), name)
        self.assertEqual(
            [item.platform for item in found.items],
            expect.get("platforms", []),
            name,
        )
        if "hosts" in expect:
            self.assertEqual([item.host for item in found.items], expect["hosts"], name)
        if "sources" in expect:
            self.assertEqual([item.source for item in found.items], expect["sources"], name)
        if "ids" in expect:
            self.assertEqual([item.meeting_id for item in found.items], expect["ids"], name)
        if "passes" in expect:
            self.assertEqual([item.passcode for item in found.items], expect["passes"], name)
        if "choices" in expect:
            self.assertEqual(
                [item.needs_choice for item in found.items], expect["choices"], name
            )
        if "modes" in expect:
            self.assertEqual(
                [row["modeLabel"] for row in found.public["candidates"]],
                expect["modes"],
                name,
            )
        if "notice" in expect:
            self.assertEqual(found.public["noticeCode"], expect["notice"], name)
        for piece in expect.get("url_has", []):
            self.assertTrue(any(piece in item.launch_url for item in found.items), (name, piece))
        for piece in expect.get("url_lacks", []):
            for item in found.items:
                self.assertNotIn(piece, item.launch_url, name)
        for secret in expect.get("ban", []):
            self.assertNotIn(secret, public, name)
        return found

    def test_fixtures(self):
        self.assert_case(
            "outlook-angle",
            platforms=["teams"],
            hosts=["teams.microsoft.com"],
            sources=["meetup-join"],
            ids=["4128290799753"],
            passes=["Sd94S45U"],
            modes=["Teams app"],
            url_has=["meetup-join/19%3ameeting_ZGE4ZmY1MGYtMzAxMS00OGE2LThkMWYtYWI1OTUxNGUyMDgy", "context="],
            url_lacks=["&p=", "?p="],
            ban=["4128290799753", "Sd94S45U", "https://", "89522aa1", "d79442ba"],
        )
        self.assert_case(
            "chromium-selection",
            platforms=["zoom", "meet", ""],
            hosts=["us02web.zoom.us", "meet.google.com", ""],
            choices=[False, False, True],
            html=False,
            modes=["Zoom app", "Browser", ""],
            passes=["", "", "TestPass1"],
            ban=["85700000000", "111122223333", "TestPass1", "abc123", "abc-defg-hij", "https://", "teams.microsoft.com/meet"],
        )
        self.assert_case(
            "chromium-label",
            platforms=["teams"],
            hosts=["teams.microsoft.com"],
            ids=["111122223333"],
            passes=["TestPass1"],
            html=True,
            modes=["Teams app"],
            url_lacks=["p=TestPass1", "?p=", "&p="],
            ban=["111122223333", "TestPass1", "https://"],
        )
        self.assert_case(
            "address-bar",
            platforms=["zoom"],
            hosts=["us02web.zoom.us"],
            html=False,
            ids=["85700000000"],
            ban=["85700000000", "111122223333", "https://", "TestPass1"],
        )
        self.assert_case(
            "teams-meet",
            platforms=["teams"],
            sources=["short-meet"],
            ids=["31827829071516"],
            passes=["AbCdEf12"],
            url_lacks=["p="],
            ban=["31827829071516", "AbCdEf12", "https://"],
        )
        self.assert_case(
            "teams-live",
            platforms=["teams"],
            hosts=["teams.live.com"],
            passes=["AbCdEf12"],
            url_lacks=["p="],
            ban=["31827829071516", "AbCdEf12", "https://"],
        )
        self.assert_case(
            "gmail-html",
            platforms=["meet"],
            ids=["abc-defg-hij"],
            html=True,
            ban=["abc-defg-hij", "81234567890", "31827829071516", "https://"],
        )
        self.assert_case(
            "gcal-wrap",
            platforms=["meet", "zoom"],
            passes=["", ""],
            url_lacks=["pwd=", "TokenOnly"],
            ban=["abc-defg-hij", "81234567890", "TokenOnly", "https://"],
        )
        self.assert_case(
            "safelinks",
            platforms=["zoom"],
            hosts=["us02web.zoom.us"],
            ids=["85700000000"],
            passes=[""],
            url_has=["https://app.zoom.us/wc/join/85700000000"],
            url_lacks=["pwd=", "abc123"],
            ban=["85700000000", "abc123", "https://"],
        )
        self.assert_case(
            "safelinks-double",
            platforms=["meet"],
            ids=["abc-defg-hij"],
            ban=["abc-defg-hij", "https://"],
        )
        self.assert_case(
            "safelinks-pp2",
            platforms=["zoom"],
            hosts=["us02web.zoom.us"],
            passes=[""],
            url_lacks=["pwd=", "abc123"],
            ban=["85700000000", "abc123", "https://"],
        )
        self.assert_case(
            "safelinks-pp3",
            platforms=["meet"],
            ids=["abc-defg-hij"],
            ban=["abc-defg-hij", "https://"],
        )
        self.assert_case("proofpoint-v1", platforms=["zoom"], ids=["81234567890"], ban=["81234567890", "https://"])
        self.assert_case("proofpoint-v2", platforms=["zoom"], hosts=["zoom.us"], ids=["81234567890"], ban=["81234567890", "https://"])
        self.assert_case("proofpoint-v3", platforms=["meet"], ids=["abc-defg-hij"], ban=["abc-defg-hij", "https://"])
        self.assert_case("barracuda", platforms=["meet"], ids=["abc-defg-hij"], ban=["abc-defg-hij", "https://"])
        self.assert_case("mimecast", platforms=[], error="protected", ban=["AbCdEfGhIj", "https://", "mimecast"])
        self.assert_case(
            "zoom-invite",
            platforms=["zoom"],
            hosts=["us02web.zoom.us"],
            ids=["85739293562"],
            passes=["248638"],
            modes=["Zoom app"],
            url_has=["https://app.zoom.us/wc/join/85739293562"],
            url_lacks=["pwd=", "uname=", "TokenOnly"],
            ban=["85739293562", "248638", "TokenOnly", "https://"],
        )
        self.assert_case(
            "zoommtg",
            platforms=["zoom"],
            sources=["zoom-scheme"],
            ids=["81234567890"],
            passes=[""],
            url_lacks=["pwd=", "TokenOnly"],
            ban=["81234567890", "TokenOnly", "https://", "zoommtg"],
        )
        self.assert_case(
            "zoom-personal",
            platforms=["zoom"],
            sources=["zoom-personal"],
            modes=["Browser"],
            notice="zoom-personal",
            url_has=["https://company.zoom.us/my/alex.smith"],
            url_lacks=["uname=", "pwd=", "TokenOnly"],
            ban=["alex.smith", "TokenOnly", "https://", "Pat"],
        )
        self.assert_case(
            "zoom-id",
            platforms=[""],
            choices=[True],
            passes=["248638"],
            modes=[""],
            ban=["85739293562", "248638", "https://"],
        )
        found = scan("zoom-id", "zoom")
        self.assertEqual(found.items[0].platform, "zoom")
        self.assertEqual(found.items[0].launch_url, "https://app.zoom.us/wc/join/85739293562")
        self.assertEqual(found.items[0].passcode, "248638")
        shown = dict(found.public)
        shown.pop("digest", None)
        self.assertNotIn("85739293562", json.dumps(shown))
        teams = scan("zoom-id", "teams")
        self.assertEqual(teams.items[0].launch_url, "https://teams.microsoft.com/meet/85739293562")
        self.assertNotIn("p=", teams.items[0].launch_url)
        unfit = scan("teams-meet", "goto")
        # The invite also has a real Teams link, so the 14-digit id is not a bare GoTo row.
        self.assertEqual([item.platform for item in unfit.items], ["teams"])
        only = analyze_text(
            "Meeting ID: 318 278 290 715 16\nPasscode: AbCdEf12\n",
            settings_from([], "goto"),
            executable=present,
            flatpak_ready=absent,
        )
        self.assertEqual(only.public["error"], "fit")
        self.assertEqual(only.public["candidates"], [])
        self.assert_case(
            "meet-pin",
            platforms=["meet"],
            passes=[""],
            ban=["abc-defg-hij", "123456", "https://", "555"],
        )
        self.assert_case(
            "webex",
            platforms=["webex", "webex", "webex", "webex"],
            url_has=["/meet/roomname", "/join/otherroom", "j.php?MTID=abc123", "/wbxmjs/joinservice/"],
            ban=["roomname", "otherroom", "abc123", "https://"],
        )
        self.assert_case(
            "webex-collabs",
            platforms=["webex"],
            hosts=["meetings.webex.com"],
            url_has=["/collabs/"],
            ban=["https://"],
        )
        self.assert_case(
            "goto",
            platforms=["goto", "goto", "goto", "goto"],
            hosts=["meet.goto.com", "app.goto.com", "global.gotomeeting.com", "gotomeet.me"],
            ban=["123456789", "223456789", "323456789", "weekly-sync", "https://"],
        )
        nine = analyze_text(
            "Meeting ID: 123 456 789\nPasscode: AbCdEf12\n",
            settings_from([], "goto"),
            executable=present,
            flatpak_ready=absent,
        )
        self.assertEqual(nine.items[0].launch_url, "https://meet.goto.com/123456789")
        self.assertEqual(nine.items[0].passcode, "AbCdEf12")
        shown_nine = dict(nine.public)
        shown_nine.pop("digest", None)
        self.assertNotIn("123456789", json.dumps(shown_nine))
        self.assert_case("jitsi", platforms=["jitsi"], hosts=["meet.jit.si"], ban=["design-room", "https://"])
        self.assert_case("whereby", platforms=["whereby"], hosts=["team.whereby.com"], ban=["design-room", "https://"])
        self.assert_case("chime", platforms=["chime"], hosts=["chime.aws"], ban=["1234-abcd", "https://"])
        self.assert_case(
            "ringcentral",
            platforms=["ringcentral"],
            hosts=["meetings.ringcentral.com"],
            ban=["148273654", "https://"],
        )
        self.assert_case(
            "ics",
            platforms=["meet", "teams", "zoom"],
            sources=["meet", "meetup-join", "zoom-url"],
            ban=["abc-defg-hij", "81234567890", "https://", "meeting_abc"],
        )
        self.assert_case(
            "two-meetings",
            platforms=["zoom", "meet"],
            ban=["81234567890", "abc-defg-hij", "https://"],
        )
        self.assert_case(
            "duplicates",
            platforms=["zoom"],
            ids=["81234567890"],
            passes=[""],
            ban=["81234567890", "abc123", "https://"],
        )
        self.assert_case(
            "teams-both",
            platforms=["teams"],
            sources=["meetup-join"],
            ids=["31827829071516"],
            passes=["LabelPass1"],
            url_has=["meetup-join/19%3ameeting_abc"],
            url_lacks=["/meet/31827829071516", "p="],
            ban=["31827829071516", "LabelPass1", "AbCdEf12", "https://"],
        )
        self.assert_case(
            "teams-launcher",
            platforms=["teams"],
            ids=["31827829071516"],
            passes=["AbCdEf12"],
            url_has=["#/meet/31827829071516"],
            url_lacks=["p="],
            ban=["31827829071516", "AbCdEf12", "https://"],
        )
        self.assert_case("wrapper-depth4", platforms=[], error="protected", ban=["abc-defg-hij", "https://", "safelinks"])

    def test_bare_id_never_guesses_from_length(self):
        text = "Join Zoom Meeting\nMeeting ID: 81234567890\nPasscode: 123456\n"
        found = analyze_text(text, settings_from([], "ask"), executable=present, flatpak_ready=absent)
        self.assertTrue(found.items[0].needs_choice)
        self.assertEqual(found.items[0].platform, "")
        self.assertEqual(found.items[0].meeting_id, "81234567890")
        picked = analyze_text(text, settings_from([], "zoom"), executable=present, flatpak_ready=absent)
        self.assertEqual(picked.items[0].platform, "zoom")
        self.assertFalse(picked.items[0].needs_choice)

    def test_labels_and_wrapping(self):
        german = analyze_text(
            "Konferenz-ID: 123 456 789 012\nKennwort: Qw3rTy88\n",
            settings_from([], "teams"),
            executable=present,
            flatpak_ready=absent,
        )
        self.assertEqual(german.items[0].meeting_id, "123456789012")
        self.assertEqual(german.items[0].passcode, "Qw3rTy88")
        dashed = analyze_text(
            "Meeting ID: 412-829-079-975-3\nPasscode: Sd94S45U\n",
            settings_from([], "ask"),
            executable=present,
            flatpak_ready=absent,
        )
        self.assertEqual(dashed.items[0].meeting_id, "4128290799753")
        wrapped = analyze_text(
            "https://zoom.us/j/812345\n67890",
            settings_from([], "ask"),
            executable=present,
            flatpak_ready=absent,
        )
        self.assertEqual(wrapped.items[0].meeting_id, "81234567890")
        hidden = analyze_text(
            "https://zoom.us/j/812\u200b34567890",
            settings_from([], "ask"),
            executable=present,
            flatpak_ready=absent,
        )
        self.assertEqual(hidden.items[0].meeting_id, "81234567890")

    def test_fragment_query_is_not_the_url_query(self):
        url = "https://teams.microsoft.com/v2/?meetingjoin=true#/meet/31827829071516?p=AbCdEf12"
        found = analyze_text(url, settings_from([], "ask"), executable=present, flatpak_ready=absent)
        self.assertIn("meetingjoin=true", found.items[0].launch_url)
        self.assertIn("#/meet/31827829071516", found.items[0].launch_url)
        self.assertNotIn("p=", found.items[0].launch_url)
        self.assertEqual(found.items[0].passcode, "AbCdEf12")
        meet = "https://meet.google.com/abc-defg-hij#section?x=1"
        kept = match_https(meet)
        self.assertIsNotNone(kept)
        self.assertIn("#section?x=1", kept.launch_url)
        encoded = analyze_text(
            "https://teams.microsoft.com/meet/31827829071516?%70=AbCdEf12",
            settings_from([], "ask"),
            executable=present,
            flatpak_ready=absent,
        )
        self.assertNotIn("p=", encoded.items[0].launch_url.lower())
        self.assertEqual(encoded.items[0].passcode, "AbCdEf12")

    def test_more_than_four_is_capped(self):
        lines = [f"https://zoom.us/j/8123456789{i}" for i in range(5)]
        found = analyze_text("\n".join(lines), settings_from([], "ask"), executable=present, flatpak_ready=absent)
        self.assertEqual(len(found.public["candidates"]), 4)
        self.assertEqual(found.public["noticeCode"], "more")
        self.assertNotIn("https://", json.dumps(found.public))

    def test_missing_desktop_app_uses_pending_notice(self):
        browser_only = lambda path: path.endswith(
            ("omarchy-launch-browser", "omarchy-launch-webapp")
        )
        zoom_text = (FIX / "zoom-invite" / "plain.txt").read_text(encoding="utf-8")
        missing_zoom = analyze_text(
            zoom_text,
            settings_from(["zoom=desktop"], "ask"),
            executable=browser_only,
            flatpak_ready=absent,
        )
        self.assertEqual(missing_zoom.public["noticeCode"], "zoom-missing-pending")
        self.assertEqual(
            missing_zoom.public["notice"],
            "Zoom app not found; Join will open it in the browser.",
        )
        self.assertEqual(missing_zoom.public["candidates"][0]["modeLabel"], "Browser")
        ready = analyze_text(
            zoom_text,
            settings_from(["zoom=desktop"], "ask"),
            executable=present,
            flatpak_ready=absent,
        )
        self.assertEqual(ready.public["noticeCode"], "")
        self.assertEqual(ready.public["candidates"][0]["modeLabel"], "Zoom app")

        missing_teams = analyze_text(
            (FIX / "teams-meet" / "plain.txt").read_text(encoding="utf-8"),
            settings_from(["teams=desktop"], "ask"),
            executable=browser_only,
            flatpak_ready=absent,
        )
        self.assertEqual(missing_teams.public["noticeCode"], "teams-missing-pending")
        self.assertEqual(
            missing_teams.public["notice"],
            "Teams app not found; Join will open it in the browser.",
        )
        self.assertEqual(missing_teams.public["candidates"][0]["modeLabel"], "Browser")

    def test_hostile_urls_are_not_meetings(self):
        samples = [
            "https://zoom.us.evil.com/j/81234567890",
            "https://evilzoom.us/j/81234567890",
            "https://teams.microsoft.com.evil.test/meet/31827829071516",
            "https://meet.google.com@evil.test/abc-defg-hij",
            "https://open.zoom.us:443@attacker.invalid/j/1",
            "https://user:pass@zoom.us/j/81234567890",
            "https://zoom.us:8443/j/81234567890",
            "http://zoom.us/j/81234567890",
            "javascript:https://zoom.us/j/81234567890",
            "data:text/html,https://zoom.us/j/81234567890",
            "https://zoom.us/j/81234567890%0aevil",
            "https://zoom.us/j/81234567890\\evil",
            "https://xn--zoom-0sa.us/j/81234567890",
            "https://zoom.us/j/8123456789012",
            "https://aka.ms/JoinTeamsMeeting?omkt=en-US",
            "https://notzoom.us/j/81234567890",
        ]
        for sample in samples:
            found = analyze_text(sample, settings_from([], "ask"), executable=present, flatpak_ready=absent)
            self.assertEqual(found.public["candidates"], [], sample)
            self.assertNotEqual(found.public["error"], "", sample)
        port = analyze_text(
            "https://us02web.zoom.us:443/j/85700000000",
            settings_from([], "ask"),
            executable=present,
            flatpak_ready=absent,
        )
        self.assertEqual(port.items[0].platform, "zoom")
        self.assertEqual(port.items[0].host, "us02web.zoom.us")

    def test_secrets_stripped_from_zoom_query(self):
        text = "https://zoom.us/j/81234567890?tk=aaa111&zak=bbb222&uname=Pat&pwd=ccc333"
        found = analyze_text(text, settings_from([], "ask"), executable=present, flatpak_ready=absent)
        url = found.items[0].launch_url
        self.assertEqual(url, "https://app.zoom.us/wc/join/81234567890")
        self.assertEqual(found.items[0].passcode, "")


if __name__ == "__main__":
    unittest.main()
