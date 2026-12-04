import Quickshell
import Quickshell.Io
import QtQuick

ShellRoot {
    id: root

    property string activeScreenName: "DP-1"
    property string mode: "idle"
    property real globalX: 2400
    property real globalY: 40

    readonly property var expandedModes: ["launcher", "notifications", "settings"]
    readonly property bool isExpanded: expandedModes.includes(mode)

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
        isBusy: root.isExpanded

        onDodgeRequested: (targetX, targetY) => {
            root.globalX = targetX;
            root.globalY = targetY;
        }
    }

    function setModeOnFocusedOutput(targetMode) {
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

        function toggleNotifications(): void {
            if (root.mode === "notifications") {
                root.mode = "idle";
            } else {
                setModeOnFocusedOutput("notifications");
            }
        }

        function toggleMenu(): void {
            if (root.mode === "launcher") {
                root.mode = "idle";
            } else {
                setModeOnFocusedOutput("launcher");
            }
        }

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
            activeScreenName: root.activeScreenName
            replicaScreen: root.replicaScreen
            globalX: root.globalX
            globalY: root.globalY
            notifManager: root.notifManager

            onUpdatePosition: (newX, newY) => {
                root.globalX = newX;
                root.globalY = newY;
            }
            onModeRequested: (newMode) => root.mode = newMode
            onFocusedModeRequested: (newMode) => root.setModeOnFocusedOutput(newMode)
        }
    }
}
