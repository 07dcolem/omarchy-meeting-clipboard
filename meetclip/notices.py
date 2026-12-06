"""Fixed notification text. No meeting id, passcode, host, or URL."""

from __future__ import annotations

HOLD_SECONDS = 30

NOTICES = {
    "opening-teams": "Opening Teams.",
    "opening-zoom": "Opening Zoom.",
    "opening-meet": "Opening Google Meet.",
    "opening-webex": "Opening Webex.",
    "opening-goto": "Opening GoTo.",
    "opening-jitsi": "Opening Jitsi.",
    "opening-whereby": "Opening Whereby.",
    "opening-chime": "Opening Amazon Chime.",
    "opening-ringcentral": "Opening RingCentral.",
    "passcode": (
        "A passcode is on the clipboard. "
        f"Paste it within {HOLD_SECONDS} seconds."
    ),
    "enter-passcode": "Enter the passcode in the meeting app if it asks.",
    "zoom-missing": "Zoom app not found; opened in the browser.",
    "teams-missing": "Teams app not found; opened in the browser.",
    "zoom-missing-pending": "Zoom app not found; Join will open it in the browser.",
    "teams-missing-pending": "Teams app not found; Join will open it in the browser.",
    "zoom-personal": "That Zoom link has no meeting number, so it opened in the browser.",
    "changed": "The clipboard changed; click again.",
    "too-large": "The clipboard is too large to scan.",
    "unavailable": "Could not read the clipboard.",
    "timed-out": "Could not read the clipboard.",
    "sensitive": "That copy is from a password manager.",
    "not-found": "No meeting link was found.",
    "protected": "Can't open this protected link. Copy the original from the invite.",
    "launch-failed": "The meeting app did not start.",
    "failed": "Could not scan the clipboard.",
    "fit": "That meeting id doesn't fit the app you picked.",
    "more": "Only the first four meetings are shown.",
    "empty": "No meeting link was found.",
}


def notice(code: str) -> str:
    return NOTICES.get(code, NOTICES["failed"])


def join_message(
    platform: str,
    *,
    copied: bool,
    fallback: str = "",
    personal: bool = False,
    passcode_failed: bool = False,
) -> str:
    """One notification body built only from fixed sentences."""
    if fallback == "zoom":
        lead = NOTICES["zoom-missing"]
    elif fallback == "teams":
        lead = NOTICES["teams-missing"]
    elif personal:
        lead = NOTICES["zoom-personal"]
    else:
        lead = notice(f"opening-{platform}")
    if copied:
        return f"{lead} {NOTICES['passcode']}"
    if passcode_failed and platform in {"teams", "zoom", "goto"}:
        return f"{lead} {NOTICES['enter-passcode']}"
    return lead
