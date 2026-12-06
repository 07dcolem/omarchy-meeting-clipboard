# <img src="assets/logo.svg" width="40" height="40" align="top" alt=""> Meeting clipboard

[![Built for Omarchy: Plugin](https://raw.githubusercontent.com/tcballard/omarchy-badges/75975e5b5bf75e7ede3764bcd2950046f7abfe2c/badges/v1/omarchy-plugin.svg)](https://github.com/tcballard/omarchy-badges) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Meeting clipboard is a bar widget for [Omarchy](https://omarchy.org/). A left click reads the clipboard once and opens a confirmation panel before any meeting app starts.

![Meeting clipboard panel](assets/screenshot.png)

## Platforms

| Platform | Link forms | Launch modes | Default |
|---|---|---|---|
| Teams | `teams.microsoft.com`, `teams.live.com`, `teams.cloud.microsoft`, `gov.teams.microsoft.us`, `dod.teams.microsoft.us` | Teams app, browser, web app | Teams app |
| Zoom | `zoom.us`, `*.zoom.us`, `zoom.com`, `*.zoom.com`, and `zoommtg:` links | Zoom app, browser, web app | Zoom app |
| Google Meet | `meet.google.com/<xxx-xxxx-xxx>` | browser, web app | browser |
| Webex | `*.webex.com` `/meet/<room>`, `/join/<room>`, `/<site>/j.php?MTID=...`, `/wbxmjs/joinservice/...`, and `meetings.webex.com/collabs/...` | browser, web app | browser |
| GoTo | `meet.goto.com/<id or name>`, `app.goto.com/meeting/<id>`, `global.gotomeeting.com/join/<id>`, `gotomeet.me/<name>` | browser, web app | browser |
| Jitsi | `meet.jit.si` | browser, web app | browser |
| Whereby | `whereby.com` and `*.whereby.com` | browser, web app | browser |
| Amazon Chime | `chime.aws` | browser, web app | browser |
| RingCentral | `meetings.ringcentral.com/j/<id>` | browser, web app | browser |

Browser mode runs `/usr/bin/omarchy-launch-browser`. Web app mode runs `/usr/bin/omarchy-launch-webapp`. The Teams app is teams-for-linux, started with `--app.url`. The Zoom app receives `--url=zoommtg://zoom.us/join?action=join&confno=<number>` (checked with Zoom 7.2.5 on Omarchy 4.6). Version 0.1.3 passed an https link the Zoom app ignored. A Zoom personal link such as `/my/<name>` has no meeting number, so it opens in the browser.

## How it works

Left click, or the shell command below, reads the clipboard once and always opens the confirmation panel, including when there is only one meeting. The panel shows the platform name, the host, and the launch mode, for example `Zoom — us02web.zoom.us — Zoom app`. It does not show the full link, the meeting id, or the passcode. Join starts that meeting. Cancel closes the panel. Several meetings are one button each, up to four.

A meeting id with no link asks whether it is Zoom, Teams, or GoTo. The digit count does not pick the platform. If Settings has a default platform for bare meeting ids, the panel names that platform and skips the question.

Wrapped links are unwrapped on this machine, up to three layers: Microsoft Safe Links, Google redirect links, Proofpoint, Barracuda, and the Teams launcher page. The inner link is checked against the same platform list. Mimecast and other wrappers are refused. Nothing is fetched.

Plain text is read first. HTML is read only when that plain text has no meeting link and no labeled meeting id, and only to collect anchor addresses. A calendar invite in plain text is read the same way.

## Settings

Right click the icon, or choose Settings in the confirmation panel. Each control is a fixed choice. The values are stored on this widget's bar entry.

| Key | Choices | Default |
|---|---|---|
| `teamsMode` | desktop, browser, webapp | desktop |
| `zoomMode` | desktop, browser, webapp | desktop |
| `meetMode` | browser, webapp | browser |
| `webexMode` | browser, webapp | browser |
| `gotoMode` | browser, webapp | browser |
| `jitsiMode` | browser, webapp | browser |
| `wherebyMode` | browser, webapp | browser |
| `chimeMode` | browser, webapp | browser |
| `ringcentralMode` | browser, webapp | browser |
| `bareIdPlatform` | ask, zoom, teams, goto | ask |

`desktop` uses the meeting app. If that app is not installed, the link opens in the browser and a notice says so: "Zoom app not found; opened in the browser." or "Teams app not found; opened in the browser." An unknown stored value is treated as the default.

## Privacy and security

The clipboard is read only when you click the icon or run the shell command. Opening the panel does not read it. Each read is size-capped and time-capped. Password-manager copies are skipped. No other clipboard type is read. Links are not fetched. Passcodes are not placed on command lines or in notifications. A passcode is copied with `wl-copy --sensitive` and cleared after 30 seconds only if the clipboard still holds that same value. The plugin writes no files and does not install a hotkey.

## Keyboard shortcut

From a running shell:

```bash
omarchy-shell io.github.07dcolem.meeting-clipboard join
```

That runs the same scan as a left click. To bind it yourself, add a free chord in `~/.config/hypr/bindings.lua`. This plugin does not write that file. For example:

```lua
o.bind("SUPER + CTRL + M", "Meeting clipboard", "omarchy-shell io.github.07dcolem.meeting-clipboard join")
```

Check current bindings before choosing a chord. `SUPER + CTRL + M` is only an illustration.

## Requirements

`wl-clipboard` provides the clipboard tools. On Omarchy:

```bash
omarchy pkg add wl-clipboard
```

teams-for-linux and Zoom are optional. teams-for-linux 2.33.1 or newer is required for `--app.url`. If the one you chose is missing, the meeting opens in the browser. Web app mode needs a Chromium-family browser. No sudo or pkexec is required.

## Install

```bash
omarchy plugin add https://github.com/07dcolem/omarchy-meeting-clipboard --enable
```

The icon lands on the right side of the bar. Move it with:

```bash
omarchy bar move io.github.07dcolem.meeting-clipboard --section right
```

## Remove

```bash
omarchy plugin remove io.github.07dcolem.meeting-clipboard
```

Remove deletes this plugin. It does not remove teams-for-linux, Zoom, or wl-clipboard. This plugin writes no files of its own.

## Compatibility

Omarchy 4.6.0.

## Development

```bash
./tests/run
```

The tests use stand-in clipboard tools and do not start Zoom, Teams, or a browser.

## Disclaimer

Meeting clipboard is an independent, unofficial community plugin. It is not affiliated with, endorsed by, or sponsored by Microsoft (Teams), Zoom, Google (Meet), Cisco (Webex), GoTo, Jitsi/8x8, Whereby, Amazon (Chime), RingCentral, or the teams-for-linux project. Product names and trademarks belong to their owners and are used only to describe compatibility.

This plugin is provided as-is under the [MIT License](LICENSE), with no warranty. Use is at your own risk.

It only reads the clipboard when you click, and it opens links in apps you already have installed. It does not sign in, record, or connect to any meeting service itself. You are responsible for following your organization's and each meeting service's terms and policies.

## License

[MIT](LICENSE). Copyright (c) 2026 Dylan Coleman.
