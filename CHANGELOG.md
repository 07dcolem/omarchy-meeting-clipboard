# Changelog

## 0.2.2 - 2026-12-06

- The README now has a disclaimer: this is an unofficial community plugin, not affiliated with any of the meeting apps.


## 0.2.1 - 2026-12-05

- The README screenshot shows the confirmation panel and the settings panel at the default launch modes.


## 0.2.0 - 2026-12-05

- A left click reads the clipboard once and opens a confirmation panel before a meeting starts. The panel names the platform, the host, and the launch mode.
- Teams, Zoom, Google Meet, Webex, GoTo, Jitsi, Whereby, Amazon Chime, and RingCentral come from one table. Teams and Zoom can use a desktop app. The others open in the browser or as a web app.
- A meeting id with no link asks whether it is Zoom, Teams, or GoTo, unless a default platform is set.
- Wrapped links are unwrapped on this machine. HTML is read only when the plain text has no meeting. A passcode is copied for 30 seconds and then cleared only if it is unchanged.
- Right click opens settings. `omarchy-shell io.github.07dcolem.meeting-clipboard join` runs the same scan as a click. The plugin does not install a key binding.
- The Zoom app receives `--url=zoommtg://zoom.us/join?action=join&confno=<number>` (checked with Zoom 7.2.5 on Omarchy 4.6). Version 0.1.3 passed an https link the Zoom app ignored.

## 0.1.3

- Left click read the clipboard once and opened a Teams or Zoom meeting. A Zoom link opened in Zoom. A Teams passcode was copied to the clipboard for 30 seconds.
