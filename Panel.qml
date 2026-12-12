import QtQuick
import QtQuick.Controls
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

// Startup applications, searchable and switchable from the bar.
//
// autostart.py beside this file reads and writes the entries: XDG autostart
// files (a per-user Hidden=true override) and Hyprland autostart.lua lines.
// The list is read each time the panel opens, so an idle panel runs nothing.
// The search field holds the keyboard: typing filters, Up/Down move the
// cursor, Enter switches the entry under it, Escape clears and then closes.
Panel {
  id: root
  moduleName: "kayra.autostart"
  ipcTarget: "kayra.autostart"
  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  readonly property string helperPath: String(Qt.resolvedUrl("autostart.py")).replace(/^file:\/\//, "")
  // Every helper run has a deadline, so a stuck read or a held lock can
  // never leave the panel waiting: timeout ends it and onExited reports it.
  readonly property var helperCommand: ["timeout", "-k", "1", "5", "python3", "-I", helperPath]
  // More entries than any real system has; the rest are not shown.
  readonly property int maxEntries: 1000

  property var entries: []
  property string query: ""
  property int cursorIndex: 0
  property bool loading: false
  property string errorText: ""
  // Switches waiting for the helper, run one at a time: [{ id, on }].
  property var pending: []

  readonly property var filtered: {
    var q = root.query.trim().toLowerCase()
    if (q === "") return root.entries
    return root.entries.filter(function(e) {
      return e.name.toLowerCase().indexOf(q) !== -1 || e.command.toLowerCase().indexOf(q) !== -1
    })
  }
  readonly property int enabledCount: root.entries.filter(function(e) { return e.enabled }).length

  readonly property color foreground: bar ? bar.foreground : Commons.Color.foreground
  readonly property color dim: Qt.darker(foreground, 1.55)
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  onOpenedChanged: {
    if (!opened) return
    root.query = ""
    root.cursorIndex = 0
    root.errorText = ""
    root.reload()
  }
  onFilteredChanged: root.cursorIndex = Math.max(0, Math.min(root.cursorIndex, root.filtered.length - 1))

  function reload() {
    if (listProc.running) return
    root.loading = true
    listProc.command = root.helperCommand.concat(["list"])
    listProc.running = true
  }

  function applyList(text) {
    var parsed = []
    try { parsed = JSON.parse(text) } catch (e) { parsed = [] }
    if (!Array.isArray(parsed)) parsed = []
    root.entries = parsed.slice(0, root.maxEntries).filter(function(e) {
      return e && typeof e.id === "string" && typeof e.name === "string"
    }).map(function(e) {
      return { id: e.id, source: e.source === "hypr" ? "hypr" : "xdg", name: e.name,
               command: String(e.command || ""), enabled: e.enabled === true }
    }).sort(function(a, b) { return a.name.toLowerCase().localeCompare(b.name.toLowerCase()) })
  }

  function switchEntry(entry) {
    if (!entry) return
    var on = !entry.enabled
    // Thrown at once so the switch answers the click; the reload after the
    // helper finishes puts back whatever really happened.
    root.entries = root.entries.map(function(e) {
      return e.id === entry.id ? Object.assign({}, e, { enabled: on }) : e
    })
    root.pending = root.pending.concat([{ id: entry.id, name: entry.name, on: on }])
    root.runNext()
  }

  function runNext() {
    if (setProc.running || root.pending.length === 0) return
    var next = root.pending[0]
    setProc.current = next
    setProc.command = root.helperCommand.concat(["set", next.id, next.on ? "on" : "off"])
    setProc.running = true
  }

  function moveCursor(dy) {
    if (root.filtered.length === 0) return
    root.cursorIndex = Math.max(0, Math.min(root.filtered.length - 1, root.cursorIndex + dy))
    if (panel.loadedContent) panel.loadedContent.revealCursor()
  }

  Process {
    id: listProc
    running: false
    stdout: StdioCollector { id: listOut; waitForEnd: true }
    onExited: function(exitCode) {
      root.loading = false
      if (exitCode === 0) root.applyList(String(listOut.text || ""))
      else root.errorText = strings.t("loadFailed")
    }
  }

  Process {
    id: setProc
    property var current: null
    running: false
    onExited: function(exitCode) {
      if (exitCode !== 0 && current) root.errorText = strings.t("failed").arg(current.name)
      root.pending = root.pending.slice(1)
      current = null
      if (root.pending.length > 0) root.runNext()
      else root.reload()
    }
  }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "\u{F14DE}"
    tooltipText: strings.t("tooltip")
    onPressed: function(b) { root.toggle() }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: panel.loadedContent ? panel.loadedContent.searchField : null
    contentWidth: panel.fittedContentWidth(Style.space(420))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight, Style.space(560))

    content: Item {
      id: body
      property alias searchField: search
      implicitHeight: header.implicitHeight + search.height + listBox.height + footer.implicitHeight + Style.space(10) * 3
      anchors.fill: parent

      function revealCursor() {
        var row = rows.itemAt(root.cursorIndex)
        if (!row) return
        if (row.y < flick.contentY) flick.contentY = row.y
        else if (row.y + row.height > flick.contentY + flick.height)
          flick.contentY = row.y + row.height - flick.height
      }

      Item {
        id: header
        width: parent.width
        implicitHeight: title.implicitHeight

        Text {
          id: title
          anchors.left: parent.left
          textFormat: Text.PlainText
          text: strings.t("title")
          color: root.foreground
          font.family: root.fontFamily
          font.pixelSize: Style.font.subtitle
          font.bold: true
        }
        Text {
          anchors.right: parent.right
          anchors.baseline: title.baseline
          textFormat: Text.PlainText
          text: root.entries.length === 0 ? "" : strings.tn("count", root.entries.length)
            .arg(Commons.I18n.formatNumber(root.enabledCount))
            .arg(Commons.I18n.formatNumber(root.entries.length))
          color: root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.caption
        }
      }

      TextField {
        id: search
        y: header.implicitHeight + Style.space(10)
        width: parent.width
        placeholderText: strings.t("search")
        text: root.query
        onTextEdited: root.query = text
        Keys.onPressed: function(event) {
          if (event.key === Qt.Key_Down) { root.moveCursor(1); event.accepted = true }
          else if (event.key === Qt.Key_Up) { root.moveCursor(-1); event.accepted = true }
          else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            root.switchEntry(root.filtered[root.cursorIndex]); event.accepted = true
          } else if (event.key === Qt.Key_Escape) {
            if (root.query !== "") { root.query = ""; search.text = "" } else root.close()
            event.accepted = true
          } else if (event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab) {
            root.switchPanel(event.key === Qt.Key_Tab ? 1 : -1); event.accepted = true
          }
        }
      }

      Item {
        id: listBox
        y: search.y + search.height + Style.space(10)
        width: parent.width
        height: Math.min(Style.space(420), Math.max(Style.space(40), rowsColumn.implicitHeight))

        Text {
          anchors.centerIn: parent
          visible: !root.loading && root.filtered.length === 0
          textFormat: Text.PlainText
          text: root.query.trim() === "" ? strings.t("empty") : strings.t("noMatch").arg(root.query.trim())
          color: root.dim
          font.family: root.fontFamily
          font.pixelSize: Style.font.body
        }

        Flickable {
          id: flick
          anchors.fill: parent
          contentWidth: width
          contentHeight: rowsColumn.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          flickableDirection: Flickable.VerticalFlick
          interactive: contentHeight > height
          ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

          Column {
            id: rowsColumn
            width: flick.width
            spacing: Style.space(4)

            Repeater {
              id: rows
              model: root.filtered

              Toggle {
                required property var modelData
                required property int index
                width: rowsColumn.width
                label: modelData.name
                description: (modelData.source === "hypr" ? strings.t("hyprland") + " · " : "") + modelData.command
                checked: modelData.enabled
                hasCursor: index === root.cursorIndex
                foreground: root.foreground
                fontFamily: root.fontFamily
                onClicked: { root.cursorIndex = index; root.switchEntry(modelData); search.forceActiveFocus() }
                onHovered: function(isHovered) { if (isHovered) root.cursorIndex = index }
              }
            }
          }
        }
      }

      Text {
        id: footer
        y: listBox.y + listBox.height + Style.space(10)
        width: parent.width
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
        text: root.errorText !== "" ? root.errorText : strings.t("hint")
        color: root.errorText !== "" ? (root.bar ? root.bar.urgent : Commons.Color.urgent) : root.dim
        font.family: root.fontFamily
        font.pixelSize: Style.font.caption
      }
    }
  }
}
