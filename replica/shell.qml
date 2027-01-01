//@ pragma UseQApplication
import Quickshell
import Quickshell.Io
import QtQuick
import QtCore

ShellRoot {
    id: root

    property string activeScreenName: ""
    property string mode: "idle"
    property real globalX: 2400
    property real globalY: 40

    function ensureReplicaOnScreen() {
        if (!Quickshell.screens || Quickshell.screens.length === 0) return;
        const cx = root.globalX + 43;
        const cy = root.globalY + 38;
        const inside = Quickshell.screens.find(s =>
            cx >= s.x && cx < (s.x + s.width) &&
            cy >= s.y && cy < (s.y + s.height)
        );
        if (!Quickshell.screens.some(s => s.name === root.activeScreenName))
            root.activeScreenName = (inside ?? Quickshell.screens[0]).name;
        if (!inside) {
            const s0 = Quickshell.screens[0];
            root.globalX = s0.x + Math.max(40, s0.width - 150);
            root.globalY = s0.y + 40;
        }
    }

    Component.onCompleted: ensureReplicaOnScreen()
    Connections {
        target: Quickshell
        function onScreensChanged() { root.ensureReplicaOnScreen(); }
    }

    property var modulesRegistry: [
        {
            id: "llm",
            name: "Neural Brain",
            desc: "Fast local routing for everyday commands",
            type: "service",
            file: "",
            w: 0,
            h: 0,
            enabled: true,
            pinned: false
        },
        {
            id: "clock",
            name: "Timer",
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
            name: "Orbital Tray",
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
            name: "Apps",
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
            name: "Notifications",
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
            name: "Auto Dodge",
            desc: "Avoid overlapping windows",
            type: "service",
            file: "",
            w: 0,
            h: 0,
            enabled: true,
            pinned: false
        },
            {
                id: "chat",
                name: "Chat",
                desc: "Text interface for Replica",
                type: "panel",
                file: "modules/CustomChat.qml",
                w: 760,
                h: 720,
                enabled: true,
                pinned: false
            },
            {
                id: "clipboard",
                name: "Clipboard",
                desc: "Clipboard history and snippets",
                type: "panel",
                file: "modules/Clipboard.qml",
                w: 420,
                h: 460,
                enabled: true,
                pinned: false
            }
        ]

    property var baseColors: ({
        background: "#11131a",
        surface: "#11131a",
        surface_container: "#1b1d24",
        surface_container_high: "#252834",
        foreground: "#e6e8ef",
        muted: "#94a3b8",
        primary: "#7aa2f7",
        on_primary: "#11131a",
        secondary: "#bb9af7",
        tertiary: "#9ece6a",
        border: "#78689d",
        outline: "#3b4052",
        error: "#f7768e"
    })
    property var matugenColors: ({})
    property var overrideColors: ({})
    readonly property var theme: Object.assign({}, baseColors, matugenColors, overrideColors)

    FileView {
        id: matugenColorsFile
        path: root.replicaStateDir + "/colors.json"
        blockLoading: true
        watchChanges: true
        onFileChanged: reload()
        onLoaded: {
            try {
                const parsed = JSON.parse(matugenColorsFile.text());
                if (parsed && typeof parsed === "object") root.matugenColors = parsed;
            } catch (e) {}
        }
    }

    FileView {
        id: customOverridesFile
        path: root.replicaStateDir + "/custom_overrides.json"
        blockLoading: true
        watchChanges: true
        onFileChanged: reload()
        onLoaded: {
            try {
                const parsed = JSON.parse(customOverridesFile.text());
                if (parsed && typeof parsed === "object") root.overrideColors = parsed;
            } catch (e) {}
        }
    }

    property var screenOverlays: []
    readonly property string screenOverlayHelper: Quickshell.shellPath("screen_overlay_helper.py")
    readonly property string userHome: decodeURIComponent(String(StandardPaths.writableLocation(StandardPaths.HomeLocation)).replace(/^file:\/\//, ""))
    readonly property string replicaStateDir: Quickshell.env("REPLICA_STATE_DIR")
        || ((Quickshell.env("XDG_STATE_HOME") || root.userHome + "/.local/state") + "/replica")

    FileView {
        id: screenOverlaysFile
        atomicWrites: false
        path: root.replicaStateDir + "/screen_overlays.json"
        blockLoading: true
        watchChanges: true
        onFileChanged: reload()
        onLoaded: {
            try {
                const parsed = JSON.parse(screenOverlaysFile.text());
                if (Array.isArray(parsed)) root.screenOverlays = parsed;
            } catch (e) {}
        }
    }

    Process {
        id: screenOverlayProc
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const parsed = JSON.parse(this.text.trim());
                    if (Array.isArray(parsed)) root.screenOverlays = parsed;
                } catch (e) {}
            }
        }
    }
    Process { id: overlayClipProc }

    function runScreenOverlay(ovMode) {
        screenOverlayProc.running = false;
        screenOverlayProc.command = ["python3", root.screenOverlayHelper, ovMode];
        screenOverlayProc.running = true;
    }

    function clearScreenOverlays() {
        root.screenOverlays = [];
        screenOverlayProc.command = ["python3", root.screenOverlayHelper, "clear"];
        screenOverlayProc.running = false;
        screenOverlayProc.running = true;
    }

    function removeScreenOverlay(ovId) {
        root.screenOverlays = root.screenOverlays.filter(i => i.id !== ovId);
        screenOverlayProc.command = ["python3", root.screenOverlayHelper, "remove", ovId];
        screenOverlayProc.running = false;
        screenOverlayProc.running = true;
    }

    function copyScreenOverlay(txt) {
        overlayClipProc.command = ["python3", root.screenOverlayHelper, "copy", txt];
        overlayClipProc.running = false;
        overlayClipProc.running = true;
    }

    property var savedWindowGeometry: ({})

    FileView {
        id: windowGeometryFile
        path: root.replicaStateDir + "/window_geometry.json"
        blockLoading: true
        onLoaded: {
            try {
                const parsed = JSON.parse(windowGeometryFile.text());
                if (parsed && typeof parsed === "object") root.savedWindowGeometry = parsed;
            } catch (e) {}
        }
    }

    function saveWindowGeometry(modId, w, h, offsetX, offsetY) {
        if (!modId) return;
        const next = Object.assign({}, root.savedWindowGeometry);
        next[modId] = {
            w: Math.round(w),
            h: Math.round(h),
            offsetX: Math.round(offsetX),
            offsetY: Math.round(offsetY)
        };
        root.savedWindowGeometry = next;
        windowGeometryFile.setText(JSON.stringify(next, null, 2));
    }

    function resetWindowGeometry(modId) {
        if (!modId) return;
        const next = Object.assign({}, root.savedWindowGeometry);
        delete next[modId];
        root.savedWindowGeometry = next;
        windowGeometryFile.setText(JSON.stringify(next, null, 2));
    }

    property var savedModuleStates: ({})

    function applySavedStates(list) {
        const saved = root.savedModuleStates;
        if (!saved || Object.keys(saved).length === 0) return list;
        return list.map(m => {
            if (saved[m.id]) {
                return Object.assign({}, m, {
                    enabled: saved[m.id].enabled !== undefined ? saved[m.id].enabled : m.enabled,
                    pinned: saved[m.id].pinned !== undefined ? saved[m.id].pinned : m.pinned
                });
            }
            return m;
        });
    }

    function restorePinnedMode() {
        if (root.mode !== "idle") return;
        const pinned = root.modulesRegistry.find(m => m.pinned && m.type === "panel" && m.enabled);
        if (pinned) {
            root.mode = pinned.id;
        }
    }

    FileView {
        id: stateFile
        path: root.replicaStateDir + "/modules.json"
        blockLoading: true

        onLoaded: {
            try {
                const content = stateFile.text();
                if (content) {
                    const saved = JSON.parse(content);
                    if (saved && typeof saved === "object") {
                        root.savedModuleStates = saved;
                        root.modulesRegistry = root.applySavedStates(root.modulesRegistry);
                    }
                }
            } catch (e) {}
            root.assistantController.setLlmEnabled(root.isModuleEnabled("llm"));
        }
    }

    FileView {
        id: customModulesFile
        path: root.replicaStateDir + "/custom_modules.json"
        blockLoading: true
        watchChanges: true

        onFileChanged: reload()
        onLoaded: {
            try {
                const content = customModulesFile.text();
                if (content) {
                    const parsed = JSON.parse(content);
                    const customList = Array.isArray(parsed) ? parsed.filter(m =>
                        m && typeof m.id === "string" && m.id.startsWith("custom_")
                        && typeof m.file === "string" && /^modules\/Custom[A-Za-z0-9]+\.qml$/i.test(m.file)
                        && Number.isFinite(m.w) && Number.isFinite(m.h)) : null;
                    if (Array.isArray(customList)) {
                        const baseModules = root.modulesRegistry.filter(m => !m.id.startsWith("custom_"));
                        root.modulesRegistry = root.applySavedStates(baseModules.concat(customList));
                    }
                }
            } catch (e) {}
        }
    }

    function saveState() {
        const data = Object.assign({}, root.savedModuleStates);
        for (const m of root.modulesRegistry) {
            data[m.id] = { enabled: m.enabled, pinned: m.pinned };
        }
        root.savedModuleStates = data;
        stateFile.setText(JSON.stringify(data, null, 2));
    }
    function isModuleEnabled(modId) {
        const found = modulesRegistry.find(m => m.id === modId);
        return found ? Boolean(found.enabled) : false;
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
        stateDirectory: root.replicaStateDir
        onOpenPanelRequested: (panelId) => {
            if (panelId === "screen_translate") root.runScreenOverlay("translate");
            else if (panelId === "clear_overlays") root.clearScreenOverlays();
            else root.setModeOnFocusedOutput(panelId);
        }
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
        if (getFocusedOutput.pendingModes.length === 0 || getFocusedOutput.pendingModes[getFocusedOutput.pendingModes.length - 1] !== targetMode) {
            getFocusedOutput.pendingModes.push(targetMode);
        }
        if (!getFocusedOutput.running) getFocusedOutput.running = true;
    }

    Process {
        id: getFocusedOutput
        command: ["niri", "msg", "-j", "focused-output"]
        property var pendingModes: []

        stdout: StdioCollector { id: focusedOutputData }
        onExited: exitCode => {
            let outputName = "";
            if (exitCode === 0) {
                try { outputName = JSON.parse(focusedOutputData.text)?.name ?? ""; } catch (e) {}
            }
            root.activeScreenName = Quickshell.screens.some(s => s.name === outputName)
                ? outputName : (root.replicaScreen?.name ?? "");
            if (getFocusedOutput.pendingModes.length > 0) {
                root.mode = getFocusedOutput.pendingModes.shift();
                if (getFocusedOutput.pendingModes.length > 0) getFocusedOutput.running = true;
            }
        }
    }

    IpcHandler {
        target: "replica"
        function open(targetMode: string): void { root.setModeOnFocusedOutput(targetMode); }
        function toggleChat(): void { toggle("chat"); }

        function toggle(targetMode: string): void {
            if (root.mode === targetMode || getFocusedOutput.pendingModes.includes(targetMode)) {
                getFocusedOutput.pendingModes = getFocusedOutput.pendingModes.filter(mode => mode !== targetMode);
                root.mode = "idle";
            } else {
                setModeOnFocusedOutput(targetMode);
            }
        }

        function toggleNotifications(): void { toggle("notifications"); }
        function toggleMenu(): void { toggle("launcher"); }
        function screenTranslate(): void { root.runScreenOverlay("translate"); }
        function selTranslate(): void { root.runScreenOverlay("sel_translate"); }
        function screenExplain(): void { root.runScreenOverlay("explain"); }
        function screenOcr(): void { root.runScreenOverlay("ocr"); }
        function clearOverlays(): void { root.clearScreenOverlays(); }
        function setRecording(recMode: string): void {
            root.recordingController.setRecording(recMode);
        }

        function toggleVoice(): void {
            root.assistantController.toggleListening();
        }

        function cancel(): void {
            root.assistantController.sendCommand("cancel", "");
        }
    }

    Variants {
        model: Quickshell.screens

        ScreenOverlay {
            required property var modelData
            targetScreen: modelData
            assistantController: root.assistantController

            mode: root.mode
            theme: root.theme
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
            savedWindowGeometry: root.savedWindowGeometry
            screenOverlays: root.screenOverlays
            onRemoveOverlayRequested: (ovId) => root.removeScreenOverlay(ovId)
            onCopyOverlayRequested: (txt) => root.copyScreenOverlay(txt)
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
            onSaveGeometryRequested: (modId, w, h, ox, oy) => root.saveWindowGeometry(modId, w, h, ox, oy)
            onResetGeometryRequested: (modId) => root.resetWindowGeometry(modId)
            onStopRecordingRequested: root.recordingController.stop()
            onToggleVoiceRequested: root.assistantController.toggleListening()
        }
    }
}
