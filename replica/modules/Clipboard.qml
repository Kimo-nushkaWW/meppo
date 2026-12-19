pragma ComponentBehavior: Bound

import Quickshell.Io
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: root
    property var theme: ({})
    property string query: ""
    property var items: []
    spacing: 8
    signal closeRequested()

    onVisibleChanged: {
        if (root.visible) {
            root.forceActiveFocus();
            searchInput.forceActiveFocus();
            listProc.running = true;
        }
    }
    Component.onCompleted: root.forceActiveFocus()
    Keys.onEscapePressed: root.closeRequested()

    Process {
        id: listProc
        command: ["cliphist", "list"]
        stdout: StdioCollector {
            onStreamFinished: {
                root.items = (this.text || "").trim().split("\n");
            }
        }
        running: true
    }

    Process {
        id: decodeProc
        function copy(item) {
            const id = (item || "").split("\t")[0];
            decodeProc.command = ["sh", "-c", "cliphist decode <<< '" + id + "' | wl-copy"];
            decodeProc.running = true;
            root.closeRequested();
        }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 40
        color: root.theme.surface_container !== undefined ? root.theme.surface_container : "#1e2230"
        radius: 8
        border.color: root.theme.primary !== undefined ? root.theme.primary : "#78689d"
        border.width: 1

        TextInput {
            id: searchInput
            anchors.fill: parent
            anchors.margins: 10
            color: root.theme.foreground !== undefined ? root.theme.foreground : "#ffffff"
            font.family: "Monocraft"
            font.pixelSize: 12
            focus: true
            onTextChanged: root.query = searchInput.text
            Keys.onPressed: (event) => {
                if (event.key === Qt.Key_Escape) root.closeRequested();
                if (event.key === Qt.Key_Down) listView.forceActiveFocus();
            }
        }
    }

    ListView {
        id: listView
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        model: root.items
        delegate: Rectangle {
            id: delegateItem
            required property string modelData
            required property int index
            readonly property bool matches: root.query === "" || delegateItem.modelData.toLowerCase().indexOf(root.query.toLowerCase()) !== -1

            width: listView.width
            Layout.preferredHeight: delegateItem.matches ? 36 : 0
            visible: delegateItem.matches
            color: delegateItem.ListView.isCurrentItem ? (root.theme.surface_container_high !== undefined ? root.theme.surface_container_high : "#2a263d") : "transparent"
            radius: 6

            Text {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                text: delegateItem.modelData
                color: root.theme.foreground !== undefined ? root.theme.foreground : "#ffffff"
                font.family: "Monocraft"
                font.pixelSize: 11
                elide: Text.ElideRight
                verticalAlignment: Text.AlignVCenter
            }

            MouseArea {
                anchors.fill: parent
                onClicked: decodeProc.copy(delegateItem.modelData)
            }
        }

        Keys.onPressed: (event) => {
            if (event.key === Qt.Key_Return && listView.currentIndex >= 0 && listView.currentIndex < root.items.length) {
                decodeProc.copy(root.items[listView.currentIndex]);
            }
            if (event.key === Qt.Key_Escape) root.closeRequested();
        }
    }
}
