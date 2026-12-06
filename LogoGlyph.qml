import QtQuick
import QtQuick.Shapes
import qs.Commons

// Glyph only: clipboard, clip, and camera. No tile, no text.
// Coordinates are the logo.svg paths, with the background tile left out.
Item {
  id: root

  property color color: Commons.Color.foreground
  property bool fillContent: false

  implicitWidth: Style.font.display * 2
  implicitHeight: Style.font.display * 2

  // Outer edge of the clip and the body stroke, in the 256 viewBox.
  readonly property real inkLeft: 66
  readonly property real inkTop: 58
  readonly property real inkRight: 190
  readonly property real inkBottom: 214
  readonly property real inkWidth: inkRight - inkLeft
  readonly property real inkHeight: inkBottom - inkTop

  readonly property real fit: fillContent && inkWidth > 0 && inkHeight > 0
    ? Math.min(width / inkWidth, height / inkHeight) : 0
  readonly property real ux: fillContent ? fit : width / 256
  readonly property real uy: fillContent ? fit : height / 256
  readonly property real ox: fillContent ? (width - inkWidth * fit) / 2 - inkLeft * fit : 0
  readonly property real oy: fillContent ? (height - inkHeight * fit) / 2 - inkTop * fit : 0
  readonly property real unit: Math.min(ux, uy)

  Rectangle {
    x: root.ox + 104 * root.ux
    y: root.oy + 58 * root.uy
    width: 48 * root.ux
    height: 28 * root.uy
    radius: 10 * root.unit
    color: root.color
    antialiasing: true
  }

  Rectangle {
    x: root.ox + 72 * root.ux - root.bodyStroke / 2
    y: root.oy + 74 * root.uy - root.bodyStroke / 2
    width: 112 * root.ux + root.bodyStroke
    height: 134 * root.uy + root.bodyStroke
    radius: 20 * root.unit + root.bodyStroke / 2
    color: "transparent"
    border.width: root.bodyStroke
    border.color: root.color
    antialiasing: true
  }

  Rectangle {
    x: root.ox + 94 * root.ux - root.cameraStroke / 2
    y: root.oy + 120 * root.uy - root.cameraStroke / 2
    width: 44 * root.ux + root.cameraStroke
    height: 38 * root.uy + root.cameraStroke
    radius: 9 * root.unit + root.cameraStroke / 2
    color: "transparent"
    border.width: root.cameraStroke
    border.color: root.color
    antialiasing: true
  }

  readonly property real bodyStroke: 12 * unit
  readonly property real cameraStroke: 10 * unit

  Shape {
    anchors.fill: parent
    ShapePath {
      strokeColor: root.color
      strokeWidth: 6 * root.unit
      fillColor: root.color
      joinStyle: ShapePath.RoundJoin
      capStyle: ShapePath.RoundCap
      startX: root.ox + 146 * root.ux
      startY: root.oy + 130 * root.uy
      PathLine { x: root.ox + 166 * root.ux; y: root.oy + 118 * root.uy }
      PathLine { x: root.ox + 166 * root.ux; y: root.oy + 160 * root.uy }
      PathLine { x: root.ox + 146 * root.ux; y: root.oy + 148 * root.uy }
      PathLine { x: root.ox + 146 * root.ux; y: root.oy + 130 * root.uy }
    }
  }
}
