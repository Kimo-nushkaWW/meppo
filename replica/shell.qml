import Quickshell
import Quickshell.Io
import QtQuick

ShellRoot {
    id: root

    property string activeScreenName: "DP-1"
    property string mode: "idle"
    property real globalX: 2400
    property real globalY: 40

    // ЕДИНЫЙ РЕЕСТР МОДУЛЕЙ
    // Чтобы добавить новый модуль, просто допишите объект в этот массив!
    property var modulesRegistry: [
        {
            id: "launcher",
            name: "Приложения",
            desc: "Поиск и запуск программ",
            type: "panel",
            file: "modules/LauncherMenu.qml",
            w: 460,
            h: 380,
            enabled: true
        },
        {
            id: "notifications",
            name: "Уведомления",
            desc: "Всплывающие облачка и история",
            type: "panel",
            file: "modules/NotificationPanel.qml",
            w: 420,
            h: 440,
            enabled: true
        },
        {
            id: "dodge",
            name: "Уклонение от окон",
            desc: "Авто-перелёт на свободное место",
            type: "service",
            file: "",
            w: 0,
            h: 0,
            enabled: true
        }
    ]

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
        // Если выключили модуль, который сейчас открыт — сворачиваем в каплю
        if (root.mode === modId && !isModuleEnabled(modId)) {
            root.mode = "idle";
        }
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

    property NotificationManager notifManager: NotificationManager {}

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

        // Универсальный вызов любого модуля из биндов Niri:
        // quickshell ipc call replica toggle <id_модуля>
        function toggle(targetMode: string): void {
            if (root.mode === targetMode) {
                root.mode = "idle";
            } else {
                setModeOnFocusedOutput(targetMode);
            }
        }

        function toggleNotifications(): void { toggle("notifications"); }
        function toggleMenu(): void { toggle("launcher"); }

        function toggleVoice(): void {
            root.mode = (root.mode === "listening") ? "idle" : "listening";
        }
    }

    Variants {
        model: Quickshell.screens

        ScreenOverlay {
            required property var modelData
            targetScreen: modelData

            mode: root.mode
            isExpanded: root.isExpanded
            activeModule: root.activeModule
            activeScreenName: root.activeScreenName
            replicaScreen: root.replicaScreen
            globalX: root.globalX
            globalY: root.globalY
            notifManager: root.notifManager
            modulesRegistry: root.modulesRegistry
            notificationsEnabled: root.isModuleEnabled("notifications")

            onUpdatePosition: (newX, newY) => {
                root.globalX = newX;
                root.globalY = newY;
            }
            onModeRequested: (newMode) => root.mode = newMode
            onFocusedModeRequested: (newMode) => root.setModeOnFocusedOutput(newMode)
            onToggleModuleRequested: (modId) => root.toggleModule(modId)
        }
    }
}
