import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Ui

// Left click scans the clipboard once, then opens the confirmation panel.
// Right click opens settings and does not read the clipboard. The panel
// itself never starts a read.
BarWidget {
  id: root
  moduleName: "io.github.07dcolem.meeting-clipboard"

  readonly property string helper: {
    var url = Qt.resolvedUrl("meeting_clipboard.py").toString()
    if (url.indexOf("file://") === 0)
      url = url.substring(7)
    try {
      return decodeURIComponent(url)
    } catch (e) {
      return url
    }
  }
  readonly property int outputCap: 8192
  readonly property color ink: bar && bar.barForeground ? bar.barForeground : Commons.Color.foreground
  readonly property var spec: [
    { key: "teamsMode", label: "Teams", options: [
      { value: "desktop", label: "Teams app" },
      { value: "browser", label: "Browser" },
      { value: "webapp", label: "Web app" }
    ]},
    { key: "zoomMode", label: "Zoom", options: [
      { value: "desktop", label: "Zoom app" },
      { value: "browser", label: "Browser" },
      { value: "webapp", label: "Web app" }
    ]},
    { key: "meetMode", label: "Google Meet", options: [
      { value: "browser", label: "Browser" },
      { value: "webapp", label: "Web app" }
    ]},
    { key: "webexMode", label: "Webex", options: [
      { value: "browser", label: "Browser" },
      { value: "webapp", label: "Web app" }
    ]},
    { key: "gotoMode", label: "GoTo", options: [
      { value: "browser", label: "Browser" },
      { value: "webapp", label: "Web app" }
    ]},
    { key: "jitsiMode", label: "Jitsi", options: [
      { value: "browser", label: "Browser" },
      { value: "webapp", label: "Web app" }
    ]},
    { key: "wherebyMode", label: "Whereby", options: [
      { value: "browser", label: "Browser" },
      { value: "webapp", label: "Web app" }
    ]},
    { key: "chimeMode", label: "Amazon Chime", options: [
      { value: "browser", label: "Browser" },
      { value: "webapp", label: "Web app" }
    ]},
    { key: "ringcentralMode", label: "RingCentral", options: [
      { value: "browser", label: "Browser" },
      { value: "webapp", label: "Web app" }
    ]},
    { key: "bareIdPlatform", label: "Default platform for bare meeting IDs", options: [
      { value: "ask", label: "Ask" },
      { value: "zoom", label: "Zoom" },
      { value: "teams", label: "Teams" },
      { value: "goto", label: "GoTo" }
    ]}
  ]

  property string view: "confirm"
  property var rows: []
  property string noticeText: ""
  property string digest: ""
  property int revision: 0
  property bool busy: false
  property bool popupOpen: false
  property bool dismissed: false
  property bool overflow: false
  property bool timedOut: false
  property bool stuckNoted: false
  property int generation: 0
  property string procKind: ""
  property string stdoutLine: ""
  property int stdoutUnits: 0
  property int stderrUnits: 0

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  function defaultFor(key) {
    if (key === "teamsMode" || key === "zoomMode")
      return "desktop"
    if (key === "bareIdPlatform")
      return "ask"
    return "browser"
  }

  function optionsFor(key) {
    for (var i = 0; i < spec.length; i++) {
      if (spec[i].key === key)
        return spec[i].options
    }
    return []
  }

  function token(key) {
    var fallback = defaultFor(key)
    var value = setting(key, fallback)
    var options = optionsFor(key)
    for (var i = 0; i < options.length; i++) {
      if (options[i].value === value)
        return value
    }
    return fallback
  }

  function persist(key, value) {
    var options = optionsFor(key)
    var allowed = false
    for (var i = 0; i < options.length; i++) {
      if (options[i].value === value)
        allowed = true
    }
    if (!allowed)
      return
    var entry = { id: moduleName }
    var current = settings || {}
    for (var name in current) {
      if (name === "id")
        continue
      entry[name] = current[name]
    }
    entry[key] = value
    settings = entry
    revision += 1
    var shell = bar && bar.shell
    if (shell && typeof shell.updateEntryInline === "function")
      shell.updateEntryInline(moduleName, entry)
  }

  function modeArgs() {
    var pairs = [
      ["teamsMode", "teams"],
      ["zoomMode", "zoom"],
      ["meetMode", "meet"],
      ["webexMode", "webex"],
      ["gotoMode", "goto"],
      ["jitsiMode", "jitsi"],
      ["wherebyMode", "whereby"],
      ["chimeMode", "chime"],
      ["ringcentralMode", "ringcentral"]
    ]
    var args = ["--bare", token("bareIdPlatform")]
    for (var i = 0; i < pairs.length; i++) {
      args.push("--mode")
      args.push(pairs[i][1] + "=" + token(pairs[i][0]))
    }
    return args
  }

  function known(code) {
    var map = {
      "zoom-missing": "Zoom app not found; opened in the browser.",
      "teams-missing": "Teams app not found; opened in the browser.",
      "zoom-missing-pending": "Zoom app not found; Join will open it in the browser.",
      "teams-missing-pending": "Teams app not found; Join will open it in the browser.",
      "zoom-personal": "That Zoom link has no meeting number, so it opened in the browser.",
      "more": "Only the first four meetings are shown.",
      "too-large": "The clipboard is too large to scan.",
      "unavailable": "Could not read the clipboard.",
      "timed-out": "Could not read the clipboard.",
      "sensitive": "That copy is from a password manager.",
      "not-found": "No meeting link was found.",
      "empty": "No meeting link was found.",
      "protected": "Can't open this protected link. Copy the original from the invite.",
      "launch-failed": "The meeting app did not start.",
      "failed": "Could not scan the clipboard.",
      "fit": "That meeting id doesn't fit the app you picked.",
      "changed": "The clipboard changed; click again."
    }
    return map[code] || ""
  }

  function hostOk(host) {
    if (typeof host !== "string" || host.length < 3 || host.length > 253)
      return false
    if (host.indexOf("..") >= 0 || host.charAt(0) === "." || host.charAt(host.length - 1) === ".")
      return false
    return /^[a-z0-9.-]+$/.test(host)
  }

  function modeOk(platform, label) {
    if (platform === "zoom")
      return label === "Zoom app" || label === "Browser" || label === "Web app"
    if (platform === "teams")
      return label === "Teams app" || label === "Browser" || label === "Web app"
    return label === "Browser" || label === "Web app"
  }

  function cleanRows(candidates) {
    if (candidates === undefined || candidates === null)
      return []
    if (!Array.isArray(candidates) || candidates.length > 4)
      return null
    var names = {
      "teams": "Teams",
      "zoom": "Zoom",
      "meet": "Google Meet",
      "webex": "Webex",
      "goto": "GoTo",
      "jitsi": "Jitsi",
      "whereby": "Whereby",
      "chime": "Amazon Chime",
      "ringcentral": "RingCentral"
    }
    var built = []
    for (var i = 0; i < candidates.length; i++) {
      var raw = candidates[i]
      if (!raw || raw.index !== i)
        return null
      if (raw.needsPlatformChoice === true) {
        if (raw.platform !== "" || raw.name !== "" || raw.host !== "" || raw.modeLabel !== "")
          return null
        built.push({ index: i, choice: true, line: "Which app is this meeting id for?" })
        continue
      }
      if (!names[raw.platform] || raw.name !== names[raw.platform])
        return null
      if (!hostOk(raw.host) || !modeOk(raw.platform, raw.modeLabel))
        return null
      built.push({
        index: i,
        choice: false,
        line: names[raw.platform] + " \u2014 " + raw.host + " \u2014 " + raw.modeLabel
      })
    }
    return built
  }

  function showSettings() {
    view = "settings"
    popupOpen = true
  }

  function showConfirm() {
    view = "confirm"
    popupOpen = true
  }

  function close() {
    popupOpen = false
    dismissed = true
  }

  function showError(code) {
    rows = []
    digest = ""
    noticeText = known(code) || known("failed")
    if (!(view === "settings" && popupOpen))
      view = "confirm"
    if (!dismissed)
      popupOpen = true
  }

  function noteStuck() {
    if (stuckNoted)
      return
    stuckNoted = true
    noteProc.running = false
    noteProc.command = [
      "/usr/bin/notify-send",
      "-a", "meeting-clipboard",
      "-u", "normal",
      "Meeting clipboard",
      "The join helper did not finish."
    ]
    noteDeadline.restart()
    noteProc.running = true
  }

  function finish(token) {
    if (token !== generation)
      return
    var kind = procKind
    var line = stdoutLine
    var stuck = overflow || timedOut
    deadline.stop()
    killTimer.stop()
    busy = false
    stdoutUnits = 0
    stderrUnits = 0
    stdoutLine = ""
    if (stuck) {
      noteStuck()
      return
    }
    if (kind === "join")
      applyJoin(line)
    else
      applyScan(line)
  }

  function applyScan(line) {
    var parsed
    try {
      parsed = JSON.parse(line)
    } catch (e) {
      showError("failed")
      return
    }
    if (!parsed || typeof parsed !== "object") {
      showError("failed")
      return
    }
    var built = cleanRows(parsed.candidates)
    if (built === null) {
      showError("failed")
      return
    }
    var nextDigest = ""
    if (typeof parsed.digest === "string" && /^[0-9a-f]{64}$/.test(parsed.digest))
      nextDigest = parsed.digest
    if (parsed.ok === true && (nextDigest === "" || built.length === 0)) {
      showError("failed")
      return
    }
    if (parsed.ok !== true)
      built = []
    rows = built
    digest = parsed.ok === true ? nextDigest : ""
    var code = parsed.ok === true ? parsed.noticeCode : parsed.error
    if (typeof code !== "string" || code === "")
      code = parsed.noticeCode
    noticeText = known(code)
    if (parsed.ok !== true && noticeText === "")
      noticeText = known("failed")
    if (!(view === "settings" && popupOpen))
      view = "confirm"
    if (!dismissed)
      popupOpen = true
  }

  function applyJoin(line) {
    var parsed
    try {
      parsed = JSON.parse(line)
    } catch (e) {
      noticeText = known("failed")
      view = "confirm"
      if (!dismissed)
        popupOpen = true
      return
    }
    if (parsed && parsed.ok === true) {
      close()
      return
    }
    var code = parsed && typeof parsed.error === "string" ? parsed.error : "failed"
    noticeText = known(code) || known("failed")
    if (code === "changed")
      digest = ""
    view = "confirm"
    if (!dismissed)
      popupOpen = true
  }

  function startHelper(kind, index, platform) {
    if (busy || helper === "")
      return
    generation += 1
    var token = generation
    busy = true
    overflow = false
    timedOut = false
    stuckNoted = false
    stdoutLine = ""
    stdoutUnits = 0
    stderrUnits = 0
    procKind = kind
    deadline.stop()
    killTimer.stop()
    helperProc.procToken = token
    helperProc.stdinEnabled = false
    helperProc.payload = ""
    helperProc.running = false
    var args = ["/usr/bin/python3", "-I", "-S", helper, kind]
    if (kind === "scan")
      args.push("--no-notify")
    if (kind === "join") {
      args.push("--index")
      args.push(String(index))
      if (platform === "zoom" || platform === "teams" || platform === "goto") {
        args.push("--platform")
        args.push(platform)
      }
      helperProc.payload = digest
      helperProc.stdinEnabled = true
    }
    var extra = modeArgs()
    for (var i = 0; i < extra.length; i++)
      args.push(extra[i])
    helperProc.command = args
    deadline.restart()
    helperProc.running = true
  }

  function scan() {
    dismissed = false
    view = "confirm"
    startHelper("scan", 0, "")
  }

  function joinRow(index, platform) {
    if (busy)
      return
    if (typeof index !== "number" || index < 0 || index > 3)
      return
    if (!rows[index])
      return
    if (platform !== "" && platform !== "zoom" && platform !== "teams" && platform !== "goto")
      return
    if (!/^[0-9a-f]{64}$/.test(digest)) {
      noticeText = known("changed")
      view = "confirm"
      popupOpen = true
      return
    }
    dismissed = false
    startHelper("join", index, platform)
  }

  Timer {
    id: deadline
    interval: 12000
    repeat: false
    onTriggered: {
      root.timedOut = true
      if (helperProc.running)
        helperProc.signal(15)
      killTimer.restart()
    }
  }

  Timer {
    id: killTimer
    interval: 2000
    repeat: false
    onTriggered: {
      if (helperProc.running)
        helperProc.signal(9)
    }
  }

  Process {
    id: helperProc
    property int procToken: 0
    property string payload: ""
    stdinEnabled: false
    onStarted: {
      if (stdinEnabled) {
        write(payload)
        payload = ""
        stdinEnabled = false
      }
    }
    stdout: SplitParser {
      splitMarker: "\n"
      onRead: function(chunk) {
        root.stdoutUnits += chunk.length
        if (root.stdoutUnits > root.outputCap) {
          root.overflow = true
          root.stdoutLine = ""
          root.stdoutUnits = 0
          if (helperProc.running)
            helperProc.signal(15)
          return
        }
        if (chunk.length > 0)
          root.stdoutLine = chunk
      }
    }
    stderr: SplitParser {
      splitMarker: ""
      onRead: function(chunk) {
        root.stderrUnits += chunk.length
        if (root.stderrUnits > root.outputCap) {
          root.overflow = true
          root.stderrUnits = 0
          if (helperProc.running)
            helperProc.signal(15)
        }
      }
    }
    onExited: function(_code, _status) {
      var token = procToken
      Qt.callLater(function() { root.finish(token) })
    }
  }

  Timer {
    id: noteDeadline
    interval: 3000
    repeat: false
    onTriggered: {
      if (noteProc.running)
        noteProc.signal(15)
    }
  }

  Process {
    id: noteProc
    stdout: SplitParser {
      splitMarker: ""
      onRead: function(chunk) {
        if (chunk.length > 0 && noteProc.running)
          noteProc.signal(15)
      }
    }
    onExited: function(_code, _status) {
      noteDeadline.stop()
    }
  }

  Component.onDestruction: {
    deadline.stop()
    killTimer.stop()
    noteDeadline.stop()
    if (helperProc.running)
      helperProc.signal(15)
    if (noteProc.running)
      noteProc.signal(15)
  }

  IpcHandler {
    target: "io.github.07dcolem.meeting-clipboard"

    function join(): void {
      root.scan()
    }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    slotSize: Style.bar.iconSlot
    foreground: root.ink
    iconComponent: Component {
      Item {}
    }
    active: root.popupOpen || root.busy
    tooltipText: "Meeting clipboard"

    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) {
        root.showSettings()
        return
      }
      if (mouseButton === Qt.LeftButton)
        root.scan()
    }

    LogoGlyph {
      anchors.centerIn: parent
      width: 15
      height: 15
      fillContent: true
      enabled: false
      color: button.active && button.useActiveColor ? button.activeColor : button.foreground
      scale: button.pressScale
    }
  }

  PopupCard {
    id: popup
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.popupOpen
    // Wide enough for a 120px setting label plus the longest option row
    // (Teams app / Browser / Web app) inside the card padding.
    contentWidth: popup.fittedContentWidth(Style.space(440))
    contentHeight: popup.fittedContentHeight(panel.implicitHeight, Style.space(520))

    // MeetingPanel: import qs.Ui already binds the name Panel to the shell type.
    MeetingPanel {
      id: panel
      width: parent.width
      height: parent.height
      host: root
    }
  }
}
