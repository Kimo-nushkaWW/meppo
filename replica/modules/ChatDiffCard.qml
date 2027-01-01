pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import Quickshell

Rectangle {
    id: root
    property var theme: ({})
    property string file: ""
    property string diff: ""
    property bool expanded: false
    readonly property var diffLines: root.cleanLines()
    readonly property string displayFile: root.file || root.findFile()
    readonly property string stats: {
        let added = 0
        let removed = 0
        for (const line of root.diffLines) {
            if (line.startsWith("+") && !line.startsWith("+++")) added++
            if (line.startsWith("-") && !line.startsWith("---")) removed++
        }
        return "+" + added + " / -" + removed
    }

    signal copyRequested(string text)
    signal applyRequested()
    signal rejectRequested()
    signal openRequested(string file)
    signal toggleRequested()

    function cleanLines() {
        const fence = String.fromCharCode(96).repeat(3)
        return String(root.diff || "").replace(/\r/g, "").split("\n").map((line) => line.replace(/^\s*•\s?/, "")).filter((line) => !line.startsWith(fence) && !/^diff --git /.test(line) && !/^index /.test(line) && !/^\[[^\]]+\]$/.test(line))
    }

    function findFile() {
        const text = String(root.diff || "")
        let match = text.match(/^\s*•?\s*\[([^\]]+)\]$/m)
        if (!match) match = text.match(/^\+\+\+\s+(?:a\/|b\/)?([^\s]+)$/m)
        if (!match) match = text.match(/^---\s+(?:a\/|b\/)?([^\s]+)$/m)
        return match ? match[1] : "Proposed changes"
    }

    radius: 7
    color: root.theme.surface_container
    border.width: 1
    border.color: root.theme.outline
    implicitHeight: 30 + (root.expanded ? content.implicitHeight + 10 : 0)

    Column {
        width: parent.width

        Item {
            width: parent.width
            height: 30

            MouseArea {
                anchors.fill: parent
                onClicked: root.toggleRequested()
            }

            RowLayout {
                id: header
                anchors.fill: parent
                anchors.leftMargin: 20
                anchors.rightMargin: 10
                spacing: 8

                Text { text: root.expanded ? "▾" : "▸"; color: root.theme.primary; font.pixelSize: 14; verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter; Layout.preferredWidth: 14; Layout.leftMargin: 8 }
                Text { Layout.fillWidth: true; text: root.displayFile; color: root.theme.foreground; font.pixelSize: 11; elide: Text.ElideMiddle }
                Text { text: root.stats; color: root.theme.tertiary; font.pixelSize: 10 }
                Text {
                    z: 2
                    text: "Copy"
                    color: root.theme.primary
                    font.pixelSize: 10
                    MouseArea { anchors.fill: parent; onClicked: root.copyRequested(root.diff) }
                }
            }
        }

        Column {
            id: content
            visible: root.expanded
            width: parent.width - 16
            x: 8
            spacing: 1

            Repeater {
                model: root.diffLines
                delegate: Rectangle {
                    id: lineDelegate
                    required property string modelData
                    width: parent.width
                    implicitHeight: lineText.implicitHeight + 5
                    color: root.theme.surface
                    Rectangle {
                        width: 3
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        color: lineDelegate.modelData.startsWith("+") && !lineDelegate.modelData.startsWith("+++") ? root.theme.tertiary : (lineDelegate.modelData.startsWith("-") && !lineDelegate.modelData.startsWith("---") ? root.theme.error : root.theme.outline)
                    }
                    Text {
                        id: lineText
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.leftMargin: 9
                        anchors.rightMargin: 5
                        anchors.top: parent.top
                        anchors.topMargin: 2
                        text: lineDelegate.modelData
                        textFormat: Text.PlainText
                        color: lineDelegate.modelData.startsWith("+") && !lineDelegate.modelData.startsWith("+++") ? root.theme.tertiary : (lineDelegate.modelData.startsWith("-") && !lineDelegate.modelData.startsWith("---") ? root.theme.error : root.theme.muted)
                        font.family: "monospace"
                        font.pixelSize: 11
                        wrapMode: Text.WrapAnywhere
                    }
                }
            }

            Row {
                spacing: 9
                topPadding: 5
                Text { text: "Open"; color: root.theme.primary; font.pixelSize: 10; MouseArea { anchors.fill: parent; onClicked: { if (root.displayFile && root.displayFile !== "Proposed changes") Quickshell.execDetached(["codium", root.displayFile]); root.openRequested(root.displayFile) } } }
                Text { text: "Apply"; color: root.theme.tertiary; font.pixelSize: 10; MouseArea { anchors.fill: parent; onClicked: root.applyRequested() } }
                Text { text: "Reject"; color: root.theme.error; font.pixelSize: 10; MouseArea { anchors.fill: parent; onClicked: root.rejectRequested() } }
            }
        }
    }
}
