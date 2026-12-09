//@ pragma UseQApplication
import Quickshell
import Quickshell.Io
import QtQuick

ShellRoot {
    id: root

    property string activeScreenName: "DP-1"
    property string mode: "idle"
    property real globalX: 2400
    property real globalY: 40

    property var modulesRegistry: [
        {
            id: "llm",
            name: "NEURAL BRAIN",
            desc: "Local Qwen 2.5 AI (uses ~2GB VRAM)",
            type: "service",
            file: "",
            w: 0,
            h: 0,
            enabled: true,
            pinned: false
        },
        {
            id: "clock",
            name: "CLOCK & TIMER",
            desc: "Floating HUD clock and timer",
            type: "panel",
            file: "modules/ClockPanel.qml",
            w: 380,
            h: 350,
            enabled: true,
            pinned: false
        },
        {
            id: "tray",
            name: "ORBITAL TRAY",
            desc: "Background apps orbiting Replica",
            type: "service",
            file: "",
            w: 0,
            h: 0,
            enabled: true,
            pinned: false
        },
        {
            id: "launcher",
            name: "APPS",
            desc: "Search and launch applications",
            type: "panel",
            file: "modules/LauncherMenu.qml",
            w: 460,
            h: 380,
            enabled: true,
            pinned: true
        },
        {
            id: "notifications",
            name: "NOTIFICATIONS",
            desc: "Popups and notification history",
            type: "panel",
            file: "modules/NotificationPanel.qml",
            w: 420,
            h: 440,
            enabled: true,
            pinned: false
        },
        {
            id: "dodge",
            name: "AUTO DODGE",
            desc: "Avoid overlapping windows",
            type: "service",
            file: "",
            w: 0,
            h: 0,
            enabled: true,
            pinned: false
        }
    ]

    FileView {
        id: stateFile
        path: Quickshell.env("HOME") + "/.local/state/replica/modules.json"
        blockLoading: true

        onLoaded: {
            try {
                const saved = JSON.parse(stateFile.text());
                if (saved && typeof saved === "object") {
                    root.modulesRegistry = root.modulesRegistry.map(m => {
                        if (saved[m.id]) {
                            return Object.assign({}, m, {
                                enabled: saved[m.id].enabled ?? m.enabled,
                                pinned: saved[m.id].pinned ?? m.pinned
                            });
                        }
                        return m;
                    });
                }
            } catch (e) {}
            root.assistantController.setLlmEnabled(root.isModuleEnabled("llm"));
        }
    }

    FileView {
        id: customModulesFile
        path: Quickshell.env("HOME") + "/.local/state/replica/custom_modules.json"
        blockLoading: true
        watchChanges: true

        onFileChanged: reload()
        onLoaded: {
            try {
                const customList = JSON.parse(customModulesFile.text());
                if (Array.isArray(customList)) {
                    const baseIds = new Set(root.modulesRegistry.filter(m => !m.id.startsWith("custom_")).map(m => m.id));
                    const filteredBase = root.modulesRegistry.filter(m => baseIds.has(m.id));
                    root.modulesRegistry = filteredBase.concat(customList);
                }
            } catch (e) {}
        }
    }


    function saveState(): void {
        const data = {};
        for (const m of root.modulesRegistry) {
            data[m.id] = { enabled: m.enabled, pinned: m.pinned };
        }
        stateFile.setText(JSON.stringify(data, null, 2));
    }

    function isModuleEnabled(modId) {
        const mod = modulesRegistry.find(m => m.id === modId);
        return mod ? mod.enabled : false;
    }

    function toggleModule(modId) {
        modulesRegistry = modulesRegistry.map(m => {
            if (m.id === modId) {
                return Object.assign({}, m, { enabled: !m.enabled });
            }
            return m;
        });
        saveState();

        if (modId === "llm") {
            root.assistantController.setLlmEnabled(isModuleEnabled("llm"));
        }

        if (root.mode === modId && !isModuleEnabled(modId)) {
            root.mode = "idle";
        }
    }

    function toggleModulePinned(modId) {
        modulesRegistry = modulesRegistry.map(m => {
            if (m.id === modId) {
                return Object.assign({}, m, { pinned: !m.pinned });
            }
            return m;
        });
        saveState();
    }

    readonly property var activeModule: modulesRegistry.find(m => m.id === mode && m.type === "panel") ?? null
    readonly property bool isExpanded: mode === "modules" || Boolean(activeModule)

    readonly property var replicaScreen: {
        const cx = globalX + 43;
        const cy = globalY + 38;
        return Quickshell.screens.find(s =>
            cx >= s.x && cx < (s.x + s.width) &&
            cy >= s.y && cy < (s.y + s.height)
        ) ?? Quickshell.screens[0];
    }

    property AssistantController assistantController: AssistantController {
        onOpenPanelRequested: (panelId) => root.setModeOnFocusedOutput(panelId)
    }
    property NotificationManager notifManager: NotificationManager {}
    property RecordingController recordingController: RecordingController {}

    NiriWatcher {
        id: niriWatcher
        replicaX: root.globalX
        replicaY: root.globalY
        replicaWidth: 86
        replicaHeight: 76
        isBusy: root.isExpanded || !root.isModuleEnabled("dodge")

        onDodgeRequested: (targetX, targetY) => {
            root.globalX = targetX;
            root.globalY = targetY;
        }
    }

    function setModeOnFocusedOutput(targetMode) {
        if (targetMode !== "modules" && !isModuleEnabled(targetMode)) return;
        getFocusedOutput.pendingMode = targetMode;
        getFocusedOutput.running = true;
    }

    Process {
        id: getFocusedOutput
        command: ["niri", "msg", "-j", "focused-output"]
        property string pendingMode: "launcher"

        stdout: SplitParser {
            splitMarker: ""
            onRead: (data) => {
                try {
                    const out = JSON.parse(data);
                    if (out && out.name) {
                        root.activeScreenName = out.name;
                    }
                } catch (e) {}
                root.mode = getFocusedOutput.pendingMode;
            }
        }
    }

    IpcHandler {
        target: "replica"

        function toggle(targetMode: string): void {
            if (root.mode === targetMode) {
                root.mode = "idle";
            } else {
                setModeOnFocusedOutput(targetMode);
            }
        }

        function toggleNotifications(): void { toggle("notifications"); }
        function toggleMenu(): void { toggle("launcher"); }
        function setRecording(recMode: string): void {
            root.recordingController.setRecording(recMode);
        }

        function toggleVoice(): void {
            root.assistantController.toggleListening();
        }

        function cancel(): void {
            root.assistantController.sendCommand("cancel");
        }
    }

    Variants {
        model: Quickshell.screens

        ScreenOverlay {
            required property var modelData
            targetScreen: modelData

            mode: root.mode
            isExpanded: root.isExpanded
            recordingMode: root.recordingController.recordingMode
            voiceState: root.assistantController.state
            micLevel: root.assistantController.micLevel
            activeContextLabel: root.assistantController.activeContextLabel
            awaitingConfirmation: root.assistantController.awaiting_confirmation
            interactionHistory: root.assistantController.interactionHistory
            activeModule: root.activeModule
            activeScreenName: root.activeScreenName
            replicaScreen: root.replicaScreen
            globalX: root.globalX
            globalY: root.globalY
            notifManager: root.notifManager
            modulesRegistry: root.modulesRegistry
            notificationsEnabled: root.isModuleEnabled("notifications")
            trayEnabled: root.isModuleEnabled("tray")
            clockEnabled: root.isModuleEnabled("clock")

            onUpdatePosition: (newX, newY) => {
                root.globalX = newX;
                root.globalY = newY;
            }
            onModeRequested: (newMode) => root.mode = newMode
            onFocusedModeRequested: (newMode) => root.setModeOnFocusedOutput(newMode)
            onToggleModuleRequested: (modId) => root.toggleModule(modId)
            onTogglePinRequested: (modId) => root.toggleModulePinned(modId)
            onStopRecordingRequested: root.recordingController.stop()
            onToggleVoiceRequested: root.assistantController.toggleListening()
        }
    }
}
