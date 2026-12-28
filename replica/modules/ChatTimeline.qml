import QtQuick
import QtQuick.Layouts

Rectangle {
    id: root
    property var theme: ({})
    property var entries: []
    property bool expanded: false
    property bool running: false
    property bool paused: false
    property real expansionProgress: 0
    readonly property int entryCount: typeof root.entries.count === "number" ? root.entries.count : (root.entries.length || 0)

    signal hintRequested()
    signal cancelRequested()
    signal pauseRequested()
    signal resumeRequested()
    signal toggleRequested()

    Behavior on expansionProgress {
        NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
    }
    Behavior on implicitHeight {
        NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
    }
    onExpandedChanged: root.expansionProgress = root.expanded ? 1 : 0
    Component.onCompleted: root.expansionProgress = root.expanded ? 1 : 0

    color: root.theme.surface_container
    radius: 6
    visible: root.entryCount > 0
    opacity: root.entryCount > 0 ? 1 : 0
    implicitHeight: root.entryCount > 0 ? header.height + root.expansionProgress * Math.min(168, Math.max(1, root.entryCount) * 22 + 8) : 0
    clip: true
    Behavior on opacity { NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }

    RowLayout {
        id: header
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 30
        anchors.leftMargin: 9
        anchors.rightMargin: 8
        spacing: 6

        Text { text: root.expanded ? "▾" : "▸"; color: root.theme.primary; font.pixelSize: 11 }
        Text { text: "Actions · " + root.entryCount; color: root.theme.foreground; font.pixelSize: 9 }
        Text { Layout.fillWidth: true; text: root.running ? (root.paused ? "Paused" : "Inspecting files") : "Complete"; color: root.running ? root.theme.secondary : root.theme.muted; font.pixelSize: 8; elide: Text.ElideRight }
        Text { visible: root.running; text: "Hint"; color: root.theme.primary; font.pixelSize: 8; MouseArea { anchors.fill: parent; onClicked: root.hintRequested() } }
        Text { visible: root.running; text: root.paused ? "Resume" : "Pause"; color: root.theme.primary; font.pixelSize: 8; MouseArea { anchors.fill: parent; onClicked: root.paused ? root.resumeRequested() : root.pauseRequested() } }
        Text { visible: root.running; text: "Stop"; color: root.theme.error; font.pixelSize: 8; MouseArea { anchors.fill: parent; onClicked: root.cancelRequested() } }
        MouseArea { z: -1; anchors.fill: parent; onClicked: root.toggleRequested() }
    }

    ListView {
        visible: root.expansionProgress > 0.001
        opacity: root.expansionProgress
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: header.bottom
        anchors.bottom: parent.bottom
        anchors.margins: 8
        clip: true
        model: root.entries
        delegate: RowLayout {
            width: ListView.view.width
            height: 21
            spacing: 7
            Text { text: modelData.stage || "step"; color: root.theme.primary; font.pixelSize: 8 }
            Text { Layout.fillWidth: true; text: modelData.activityText || modelData.message || ""; color: root.theme.muted; font.pixelSize: 8; elide: Text.ElideRight }
            Text { text: modelData.duration ? String(modelData.duration) + "s" : ""; color: root.theme.muted; font.pixelSize: 8 }
        }
    }
}
