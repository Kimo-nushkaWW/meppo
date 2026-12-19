import QtQuick
import QtQuick.Layouts

ColumnLayout {
    property var theme: ({})
    id: root
    Layout.fillWidth: true
    Layout.fillHeight: true
    spacing: 8
    focus: true
    signal closeRequested()

    property string quotedMessage: ""
    property var assistantController: null
    readonly property string runtimeState: assistantController?.state ?? "idle"
    readonly property bool awaitingConfirmation: Boolean(assistantController?.awaiting_confirmation)
    readonly property bool connected: Boolean(assistantController?.runtimeConnected)
    readonly property bool canSend: connected && ["idle", "speaking", "awaiting_confirmation"].includes(runtimeState)

    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Escape) {
            event.accepted = true;
            root.closeRequested();
        }
    }

    function stateLabel(st) {
        if (st === "listening") return "LISTENING";
        if (st === "processing") return "PROCESSING…";
        if (st === "awaiting_confirmation") return "CONFIRMATION";
        if (st === "thinking_hard") return "ANALYZING...";
        if (st === "speaking") return "SPEAKING";
        if (st === "cancelling") return "CANCELLING…";
        if (st === "error") return "ERROR";
        return "READY";
    }

    function appendMessage(role, text, kind) {
        const clean = String(text || "").trim();
        if (!clean) return;
        const followTail = chatList.atYEnd || chatList.count === 0 || role === "user";
        if (messagesModel.count >= 60) messagesModel.remove(0);
        messagesModel.append({
            role: role,
            msgText: clean,
            kind: kind || ""
        });
        Qt.callLater(() => {
            if (chatList.count > 0) {
                chatList.positionViewAtEnd();
            }
        });
    }

    function sendText(rawText) {
        const text = rawText.trim();
        if (!root.canSend || !text) return false;
        root.assistantController.sendCommand("text_input", text);
        return true;
    }

    function sendFromInput() {
        if (root.sendText(inputField.text)) inputField.clear();
    }

    function quoteSelection(selection) {
        const quote = String(selection || "").trim();
        if (!quote) return;
        root.quotedMessage = quote;
        inputField.text = "> " + quote.replace(/\s+/g, " ") + " ";
        inputField.forceActiveFocus();
        inputField.cursorPosition = inputField.text.length;
    }

    ListModel { id: messagesModel }

    function loadHistory() {
        messagesModel.clear();
        const recent = root.assistantController?.interactionHistory.slice(-15) ?? [];
        for (const entry of recent) {
            if (entry.request && !["[Событие системы]", "[System Event]"].includes(entry.request)) {
                root.appendMessage("user", entry.request, "history");
            }
            root.appendMessage(entry.kind === "error" ? "error" : "assistant", entry.outcome, entry.kind);
        }
    }

    onAssistantControllerChanged: loadHistory()
    Connections {
        target: root.assistantController
        function onMessageReceived(role, text, kind) { root.appendMessage(role, text, kind); }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Rectangle {
            implicitWidth: 8
            implicitHeight: 8
            radius: 4
            color: !root.connected ? "#f7768e"
                : (root.awaitingConfirmation ? "#e0af68"
                : (root.runtimeState === "idle" ? "#9ece6a" : (root.theme.primary || "#7aa2f7")))
        }

        Text {
            Layout.fillWidth: true
            text: root.connected ? root.stateLabel(root.runtimeState) : "CONNECTING..."
            color: (root.theme.muted || "#8b93a6")
            font.family: "Monocraft"
            font.pixelSize: 11
            elide: Text.ElideRight
        }

        Rectangle {
            visible: ["listening", "processing", "thinking_hard", "speaking"].includes(root.runtimeState)
            implicitWidth: cancelText.implicitWidth + 14
            implicitHeight: 22
            radius: 6
            color: cancelMouse.containsMouse ? "#3b232a" : "#24191e"
            border.color: "#f7768e"
            border.width: 1

            Text {
                id: cancelText
                anchors.centerIn: parent
                text: "STOP"
                color: "#f7768e"
                font.family: "Monocraft"
                font.pixelSize: 10
            }

            MouseArea {
                id: cancelMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    root.assistantController?.sendCommand("cancel", "");
                }
            }
        }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.fillHeight: true
        radius: 8
        color: (root.theme.surface || "#121318")
        border.color: (root.theme.outline || "#2d313d")
        border.width: 1
        clip: true

        ListView {
            id: chatList
            anchors.fill: parent
            anchors.margins: 8
            spacing: 8
            model: messagesModel
            clip: true

            delegate: Item {
                required property string role
                required property string msgText
                required property string kind

                width: chatList.width
                height: bubble.height + 6

                Rectangle {
                    id: bubble
                    width: Math.min(parent.width * 0.88, Math.max(roleLabel.implicitWidth, bodyEdit.implicitWidth) + 20)
                    height: msgContent.implicitHeight + 18
                    anchors.right: role === "user" ? parent.right : undefined
                    anchors.left: role !== "user" ? parent.left : undefined
                    radius: 8
                    color: role === "user" ? (root.theme.surface_container_high || "#1f2536")
                        : (role === "error" ? "#2a181e" : (root.theme.surface_container || "#1b1d24"))
                    border.color: role === "user" ? (root.theme.primary || "#41527d")
                        : (role === "error" ? "#f7768e" : (root.theme.outline || "#2d313d"))
                    border.width: 1

                    Column {
                        id: msgContent
                        x: 9
                        y: 9
                        width: bubble.width - 18
                        spacing: 3

                        Text {
                            id: roleLabel
                            text: role === "user" ? "YOU" : (role === "error" ? "ERROR" : "REPLICA")
                            color: role === "user" ? (root.theme.primary || "#7aa2f7")
                                : (role === "error" ? "#f7768e" : "#9ece6a")
                            font.family: "Monocraft"
                            font.pixelSize: 9
                            font.bold: true
                        }

                        TextEdit {
                            id: bodyEdit
                            width: Math.min(chatList.width * 0.88 - 20, implicitWidth)
                            text: msgText
                            color: (root.theme.foreground || "#e4e7f0")
                            font.family: "Monocraft"
                            font.pixelSize: 11
                            wrapMode: TextEdit.Wrap
                            readOnly: true
                            selectByMouse: true
                            selectionColor: (root.theme.primary || "#41527d")
                            selectedTextColor: "#ffffff"
                        }

                        Text {
                            visible: bodyEdit.selectedText.length > 0
                            text: "QUOTE"
                            color: root.theme.primary || "#7aa2f7"
                            font.family: "Monocraft"
                            font.pixelSize: 9
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.quoteSelection(bodyEdit.selectedText)
                            }
                        }
                    }
                }
            }
        }

        Text {
            anchors.centerIn: parent
            visible: chatList.count === 0
            text: "Type a message to Replica..."
            color: (root.theme.muted || "#565f73")
            font.family: "Monocraft"
            font.pixelSize: 11
        }
    }

    RowLayout {
        visible: root.awaitingConfirmation
        Layout.fillWidth: true
        spacing: 8

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 28
            radius: 6
            color: yesMouse.containsMouse ? "#263b2a" : "#1b291e"
            border.color: "#9ece6a"
            border.width: 1

            Text {
                anchors.centerIn: parent
                text: "CONFIRM (YES)"
                color: "#9ece6a"
                font.family: "Monocraft"
                font.pixelSize: 10
            }

                MouseArea {
                    id: yesMouse
                    enabled: root.canSend
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.sendText("да")
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 28
                radius: 6
                color: noMouse.containsMouse ? "#3b232a" : "#24191e"
                border.color: "#f7768e"
                border.width: 1

                Text {
                    anchors.centerIn: parent
                    text: "CANCEL (NO)"
                    color: "#f7768e"
                    font.family: "Monocraft"
                    font.pixelSize: 10
                }

                MouseArea {
                    id: noMouse
                    enabled: root.canSend
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.sendText("нет")
                }
            }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 36
            radius: 8
            color: (root.theme.surface_container || "#1b1d24")
            border.color: inputField.activeFocus ? (root.theme.primary || "#7aa2f7") : (root.theme.outline || "#2d313d")
            border.width: 1
            clip: true

            TextInput {
                id: inputField
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                verticalAlignment: TextInput.AlignVCenter
                color: (root.theme.foreground || "#e4e7f0")
                font.family: "Monocraft"
                font.pixelSize: 12
                selectByMouse: true
                focus: true
                maximumLength: 10000
                onAccepted: root.sendFromInput()

                Keys.onPressed: (event) => {
                    if (event.key === Qt.Key_Escape) {
                        event.accepted = true;
                        root.closeRequested();
                    }
                }
            }

            Text {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                verticalAlignment: Text.AlignVCenter
                visible: inputField.text.length === 0
                text: "Enter command or question..."
                color: (root.theme.muted || "#565f73")
                font.family: "Monocraft"
                font.pixelSize: 11
            }
        }

        Rectangle {
            implicitWidth: 44
            implicitHeight: 36
            radius: 8
            color: !root.canSend ? (root.theme.surface_container || "#1b1d24")
                : (sendMouse.containsMouse ? "#33467c" : "#242d47")
            border.color: (root.theme.primary || "#7aa2f7")
            border.width: 1

            Text {
                anchors.centerIn: parent
                text: "→"
                color: (root.theme.foreground || "#e4e7f0")
                font.family: "Monocraft"
                font.pixelSize: 12
                font.bold: true
            }

            MouseArea {
                id: sendMouse
                enabled: root.canSend
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.sendFromInput()
            }
        }
    }
}
