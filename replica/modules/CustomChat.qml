import Quickshell
import Quickshell.Io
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

    property string socketPath: Quickshell.env("REPLICA_RUNTIME_SOCKET") || (Quickshell.env("HOME") + "/.local/state/replica/runtime.sock")
    property string historyPath: Quickshell.env("HOME") + "/.local/state/replica/history.json"
    property string runtimeState: "idle"
    property bool awaitingConfirmation: false
    property bool connected: false
    property bool historyLoaded: false
    property int reqSeq: 0
    property var pendingMessages: []

    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Escape) {
            event.accepted = true;
            root.closeRequested();
        }
    }

    function stateLabel(st) {
        if (st === "listening") return "LISTENING";
        if (st === "thinking") return "THINKING...";
        if (st === "thinking_hard") return "ANALYZING...";
        if (st === "speaking") return "SPEAKING";
        if (st === "error") return "ERROR";
        return "READY";
    }

    function appendMessage(role, text, kind) {
        const clean = String(text || "").trim();
        if (!clean) return;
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

    function flushPending() {
        if (!runtimeProc.running || !root.connected) return;
        while (root.pendingMessages.length > 0) {
            const txt = root.pendingMessages.shift();
            const payload = {
                id: "chat_" + (++root.reqSeq),
                cmd: "text_input",
                text: txt
            };
            runtimeProc.write(JSON.stringify(payload) + "\n");
        }
    }

    function sendText(rawText) {
        const txt = String(rawText || "").trim();
        if (!txt) return;
        root.appendMessage("user", txt, "text");
        root.pendingMessages.push(txt);
        if (!runtimeProc.running) {
            runtimeProc.running = true;
        } else {
            root.flushPending();
        }
    }

    function sendFromInput() {
        const txt = inputField.text.trim();
        if (!txt) return;
        inputField.text = "";
        root.sendText(txt);
    }

    ListModel {
        id: messagesModel
    }

    FileView {
        id: historyFile
        path: root.historyPath
        blockLoading: true

        onLoaded: {
            if (root.historyLoaded) return;
            root.historyLoaded = true;
            try {
                const saved = JSON.parse(historyFile.text());
                if (Array.isArray(saved)) {
                    const recent = saved.slice(-15);
                    for (let i = 0; i < recent.length; i++) {
                        const entry = recent[i];
                        if (entry && entry.request && entry.request !== "[System Event]" && entry.request !== "[Событие системы]") {
                            root.appendMessage("user", entry.request, "history");
                        }
                        if (entry && entry.outcome) {
                            const rRole = entry.kind === "error" ? "error" : "assistant";
                            root.appendMessage(rRole, entry.outcome, entry.kind || "history");
                        }
                    }
                }
            } catch (e) {}
        }
    }

    Timer {
        id: reconnectTimer
        interval: 2000
        repeat: false
        onTriggered: {
            if (!runtimeProc.running) {
                runtimeProc.running = true;
            }
        }
    }

    Process {
        id: runtimeProc
        command: ["socat", "-", "UNIX-CONNECT:" + root.socketPath]
        running: true
        stdinEnabled: true

        stdout: SplitParser {
            onRead: (line) => {
                try {
                    const msg = JSON.parse(line);
                    root.connected = true;
                    root.flushPending();

                    if (msg.event === "state") {
                        root.runtimeState = msg.state || "idle";
                        if (msg.awaiting_confirmation !== undefined && msg.awaiting_confirmation !== null) {
                            root.awaitingConfirmation = Boolean(msg.awaiting_confirmation);
                        }
                    } else if (msg.event === "confirmation_required") {
                        root.awaitingConfirmation = Boolean(msg.awaiting_confirmation);
                    } else if (msg.event === "debug") {
                        if (msg.stage === "whisper") {
                            const utterance = (msg.transcript || msg.user_text || msg.text || "").trim();
                            if (utterance) {
                                let isDup = false;
                                if (messagesModel.count > 0) {
                                    const last = messagesModel.get(messagesModel.count - 1);
                                    if (last.role === "user" && last.msgText === utterance) isDup = true;
                                }
                                if (!isDup) root.appendMessage("user", utterance, "voice");
                            }
                        }
                    } else if (msg.event === "result") {
                        if (msg.text) {
                            root.appendMessage("assistant", msg.text, msg.intent || "reply");
                        }
                    } else if (msg.event === "proactive") {
                        if (msg.text) {
                            root.appendMessage("assistant", msg.text, "proactive");
                        }
                    } else if (msg.event === "error") {
                        const errText = msg.error || msg.message || "Execution error";
                        if (errText !== "Runtime is busy") {
                            root.appendMessage("error", errText, "error");
                        }
                    }
                } catch (e) {}
            }
        }

        onExited: {
            root.connected = false;
            reconnectTimer.restart();
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Rectangle {
            width: 8
            height: 8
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
            visible: root.runtimeState === "thinking" || root.runtimeState === "thinking_hard" || root.runtimeState === "speaking"
            width: cancelText.implicitWidth + 14
            height: 22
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
                    if (runtimeProc.running && root.connected) {
                        runtimeProc.write(JSON.stringify({ id: "cancel_" + (++root.reqSeq), cmd: "cancel" }) + "\n");
                    }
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
            height: 28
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
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.sendText("да")
                }
            }

            Rectangle {
                Layout.fillWidth: true
                height: 28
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
            height: 36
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
            width: 44
            height: 36
            radius: 8
            color: sendMouse.containsMouse ? "#33467c" : "#242d47"
            border.color: (root.theme.primary || "#7aa2f7")
            border.width: 1

            Text {
                anchors.centerIn: parent
                text: "->"
                color: (root.theme.foreground || "#e4e7f0")
                font.family: "Monocraft"
                font.pixelSize: 12
                font.bold: true
            }

            MouseArea {
                id: sendMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.sendFromInput()
            }
        }
    }
}
