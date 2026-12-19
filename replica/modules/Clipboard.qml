pragma ComponentBehavior: Bound

import Quickshell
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

    function refreshList() {
        listProc.running = false;
        listProc.running = true;
    }

    function copyEntry(rawLine) {
        const idx = rawLine.indexOf("\t");
        const entryId = idx > 0 ? rawLine.slice(0, idx) : rawLine.trim();
        if (!entryId) return;
        Quickshell.execDetached(["sh", "-c", "printf %s \"$1\" | cliphist decode | wl-copy", "sh", entryId]);
        root.closeRequested();
    }

    function previewUrl(rawLine) {
        const idx = rawLine.indexOf("\t");
        const entryId = idx > 0 ? rawLine.slice(0, idx) : "";
        const body = idx > 0 ? rawLine.slice(idx + 1) : rawLine;
        const m = body.match(/\[\[\s*binary data\s+.*?\s+(png|jpg|jpeg|webp|bmp|gif)(?:\s+\d+x\d+)?\s*\]\]/i);
        if (!entryId || !m) return "";
        const ext = m[1].toLowerCase();
        const out = "/tmp/replica-clip-" + entryId + "." + ext;
        return root.decodedImages[entryId] === true ? "file://" + out : "";
    }

    property var decodedImages: ({})
    property string rawListText: ""
    property int decodeGeneration: 0
    property var batchLinesByGeneration: ({})

    function decodeImagesBatch(rawText) {
        decoderProc.running = false;
        root.decodeGeneration += 1;
        const lines = rawText ? rawText.split("\n") : [];
        const generation = root.decodeGeneration;
        root.batchLinesByGeneration[generation] = lines;
        let cmds = [];
        for (let i = 0; i < lines.length; i++) {
            const line = lines[i];
            const idx = line.indexOf("\t");
            const entryId = idx > 0 ? line.slice(0, idx) : "";
            const body = idx > 0 ? line.slice(idx + 1) : line;
            const m = body.match(/\[\[\s*binary data\s+.*?\s+(png|jpg|jpeg|webp|bmp|gif)(?:\s+\d+x\d+)?\s*\]\]/i);
            if (entryId && m) {
                const ext = m[1].toLowerCase();
                const out = "/tmp/replica-clip-" + entryId + "." + ext;
                cmds.push('[ -s "' + out + '" ] || { printf %s "' + entryId + '" | cliphist decode > "' + out + '"; }; if [ -s "' + out + '" ]; then printf "%s\\n" "' + entryId + '"; fi');
            }
        }
        if (cmds.length > 0) {
            decoderProc.command = ["sh", "-c", "printf '__replica_generation_" + generation + "__\\n'; " + cmds.join("; ")];
            decoderProc.running = true;
        } else {
            root.decodedImages = {};
            root.items = lines;
        }
    }

    onVisibleChanged: {
        if (root.visible) {
            root.query = "";
            searchInput.text = "";
            root.forceActiveFocus();
            searchInput.forceActiveFocus();
            root.refreshList();
        }
    }
    Component.onCompleted: {
        root.forceActiveFocus();
        root.refreshList();
    }
    Keys.onEscapePressed: root.closeRequested()

    Process {
        id: listProc
        command: ["cliphist", "list"]
        stdout: StdioCollector {
            onStreamFinished: {
                root.rawListText = this.text || "";
                root.decodeImagesBatch(root.rawListText);
            }
        }
    }

    Process {
        id: decoderProc
        command: ["true"]
        stdout: StdioCollector {
            onStreamFinished: {
                const output = (this.text || "").trim();
                const outputLines = output ? output.split("\n") : [];
                const marker = outputLines.shift() || "";
                const match = marker.match(/^__replica_generation_(\d+)__$/);
                if (!match || Number(match[1]) !== root.decodeGeneration) return;
                const ids = outputLines;
                let map = {};
                for (let i = 0; i < ids.length; i++) {
                    const entryId = ids[i].trim();
                    if (entryId) map[entryId] = true;
                }
                root.decodedImages = map;
                const batchLines = root.batchLinesByGeneration[match[1]] || [];
                root.items = batchLines.filter(line => line !== "");
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 38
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

        Rectangle {
            Layout.preferredWidth: 68
            Layout.preferredHeight: 38
            radius: 8
            color: root.theme.surface_container !== undefined ? root.theme.surface_container : "#1e2230"
            border.color: root.theme.outline !== undefined ? root.theme.outline : "#475569"
            border.width: 1

            Text {
                anchors.centerIn: parent
                text: "Clear"
                color: root.theme.foreground !== undefined ? root.theme.foreground : "#cbd5e1"
                font.family: "Monocraft"
                font.pixelSize: 11
            }

            MouseArea {
                anchors.fill: parent
                onClicked: {
                    Quickshell.execDetached(["cliphist", "wipe"]);
                    root.items = [];
                }
            }
        }
    }

    Text {
        visible: root.items.length === 0
        Layout.fillWidth: true
        Layout.topMargin: 24
        horizontalAlignment: Text.AlignHCenter
        text: "История буфера обмена пуста"
        color: root.theme.foreground !== undefined ? root.theme.foreground : "#94a3b8"
        font.family: "Monocraft"
        font.pixelSize: 12
    }

    ListView {
        id: listView
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 4
        model: root.items

        delegate: Rectangle {
            id: delegateItem
            required property string modelData
            required property int index
            readonly property int tabIdx: delegateItem.modelData.indexOf("\t")
            readonly property string displayBody: delegateItem.tabIdx > 0 ? delegateItem.modelData.slice(delegateItem.tabIdx + 1) : delegateItem.modelData
            readonly property string imgSource: root.previewUrl(delegateItem.modelData)
            readonly property bool matches: root.query === "" || delegateItem.displayBody.toLowerCase().indexOf(root.query.toLowerCase()) !== -1

            width: listView.width
            height: delegateItem.matches ? (delegateItem.imgSource !== "" ? 76 : 38) : 0
            visible: delegateItem.matches
            color: delegateItem.ListView.isCurrentItem ? (root.theme.surface_container_high !== undefined ? root.theme.surface_container_high : "#2a263d") : (root.theme.surface_container !== undefined ? root.theme.surface_container : "#181b26")
            radius: 6

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                spacing: 10

                Image {
                    visible: delegateItem.imgSource !== ""
                    Layout.preferredWidth: 96
                    Layout.preferredHeight: 62
                    fillMode: Image.PreserveAspectFit
                    asynchronous: true
                    cache: false
                    source: delegateItem.imgSource
                }

                Text {
                    Layout.fillWidth: true
                    text: delegateItem.displayBody
                    color: root.theme.foreground !== undefined ? root.theme.foreground : "#ffffff"
                    font.family: "Monocraft"
                    font.pixelSize: 11
                    elide: Text.ElideRight
                    maximumLineCount: 2
                    wrapMode: Text.WrapAnywhere
                    verticalAlignment: Text.AlignVCenter
                }
            }

            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                onEntered: listView.currentIndex = delegateItem.index
                onClicked: root.copyEntry(delegateItem.modelData)
            }
        }

        Keys.onPressed: (event) => {
            if (event.key === Qt.Key_Return && listView.currentIndex >= 0 && listView.currentIndex < root.items.length) {
                root.copyEntry(root.items[listView.currentIndex]);
            }
            if (event.key === Qt.Key_Escape) root.closeRequested();
        }
    }
}
