import Quickshell
import Quickshell.Io
import QtQuick

QtObject {
    id: assistant

    property string state: "idle"
    property real micLevel: 0.0
    property string lastText: ""

    signal openPanelRequested(string panelId)

    property Process worker: Process {
        command: ["python3", Quickshell.env("HOME") + "/.config/quickshell/voice_worker.py"]
        running: true
        stdinEnabled: true

        stdout: SplitParser {
            onRead: (line) => {
                try {
                    const msg = JSON.parse(line);
                    if (msg.event === "state") {
                        assistant.state = msg.state;
                        if (msg.state !== "listening") assistant.micLevel = 0.0;
                    } else if (msg.event === "level") {
                        assistant.micLevel = msg.value;
                    } else if (msg.event === "debug") {
                        console.log("[Replica DEBUG]:", JSON.stringify(msg)); 
                    } else if (msg.event === "result") {
                        console.log("[Replica AI]:", JSON.stringify(msg));
                        assistant.lastText = msg.raw_speech || msg.text || "";
                        assistant.executeIntent(msg);
                    }
                } catch (e) {}
            }
        }
    }

    function toggleListening(): void {
        if (assistant.state === "idle") {
            worker.write("start\n");
        } else if (assistant.state === "listening") {
            worker.write("stop\n");
        }
    }

    function setLlmEnabled(enabled: bool): void {
        worker.write(enabled ? "llm_on\n" : "llm_off\n");
    }

    property Process execProc: Process {}

    function runCmd(cmdList): void {
        execProc.running = false;
        execProc.command = cmdList;
        execProc.running = true;
    }

    function executeIntent(msg): void {
        if (!msg || msg.intent === "none") return;

        if (msg.intent === "app" && msg.target) {
            runCmd(["sh", "-c", msg.target + " &"]);
                } else if (msg.intent === "volume") {
            if (msg.action === "up") {
                runCmd(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%+"]);
            } else if (msg.action === "down") {
                runCmd(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"]);
            } else if (msg.action === "mute") {
                runCmd(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1"]);
            } else if (msg.action === "unmute") {
                runCmd(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"]);
            } else if (msg.action === "set" && msg.value !== undefined) {
                const vol = Math.max(0, Math.min(100, Number(msg.value))) / 100.0;
                runCmd(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", vol.toFixed(2)]);
            }
        } else if (msg.intent === "media") {
            const act = (msg.action === "next" || msg.action === "previous") ? msg.action : "play-pause";
            runCmd(["playerctl", act]);
        } else if (msg.intent === "niri") {
            if (msg.action === "close-window" || msg.action === "fullscreen-window") {
                runCmd(["niri", "msg", "action", msg.action]);
            } else if ((msg.action === "focus-workspace" || msg.action === "move-window-to-workspace") && msg.target) {
                runCmd(["niri", "msg", "action", msg.action, String(msg.target)]);
            }
        } else if (msg.intent === "record") {
            if (msg.mode === "mic") runCmd(["niri-record-mic"]);
            else runCmd(["niri-record"]);
        } else if (msg.intent === "ui" && msg.target) {
            assistant.openPanelRequested(msg.target);
        } else if (msg.intent === "reply" && msg.text) {
            runCmd(["notify-send", "REPLICA", msg.text]);
        }  else if (msg.intent === "shell" && msg.cmd) {
         if (msg.text) runCmd(["notify-send", "REPLICA // EXEC", msg.text]);
         runCmd(["sh", "-c", msg.cmd]);
        }
    }
}
