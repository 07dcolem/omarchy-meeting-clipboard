import QtQuick
import qs.Commons
import qs.Ui

// Confirmation and settings. This item never reads the clipboard.
Item {
  id: root

  property var host: null
  readonly property string view: host ? host.view : "confirm"
  readonly property var rows: host ? host.rows : []
  readonly property string noticeText: host ? host.noticeText : ""
  readonly property color ink: host && host.ink ? host.ink : Commons.Color.foreground
  readonly property bool singleJoin: rows.length === 1 && rows[0] && !rows[0].choice

  implicitWidth: Math.max(headerColumn.implicitWidth, settingsColumn.implicitWidth)
  implicitHeight: headerColumn.implicitHeight + (root.view === "settings" ? settingsFlick.anchors.topMargin + settingsColumn.implicitHeight : 0)

  Column {
    id: headerColumn
    width: parent.width
    spacing: Style.space(8)

    Row {
      width: parent.width
      spacing: Style.space(8)

      LogoGlyph {
        width: Style.space(28)
        height: Style.space(28)
        fillContent: true
        color: root.ink
      }

      Text {
        textFormat: Text.PlainText
        text: "Meeting clipboard"
        color: root.ink
        font.family: Style.font.family
        font.pixelSize: Style.font.body
        font.bold: true
        anchors.verticalCenter: parent.verticalCenter
      }
    }

    Text {
      textFormat: Text.PlainText
      width: parent.width
      visible: root.view === "confirm" && root.noticeText !== ""
      text: root.noticeText
      wrapMode: Text.WordWrap
      color: root.ink
      font.family: Style.font.family
      font.pixelSize: Style.font.bodySmall
    }

    Column {
      width: parent.width
      spacing: Style.space(6)
      visible: root.view === "confirm" && root.rows.length > 0

      Repeater {
        model: root.rows

        Column {
          width: parent.width
          spacing: Style.space(6)

          Text {
            textFormat: Text.PlainText
            width: parent.width
            visible: root.singleJoin && !modelData.choice
            text: modelData.line
            wrapMode: Text.WordWrap
            color: root.ink
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
          }

          Button {
            visible: !modelData.choice && !root.singleJoin
            text: modelData.line
            width: parent.width
            onClicked: root.host.joinRow(modelData.index, "")
          }

          Text {
            textFormat: Text.PlainText
            visible: modelData.choice
            text: "Which app is this meeting id for?"
            color: root.ink
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
          }

          Flow {
            width: parent.width
            spacing: Style.space(6)
            visible: modelData.choice

            Button {
              text: "Zoom"
              onClicked: root.host.joinRow(modelData.index, "zoom")
            }
            Button {
              text: "Teams"
              onClicked: root.host.joinRow(modelData.index, "teams")
            }
            Button {
              text: "GoTo"
              onClicked: root.host.joinRow(modelData.index, "goto")
            }
          }
        }
      }
    }

    Flow {
      width: parent.width
      spacing: Style.space(6)
      visible: root.view === "confirm"

      Button {
        text: "Join"
        visible: root.singleJoin
        onClicked: root.host.joinRow(root.rows[0].index, "")
      }
      Button {
        text: "Settings"
        onClicked: root.host.showSettings()
      }
      Button {
        text: "Cancel"
        onClicked: root.host.close()
      }
    }
  }

  Flickable {
    id: settingsFlick
    visible: root.view === "settings"
    anchors.left: parent.left
    anchors.right: parent.right
    anchors.top: headerColumn.bottom
    anchors.topMargin: Style.space(6)
    anchors.bottom: parent.bottom
    clip: true
    contentWidth: width
    contentHeight: settingsColumn.implicitHeight
    interactive: contentHeight > height
    flickableDirection: Flickable.VerticalFlick

    Column {
      id: settingsColumn
      width: settingsFlick.width
      spacing: Style.space(4)

      Repeater {
        model: root.host ? root.host.spec : []

        Row {
          id: settingRow
          width: parent.width
          spacing: Style.space(8)
          // The inner repeater's modelData is one option. The setting key
          // stays on this row so a click cannot write the wrong key.
          readonly property string settingKey: modelData.key
          readonly property var settingOptions: modelData.options

          Text {
            textFormat: Text.PlainText
            width: Style.space(120)
            text: settingRow.settingKey === "bareIdPlatform" ? "Bare meeting IDs" : modelData.label
            elide: Text.ElideRight
            color: root.ink
            font.family: Style.font.family
            font.pixelSize: Style.font.caption
            anchors.verticalCenter: parent.verticalCenter
          }

          Row {
            spacing: Style.space(6)

            Repeater {
              model: settingRow.settingOptions

              Button {
                text: modelData.label
                selected: root.host && root.host.revision >= 0 && root.host.token(settingRow.settingKey) === modelData.value
                onClicked: root.host.persist(settingRow.settingKey, modelData.value)
              }
            }
          }
        }
      }

      Flow {
        width: parent.width
        spacing: Style.space(6)

        Button {
          text: "Meetings"
          visible: root.rows.length > 0
          onClicked: root.host.showConfirm()
        }
        Button {
          text: "Close"
          onClicked: root.host.close()
        }
      }
    }
  }
}
