import Quickshell
import Quickshell.Wayland
import Quickshell.Io
import QtQuick
import QtQuick.Layouts

ShellRoot {
    id: root

    property string activeScreenName: "DP-1"

    // Состояния Реплики: "idle" (капля), "listening" (слушает голос), "launcher" (меню)
    property string mode: "idle"

    property real globalX: 2400
    property real globalY: 40

    property real savedX: 2400
    property real savedY: 40

    NiriWatcher {
        id: niriWatcher
        currentReplicaScreenName: root.replicaScreen.name
        isBusy: root.mode === "launcher"

        onDodgeRequested: (targetX, targetY) => {
            // Запоминаем место перед побегом
            root.savedX = root.globalX;
            root.savedY = root.globalY;

            // Перелетаем на свободный монитор
            root.globalX = targetX;
            root.globalY = targetY;
        }

        onRestoreRequested: {
            // Возвращаемся обратно после сворачивания/закрытия игры
            root.globalX = root.savedX;
            root.globalY = root.savedY;
        }
    }

    readonly property var replicaScreen: {
        const cx = globalX + 31;
        const cy = globalY + 22;
        return Quickshell.screens.find(s =>
            cx >= s.x && cx < (s.x + s.width) &&
            cy >= s.y && cy < (s.y + s.height)
        ) ?? Quickshell.screens[0];
    }

    function setModeOnFocusedOutput(targetMode) {
        getFocusedOutput.pendingMode = targetMode;
        getFocusedOutput.running = true;
    }

    Process {
        id: getFocusedOutput
        command: ["niri" , "msg", "-j", "focused-output"]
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

    // IPC-интерфейс для вызова из горячих клавиш Niri!
    IpcHandler {
        target: "replica"

        function toggleMenu(): void {
            if (root.mode === "launcher") {
                root.mode = "idle";
            } else {
                setModeOnFocusedOutput("launcher")
            }
        }

        function toggleVoice(): void {
            root.mode = (root.mode === "listening") ? "idle" : "listening";
        }
    }

    Variants {
        model: Quickshell.screens

        PanelWindow {
            id: win
            required property var modelData
            screen: modelData

            // Определяем, должен ли этот монитор показывать меню или саму Реплику
            readonly property bool isTargetScreen: (root.mode === "launcher")
                ? (win.screen.name === root.activeScreenName)
                : (root.replicaScreen === win.screen)

            anchors { top: true; left: true; right: true; bottom: true }
            color: "transparent"

            // Перехватываем фокус клавиатуры только на том мониторе, где открыто меню
            WlrLayershell.keyboardFocus: (root.mode === "launcher" && win.isTargetScreen)
                ? WlrKeyboardFocus.Exclusive
                : WlrKeyboardFocus.None

            mask: Region { item: replicaBody }

            Rectangle {
                id: replicaBody

                // Скрываем дубликат на втором мониторе, когда открыто меню
                visible: win.isTargetScreen || (root.mode !== "launcher" && Math.abs(root.globalX - win.screen.x) < win.width)

                // Переводим глобальные координаты в локальные координаты текущего экрана
                x: (root.mode === "launcher" && win.isTargetScreen)
                    ? (win.width - width) / 2
                    : (root.globalX - win.screen.x)

                y: (root.mode === "launcher" && win.isTargetScreen)
                    ? (win.height - height) / 2
                    : (root.globalY - win.screen.y)

                width: (root.mode === "launcher" && win.isTargetScreen) ? 460 :86
                height: (root.mode === "launcher" && win.isTargetScreen) ? 380 : 76
                radius: (root.mode === "launcher" && win.isTargetScreen) ? 24 : height / 2

                color: (root.mode === "launcher" && win.isTargetScreen) ? "#11131a" : "transparent"
                border.color: (root.mode === "launcher" && win.isTargetScreen) ? "#78689d" : "transparent"
                border.width: (root.mode === "launcher" && win.isTargetScreen) ? 2 : 0

                Behavior on x {
                    enabled: !dragArea.pressed
                    NumberAnimation { duration: 400; easing.type: Easing.OutBack; easing.overshoot: 0.8 }
                }
                Behavior on y {
                    enabled: !dragArea.pressed
                    NumberAnimation { duration: 400; easing.type: Easing.OutBack; easing.overshoot: 0.8 }
                }
                Behavior on width { NumberAnimation { duration: 400; easing.type: Easing.OutBack; easing.overshoot: 0.9 } }
                Behavior on height { NumberAnimation { duration: 400; easing.type: Easing.OutBack; easing.overshoot: 0.8 } }
                Behavior on radius { NumberAnimation { duration: 350; easing.type: Easing.OutCubic } }
                Behavior on color { ColorAnimation { duration: 250 } }

                ReplicaAvatar {
                    anchors.fill: parent
                    mode: root.mode
                    visible: !(root.mode === "launcher" && win.isTargetScreen)
                }

                // Свободное перетаскивание через глобальные координаты
                MouseArea {
                    id: dragArea
                    anchors.fill: parent
                    enabled: root.mode !== "launcher"

                    property real startMouseGlobalX: 0
                    property real startMouseGlobalY: 0
                    property real startReplicaX: 0
                    property real startReplicaY: 0
                    property bool moved: false

                    onPressed: (mouse) => {
                        const globalPos = mapToGlobal(mouse.x, mouse.y);
                        startMouseGlobalX = win.screen.x + globalPos.x;
                        startMouseGlobalY = win.screen.y + globalPos.y;
                        startReplicaX = root.globalX;
                        startReplicaY = root.globalY;
                        moved = false;
                    }

                    onPositionChanged: (mouse) => {
                        if (pressed) {
                            const globalPos = mapToGlobal(mouse.x, mouse.y);
                            const curX = win.screen.x + globalPos.x;
                            const curY = win.screen.y + globalPos.y;
                            const dx = curX - startMouseGlobalX;
                            const dy = curY - startMouseGlobalY;

                            if (Math.abs(dx) > 3 || Math.abs(dy) > 3) {
                                moved = true;
                            }

                            root.globalX = startReplicaX + dx;
                            root.globalY = startReplicaY + dy;
                        }
                    }

                    onClicked: {
                        if (!moved) {
                            root.mode = (root.mode === "idle") ? "listening" : "idle";
                        }
                    }
                }

                LauncherMenu {
                    anchors.fill: parent
                    anchors.margins: 20
                    visible: root.mode === "launcher" && win.isTargetScreen
                    opacity: visible ? 1.0 : 0.0
                    Behavior on opacity { NumberAnimation { duration: 250 } }

                    onCloseRequested: root.mode = "idle"
                }
            }
        }
    }
}
