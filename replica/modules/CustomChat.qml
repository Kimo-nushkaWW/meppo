import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

ColumnLayout {
    property var theme: ({})
    id: root
    Layout.fillWidth: true
    Layout.fillHeight: true
    spacing: 8
    focus: true
    signal closeRequested()

    property string quotedMessage: ""
    property string lastJobNotice: ""
    property bool activityExpanded: true
    property var assistantController: null
    property bool restoringState: false
    readonly property string runtimeState: assistantController?.state ?? "idle"
    readonly property bool awaitingConfirmation: Boolean(assistantController?.awaiting_confirmation)
    readonly property bool connected: Boolean(assistantController?.runtimeConnected)
    readonly property bool canSend: connected && !["listening", "cancelling"].includes(runtimeState)
    readonly property string activeJobId: assistantController?.activeJobId ?? ""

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
        if (root.assistantController && !root.restoringState) {
            root.assistantController.chatMessages = root.messagesSnapshot();
        }
        Qt.callLater(() => {
            if (chatList.count > 0) {
                chatList.positionViewAtEnd();
            }
        });
    }

    function sendText(rawText) {
        const text = rawText.trim();
        if (!root.canSend || !text) return false;
        root.assistantController.rememberChatMessage("user", text, "request");
        root.assistantController.sendCommand("text_input", text, {selected_quote: root.quotedMessage});
        root.quotedMessage = "";
        root.savePanelState();
        return true;
    }

    function sendFromInput() {
        if (root.sendText(inputField.text)) inputField.clear();
    }

    function quoteSelection(selection) {
        const quote = String(selection || "").trim();
        if (!quote) return;
        root.quotedMessage = quote;
        const quoteText = "> " + quote.replace(/\s+/g, " ") + "\n\n";
        inputField.text = quoteText + inputField.text;
        inputField.forceActiveFocus();
        inputField.cursorPosition = inputField.text.length;
        root.savePanelState();
    }

    function messagesSnapshot() {
        const result = [];
        for (let i = 0; i < messagesModel.count; i++) {
            const item = messagesModel.get(i);
            result.push({role: String(item.role || ""), msgText: String(item.msgText || ""), kind: String(item.kind || "")});
        }
        return result;
    }

    function savePanelState() {
        if (!root.assistantController || root.restoringState) return;
        root.assistantController.chatDraftText = inputField.text;
        root.assistantController.chatQuotedMessage = root.quotedMessage;
        root.assistantController.chatActivityExpanded = root.activityExpanded;
        root.assistantController.chatMessages = root.messagesSnapshot();
        const activity = [];
        for (let i = 0; i < activityModel.count; i++) {
            const item = activityModel.get(i);
            activity.push({stage: String(item.stage || "step"), activityText: String(item.activityText || "")});
        }
        root.assistantController.activity = activity;
    }

    ListModel { id: messagesModel }
    ListModel { id: activityModel }

    function loadHistory() {
        messagesModel.clear();
        const savedMessages = root.assistantController?.chatMessages ?? [];
        if (savedMessages.length > 0) {
            for (const entry of savedMessages) messagesModel.append(entry);
            return;
        }
        const recent = root.assistantController?.interactionHistory.slice(-15) ?? [];
        for (const entry of recent) {
            if (entry.request && !["[Событие системы]", "[System Event]"].includes(entry.request)) {
                root.appendMessage("user", entry.request, "history");
            }
            root.appendMessage(entry.kind === "error" ? "error" : "assistant", entry.outcome, entry.kind);
        }
    }

    function restorePanelState() {
        if (!root.assistantController) return;
        root.restoringState = true;
        loadHistory();
        inputField.text = root.assistantController.chatDraftText || "";
        root.quotedMessage = root.assistantController.chatQuotedMessage || "";
        root.activityExpanded = root.assistantController.chatActivityExpanded !== undefined
            ? Boolean(root.assistantController.chatActivityExpanded) : true;
        activityModel.clear();
        for (const entry of (root.assistantController.activity || [])) {
            activityModel.append({stage: String(entry.stage || "step"), activityText: String(entry.activityText || entry.message || "")});
        }
        root.restoringState = false;
    }

    onAssistantControllerChanged: restorePanelState()
    Connections {
        target: root.assistantController
        function onMessageReceived(role, text, kind) { root.appendMessage(role, text, kind); }
        function onActivityReceived(stage, message, details) {
            activityModel.append({stage: String(stage), activityText: String(message)});
            if (activityModel.count > 40) activityModel.remove(0);
            root.savePanelState();
        }
        function onJobUpdated(jobId, state, details) {
            if (state !== "done" && state !== "error" && state !== "cancelled") return;
            const signature = String(jobId) + ":" + String(state);
            if (root.lastJobNotice === signature) return;
            root.lastJobNotice = signature;
            const result = details && details.result ? details.result : null;
            const resultText = result && result.text ? String(result.text).trim() : "";
            root.appendMessage("assistant", resultText || ("Задача " + state + ": " + jobId), state === "error" ? "error" : "job");
        }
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
                    width: Math.min(parent.width * 0.88, Math.max(roleLabel.implicitWidth, msgEdit.implicitWidth) + 20)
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
                            id: msgEdit
                            width: bubble.width - 18
                            text: msgText
                            color: (root.theme.foreground || "#e4e7f0")
                            font.family: "Monocraft"
                            font.pixelSize: 11
                            wrapMode: TextEdit.Wrap
                            readOnly: true
                            selectByMouse: true
                            persistentSelection: true
                            selectionColor: (root.theme.primary || "#41527d")
                            selectedTextColor: "#ffffff"
                        }

                        Rectangle {
                            visible: msgEdit.selectedText.length > 0
                            implicitWidth: quoteLabel.implicitWidth + 12
                            implicitHeight: 18
                            radius: 4
                            color: root.theme.surface_container_high || "#252136"
                            border.color: root.theme.primary || "#7aa2f7"
                            Text {
                                id: quoteLabel
                                anchors.centerIn: parent
                                text: "QUOTE"
                                color: root.theme.primary || "#7aa2f7"
                                font.family: "Monocraft"
                                font.pixelSize: 9
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.quoteSelection(msgEdit.selectedText || msgText)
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

    Rectangle {
        Layout.fillWidth: true
        visible: activityModel.count > 0
        implicitHeight: activityExpanded ? Math.min(120, activityModel.count * 22 + 28) : 28
        radius: 7
        color: root.theme.surface_container || "#1b1d24"
        border.color: root.theme.outline || "#2d313d"
        clip: true

        Text {
            id: activityTitle
            x: 9
            y: 7
            text: (root.activityExpanded ? "▾ " : "▸ ") + "ACTIVITY" + (root.activeJobId ? " · " + root.activeJobId : "")
            color: root.theme.primary || "#7aa2f7"
            font.family: "Monocraft"
            font.pixelSize: 9
            MouseArea { anchors.fill: parent; onClicked: { root.activityExpanded = !root.activityExpanded; root.savePanelState(); } }
        }

        ListView {
            visible: root.activityExpanded
            anchors.top: activityTitle.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 7
            model: activityModel
            clip: true
            delegate: Text {
                required property string stage
                required property string activityText
                width: parent ? parent.width : 0
                text: "• " + stage.toUpperCase() + "  " + activityText
                color: root.theme.muted || "#8b93a6"
                font.family: "Monocraft"
                font.pixelSize: 9
                elide: Text.ElideRight
            }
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

            TextArea {
                id: inputField
                anchors.fill: parent
                leftPadding: 10
                rightPadding: 10
                verticalAlignment: TextArea.AlignVCenter
                color: (root.theme.foreground || "#e4e7f0")
                font.family: "Monocraft"
                font.pixelSize: 12
                selectByMouse: true
                focus: true
                wrapMode: TextArea.Wrap
                background: null
                onTextChanged: root.savePanelState()
                Keys.onReturnPressed: (event) => { if (!event.modifiers) { root.sendFromInput(); event.accepted = true; } }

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

        Rectangle {
            visible: root.activeJobId.length > 0
            implicitWidth: hintText.implicitWidth + 14
            implicitHeight: 22
            radius: 6
            color: root.theme.surface_container_high || "#252136"
            border.color: root.theme.secondary || "#a855f7"
            Text { id: hintText; anchors.centerIn: parent; text: "HINT"; color: root.theme.secondary || "#c084fc"; font.family: "Monocraft"; font.pixelSize: 10 }
            MouseArea { anchors.fill: parent; onClicked: hintPopup.open() }
        }
    }

    Popup {
        id: hintPopup
        anchors.centerIn: Overlay.overlay
        width: Math.min(root.width - 20, 360)
        padding: 10
        modal: true
        background: Rectangle { color: root.theme.surface || "#121318"; border.color: root.theme.outline || "#2d313d"; radius: 8 }
        ColumnLayout {
            anchors.fill: parent
            Text { text: "Добавить корректировку в активную задачу"; color: root.theme.foreground || "#e4e7f0"; font.pixelSize: 11; wrapMode: Text.Wrap; Layout.fillWidth: true }
            TextArea { id: hintInput; Layout.fillWidth: true; Layout.preferredHeight: 70; color: root.theme.foreground || "#e4e7f0"; wrapMode: TextArea.Wrap; placeholderText: "Что уточнить архитектору…" }
            Button { text: "Добавить"; Layout.alignment: Qt.AlignRight; onClicked: { root.assistantController.sendCommand("job_hint", hintInput.text, {job_id: root.activeJobId, hint: hintInput.text}); hintInput.clear(); hintPopup.close(); } }
        }
    }
}
