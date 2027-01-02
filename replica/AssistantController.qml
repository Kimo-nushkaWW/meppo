import Quickshell
import Quickshell.Io
import QtQuick

QtObject {
    id: assistant

    property string state: "idle"
    readonly property bool speaking: state === "speaking"
    property real micLevel: 0.0
    property string lastText: ""
    property string activeContextLabel: ""
    property bool awaiting_confirmation: false
    property string lastUserUtterance: ""
    property var interactionHistory: []
    required property string stateDirectory
    readonly property string historyPath: stateDirectory + "/history.json"
    readonly property string chatThreadsPath: stateDirectory + "/chat_threads.json"
    readonly property string socketPath: Quickshell.env("REPLICA_RUNTIME_SOCKET") || stateDirectory + "/runtime.sock"
    property bool runtimeConnected: false
    property var modelCatalog: ["Auto"]
    property var modeCatalog: ["Chat", "Code", "Plan", "Review", "Computer Use"]
    property string activeModel: "Auto"
    property string activeMode: "Chat"
    property var confirmation: ({})
    property int requestSequence: 0
    property var pendingCommands: []
    property var activity: []
    property var chatThreads: []
    property string activeThreadId: ""
    // Compatibility properties used by older modules.
    property var chatMessages: currentChatThread()?.messages || []
    property string chatDraftText: currentChatThread()?.draft || ""
    property string chatQuotedMessage: currentChatThread()?.quote || ""
    property bool chatActivityExpanded: currentChatThread()?.activityExpanded === true
    property var clockState: ({})
    property string activeJobId: ""
    property real jobHeartbeat: 0
    property real heartbeatClock: Date.now() / 1000
    readonly property bool jobAlive: activeJobId.length > 0 && (heartbeatClock - jobHeartbeat) < 12

    signal openPanelRequested(string panelId)
    signal messageReceived(string role, string text, string kind, var attachments)
    signal activityReceived(string stage, string message, var details)
    signal jobUpdated(string jobId, string state, var details)
    signal attachmentReceived(var attachment)

    property FileView chatThreadsFile: FileView {
        path: assistant.chatThreadsPath
        atomicWrites: true
        blockLoading: true
        onLoaded: assistant.loadChatThreads()
    }

    property FileView historyFile: FileView {
        path: assistant.historyPath
        atomicWrites: false
        blockLoading: true

        onLoaded: {
            try {
                const saved = JSON.parse(historyFile.text());
                if (Array.isArray(saved)) {
                    assistant.interactionHistory = saved.slice(-30).map((entry) => ({
                        timestamp: assistant.historyText(entry?.timestamp, ""),
                        request: assistant.historyText(entry?.request, "[Событие системы]"),
                        context: assistant.historyText(entry?.context, ""),
                        outcome: assistant.historyText(entry?.outcome, ""),
                        kind: assistant.historyText(entry?.kind, "")
                    }));
                }
            } catch (e) {}
        }
    }

    property Process runtime: Process {
        command: ["socat", "-", "UNIX-CONNECT:" + assistant.socketPath]
        running: false
        stdinEnabled: true

        stdout: SplitParser {
            onRead: (line) => {
                try {
                    const msg = JSON.parse(line);
                    assistant.runtimeConnected = true;
                    if (Array.isArray(msg.models) && msg.models.length) assistant.modelCatalog = ["Auto"].concat(msg.models.map((item) => String(item)));
                    if (Array.isArray(msg.modes) && msg.modes.length) assistant.modeCatalog = msg.modes.map((item) => String(item));
                    if (msg.active_model) assistant.activeModel = String(msg.active_model);
                    if (msg.active_mode) assistant.activeMode = String(msg.active_mode);
                    const eventThreadId = String(msg.thread_id || assistant.activeThreadId || "default");
                    if (msg.event === "error") {
                        const errText = msg.error || msg.message || "Voice engine error";
                        if (eventThreadId === assistant.activeThreadId) assistant.messageReceived("error", errText, "error");
                        else assistant.rememberChatMessageForThread(eventThreadId, "error", errText, "error");
                        assistant.micLevel = 0.0;
                        assistant.appendHistory("error", errText);
                        if (errText === "Runtime is busy") {
                            const busyMsg = "Предыдущий запрос ещё выполняется. Нажми Stop, чтобы прервать его.";
                            assistant.messageReceived("error", busyMsg, "error");
                        }
                    } else if (msg.event === "state") {
                        assistant.state = msg.state;
                        if (msg.context_label !== undefined) assistant.activeContextLabel = msg.context_label || "";
                        if (msg.awaiting_confirmation !== undefined && msg.awaiting_confirmation !== null) {
                            assistant.awaiting_confirmation = Boolean(msg.awaiting_confirmation);
                        }
                        if (msg.state === "listening" && !assistant.awaiting_confirmation) assistant.activeContextLabel = "";
                        if (msg.state !== "listening") assistant.micLevel = 0.0;
                    } else if (msg.event === "context") {
                        assistant.activeContextLabel = msg.label || "";
                    } else if (msg.event === "confirmation_required") {
                        assistant.awaiting_confirmation = Boolean(msg.awaiting_confirmation);
                        assistant.confirmation = msg.awaiting_confirmation ? (msg.confirmation || {action: String(msg.action || "action")}) : ({});
                    } else if (msg.event === "level") {
                        assistant.micLevel = msg.level !== null ? msg.level : msg.value;
                    } else if (msg.event === "debug") {
                        if (msg.stage === "whisper") {
                            const utterance = msg.transcript || msg.user_text || msg.text;
                            if (utterance) {
                                assistant.lastUserUtterance = String(utterance).trim();
                                if (eventThreadId === assistant.activeThreadId) assistant.messageReceived("user", assistant.lastUserUtterance, "request");
                                else assistant.rememberChatMessageForThread(eventThreadId, "user", assistant.lastUserUtterance, "request");
                            }
                        }
                    } else if (msg.event === "progress") {
                        const stage = String(msg.stage || "step");
                        const activityText = String(msg.message || stage);
                        const now = Date.now();
                        const previous = assistant.activity.length ? assistant.activity[assistant.activity.length - 1] : null;
                        const duration = previous && previous.timestamp ? Math.max(0, Math.round((now - previous.timestamp) / 100) / 10) : 0;
                        const activityItem = {
                            stage: stage,
                            message: activityText,
                            detail: String(msg.detail || msg.summary || ""),
                            timestamp: now,
                            duration: duration,
                            job_id: String(msg.job_id || ""),
                            step: Number(msg.step || 0)
                        };
                        assistant.activity = assistant.activity.concat([activityItem]).slice(-40);
                        const thread = (assistant.chatThreads || []).find((item) => item.id === eventThreadId);
                        if (thread) {
                            assistant.chatThreads = (assistant.chatThreads || []).map((item) => item.id === eventThreadId
                                ? Object.assign({}, item, {activity: (item.activity || []).concat([{
                                    stage: stage,
                                    activityText: activityText,
                                    detail: activityItem.detail,
                                    duration: duration,
                                    step: activityItem.step,
                                    timestamp: now,
                                    job_id: activityItem.job_id
                                }]).slice(-40), updatedAt: Date.now()}) : item);
                            assistant.persistChatThreads();
                        }
                        if (msg.job_id) {
                            assistant.activeJobId = String(msg.job_id);
                            assistant.jobHeartbeat = Date.now() / 1000;
                        }
                        assistant.activityReceived(stage, activityText, Object.assign({}, msg, {
                            duration: duration,
                            detail: activityItem.detail
                        }));
                    } else if (msg.event === "job") {
                        const jid = String(msg.job_id || "");
                        if (jid && !["done", "error", "cancelled"].includes(String(msg.state || ""))) assistant.activeJobId = jid;
                        else if (jid) assistant.activeJobId = "";
                        const jobState = String(msg.state || "");
                        if (jobState === "awaiting_confirmation") {
                            assistant.awaiting_confirmation = true;
                            const pending = msg.result || {};
                            assistant.confirmation = {action: String(pending.intent || "propose_config"), description: String(pending.confirm_text || "Background task proposes a protected action."), files: (pending._changes || []).map((item) => String(item.file || "")).filter((item) => item), risk: "Background task requires approval", attachments: Array.isArray(pending.attachments) ? pending.attachments : []};
                        } else if (jobState === "done") {
                            const jobResult = msg.result || {};
                            const replyText = String(jobResult.text || jobResult.answer || jobResult.message || jobResult.summary || msg.message || "Задача завершена.").trim();
                            const targetThread = (!msg.thread_id || msg.thread_id === "default") ? assistant.activeThreadId : eventThreadId;
                            if (replyText) {
                                if (targetThread === assistant.activeThreadId) assistant.messageReceived("assistant", replyText, String(jobResult.intent || "reply"), Array.isArray(jobResult.attachments) ? jobResult.attachments : []);
                                else assistant.rememberChatMessageForThread(targetThread, "assistant", replyText, String(jobResult.intent || "reply"), Array.isArray(jobResult.attachments) ? jobResult.attachments : []);
                                assistant.lastText = replyText;
                                assistant.appendHistory("assistant", replyText);
                            }
                        } else if (jobState === "error") {
                            const errText = String(msg.error || msg.message || "Ошибка фоновой задачи").trim();
                            if (errText) {
                                if (eventThreadId === assistant.activeThreadId) assistant.messageReceived("error", errText, "error");
                                else assistant.rememberChatMessageForThread(eventThreadId, "error", errText, "error");
                                assistant.appendHistory("error", errText);
                            }
                        }
                        assistant.jobHeartbeat = Date.now() / 1000;
                        assistant.jobUpdated(jid, jobState, msg);
                    } else if (msg.event === "proactive") {
                        if (eventThreadId === assistant.activeThreadId) assistant.messageReceived("assistant", msg.text || "", "proactive");
                        else assistant.rememberChatMessageForThread(eventThreadId, "assistant", msg.text || "", "proactive");
                        assistant.lastText = msg.text || "";
                        assistant.runCmd(["notify-send", "REPLICA // OBSERVER", msg.text || "System alert"]);
                        assistant.appendHistory("proactive", msg.text || "System alert");
                    } else if (msg.event === "result") {
                        const result = msg.result || msg;
                        if (result.attachment) assistant.attachmentReceived(result.attachment);
                        if (result.confirmation) assistant.confirmation = result.confirmation;
                        if (result.job_id || msg.job_id) {
                            assistant.activeJobId = String(result.job_id || msg.job_id);
                            assistant.jobHeartbeat = Date.now() / 1000;
                        }
                        const utterance = result.transcript || result.user_text || msg.transcript || msg.user_text;
                        if (utterance) assistant.lastUserUtterance = String(utterance).trim();
                        assistant.lastText = result.raw_speech || result.text || "";
                        if (result.observer && result.text) {
                            assistant.runCmd(["notify-send", "REPLICA // OBSERVER", result.text]);
                        }
                        if (result.job_id) {
                            assistant.activeJobId = String(result.job_id);
                            assistant.jobHeartbeat = Date.now() / 1000;
                        }
                        if (result.intent || result.text || result.confirm_text) {
                            const replyBody = String(result.text || result.confirm_text || (result.confirmation && result.confirmation.description) || "").trim();
                            const displayMsg = replyBody || String(result.intent || "Выполнено");
                            const resultAttachments = Array.isArray(result.attachments) ? result.attachments : (result.attachment ? [result.attachment] : []);
                            if (eventThreadId === assistant.activeThreadId) assistant.messageReceived("assistant", displayMsg, result.intent || "reply", resultAttachments);
                            else assistant.rememberChatMessageForThread(eventThreadId, "assistant", displayMsg, result.intent || "reply", resultAttachments);
                            assistant.appendHistory("result", displayMsg);
                            assistant.executeIntent(result);
                        }
                    } else if (msg.event === "interview") {
                        const utterance = msg.user_text || msg.transcript || msg.text;
                        if (utterance) assistant.lastUserUtterance = String(utterance).trim();
                        assistant.lastText = msg.text || "";
                        if (eventThreadId === assistant.activeThreadId) assistant.messageReceived("assistant", msg.text || "", "interview");
                        else assistant.rememberChatMessageForThread(eventThreadId, "assistant", msg.text || "", "interview");
                        assistant.appendHistory("interview", msg.text || "Уточнение");
                    }
                    assistant.flushPendingCommands();
                } catch (e) {}
            }
        }

        onExited: (exitCode, exitStatus) => {
            assistant.runtimeConnected = false;
            assistant.state = "idle";
            assistant.awaiting_confirmation = false;
            assistant.micLevel = 0;
            reconnectTimer.restart();
        }
    }

    property Timer reconnectTimer: Timer {
        interval: 2000
        repeat: false
        onTriggered: assistant.startRuntimeClient()
    }

    property Timer heartbeatTimer: Timer {
        interval: 2000
        repeat: true
        running: true
        onTriggered: assistant.heartbeatClock = Date.now() / 1000
    }

    Component.onCompleted: startRuntimeClient()

    function newThreadId(): string {
        return "thread-" + Date.now() + "-" + Math.floor(Math.random() * 1000000);
    }

    function normalizeThread(raw: var): var {
        const item = raw && typeof raw === "object" ? raw : {};
        return {
            id: String(item.id || newThreadId()),
            title: String(item.title || "New chat") === "Новый чат" ? "New chat" : String(item.title || "New chat"),
            createdAt: Number(item.createdAt || Date.now()),
            updatedAt: Number(item.updatedAt || item.createdAt || Date.now()),
            messages: Array.isArray(item.messages) ? item.messages.slice(-80) : [],
            draft: String(item.draft || ""),
            quote: String(item.quote || ""),
            activity: Array.isArray(item.activity) ? item.activity.slice(-40) : [],
            activityExpanded: item.activityExpanded === true,
            background: Boolean(item.background),
            archived: Boolean(item.archived),
            pinned: Boolean(item.pinned),
            deletedAt: Number(item.deletedAt || 0),
            model: String(item.model || "Auto"),
            mode: String(item.mode || "Chat"),
            attachments: Array.isArray(item.attachments) ? item.attachments.slice(-24) : []
        };
    }

    function currentChatThread(): var {
        if (!Array.isArray(chatThreads) || chatThreads.length === 0) return null;
        return chatThreads.find((thread) => thread.id === activeThreadId) || chatThreads[0];
    }

    function loadChatThreads(): void {
        let parsed = [];
        try { parsed = JSON.parse(chatThreadsFile.text()); } catch (e) {}
        chatThreads = (Array.isArray(parsed) ? parsed : []).map(normalizeThread);
        if (chatThreads.length === 0) {
            chatThreads = [normalizeThread({title: "Новый чат"})];
        }
        if (!chatThreads.some((thread) => thread.id === activeThreadId)) activeThreadId = chatThreads[0].id;
        syncLegacyChatProperties();
    }

    function persistChatThreads(): void {
        if (!chatThreadsFile) return;
        chatThreadsFile.setText(JSON.stringify(chatThreads, null, 2) + "\n");
    }

    function syncLegacyChatProperties(): void {
        const thread = currentChatThread();
        chatMessages = thread ? thread.messages : [];
        chatDraftText = thread ? thread.draft : "";
        chatQuotedMessage = thread ? thread.quote : "";
        chatActivityExpanded = thread ? thread.activityExpanded === true : false;
    }

    function createChatThread(title: string): string {
        const thread = normalizeThread({title: String(title || "").trim() || "Новый чат"});
        chatThreads = [thread].concat(chatThreads || []).slice(0, 50);
        activeThreadId = thread.id;
        syncLegacyChatProperties();
        persistChatThreads();
        return thread.id;
    }

    function switchChatThread(threadId: string): void {
        const thread = (chatThreads || []).find((item) => item.id === threadId);
        if (!thread) return;
        activeThreadId = thread.id;
        syncLegacyChatProperties();
    }

    function deleteChatThread(threadId: string): void {
        softDeleteChatThread(threadId);
    }

    function softDeleteChatThread(threadId: string): void {
        if (!threadId || !Array.isArray(chatThreads)) return;
        chatThreads = chatThreads.map((thread) => thread.id === threadId
            ? Object.assign({}, thread, {deletedAt: Date.now(), updatedAt: Date.now()}) : thread);
        if (!chatThreads.some((thread) => thread.id === activeThreadId && !thread.deletedAt)) {
            const next = chatThreads.find((thread) => !thread.deletedAt && !thread.archived);
            if (next) activeThreadId = next.id;
            else {
                const fresh = normalizeThread({title: "New chat"});
                chatThreads = [fresh].concat(chatThreads || []).slice(0, 50);
                activeThreadId = fresh.id;
            }
        }
        syncLegacyChatProperties();
        persistChatThreads();
    }

    function undoDeleteChatThread(threadId: string): void {
        chatThreads = (chatThreads || []).map((thread) => thread.id === threadId
            ? Object.assign({}, thread, {deletedAt: 0, updatedAt: Date.now()}) : thread);
        if (chatThreads.some((thread) => thread.id === threadId)) activeThreadId = threadId;
        syncLegacyChatProperties();
        persistChatThreads();
    }

    function archiveChatThread(threadId: string): void {
        chatThreads = (chatThreads || []).map((thread) => thread.id === threadId
            ? Object.assign({}, thread, {archived: true, updatedAt: Date.now()}) : thread);
        if (activeThreadId === threadId) {
            const next = chatThreads.find((thread) => !thread.archived && !thread.deletedAt);
            if (next) activeThreadId = next.id;
            else {
                const fresh = normalizeThread({title: "New chat"});
                chatThreads = [fresh].concat(chatThreads || []).slice(0, 50);
                activeThreadId = fresh.id;
            }
        }
        syncLegacyChatProperties();
        persistChatThreads();
    }

    function restoreChatThread(threadId: string): void {
        chatThreads = (chatThreads || []).map((thread) => thread.id === threadId
            ? Object.assign({}, thread, {archived: false, deletedAt: 0, updatedAt: Date.now()}) : thread);
        activeThreadId = threadId;
        syncLegacyChatProperties();
        persistChatThreads();
    }

    function renameChatThread(threadId: string, title: string): void {
        const clean = String(title || "").trim();
        if (!clean) return;
        updateThreadById(threadId, {title: clean});
    }

    function togglePinChatThread(threadId: string): void {
        const item = (chatThreads || []).find((thread) => thread.id === threadId);
        if (item) updateThreadById(threadId, {pinned: !item.pinned});
    }

    function updateThreadById(threadId: string, patch: var): void {
        chatThreads = (chatThreads || []).map((thread) => thread.id === threadId
            ? Object.assign({}, thread, patch || {}, {updatedAt: Date.now()}) : thread);
        syncLegacyChatProperties();
        persistChatThreads();
    }

    function updateChatThread(patch: var): void {
        const id = activeThreadId || currentChatThread()?.id;
        if (!id || !patch || typeof patch !== "object") return;
        chatThreads = (chatThreads || []).map((thread) => thread.id === id
            ? Object.assign({}, thread, patch, {updatedAt: Date.now()}) : thread);
        syncLegacyChatProperties();
        persistChatThreads();
    }

    function historyText(value: var, fallback: string): string {
        const text = value === undefined || value === null ? "" : String(value).trim();
        return text && text !== "undefined" ? text : fallback;
    }

    function appendHistory(kind: string, outcome: string): void {
        const entry = {
            timestamp: new Date().toISOString(),
            request: historyText(lastUserUtterance, "[Событие системы]"),
            context: historyText(activeContextLabel, ""),
            outcome: historyText(outcome, ""),
            kind: historyText(kind, "")
        };
        interactionHistory = interactionHistory.concat([entry]).slice(-30);
        historyFile.setText(JSON.stringify(interactionHistory, null, 2) + "\n");
        lastUserUtterance = "";
    }

    function rememberChatMessage(role: string, text: string, kind: string): void {
        rememberChatMessageForThread(activeThreadId, role, text, kind);
    }

    function rememberChatMessageForThread(threadId: string, role: string, text: string, kind: string, attachments: var): void {
        const clean = historyText(text, "");
        if (!clean) return;
        const thread = (chatThreads || []).find((item) => item.id === threadId);
        if (!thread) return;
        const safeAttachments = Array.isArray(attachments) ? attachments.slice(-6) : [];
        chatThreads = (chatThreads || []).map((item) => item.id === threadId
            ? Object.assign({}, item, {messages: (item.messages || []).concat([{role: role, msgText: clean, kind: kind || "", attachments: safeAttachments, activity: [], activityExpanded: false, diffExpanded: false}]).slice(-80), updatedAt: Date.now()})
            : item);
        if (threadId === activeThreadId) syncLegacyChatProperties();
        persistChatThreads();
    }

    function startRuntimeClient(): void {
        if (!runtime.running) runtime.running = true;
    }

    function flushPendingCommands(): void {
        if (!runtimeConnected || pendingCommands.length === 0) return;
        const commands = pendingCommands;
        pendingCommands = [];
        for (let i = 0; i < commands.length; i++) runtime.write(commands[i]);
    }

    function sendCommand(cmd: string, text: string, extra = null): void {
        requestSequence += 1;
        const command = {
            id: "quickshell-" + Date.now() + "-" + requestSequence,
            cmd: cmd,
            text: text
        };
        if (extra && typeof extra === "object") {
            for (const key in extra) command[key] = extra[key];
        }
        if (cmd === "text_input" && !command.thread_id && activeThreadId) command.thread_id = activeThreadId;
        const message = JSON.stringify(command) + "\n";
        if (!runtimeConnected) {
            if (cmd === "cancel") pendingCommands = [];
            pendingCommands = pendingCommands.concat([message]).slice(-8);
            startRuntimeClient();
            return;
        }
        runtime.write(message);
    }

    function toggleListening(): void {
        if (["idle", "awaiting_confirmation", "speaking"].includes(assistant.state)) {
            sendCommand("start", "");
        } else if (assistant.state === "listening") {
            sendCommand("stop", "");
        } else if (assistant.state === "processing" || assistant.state === "thinking_hard") {
            sendCommand("cancel", "");
        }
    }

    function setLlmEnabled(enabled: bool): void {
        sendCommand(enabled ? "llm_on" : "llm_off", "");
    }

    function runCmd(cmdList): void {
        Quickshell.execDetached(cmdList);
    }

    function executeIntent(msg): void {
        if (msg && msg.intent === "ui" && msg.target) {
            assistant.openPanelRequested(msg.target);
        }
    }
}
