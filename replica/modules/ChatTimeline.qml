import QtQuick
import QtQuick.Layouts

Item {
    id: root
    property var theme: ({})
    property var entries: []
    property bool expanded: false
    property bool running: false
    property bool paused: false
    property real expansionProgress: 0
    property real topSpacing: 9
    property real bottomSpacing: 4
    readonly property int entryCount: root.entries && typeof root.entries.count === "number"
        ? root.entries.count
        : (root.entries && typeof root.entries.length === "number" ? root.entries.length : 0)
    readonly property var latestEntry: root.entryCount > 0 ? root.entryAt(root.entryCount - 1) : ({})
    readonly property string latestText: root.entryText(root.latestEntry)
    readonly property string latestStage: String(root.latestEntry.stage || "step")
    readonly property real detailsHeight: Math.min(168, Math.max(1, root.entryCount) * 22 + 8)

    signal hintRequested()
    signal cancelRequested()
    signal pauseRequested()
    signal resumeRequested()
    signal toggleRequested()

    function entryAt(index) {
        if (!root.entries || index < 0) return ({})
        if (typeof root.entries.get === "function") return root.entries.get(index) || ({})
        return root.entries[index] || ({})
    }

    function entryText(entry) {
        if (!entry) return ""
        const detail = String(entry.detail || entry.summary || "").trim()
        const message = String(entry.activityText || entry.message || "").trim()
        return detail && message && detail !== message ? message + " · " + detail : (detail || message)
    }

    function entryDuration(entry) {
        const value = Number(entry && entry.duration)
        return Number.isFinite(value) && value > 0 ? value.toFixed(value % 1 ? 1 : 0) + "s" : ""
    }

    Behavior on expansionProgress {
        NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
    }
    Behavior on implicitHeight {
        NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
    }
    onExpandedChanged: root.expansionProgress = root.expanded ? 1 : 0
    Component.onCompleted: root.expansionProgress = root.expanded ? 1 : 0

    visible: root.entryCount > 0 || root.running
    opacity: root.visible ? 1 : 0
    implicitHeight: root.visible ? root.topSpacing + card.implicitHeight + root.bottomSpacing : 0
    Behavior on opacity { NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }

    Rectangle {
        id: card
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: root.topSpacing
        implicitHeight: headerRow.height + root.expansionProgress * root.detailsHeight
        height: implicitHeight
        color: root.theme.surface_container
        radius: 6
        clip: true

        MouseArea {
            z: -1
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: headerRow.height
            onClicked: root.toggleRequested()
        }

        RowLayout {
            id: headerRow
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: 30
            anchors.leftMargin: 9
            anchors.rightMargin: 8
            spacing: 6

            Text { text: root.expanded ? "▾" : "▸"; color: root.theme.primary; font.pixelSize: 11 }
            Text { text: "Actions · " + root.entryCount; color: root.theme.foreground; font.pixelSize: 9 }
            Text {
                visible: root.running
                text: "●"
                color: root.theme.primary
                font.pixelSize: 8
                opacity: 0.35
                SequentialAnimation on opacity {
                    running: root.running
                    loops: Animation.Infinite
                    NumberAnimation { to: 1; duration: 520; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 0.35; duration: 520; easing.type: Easing.InOutSine }
                }
            }
            Text {
                Layout.fillWidth: true
                text: root.running
                    ? (root.paused ? "Пауза · " + (root.latestText || "ожидаю") : (root.latestText || "Работаю…"))
                    : (root.latestText || "Готово")
                color: root.running ? root.theme.secondary : root.theme.muted
                font.pixelSize: 8
                elide: Text.ElideRight
            }
            Text { visible: root.running; text: "Hint"; color: root.theme.primary; font.pixelSize: 8; MouseArea { anchors.fill: parent; onClicked: root.hintRequested() } }
            Text { visible: root.running; text: root.paused ? "Resume" : "Pause"; color: root.theme.primary; font.pixelSize: 8; MouseArea { anchors.fill: parent; onClicked: root.paused ? root.resumeRequested() : root.pauseRequested() } }
            Text { visible: root.running; text: "Stop"; color: root.theme.error; font.pixelSize: 8; MouseArea { anchors.fill: parent; onClicked: root.cancelRequested() } }
        }

        ListView {
            id: details
            visible: root.expansionProgress > 0.001 && root.entryCount > 0
            opacity: root.expansionProgress
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: headerRow.bottom
            anchors.bottom: parent.bottom
            anchors.leftMargin: 8
            anchors.rightMargin: 8
            anchors.bottomMargin: 8
            clip: true
            model: root.entries
            delegate: RowLayout {
                id: entryRow
                required property int index
                readonly property var entry: root.entryAt(entryRow.index)
                width: details.width
                height: 21
                spacing: 7
                Text { text: String(entryRow.entry.stage || "step"); color: root.theme.primary; font.pixelSize: 8 }
                Text { Layout.fillWidth: true; text: root.entryText(entryRow.entry); color: root.theme.muted; font.pixelSize: 8; elide: Text.ElideRight }
                Text { text: root.entryDuration(entryRow.entry); color: root.theme.muted; font.pixelSize: 8 }
            }
            onCountChanged: details.positionViewAtEnd()
            Component.onCompleted: details.positionViewAtEnd()
        }
    }
}
