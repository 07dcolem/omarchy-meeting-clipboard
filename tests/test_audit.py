"""Static checks for the QML surface and the strings review flags."""

import json
import re
import unittest
from pathlib import Path

from meetclip.notices import NOTICES

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", "__pycache__", "tests", "output"}
BANNED = ("TextField", "TextInput", "TextEdit", "TextArea", "execDetached", "systemd-run", "systemctl")


def files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP for part in path.parts):
            continue
        if path.suffix.lower() not in {".py", ".qml", ".md", ".yml", ".yaml", ".json", ".sh"}:
            continue
        yield path


class AuditTests(unittest.TestCase):
    def test_no_flagged_strings_outside_the_readme_sentence(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        sentence = "No sudo or pkexec is required."
        self.assertEqual(readme.count(sentence), 1)
        self.assertEqual(readme.count("sudo"), 1)
        self.assertEqual(readme.count("pkexec"), 1)
        for word in ("systemd-run", "systemctl", "TextField", "TextInput", "TextEdit", "TextArea"):
            self.assertNotIn(word, readme)
        for path in files():
            if path.name == "README.md":
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for word in ("sudo", "pkexec", *BANNED):
                self.assertNotIn(word, text, f"{path} contains {word}")

    def test_qml_is_plain_text_and_does_not_launch_a_shell(self):
        qml = list(ROOT.glob("*.qml"))
        self.assertGreaterEqual(len(qml), 3)
        joined = ""
        for path in qml:
            text = path.read_text(encoding="utf-8")
            joined += text
            for word in BANNED + ("bar.run", "bindings.lua", "hyprland.conf", "wl-paste", "wl-copy"):
                self.assertNotIn(word, text, path.name)
            for match in re.finditer(r"\bText\s*\{", text):
                body = text[match.end() :]
                depth = 1
                end = len(body)
                for index, char in enumerate(body):
                    if char == "{":
                        depth += 1
                    elif char == "}":
                        depth -= 1
                        if depth == 0:
                            end = index
                            break
                self.assertIn("textFormat: Text.PlainText", body[:end], path.name)
        self.assertIn('target: "io.github.07dcolem.meeting-clipboard"', joined)
        self.assertIn("function join()", joined)
        self.assertIn("updateEntryInline", joined)
        self.assertNotIn("teams-join-from-clipboard.py", joined)

    def test_root_qml_names_do_not_match_shell_types(self):
        directories = (
            Path("/usr/share/omarchy/shell/Ui"),
            Path("/usr/share/omarchy/shell/Commons"),
        )
        if not all(path.is_dir() for path in directories):
            self.skipTest("Omarchy shell Ui or Commons is not installed")
        taken = set()
        for directory in directories:
            taken.update(path.stem for path in directory.glob("*.qml"))
        # The bar entry point is loaded by path and extends qs.Ui.BarWidget,
        # so that filename is the shell type on purpose. Any other root file
        # with a shell type's name is shadowed by import qs.Ui or qs.Commons.
        manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
        allowed = set()
        for value in (manifest.get("entryPoints") or {}).values():
            if isinstance(value, str):
                allowed.add(Path(value).stem)
        collisions = sorted(
            path.name
            for path in ROOT.glob("*.qml")
            if path.stem in taken and path.stem not in allowed
        )
        self.assertEqual(collisions, [])

    def test_panel_notice_map_matches_helper(self):
        text = (ROOT / "BarWidget.qml").read_text(encoding="utf-8")
        match = re.search(
            r"function known\(code\) \{\n    var map = \{(.*?)\n    \}\n    return map\[code\]",
            text,
            re.S,
        )
        self.assertIsNotNone(match)
        panel = {}
        for key, value in re.findall(r'\n      "([^"]+)": "([^"]*)"', match.group(1)):
            panel[key] = value
        # Join notifications build opening / passcode sentences in Python.
        # Every code the panel can show is a fixed string in both maps.
        notify_only = {
            key
            for key in NOTICES
            if key.startswith("opening-") or key in {"passcode", "enter-passcode"}
        }
        helper = {key: value for key, value in NOTICES.items() if key not in notify_only}
        self.assertEqual(panel, helper)
        self.assertEqual(
            panel["zoom-missing-pending"],
            "Zoom app not found; Join will open it in the browser.",
        )
        self.assertEqual(
            panel["teams-missing-pending"],
            "Teams app not found; Join will open it in the browser.",
        )
        self.assertEqual(panel["zoom-missing"], "Zoom app not found; opened in the browser.")
        self.assertEqual(panel["teams-missing"], "Teams app not found; opened in the browser.")

    def test_helper_has_no_paste_path_switch(self):
        source = (ROOT / "meeting_clipboard.py").read_text(encoding="utf-8")
        self.assertNotIn("--paste", source)
        self.assertNotIn("wl-paste", source)
        self.assertIn("scan", source)
        self.assertIn("join", source)


if __name__ == "__main__":
    unittest.main()
