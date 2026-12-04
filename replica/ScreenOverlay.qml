import Quickshell
import Quickshell.Wayland
import QtQuick

PanelWindow {
    id: win

    required property var targetScreen
    required property string mode
    required property bool isExpanded
    required property string activeScreenName
    required property var replicaScreen
    required property real globalX
    required property real globalY
    required property var notifManager

    signal updatePosition(real newX, real newY)
    signal modeRequested(string newMode)
    signal focusedModeRequested(string newMode)

    screen: targetScreen

    readonly property bool isTargetScreen: win.isExpanded
        ? (win.screen.name === win.activeScreenName)
        : (win.replicaScreen === win.screen)

    anchors { top: true; left: true; right: true; bottom: true }
    color: "transparent"

    // 1. Перехватываем клавиатуру для ЛЮБОГО раскрытого меню (чтобы работал Esc)
    WlrLayershell.keyboardFocus: (win.isExpanded && win.isTargetScreen)
        ? WlrKeyboardFocus.Exclusive
        : WlrKeyboardFocus.None

    // 2. Если меню открыто — ловим клики по всему экрану (чтобы закрывать по клику мимо)
    mask: win.isExpanded ? null : idleMask

    Region {
        id: idleMask
        regions: [
            Region { item: replicaBody },
            Region { item: toastBubble }
        ]
    }

    // 3. Невидимая фоновая зона: закрывает любое меню при клике за его пределами
    MouseArea {
        anchors.fill: parent
        enabled: win.isExpanded
        onClicked: win.modeRequested("idle")
    }

    // Всплывающее облачко уведомления
    NotificationToast {
        id: toastBubble
        isShowing: Boolean(win.notifManager?.popupVisible) && (win.replicaScreen.name === win.screen.name) && !win.isExpanded
        updateTrigger: win.notifManager?.updateTrigger ?? 0
        notification: win.notifManager?.latestNotification ?? null
        anchorX: replicaBody.x
        anchorY: replicaBody.y
        anchorWidth: replicaBody.width
        anchorHeight: replicaBody.height
        screenWidth: win.width
        screenHeight: win.height

        onClicked: {
            win.notifManager.popupVisible = false;
            win.focusedModeRequested("notifications");
        }
    }


    // Главный трансформируемый корпус
    Rectangle {
        id: replicaBody

        visible: win.isTargetScreen || (!win.isExpanded && Math.abs(win.globalX - win.screen.x) < win.width)

        x: (win.isExpanded && win.isTargetScreen)
            ? (win.width - width) / 2
            : (win.globalX - win.screen.x)

        y: (win.isExpanded && win.isTargetScreen)
            ? (win.height - height) / 2
            : (win.globalY - win.screen.y)

        width: (win.isExpanded && win.isTargetScreen) ? 460 : 86
        height: (win.isExpanded && win.isTargetScreen) ? 380 : 76
        radius: (win.isExpanded && win.isTargetScreen) ? 24 : height / 2

        color: (win.isExpanded && win.isTargetScreen) ? "#11131a" : "transparent"
        border.color: (win.isExpanded && win.isTargetScreen) ? "#78689d" : "transparent"
        border.width: (win.isExpanded && win.isTargetScreen) ? 2 : 0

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

        // Перехватываем клики внутри самого окна, чтобы оно не закрывалось при клике по пустому месту внутри меню
        MouseArea {
            anchors.fill: parent
            enabled: win.isExpanded
        }

        ReplicaAvatar {
            anchors.fill: parent
            mode: win.mode
            posX: win.globalX
            posY: win.globalY
            visible: !(win.isExpanded && win.isTargetScreen)
        }

        MouseArea {
            id: dragArea
            anchors.fill: parent
            enabled: !win.isExpanded
            acceptedButtons: Qt.LeftButton | Qt.RightButton

            property real startMouseGlobalX: 0
            property real startMouseGlobalY: 0
            property real startReplicaX: 0
            property real startReplicaY: 0
            property bool moved: false

            onPressed: (mouse) => {
                const globalPos = mapToGlobal(mouse.x, mouse.y);
                startMouseGlobalX = win.screen.x + globalPos.x;
                startMouseGlobalY = win.screen.y + globalPos.y;
                startReplicaX = win.globalX;
                startReplicaY = win.globalY;
                moved = false;
            }

            onPositionChanged: (mouse) => {
                if (pressed && (mouse.buttons & Qt.LeftButton)) {
                    const globalPos = mapToGlobal(mouse.x, mouse.y);
                    const curX = win.screen.x + globalPos.x;
                    const curY = win.screen.y + globalPos.y;
                    const dx = curX - startMouseGlobalX;
                    const dy = curY - startMouseGlobalY;

                    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) {
                        moved = true;
                    }

                    win.updatePosition(startReplicaX + dx, startReplicaY + dy);
                }
            }

            onClicked: (mouse) => {
                if (!moved) {
                    if (mouse.button === Qt.RightButton) {
                        win.focusedModeRequested("notifications");
                    } else {
                        win.modeRequested((win.mode === "idle") ? "listening" : "idle");
                    }
                }
            }
        }

        LauncherMenu {
            anchors.fill: parent
            anchors.margins: 20
            visible: win.mode === "launcher" && win.isTargetScreen
            opacity: visible ? 1.0 : 0.0
            Behavior on opacity { NumberAnimation { duration: 250 } }

            onCloseRequested: win.modeRequested("idle")
        }

        NotificationPanel {
            anchors.fill: parent
            anchors.margins: 20
            notificationsModel: win.notifManager?.history?.values ?? []
            visible: win.mode === "notifications" && win.isTargetScreen
            opacity: visible ? 1.0 : 0.0
            Behavior on opacity { NumberAnimation { duration: 250 } }

            onCloseRequested: win.modeRequested("idle")
            onClearAllRequested: win.notifManager.clearAll()
        }
    }
}
