pragma ComponentBehavior: Bound
import Quickshell
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

ColumnLayout {
    id: root
    property var theme: ({})
    property var assistantController: null
    property bool sidebarCollapsed: true
    property bool showArchived: false
    property string sidebarSearch: ""
    property string editingThreadId: ""
    property string undoThreadId: ""
    property string quotedMessage: ""
    property bool restoringState: false
    property bool activityExpanded: false
    property bool backgroundMode: false
    property bool jobPaused: false
    property bool approvalExpanded: false
    property real sidebarProgress: 0
    property real approvalVisibility: 0
    property real approvalReveal: 0

    Behavior on sidebarProgress {
        NumberAnimation { duration: 170; easing.type: Easing.OutCubic }
    }
    Behavior on approvalVisibility {
        NumberAnimation { duration: 150; easing.type: Easing.OutCubic }
    }
    Behavior on approvalReveal {
        NumberAnimation { duration: 160; easing.type: Easing.OutCubic }
    }

    onSidebarCollapsedChanged: root.sidebarProgress = root.sidebarCollapsed ? 0 : 1
    onApprovalExpandedChanged: root.approvalReveal = root.approvalExpanded ? 1 : 0

    readonly property string runtimeState: assistantController?.state ?? "idle"
    readonly property bool awaitingConfirmation: Boolean(assistantController?.awaiting_confirmation)
    readonly property bool connected: Boolean(assistantController?.runtimeConnected)
    readonly property bool canSend: connected && !["listening", "cancelling"].includes(runtimeState)
    readonly property bool recording: runtimeState === "listening"
    readonly property string activeJobId: assistantController?.activeJobId ?? ""
    readonly property var allThreads: assistantController?.chatThreads || []
    readonly property var visibleThreads: {
        const query = root.sidebarSearch.toLowerCase().trim()
        return root.allThreads.filter((thread) => !thread.deletedAt
            && (root.showArchived ? thread.archived : !thread.archived)
            && (!query || String(thread.title || "New chat").toLowerCase().includes(query)))
            .slice().sort((a, b) => Number(b.pinned) - Number(a.pinned) || Number(b.updatedAt || 0) - Number(a.updatedAt || 0))
    }

    signal closeRequested()
    spacing: 0
    focus: true

    ListModel { id: messagesModel }
    ListModel { id: approvalFilesModel }
    function currentThread() { return root.assistantController?.currentChatThread() || null }
    function stateLabel() {
        if (!root.connected) return "Offline"
        if (root.runtimeState === "listening") return "Listening"
        if (["processing", "thinking_hard"].includes(root.runtimeState)) return "Thinking"
        if (root.runtimeState === "cancelling") return "Stopping"
        if (root.runtimeState === "error") return "Error"
        if (root.awaitingConfirmation) return "Needs approval"
        return "Ready"
    }
    function stamp(value) {
        const date = new Date(value)
        if (isNaN(date.getTime())) return ""
        return ("0" + date.getHours()).slice(-2) + ":" + ("0" + date.getMinutes()).slice(-2)
    }
    function copyText(value) { Quickshell.execDetached(["wl-copy", String(value || "")]) }
    function plainAttachments(raw) {
        if (!raw) return []
        const list = Array.isArray(raw) ? raw : (typeof raw.count === "number" ? Array.from({length: raw.count}, (_, idx) => raw.get(idx)) : [])
        return list.filter((a) => a && typeof a === "object").map((a) => ({
            path: String(a.path || ""),
            name: String(a.name || ""),
            mime: String(a.mime || "image/png"),
            size: Number(a.size || 0),
            preview: String(a.preview || "")
        }))
    }
    function plainActivity(raw) {
        if (!raw) return []
        const list = Array.isArray(raw) ? raw : (typeof raw.count === "number" ? Array.from({length: raw.count}, (_, idx) => raw.get(idx)) : [])
        return list.filter((a) => a && typeof a === "object").map((a) => ({
            stage: String(a.stage || "step"),
            activityText: String(a.activityText || ""),
            detail: String(a.detail || ""),
            duration: Number(a.duration || 0),
            step: Number(a.step || 0),
            timestamp: Number(a.timestamp || 0),
            job_id: String(a.job_id || "")
        }))
    }
    function activityDetail(details) {
        const item = details || {}
        const explicit = String(item.detail || item.summary || "").trim()
        if (explicit) return explicit
        if (Array.isArray(item.files) && item.files.length) return item.files.slice(0, 3).map((file) => String(file)).join(", ")
        if (item.path) return String(item.path)
        if (item.file) return String(item.file)
        if (item.command) return String(item.command)
        if (item.query) return String(item.query)
        if (item.tool) return String(item.tool)
        if (item.intent) return String(item.intent)
        return ""
    }
    function activityEntry(stage, message, details) {
        const item = details || {}
        return {
            stage: String(stage || "step"),
            activityText: String(message || stage || "step"),
            detail: root.activityDetail(item),
            duration: Number(item.duration || 0),
            step: Number(item.step || 0),
            timestamp: Number(item.timestamp || Date.now()),
            job_id: String(item.job_id || "")
        }
    }
    function messagesSnapshot() {
        const result = []
        for (let i = 0; i < messagesModel.count; i++) {
            const item = messagesModel.get(i)
            result.push({
                role: String(item.role || ""),
                msgText: String(item.msgText || ""),
                kind: (String(item.kind || "reply") === "thinking" ? "job" : String(item.kind || "reply")),
                timestamp: String(item.timestamp || ""),
                attachments: root.plainAttachments(item.attachments),
                activity: root.plainActivity(item.activity),
                activityExpanded: Boolean(item.activityExpanded !== false),
                diffExpanded: Boolean(item.diffExpanded)
            })
        }
        return result
    }
    function modelContext() {
        return (root.currentThread()?.messages || []).slice(-24).map((entry) => ({
            role: String(entry.role || ""),
            msgText: String(entry.msgText || "").slice(-4000),
            attachments: entry.attachments || []
        }))
    }
    function savePanelState() {
        if (!root.assistantController || root.restoringState) return
        root.assistantController.updateChatThread({
            messages: root.messagesSnapshot(),
            draft: composer.inputText(),
            quote: root.quotedMessage,
            activityExpanded: root.activityExpanded,
            background: root.backgroundMode,
            model: composer.selectedModel,
            mode: composer.selectedMode
        })
    }
    function appendMessage(role, text, kind, attachments) {
        const clean = String(text || "").trim()
        if (!clean) return
        if (messagesModel.count >= 80) messagesModel.remove(0)
        messagesModel.append({role: role, msgText: clean, kind: kind || "reply", timestamp: new Date().toISOString(), attachments: attachments || [], activity: [], activityExpanded: false, diffExpanded: false})
        if (!root.restoringState) root.assistantController.updateChatThread({messages: root.messagesSnapshot()})
        Qt.callLater(() => { if (chatList.count) chatList.positionViewAtEnd() })
    }
    function sendText(raw, attachments, model, mode, background) {
        const text = String(raw || "").trim()
        if (!root.canSend || !text) return false
        const thread = root.currentThread()
        if (thread && (!thread.title || thread.title === "New chat" || thread.title === "Новый чат")) root.assistantController.updateChatThread({title: text.split(/\s+/).slice(0, 7).join(" ")})
        const quote = root.quotedMessage
        root.appendMessage("user", quote ? "> " + quote + "\n\n" + text : text, "request", attachments)
        root.assistantController.updateChatThread({attachments: (thread?.attachments || []).concat(attachments || []).slice(-24), model: model || "Auto", mode: mode || "Chat"})
        root.assistantController.sendCommand("text_input", text, {
            selected_quote: quote,
            background: Boolean(background),
            thread_id: root.assistantController.activeThreadId,
            thread_context: root.modelContext(),
            attachments: attachments || [],
            model: model || "Auto",
            mode: mode || "Chat"
        })
        root.quotedMessage = ""
        root.savePanelState()
        return true
    }
    function loadHistory() {
        messagesModel.clear()
        const thread = root.currentThread()
        if (thread) {
            for (const entry of (thread.messages || [])) messagesModel.append(Object.assign({timestamp: new Date().toISOString(), attachments: [], activity: [], activityExpanded: false, diffExpanded: false}, entry, {activityExpanded: false, diffExpanded: false}))
        }
        if (!thread && !messagesModel.count) {
            const recent = root.assistantController?.interactionHistory.slice(-15) || []
            for (const entry of recent) {
                if (entry.request && !["[Событие системы]", "[System Event]"].includes(entry.request)) appendMessage("user", entry.request, "history")
                appendMessage(entry.kind === "error" ? "error" : "assistant", entry.outcome, entry.kind || "reply")
            }
        }
    }
    function restorePanelState() {
        if (!root.assistantController) return
        root.restoringState = true
        loadHistory()
        const thread = root.currentThread()
        root.quotedMessage = thread?.quote || ""
        root.activityExpanded = thread?.activityExpanded === true
        root.backgroundMode = Boolean(thread?.background)
        composer.setText(thread?.draft || "")
        root.restoringState = false
    }
    function newThread() { root.savePanelState(); root.assistantController.createChatThread("New chat"); Qt.callLater(root.restorePanelState) }
    function switchThread(id) { root.savePanelState(); root.assistantController.switchChatThread(String(id)); Qt.callLater(root.restorePanelState) }
    function deleteThread(id) { root.undoThreadId = String(id); root.assistantController.softDeleteChatThread(String(id)); undoTimer.restart() }
    function sendApproval(value) {
        const approved = String(value || "").toLowerCase() === "yes"
        if (!root.assistantController) return
        root.assistantController.sendCommand("confirm_action", "", {
            approved: approved,
            files: [],
            job_id: root.activeJobId
        })
    }
    function approveSelected() {
        const files = []
        for (let i = 0; i < approvalFilesModel.count; i++) {
            const item = approvalFilesModel.get(i);
            if (item.checked) files.push(String(item.name));
        }
        if (approvalFilesModel.count > 0 && files.length === 0) return
        if (!root.assistantController) return
        root.assistantController.sendCommand("confirm_action", "", {
            approved: true,
            files: files,
            job_id: root.activeJobId
        })
    }

    Timer { id: undoTimer; interval: 6000; repeat: false; onTriggered: { if (root.undoThreadId.length > 0 && root.assistantController) root.assistantController.sendCommand("delete_thread", "", {thread_id: root.undoThreadId}); root.undoThreadId = "" } }

    Item {
        Layout.preferredWidth: 0
        Layout.preferredHeight: 0
        Popup {
            id: hintPopup
            parent: Overlay.overlay
            anchors.centerIn: parent
            implicitWidth: Math.min(root.width - 24, 420)
            modal: true
            padding: 12
            background: Rectangle { color: root.theme.surface; border.color: root.theme.outline; radius: 8 }
            ColumnLayout {
                anchors.fill: parent
                Text { text: "Add a correction to the active background task"; color: root.theme.foreground; font.pixelSize: 10; Layout.fillWidth: true }
                TextArea { id: hintInput; Layout.fillWidth: true; Layout.preferredHeight: 80; color: root.theme.foreground; placeholderText: "Tell the agent what to adjust…"; placeholderTextColor: root.theme.muted; background: Rectangle { radius: 6; color: root.theme.surface_container; border.width: hintInput.activeFocus ? 1 : 0; border.color: root.theme.primary } }
                ChatButton { theme: root.theme; text: "Send hint"; Layout.alignment: Qt.AlignRight; onClicked: { root.assistantController.sendCommand("job_hint", hintInput.text, {job_id: root.activeJobId, hint: hintInput.text}); hintInput.clear(); hintPopup.close() } }
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 0

        Rectangle {
            visible: root.sidebarProgress > 0.001
            Layout.preferredWidth: 224 * root.sidebarProgress
            Layout.minimumWidth: 0
            Layout.fillHeight: true
            opacity: root.sidebarProgress
            clip: true
            color: root.theme.surface_container
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 10
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "Chats"; color: root.theme.foreground; font.pixelSize: 14; font.bold: true; Layout.fillWidth: true }
                    ChatButton { theme: root.theme; text: "+ New chat"; onClicked: root.newThread() }
                    ChatToolButton { theme: root.theme; text: "‹"; onClicked: root.sidebarCollapsed = true }
                }
                ChatTextField { theme: root.theme; Layout.fillWidth: true; placeholderText: "Search chats…"; font.pixelSize: 11; onTextChanged: root.sidebarSearch = text }
                RowLayout {
                    Layout.fillWidth: true
                    ChatButton { theme: root.theme; text: "Active"; Layout.fillWidth: true; opacity: root.showArchived ? 0.65 : 1; onClicked: root.showArchived = false }
                    ChatButton { theme: root.theme; text: "Archived"; Layout.fillWidth: true; opacity: root.showArchived ? 1 : 0.65; onClicked: root.showArchived = true }
                }
                ListView {
                    id: threadList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 4
                    clip: true
                    model: root.visibleThreads
                    delegate: Rectangle {
                        id: threadDelegate
                        required property var modelData
                        required property int index
                        property bool rowHovered: false
                        width: threadList.width
                        height: 42
                        radius: 6
                        color: threadDelegate.modelData.id === root.assistantController?.activeThreadId ? root.theme.surface_container_high : (rowHovered ? root.theme.surface : "transparent")
                        Behavior on color { ColorAnimation { duration: 120; easing.type: Easing.OutCubic } }
                        HoverHandler { onHoveredChanged: parent.rowHovered = hovered }
                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 7
                            spacing: 5
                            Text { visible: threadDelegate.modelData.pinned; text: "★"; color: root.theme.tertiary; font.pixelSize: 11 }
                            Text {
                                Layout.fillWidth: true
                                text: threadDelegate.modelData.title || "New chat"
                                color: root.theme.foreground
                                font.pixelSize: 11
                                elide: Text.ElideRight
                                MouseArea { anchors.fill: parent; onClicked: root.switchThread(threadDelegate.modelData.id); onDoubleClicked: root.editingThreadId = threadDelegate.modelData.id }
                            }
                            Text { text: root.stamp(threadDelegate.modelData.updatedAt); color: root.theme.muted; font.pixelSize: 9; font.family: "monospace" }
                            ChatToolButton { theme: root.theme; text: threadDelegate.modelData.archived ? "↩" : "⌑"; onClicked: threadDelegate.modelData.archived ? root.assistantController.restoreChatThread(threadDelegate.modelData.id) : root.assistantController.archiveChatThread(threadDelegate.modelData.id) }
                            ChatToolButton { theme: root.theme; text: "×"; onClicked: root.deleteThread(threadDelegate.modelData.id) }
                        }
                    }
                }
                Text { Layout.fillWidth: true; text: "Threads are saved automatically"; color: root.theme.muted; font.pixelSize: 8; wrapMode: Text.Wrap }
                Rectangle {
                    visible: root.undoThreadId.length > 0
                    Layout.fillWidth: true
                    implicitHeight: 28
                    radius: 6
                    color: root.theme.surface_container_high
                    Text { anchors.centerIn: parent; text: "Thread deleted · Undo"; color: root.theme.primary; font.pixelSize: 8 }
                    MouseArea { anchors.fill: parent; onClicked: { root.assistantController.undoDeleteChatThread(root.undoThreadId); root.undoThreadId = ""; undoTimer.stop() } }
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 7
            Layout.margins: 10

            RowLayout {
                Layout.fillWidth: true
                Text { visible: root.sidebarCollapsed; text: "☰"; color: root.theme.primary; font.pixelSize: 17; MouseArea { anchors.fill: parent; onClicked: root.sidebarCollapsed = false } }
                Text { Layout.fillWidth: true; text: root.currentThread()?.title || "New chat"; color: root.theme.foreground; font.pixelSize: 15; font.bold: true; elide: Text.ElideRight }
                Rectangle { implicitWidth: 6; implicitHeight: 6; radius: 3; color: root.connected ? root.theme.tertiary : root.theme.error }
                Text { text: root.stateLabel(); color: root.theme.muted; font.pixelSize: 10 }
            }

            Rectangle {
                id: chatSurface
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: 9
                color: root.theme.background
                clip: true
                ListView {
                    id: chatList
                    anchors.fill: parent
                    anchors.leftMargin: 14
                    anchors.rightMargin: 14
                    anchors.topMargin: 10
                    anchors.bottomMargin: 8
                    spacing: 9
                    clip: true
                    model: messagesModel
                    footer: Item { width: chatList.width; height: 10 }
                    delegate: ChatMessageBubble {
                        id: messageBubble
                        required property var model
                        required property int index
                        opacity: 0
                        Component.onCompleted: appear.start()
                        NumberAnimation { id: appear; target: messageBubble; property: "opacity"; from: 0; to: 1; duration: 150; easing.type: Easing.OutCubic }
                        theme: root.theme
                        role: String(messageBubble.model.role || "assistant")
                        kind: String(messageBubble.model.kind || "reply")
                        timestamp: String(messageBubble.model.timestamp || "")
                        attachments: { const raw = messageBubble.model.attachments; if (!raw) return []; if (Array.isArray(raw)) return raw; const out = []; for (let i = 0; i < raw.count; i++) { const it = raw.get(i); out.push({path: String(it.path || ""), name: String(it.name || "attachment"), mime: String(it.mime || ""), preview: String(it.preview || it.path || "")}); } return out; }
                        activity: messageBubble.model.activity || []
                        activityExpanded: messageBubble.model.activityExpanded === true
                        diffExpanded: !!messageBubble.model.diffExpanded
                        messageText: String(messageBubble.model.msgText || "")
                        onCopyRequested: root.copyText(messageText)
                        onQuoteRequested: root.quotedMessage = messageText
                        onRetryRequested: root.sendText(messageText, [], composer.selectedModel, composer.selectedMode, false)
                        onEditRequested: composer.setText(messageText)
                        onApplyRequested: root.approveSelected()
                        onRejectRequested: root.sendApproval("no")
                        onCancelRequested: root.assistantController.sendCommand("cancel", "")
                        onActivityToggleRequested: messagesModel.setProperty(messageBubble.index, "activityExpanded", !messageBubble.model.activityExpanded)
                        onDiffToggleRequested: messagesModel.setProperty(messageBubble.index, "diffExpanded", !messageBubble.model.diffExpanded)
                    }
                    onCountChanged: Qt.callLater(() => chatList.positionViewAtEnd())
                    onHeightChanged: Qt.callLater(() => chatList.positionViewAtEnd())
                }
                Column {
                    anchors.centerIn: parent
                    visible: messagesModel.count === 0
                    spacing: 10
                    width: Math.min(parent.width - 40, 520)
                    Text { width: parent.width; text: "What can I help you build?"; color: root.theme.foreground; font.pixelSize: 16; font.bold: true; horizontalAlignment: Text.AlignHCenter }
                    Text { width: parent.width; text: "Inspect a screenshot, plan a change, review a diff, or automate a workflow."; color: root.theme.muted; font.pixelSize: 10; wrapMode: Text.Wrap; horizontalAlignment: Text.AlignHCenter }
                    Row {
                        anchors.horizontalCenter: parent.horizontalCenter
                        spacing: 6
                        Repeater {
                            model: ["Review this screen", "Plan a safe config change", "Explain this error"]
                            delegate: Rectangle {
                                width: 150
                                height: 30
                                radius: 7
                                id: suggestionDelegate
                                required property var modelData
                                required property int index
                                color: root.theme.surface_container_high
                                Text { anchors.centerIn: parent; text: suggestionDelegate.modelData; color: root.theme.primary; font.pixelSize: 8 }
                                MouseArea { anchors.fill: parent; onClicked: root.sendText(suggestionDelegate.modelData, [], composer.selectedModel, composer.selectedMode, false) }
                            }
                        }
                    }
                }
            }

            Rectangle {
                id: approvalStrip
                visible: root.approvalVisibility > 0.001
                opacity: root.approvalVisibility
                Layout.fillWidth: true
                radius: 6
                color: root.theme.surface_container
                border.width: 1
                border.color: root.theme.primary
                clip: true
                implicitHeight: root.approvalVisibility * (approvalHeader.height + (root.approvalReveal > 0.001 ? approvalBody.height + 10 : 4))
                Behavior on implicitHeight { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }

                RowLayout {
                    id: approvalHeader
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    height: 31
                    anchors.leftMargin: 9
                    anchors.rightMargin: 8
                    spacing: 7
                    Text { text: root.approvalExpanded ? "▾" : "▸"; color: root.theme.primary; font.pixelSize: 10; MouseArea { anchors.fill: parent; onClicked: root.approvalExpanded = !root.approvalExpanded } }
                    Text {
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                        text: {
                            const conf = root.assistantController?.confirmation || {}
                            const count = (conf.files || []).length || 0
                            if (count > 0) return "Apply " + count + " file changes?"
                            const desc = String(conf.description || conf.action || "").trim()
                            return desc ? desc : "Approve action?"
                        }
                        color: root.theme.foreground
                        font.pixelSize: 9
                        MouseArea { anchors.fill: parent; onClicked: root.approvalExpanded = !root.approvalExpanded }
                    }
                    Text { text: "Reject"; color: root.theme.muted; font.pixelSize: 8; MouseArea { anchors.fill: parent; onClicked: root.sendApproval("no") } }
                    ChatButton { theme: root.theme; text: "Approve"; onClicked: root.approveSelected() }
                }

                Column {
                    id: approvalBody
                    visible: root.approvalReveal > 0.001
                    opacity: root.approvalReveal
                    height: approvalBody.implicitHeight * root.approvalReveal
                    clip: true
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: approvalHeader.bottom
                    anchors.leftMargin: 10
                    anchors.rightMargin: 10
                    spacing: 3
                    Repeater {
                        id: approvalRepeater
                        model: approvalFilesModel
                        delegate: ChatCheckBox {
                            id: approvalDelegate
                            required property var modelData
                            required property int index
                            theme: root.theme
                            text: approvalDelegate.modelData.name
                            checked: approvalDelegate.modelData.checked
                            font.pixelSize: 8
                            onCheckedChanged: approvalFilesModel.setProperty(approvalDelegate.index, "checked", checked)
                        }
                    }
                    Text { text: root.assistantController?.confirmation?.description || "Replica wants to perform a protected action."; color: root.theme.muted; font.pixelSize: 8; wrapMode: Text.Wrap; width: parent.width }
                    Row {
                        spacing: 6
                        visible: (root.assistantController?.confirmation?.attachments || []).length > 0
                        Repeater {
                            model: root.assistantController?.confirmation?.attachments || []
                            delegate: Rectangle {
                                id: confirmAttachmentDelegate
                                required property var modelData
                                width: 150
                                height: 82
                                radius: 5
                                color: root.theme.surface
                                border.width: 1
                                border.color: root.theme.outline
                                Image { anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: label.top; anchors.margins: 3; source: confirmAttachmentDelegate.modelData.preview || confirmAttachmentDelegate.modelData.path || ""; fillMode: Image.PreserveAspectFit; asynchronous: true }
                                Text { id: label; anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 4; text: confirmAttachmentDelegate.modelData.name || "preview"; color: root.theme.foreground; font.pixelSize: 8; elide: Text.ElideMiddle }
                            }
                        }
                    }
                }
            }

            ChatComposer {
                id: composer
                Layout.fillWidth: true
                theme: root.theme
                models: root.assistantController?.modelCatalog || ["Auto"]
                modes: root.assistantController?.modeCatalog || ["Chat"]
                selectedModel: root.currentThread()?.model || root.assistantController?.activeModel || "Auto"
                selectedMode: root.currentThread()?.mode || root.assistantController?.activeMode || "Chat"
                quotedMessage: root.quotedMessage
                canSend: root.canSend
                backgroundMode: root.backgroundMode
                recording: root.recording
                micLevel: root.assistantController?.micLevel || 0
                onDraftChanged: root.savePanelState()
                onSendRequested: (text, files, model, mode, background) => root.sendText(text, files, model, mode, background)
                onVoiceRequested: root.assistantController.toggleListening()
                onQuoteCleared: root.quotedMessage = ""
                onAttachmentRemoved: (index) => { const copy = composer.attachments.slice(); copy.splice(index, 1); composer.attachments = copy }
                onScreenshotRequested: (kind) => root.assistantController.sendCommand(kind === "clipboard" ? "clipboard_image" : (kind === "area" ? "screenshot_area" : "screenshot"), "")
            }
        }
    }

    function updateApprovalModel() {
        approvalFilesModel.clear();
        const files = root.assistantController?.confirmation?.files || [];
        for (let i = 0; i < files.length; i++) {
            approvalFilesModel.append({name: String(files[i]), checked: true});
        }
    }

    Connections {
        target: root.assistantController
        function onConfirmationChanged() { root.updateApprovalModel() }
        function onActiveThreadIdChanged() {
            root.restorePanelState()
            root.updateApprovalModel()
            root.approvalVisibility = root.awaitingConfirmation ? 1 : 0
            root.approvalReveal = root.approvalExpanded ? 1 : 0
        }
        function onMessageReceived(role, text, kind, attachments) {
            if (role === "user" && kind === "request" && messagesModel.count && messagesModel.get(messagesModel.count - 1).role === "user") return
            if (role === "assistant" && messagesModel.count > 0) {
                let lastIdx = messagesModel.count - 1
                let last = messagesModel.get(lastIdx)
                const curJobId = String((root.assistantController && root.assistantController.activeJobId) || "")
                if (last.role === "assistant" && (!last.msgText || last.kind === "thinking")) {
                    const preservedActivity = []
                    if (last.activity && typeof last.activity.count === "number") {
                        for (let ai = 0; ai < last.activity.count; ai++) preservedActivity.push(last.activity.get(ai))
                    } else if (Array.isArray(last.activity)) {
                        for (let ai = 0; ai < last.activity.length; ai++) preservedActivity.push(last.activity[ai])
                    }
                    const updatedItem = {
                        role: "assistant",
                        msgText: String(text || ""),
                        kind: kind || "reply",
                        timestamp: String(last.timestamp || new Date().toISOString()),
                        attachments: attachments || [],
                        activity: preservedActivity,
                        activityExpanded: last.activityExpanded === true,
                        diffExpanded: Boolean(last.diffExpanded),
                        jobId: curJobId || String(last.jobId || "")
                    }
                    messagesModel.remove(lastIdx)
                    messagesModel.insert(lastIdx, updatedItem)
                    root.savePanelState()
                    Qt.callLater(() => { if (chatList.count) chatList.positionViewAtEnd() })
                    return
                }
            }
            root.appendMessage(role, text, kind, attachments || [])
        }
        function onActivityReceived(stage, message, details) {
            const entry = root.activityEntry(stage, message, details)
            let targetIdx = -1
            const evJobId = String((details && details.job_id) || "")
            if (evJobId.length > 0) {
                for (let i = messagesModel.count - 1; i >= 0; i--) {
                    const m = messagesModel.get(i)
                    if (String(m.jobId || "") === evJobId) {
                        targetIdx = i
                        break
                    }
                }
            }
            if (targetIdx === -1 && messagesModel.count > 0) {
                let lastIdx = messagesModel.count - 1
                let last = messagesModel.get(lastIdx)
                if (!evJobId && (last.role === "assistant" || last.role === "error" || last.kind === "thinking")) targetIdx = lastIdx
            }
            
            if (targetIdx !== -1) {
                let last = messagesModel.get(targetIdx)
                let actModel = last.activity
                if (actModel && typeof actModel.append === "function") {
                    actModel.append(entry)
                } else {
                    // Fallback for unexpected types, though ListModel usually wraps nested arrays
                    let act = []
                    if (Array.isArray(actModel)) act = actModel.slice()
                    act.push(entry)
                    messagesModel.setProperty(targetIdx, "activity", act)
                }
            } else {
                messagesModel.append({
                    role: "assistant", 
                    msgText: "", 
                    kind: "thinking", 
                    jobId: evJobId,
                    timestamp: new Date().toISOString(), 
                    attachments: [], 
                    activity: [entry],
                    activityExpanded: false
                })
            }
            root.savePanelState()
        }
        function onJobUpdated(jobId, state, details) {
            root.jobPaused = state === "paused"
            const jid = String(jobId || "")
            if (["done", "error", "cancelled"].includes(state)) {
                if (jid.length > 0) {
                    for (let i = messagesModel.count - 1; i >= 0; i--) {
                        const m = messagesModel.get(i)
                        if (String(m.jobId || "") === jid) {
                            messagesModel.setProperty(i, "kind", state === "error" ? "error" : "job")
                            break
                        }
                    }
                }
                root.savePanelState()
            }
        }
        function onAttachmentReceived(attachment) { composer.attachments = composer.attachments.concat([attachment]).slice(-6) }
    }

    onAwaitingConfirmationChanged: {
        root.approvalVisibility = root.awaitingConfirmation ? 1 : 0
        if (!root.awaitingConfirmation) root.approvalExpanded = false
    }
    Component.onCompleted: {
        root.sidebarProgress = root.sidebarCollapsed ? 0 : 1
        root.approvalVisibility = root.awaitingConfirmation ? 1 : 0
        root.approvalReveal = root.approvalExpanded ? 1 : 0
        root.restorePanelState()
    }
    onAssistantControllerChanged: root.restorePanelState()
    Keys.onPressed: (event) => { if (event.key === Qt.Key_Escape) { event.accepted = true; root.closeRequested() } }
}
