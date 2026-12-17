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
    readonly property string socketPath: Quickshell.env("REPLICA_RUNTIME_SOCKET") || stateDirectory + "/runtime.sock"
    property bool runtimeConnected: false
    property int requestSequence: 0
    property var pendingCommands: []

    signal openPanelRequested(string panelId)
    signal messageReceived(string role, string text, string kind)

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
                    if (msg.event === "error") {
                        const errText = msg.error || msg.message || "Voice engine error";
                        assistant.messageReceived("error", errText, "error");
                        if (errText !== "Runtime is busy") {
                            assistant.micLevel = 0.0;
                            assistant.appendHistory("error", errText);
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
                    } else if (msg.event === "level") {
                        assistant.micLevel = msg.level !== null ? msg.level : msg.value;
                    } else if (msg.event === "debug") {
                        if (msg.stage === "whisper") {
                            const utterance = msg.transcript || msg.user_text || msg.text;
                            if (utterance) {
                                assistant.lastUserUtterance = String(utterance).trim();
                                assistant.messageReceived("user", assistant.lastUserUtterance, "request");
                            }
                        }
                    } else if (msg.event === "proactive") {
                        assistant.messageReceived("assistant", msg.text || "", "proactive");
                        assistant.lastText = msg.text || "";
                        assistant.runCmd(["notify-send", "REPLICA // OBSERVER", msg.text || "Системное предупреждение"]);
                        assistant.appendHistory("proactive", msg.text || "Системное предупреждение");
                    } else if (msg.event === "result") {
                        const result = msg.result || msg;
                        const utterance = result.transcript || result.user_text || msg.transcript || msg.user_text;
                        if (utterance) assistant.lastUserUtterance = String(utterance).trim();
                        assistant.lastText = result.raw_speech || result.text || "";
                        if (result.observer && result.text) {
                            assistant.runCmd(["notify-send", "REPLICA // OBSERVER", result.text]);
                        }
                        if (result.intent || result.text) {
                            assistant.messageReceived("assistant", result.text || "", result.intent || "reply");
                            assistant.appendHistory("result", result.text || result.intent || "Действие выполнено");
                            assistant.executeIntent(result);
                        }
                    } else if (msg.event === "interview") {
                        const utterance = msg.user_text || msg.transcript || msg.text;
                        if (utterance) assistant.lastUserUtterance = String(utterance).trim();
                        assistant.lastText = msg.text || "";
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

    Component.onCompleted: startRuntimeClient()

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

    function startRuntimeClient(): void {
        if (!runtime.running) runtime.running = true;
    }

    function flushPendingCommands(): void {
        if (!runtimeConnected || pendingCommands.length === 0) return;
        const commands = pendingCommands;
        pendingCommands = [];
        for (let i = 0; i < commands.length; i++) runtime.write(commands[i]);
    }

    function sendCommand(cmd: string, text: string): void {
        requestSequence += 1;
        const message = JSON.stringify({
            id: "quickshell-" + Date.now() + "-" + requestSequence,
            cmd: cmd,
            text: text
        }) + "\n";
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
