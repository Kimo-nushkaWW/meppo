import Quickshell
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import QtQuick.Dialogs

Rectangle {
    id: root
    property var theme: ({})
    property var models: ["Auto"]
    property var modes: ["Chat"]
    property string selectedModel: "Auto"
    property string selectedMode: "Chat"
    property bool backgroundMode: false
    property var attachments: []
    property string quotedMessage: ""
    property bool canSend: true
    property bool recording: false
    property real micLevel: 0
    property int recordingSeconds: 0

    signal sendRequested(string text, var attachments, string model, string mode, bool background)
    signal voiceRequested()
    signal screenshotRequested(string kind)
    signal quoteCleared()
    signal attachmentRemoved(int index)
    signal draftChanged()

    function setText(value) {
        inputField.text = String(value || "")
        inputField.forceActiveFocus()
        inputField.cursorPosition = inputField.text.length
    }
    function inputText() { return inputField.text }
    function addFiles(files) {
        for (let i = 0; i < files.length; i++) {
            const url = String(files[i])
            root.attachments = root.attachments.concat([{path: url.replace(/^file:\/\//, ""), preview: url, name: url.split("/").pop(), mime: "image/*"}]).slice(-6)
        }
    }

    implicitHeight: composerLayout.implicitHeight + 16
    radius: 9
    color: root.theme.surface_container
    border.width: inputField.activeFocus ? 1 : 0
    border.color: root.theme.primary

    Timer {
        interval: 1000
        repeat: true
        running: root.recording
        onTriggered: root.recordingSeconds++
    }
    FileDialog {
        id: fileDialog
        title: "Attach images"
        fileMode: FileDialog.OpenFiles
        nameFilters: ["Images (*.png *.jpg *.jpeg *.webp)"]
        onAccepted: root.addFiles(selectedFiles)
    }

    ColumnLayout {
        id: composerLayout
        anchors.fill: parent
        anchors.margins: 8
        spacing: 5

        RowLayout {
            visible: root.quotedMessage.length > 0
            Layout.fillWidth: true
            Text { Layout.fillWidth: true; text: "Quote · " + root.quotedMessage.replace(/\s+/g, " ").slice(0, 130); color: root.theme.muted; font.pixelSize: 8; elide: Text.ElideRight }
            Text { text: "×"; color: root.theme.error; font.pixelSize: 13; MouseArea { anchors.fill: parent; onClicked: root.quoteCleared() } }
        }

        Row {
            visible: root.attachments.length > 0
            spacing: 5
            Layout.fillWidth: true
            Repeater {
                model: root.attachments
                delegate: Rectangle {
                    required property int index
                    property bool hovered: false
                    width: 132
                    height: 32
                    radius: 5
                    color: hovered ? root.theme.surface_container_high : root.theme.surface
                    border.width: 1
                    border.color: root.theme.outline
                    clip: true
                    Behavior on color { ColorAnimation { duration: 120; easing.type: Easing.OutCubic } }
                    HoverHandler { onHoveredChanged: parent.hovered = hovered }
                    Image { width: 25; height: 25; anchors.left: parent.left; anchors.leftMargin: 3; anchors.verticalCenter: parent.verticalCenter; source: modelData.preview || modelData.path || ""; fillMode: Image.PreserveAspectFit; asynchronous: true }
                    Text { anchors.left: parent.left; anchors.leftMargin: 34; anchors.right: parent.right; anchors.rightMargin: 19; anchors.verticalCenter: parent.verticalCenter; text: modelData.name || "attachment"; color: root.theme.foreground; font.pixelSize: 8; elide: Text.ElideMiddle }
                    Text { anchors.right: parent.right; anchors.rightMargin: 5; anchors.verticalCenter: parent.verticalCenter; text: "×"; color: root.theme.muted; font.pixelSize: 12; MouseArea { anchors.fill: parent; onClicked: root.attachmentRemoved(index) } }
                }
            }
        }

        TextArea {
            id: inputField
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(110, Math.max(42, inputField.contentHeight + inputField.topPadding + inputField.bottomPadding))
            color: root.theme.foreground
            font.pixelSize: 11
            wrapMode: TextArea.Wrap
            background: null
            placeholderText: "Ask Replica anything…"
            placeholderTextColor: root.theme.muted
            selectByMouse: true
            onTextChanged: root.draftChanged()
            Keys.onReturnPressed: (event) => {
                if (!event.modifiers) {
                    if (root.canSend && inputField.text.trim()) {
                        root.sendRequested(inputField.text, root.attachments, root.selectedModel, root.selectedMode, root.backgroundMode)
                        inputField.clear()
                        root.attachments = []
                    }
                    event.accepted = true
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 4

            ChatToolButton { theme: root.theme; text: "＋"; ToolTip.visible: hovered; ToolTip.text: "Attach image"; onClicked: fileDialog.open() }
            ChatToolButton { theme: root.theme; text: "▣"; ToolTip.visible: hovered; ToolTip.text: "Paste image"; onClicked: root.screenshotRequested("clipboard") }
            ChatToolButton { theme: root.theme; text: "⌗"; ToolTip.visible: hovered; ToolTip.text: "Capture area"; onClicked: root.screenshotRequested("area") }
            ChatToolButton { theme: root.theme; text: root.recording ? "■" : "●"; ToolTip.visible: hovered; ToolTip.text: "Voice input"; onClicked: root.voiceRequested() }
            Text {
                visible: root.recording
                text: "Recording · " + ("0" + Math.floor(root.recordingSeconds / 60)).slice(-2) + ":" + ("0" + root.recordingSeconds % 60).slice(-2) + "  " + "▏".repeat(Math.max(1, Math.min(8, Math.round(root.micLevel * 8))))
                color: root.theme.error
                font.pixelSize: 8
            }
            Item { Layout.fillWidth: true }
            ChatComboBox { theme: root.theme; Layout.preferredWidth: 118; Layout.minimumWidth: 55; model: root.models; currentIndex: Math.max(0, root.models.indexOf(root.selectedModel)); onActivated: root.selectedModel = currentText; font.pixelSize: 8 }
            ChatComboBox { theme: root.theme; Layout.preferredWidth: 80; Layout.minimumWidth: 50; model: root.modes; currentIndex: Math.max(0, root.modes.indexOf(root.selectedMode)); onActivated: root.selectedMode = currentText; font.pixelSize: 8 }
            Rectangle {
                implicitWidth: 30
                implicitHeight: 26
                radius: 13
                color: root.canSend ? root.theme.primary : root.theme.surface_container_high
                Behavior on color { ColorAnimation { duration: 120; easing.type: Easing.OutCubic } }
                Text { anchors.centerIn: parent; text: "↑"; color: root.canSend ? root.theme.on_primary : root.theme.muted; font.pixelSize: 14; font.bold: true }
                MouseArea { anchors.fill: parent; enabled: root.canSend; onClicked: { if (inputField.text.trim()) { root.sendRequested(inputField.text, root.attachments, root.selectedModel, root.selectedMode, root.backgroundMode); inputField.clear(); root.attachments = [] } } }
            }
        }
    }
}
