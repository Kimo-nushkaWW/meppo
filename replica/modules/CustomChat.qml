import Quickshell
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

ColumnLayout {
    id: root
    property var theme: ({})
    property string quotedMessage: ""
    property string lastJobNotice: ""
    property bool activityExpanded: true
    property bool backgroundMode: false
    property bool restoringState: false
    property var assistantController: null
    readonly property string runtimeState: assistantController?.state ?? "idle"
    readonly property bool awaitingConfirmation: Boolean(assistantController?.awaiting_confirmation)
    readonly property bool connected: Boolean(assistantController?.runtimeConnected)
    readonly property bool canSend: connected && !["listening", "cancelling"].includes(runtimeState)
    readonly property string activeJobId: assistantController?.activeJobId ?? ""
    signal closeRequested()
    spacing: 0
    focus: true

    ListModel { id: messagesModel }
    ListModel { id: activityModel }

    function currentThread() { return root.assistantController?.currentChatThread() || null; }
    function stateLabel(st) {
        if (st === "processing" || st === "thinking_hard") return "Думает";
        if (st === "cancelling") return "Останавливает";
        if (st === "error") return "Ошибка";
        return root.connected ? "Готов" : "Подключение…";
    }
    function isCode(text, kind) {
        const value = String(text || "");
        return ["diff", "code", "propose_config", "propose_qml"].includes(String(kind || ""))
            || value.indexOf("```") >= 0 || value.indexOf("diff --git") >= 0
            || /^\+\+\+\s|^---\s/m.test(value);
    }
    function fileName(text) {
        const match = String(text || "").match(/(?:a|b)\/([^\s]+)|(?:Файл|file)[:\s]+([^\s]+)/i);
        return match ? (match[1] || match[2]) : "Ответ архитектора";
    }
    function codeHtml(value) {
        const escaped = String(value || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
        return escaped.split("\n").map((line) => {
            const color = line.startsWith("+") ? "#9ece6a" : (line.startsWith("-") ? "#f7768e" : "#e6e8ef");
            return "<font color='" + color + "'>" + line + "</font>";
        }).join("<br>");
    }
    function copyText(value) { Quickshell.execDetached(["wl-copy", String(value || "")]); }
    function messagesSnapshot() {
        const result = [];
        for (let i = 0; i < messagesModel.count; i++) {
            const item = messagesModel.get(i);
            result.push({role: String(item.role || ""), msgText: String(item.msgText || ""), kind: String(item.kind || "")});
        }
        return result;
    }
    function modelContext() {
        return (root.currentThread()?.messages || []).slice(-24).map((entry) => ({
            role: String(entry.role || ""), msgText: String(entry.msgText || "").slice(-4000)
        }));
    }
    function savePanelState() {
        if (!root.assistantController || root.restoringState) return;
        const activity = [];
        for (let i = 0; i < activityModel.count; i++) {
            const item = activityModel.get(i);
            activity.push({stage: String(item.stage || "step"), activityText: String(item.activityText || "")});
        }
        root.assistantController.updateChatThread({
            messages: root.messagesSnapshot(), draft: inputField.text, quote: root.quotedMessage,
            activity: activity, activityExpanded: root.activityExpanded, background: root.backgroundMode
        });
    }
    function appendMessage(role, text, kind) {
        const clean = String(text || "").trim();
        if (!clean) return;
        if (messagesModel.count >= 80) messagesModel.remove(0);
        messagesModel.append({role: role, msgText: clean, kind: kind || ""});
        if (root.assistantController && !root.restoringState) root.assistantController.updateChatThread({messages: root.messagesSnapshot()});
        Qt.callLater(() => { if (chatList.count > 0) chatList.positionViewAtEnd(); });
    }
    function sendText(rawText) {
        const text = String(rawText || "").trim();
        if (!root.canSend || !text) return false;
        const thread = root.currentThread();
        if (thread && (!thread.title || thread.title === "Новый чат")) root.assistantController.updateChatThread({title: text.split(/\s+/).slice(0, 7).join(" ")});
        root.appendMessage("user", root.quotedMessage ? ("> " + root.quotedMessage + "

" + text) : text, "request");
        root.assistantController.sendCommand("text_input", text, {selected_quote: root.quotedMessage, background: root.backgroundMode, thread_id: root.assistantController.activeThreadId, thread_context: root.modelContext()});
        root.quotedMessage = "";
        root.savePanelState();
        return true;
    }
    function sendFromInput() { if (root.sendText(inputField.text)) inputField.clear(); }
    function quoteSelection(selection) {
        const quote = String(selection || "").trim();
        if (!quote) return;
        root.quotedMessage = quote;
        inputField.forceActiveFocus();
        root.savePanelState();
    }
    function loadHistory() {
        messagesModel.clear(); activityModel.clear();
        const thread = root.currentThread();
        if (thread) {
            for (const entry of (thread.messages || [])) messagesModel.append(entry);
            for (const entry of (thread.activity || [])) activityModel.append({stage: String(entry.stage || "step"), activityText: String(entry.activityText || entry.message || "")});
        }
        if (messagesModel.count === 0) {
            const recent = root.assistantController?.interactionHistory.slice(-15) ?? [];
            for (const entry of recent) {
                if (entry.request && !["[Событие системы]", "[System Event]"].includes(entry.request)) appendMessage("user", entry.request, "history");
                appendMessage(entry.kind === "error" ? "error" : "assistant", entry.outcome, entry.kind);
            }
        }
    }
    function restorePanelState() {
        if (!root.assistantController) return;
        root.restoringState = true; loadHistory();
        const thread = root.currentThread();
        inputField.text = thread?.draft || "";
        root.quotedMessage = thread?.quote || "";
        root.activityExpanded = thread?.activityExpanded !== false;
        root.backgroundMode = Boolean(thread?.background);
        root.restoringState = false;
    }
    function switchThread(threadId) { root.savePanelState(); root.assistantController.switchChatThread(String(threadId)); Qt.callLater(root.restorePanelState); }
    function newThread() { root.savePanelState(); root.assistantController.createChatThread("Новый чат"); Qt.callLater(root.restorePanelState); }
    function removeThread(threadId) { root.assistantController.deleteChatThread(String(threadId)); Qt.callLater(root.restorePanelState); }

    Keys.onPressed: (event) => { if (event.key === Qt.Key_Escape) { event.accepted = true; root.closeRequested(); } }
    Component.onCompleted: restorePanelState()
    onAssistantControllerChanged: restorePanelState()

    Connections {
        target: root.assistantController
        function onActiveThreadIdChanged() { root.restorePanelState(); }
        function onMessageReceived(role, text, kind) { if (role === "user" && kind === "request" && messagesModel.count > 0 && messagesModel.get(messagesModel.count - 1).role === "user") return; root.appendMessage(role, text, kind); }
        function onActivityReceived(stage, message, details) { activityModel.append({stage: String(stage), activityText: String(message)}); if (activityModel.count > 40) activityModel.remove(0); root.savePanelState(); }
        function onJobUpdated(jobId, state, details) {
            if (!["done", "error", "cancelled"].includes(state)) return;
            const signature = String(jobId) + ":" + String(state);
            if (root.lastJobNotice === signature) return;
            root.lastJobNotice = signature;
            const result = details && details.result ? details.result : null;
            root.appendMessage("assistant", result && result.text ? String(result.text) : ("Задача " + state), state === "error" ? "error" : "job");
        }
    }

    RowLayout {
        Layout.fillWidth: true; Layout.fillHeight: true; spacing: 0
        Rectangle {
            Layout.fillHeight: true; Layout.preferredWidth: 186
            color: Qt.darker(root.theme.surface || "#11131a", 1.03); border.color: root.theme.outline || "#2d313d"; border.width: 1
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 10; spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "Чаты"; color: root.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 12; Layout.fillWidth: true }
                    Rectangle { implicitWidth: 24; implicitHeight: 24; radius: 6; color: addMouse.containsMouse ? (root.theme.surface_container_high || "#252834") : "transparent"; Text { anchors.centerIn: parent; text: "+"; color: root.theme.primary || "#7aa2f7"; font.pixelSize: 17 } MouseArea { id: addMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.newThread() } }
                }
                ListView {
                    id: threadList; Layout.fillWidth: true; Layout.fillHeight: true; spacing: 4; clip: true
                    model: root.assistantController?.chatThreads || []
                    delegate: Rectangle {
                        required property var modelData
                        width: threadList.width; height: 42; radius: 7
                        color: modelData.id === root.assistantController?.activeThreadId ? (root.theme.surface_container_high || "#252834") : "transparent"
                        border.color: modelData.id === root.assistantController?.activeThreadId ? (root.theme.primary || "#7aa2f7") : "transparent"
                        RowLayout { anchors.fill: parent; anchors.leftMargin: 9; anchors.rightMargin: 5; spacing: 3; Text { Layout.fillWidth: true; text: modelData.title || "Новый чат"; color: root.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 10; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter } Text { id: deleteLabel; visible: deleteMouse.containsMouse; text: "×"; color: root.theme.error || "#f7768e"; font.pixelSize: 16; MouseArea { id: deleteMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.removeThread(modelData.id) } } }
                        MouseArea { anchors.fill: parent; z: -1; cursorShape: Qt.PointingHandCursor; onClicked: root.switchThread(modelData.id) }
                    }
                }
                Text { Layout.fillWidth: true; text: "Треды сохраняются автоматически"; color: root.theme.muted || "#8b93a6"; font.family: "Monocraft"; font.pixelSize: 8; wrapMode: Text.Wrap }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 8; Layout.margins: 10
            RowLayout { Layout.fillWidth: true; spacing: 8; Text { Layout.fillWidth: true; text: root.currentThread()?.title || "Новый чат"; color: root.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 13; font.bold: true; elide: Text.ElideRight } Rectangle { implicitWidth: 8; implicitHeight: 8; radius: 4; color: root.connected ? (root.theme.tertiary || "#9ece6a") : (root.theme.error || "#f7768e") } Text { text: root.stateLabel(root.runtimeState); color: root.theme.muted || "#8b93a6"; font.family: "Monocraft"; font.pixelSize: 9 } }
            Rectangle {
                Layout.fillWidth: true; Layout.fillHeight: true; radius: 10; color: root.theme.surface || "#11131a"; border.color: root.theme.outline || "#2d313d"; border.width: 1; clip: true
                ListView {
                    id: chatList; anchors.fill: parent; anchors.margins: 10; spacing: 10; model: messagesModel; clip: true
                    footer: Rectangle {
                        width: chatList.width; visible: activityModel.count > 0; implicitHeight: root.activityExpanded ? Math.min(142, activityModel.count * 21 + 32) : 30; radius: 7; color: root.theme.surface_container || "#1b1d24"; border.color: root.theme.outline || "#2d313d"
                        RowLayout { id: activityHeader; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; height: 30; anchors.leftMargin: 9; anchors.rightMargin: 9; Text { text: root.activityExpanded ? "▾" : "▸"; color: root.theme.tertiary || "#9ece6a"; font.pixelSize: 13 } Text { Layout.fillWidth: true; text: "Действия · " + activityModel.count; color: root.theme.muted || "#8b93a6"; font.family: "Monocraft"; font.pixelSize: 10 } Text { text: root.activeJobId ? "В работе" : "Готово"; color: root.theme.muted || "#8b93a6"; font.family: "Monocraft"; font.pixelSize: 9 } MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { root.activityExpanded = !root.activityExpanded; root.savePanelState(); } } }
                        ListView { visible: root.activityExpanded; anchors.top: activityHeader.bottom; anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 8; model: activityModel; clip: true; delegate: Text { required property string stage; required property string activityText; width: parent ? parent.width : 0; text: "• " + stage + "  " + activityText; color: root.theme.muted || "#8b93a6"; font.family: "Monocraft"; font.pixelSize: 9; elide: Text.ElideRight } }
                    }
                    delegate: Column {
                        required property string role; required property string msgText; required property string kind
                        width: chatList.width; spacing: 4
                        Rectangle {
                            width: root.isCode(msgText, kind) ? parent.width * 0.92 : Math.min(parent.width * 0.92, Math.max(120, body.implicitWidth + 20)); height: content.implicitHeight + 18; anchors.left: role === "user" ? undefined : parent.left; anchors.right: role === "user" ? parent.right : undefined; radius: 9
                            color: role === "user" ? (root.theme.surface_container_high || "#252834") : (role === "error" ? "#2a181e" : (root.theme.surface_container || "#1b1d24")); border.color: role === "user" ? (root.theme.primary || "#7aa2f7") : (role === "error" ? (root.theme.error || "#f7768e") : (root.theme.outline || "#2d313d")); border.width: 1
                            Column { id: content; x: 10; y: 9; width: parent.width - 20; spacing: 5
                                RowLayout { width: parent.width; Text { Layout.fillWidth: true; text: role === "user" ? "Вы" : (role === "error" ? "Ошибка" : "Реплика"); color: role === "user" ? (root.theme.primary || "#7aa2f7") : (root.theme.tertiary || "#9ece6a"); font.family: "Monocraft"; font.pixelSize: 9; font.bold: true } Text { text: kind; color: root.theme.muted || "#8b93a6"; font.family: "Monocraft"; font.pixelSize: 8 } }
                                TextEdit { id: body; visible: !root.isCode(msgText, kind); width: parent.width; text: msgText; color: root.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 11; wrapMode: TextEdit.Wrap; readOnly: true; selectByMouse: true; persistentSelection: true; selectionColor: root.theme.primary || "#41527d"; selectedTextColor: "#ffffff" }
                                Rectangle { visible: root.isCode(msgText, kind); width: parent.width; implicitHeight: codeColumn.implicitHeight + 8; radius: 6; color: Qt.darker(root.theme.surface || "#11131a", 1.15); border.color: root.theme.outline || "#3b4052"; Column { id: codeColumn; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 5; spacing: 3; RowLayout { width: parent.width; Text { Layout.fillWidth: true; text: root.fileName(msgText); color: root.theme.muted || "#8b93a6"; font.family: "Monocraft"; font.pixelSize: 9 } Text { text: "Копировать"; color: root.theme.primary || "#7aa2f7"; font.family: "Monocraft"; font.pixelSize: 9; MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.copyText(msgText) } } } Text { width: parent.width; text: root.codeHtml(msgText.replace(/```[a-zA-Z0-9_-]*\n?/g, "")); textFormat: Text.RichText; wrapMode: Text.Wrap; font.family: "Monocraft"; font.pixelSize: 10 } } }
                                Rectangle { visible: role !== "user" && body.selectedText.length > 0; implicitWidth: quoteText.implicitWidth + 16; implicitHeight: 20; radius: 5; color: root.theme.surface_container_high || "#252834"; border.color: root.theme.primary || "#7aa2f7"; Text { id: quoteText; anchors.centerIn: parent; text: "Цитировать"; color: root.theme.primary || "#7aa2f7"; font.family: "Monocraft"; font.pixelSize: 9 } MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.quoteSelection(body.selectedText) } }
                            }
                        }
                    }
                }
                Text { anchors.centerIn: parent; visible: messagesModel.count === 0; text: "Начните новый разговор"; color: root.theme.muted || "#565f73"; font.family: "Monocraft"; font.pixelSize: 11 }
            }
            RowLayout { visible: root.awaitingConfirmation; Layout.fillWidth: true; spacing: 6; Button { text: "Подтвердить"; Layout.fillWidth: true; onClicked: root.sendText("да") } Button { text: "Отменить"; Layout.fillWidth: true; onClicked: root.sendText("нет") } }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: Math.min(140, Math.max(72, inputField.contentHeight + 38)); radius: 10; color: root.theme.surface_container || "#1b1d24"; border.color: inputField.activeFocus ? (root.theme.primary || "#7aa2f7") : (root.theme.outline || "#2d313d"); border.width: 1
                ColumnLayout { anchors.fill: parent; anchors.margins: 8; spacing: 4
                    RowLayout { visible: root.quotedMessage.length > 0; Layout.fillWidth: true; Text { Layout.fillWidth: true; text: "Цитата: " + root.quotedMessage.replace(/\s+/g, " ").slice(0, 100); color: root.theme.muted || "#8b93a6"; font.family: "Monocraft"; font.pixelSize: 9; elide: Text.ElideRight } Text { text: "×"; color: root.theme.error || "#f7768e"; font.pixelSize: 14; MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { root.quotedMessage = ""; root.savePanelState(); } } } }
                    TextArea { id: inputField; Layout.fillWidth: true; Layout.fillHeight: true; leftPadding: 2; rightPadding: 2; color: root.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 11; wrapMode: TextArea.Wrap; background: null; placeholderText: "Напишите задачу для Реплики…"; placeholderTextColor: root.theme.muted || "#565f73"; onTextChanged: root.savePanelState(); Keys.onReturnPressed: (event) => { if (!event.modifiers) { root.sendFromInput(); event.accepted = true; } } }
                    RowLayout { Layout.fillWidth: true; spacing: 6; Text { text: "＋"; color: root.theme.muted || "#8b93a6"; font.pixelSize: 16 } Rectangle { implicitWidth: 112; implicitHeight: 23; radius: 6; color: root.backgroundMode ? (root.theme.surface_container_high || "#252834") : "transparent"; Text { anchors.centerIn: parent; text: root.backgroundMode ? "Фоновый режим" : "Обычный режим"; color: root.theme.muted || "#8b93a6"; font.family: "Monocraft"; font.pixelSize: 9 } MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { root.backgroundMode = !root.backgroundMode; root.savePanelState(); } } } Item { Layout.fillWidth: true } Rectangle { visible: ["processing", "thinking_hard", "speaking"].includes(root.runtimeState) || root.activeJobId.length > 0; implicitWidth: 30; implicitHeight: 28; radius: 14; color: "#2a181e"; border.color: root.theme.error || "#f7768e"; Text { anchors.centerIn: parent; text: "■"; color: root.theme.error || "#f7768e"; font.pixelSize: 11 } MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.assistantController?.sendCommand("cancel", "") } } Rectangle { implicitWidth: 34; implicitHeight: 28; radius: 14; color: root.canSend ? (root.theme.primary || "#7aa2f7") : (root.theme.surface_container_high || "#252834"); Text { anchors.centerIn: parent; text: "↑"; color: root.canSend ? (root.theme.on_primary || "#11131a") : (root.theme.muted || "#8b93a6"); font.pixelSize: 15; font.bold: true } MouseArea { anchors.fill: parent; enabled: root.canSend; cursorShape: Qt.PointingHandCursor; onClicked: root.sendFromInput() } } }
                }
            }
        }
    }
}
