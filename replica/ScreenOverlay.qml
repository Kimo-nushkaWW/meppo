import Quickshell
import Quickshell.Wayland
import QtQuick
import "modules"

PanelWindow {
    id: win

    required property bool clockEnabled
    required property var targetScreen
    required property string mode
    required property bool isExpanded
    required property var activeModule
    required property string activeScreenName
    required property var replicaScreen
    required property real globalX
    required property real globalY
    required property var notifManager
    required property var modulesRegistry
    required property bool notificationsEnabled
    required property bool trayEnabled
    required property string recordingMode
    required property string voiceState
    required property real micLevel

    signal updatePosition(real newX, real newY)
    signal modeRequested(string newMode)
    signal focusedModeRequested(string newMode)
    signal toggleModuleRequested(string modId)
    signal togglePinRequested(string modId)
    signal toggleVoiceRequested()
    signal stopRecordingRequested()

    screen: targetScreen

    readonly property bool isTargetScreen: win.isExpanded
        ? (win.screen.name === win.activeScreenName)
        : (win.replicaScreen.name === win.screen.name)

    // Размеры раскрытого окна берутся из реестра модулей (по умолчанию 460x380)
    readonly property real targetWidth: win.activeModule ? win.activeModule.w : 460
    readonly property real targetHeight: win.activeModule ? win.activeModule.h : 380

    anchors { top: true; left: true; right: true; bottom: true }
    color: "transparent"

    WlrLayershell.keyboardFocus: (win.isExpanded && win.isTargetScreen)
        ? WlrKeyboardFocus.Exclusive
        : WlrKeyboardFocus.None

    mask: (win.isExpanded || orbitalTray.menuOpen) ? null : idleMask

    Region {
        id: idleMask
        regions: [
            Region { item: replicaBody },
            Region { item: toastBubble },
            Region { item: orbitalTray }
        ]
    }



    // Закрытие по клику мимо окна
    MouseArea {
        anchors.fill: parent
        enabled: win.isExpanded || orbitalTray.menuOpen
        onClicked: {
            if (orbitalTray.menuOpen) {
                orbitalTray.activeMenuHandle = null;
            } else {
                win.modeRequested("idle");
            }
        }
    }

    OrbitalTray {
        id: orbitalTray
        z: 20
        visible: (win.trayEnabled || win.clockEnabled) && (win.replicaScreen.name === win.screen.name) && !win.isExpanded
        clockEnabled: win.clockEnabled

        x: replicaBody.x + (replicaBody.width / 2) - (width / 2)
        y: replicaBody.y + (replicaBody.height / 2) - (height / 2)

        onOpenClockRequested: win.focusedModeRequested("clock")
    }


    // Облачко уведомлений (показывается только если включён модуль уведомлений)
    NotificationToast {
        id: toastBubble
        isShowing: win.notificationsEnabled && Boolean(win.notifManager?.popupVisible) && (win.replicaScreen.name === win.screen.name) && !win.isExpanded
        updateTrigger: win.notifManager?.updateTrigger ?? 0
        notification: win.notifManager?.latestNotification ?? null
        anchorX: replicaBody.x
        anchorY: replicaBody.y
        z: 50
        anchorWidth: replicaBody.width
        anchorHeight: replicaBody.height
        screenWidth: win.width
        screenHeight: win.height

        onClicked: {
            if (win.notifManager) win.notifManager.popupVisible = false;
            win.focusedModeRequested("notifications");
        }
    }

    Rectangle {
        id: replicaBody

        visible: win.isTargetScreen || (!win.isExpanded && Math.abs(win.globalX - win.screen.x) < win.width)

        x: (win.isExpanded && win.isTargetScreen)
            ? (win.width - width) / 2
            : (win.globalX - win.screen.x)

        y: (win.isExpanded && win.isTargetScreen)
            ? (win.height - height) / 2
            : (win.globalY - win.screen.y)

        width: (win.isExpanded && win.isTargetScreen) ? win.targetWidth : 86
        height: (win.isExpanded && win.isTargetScreen) ? win.targetHeight : 76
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

        MouseArea {
            anchors.fill: parent
            enabled: win.isExpanded
        }

        ReplicaAvatar {
            anchors.fill: parent
            voiceState: win.voiceState
            micLevel: win.micLevel
            mode: win.mode
            recordingMode: win.recordingMode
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
                        win.focusedModeRequested("modules");
                    } else if (win.recordingMode !== "") {
                        // Если идёт запись — левый клик по Реплике сразу её останавливает!
                        win.stopRecordingRequested();
                    } else {
                        win.toggleVoiceRequested();
                    }
                }
            }
        }

        // Хаб выбора и настройки модулей (открывается по ПКМ)
        ModuleHub {
            anchors.fill: parent
            anchors.margins: 20
            modulesModel: win.modulesRegistry
            visible: win.mode === "modules" && win.isTargetScreen
            opacity: visible ? 1.0 : 0.0
            Behavior on opacity { NumberAnimation { duration: 250 } }

            onOpenModuleRequested: (modId) => win.modeRequested(modId)
            onToggleModuleEnabled: (modId) => win.toggleModuleRequested(modId)
            onCloseRequested: win.modeRequested("idle")
            onTogglePinRequested: (modId) => win.togglePinRequested(modId)
        }

        // Универсальный загрузчик активного модуля-панели
        Loader {
            id: dynamicModuleLoader
            anchors.fill: parent
            anchors.margins: 20
            active: Boolean(win.activeModule) && win.isTargetScreen
            source: active ? win.activeModule.file : ""

            opacity: active ? 1.0 : 0.0
            Behavior on opacity { NumberAnimation { duration: 250 } }

            onLoaded: {
                if (item.hasOwnProperty("notificationsModel")) {
                    item.notificationsModel = Qt.binding(() => win.notifManager?.history?.values ?? []);
                }
                if (item.closeRequested) {
                    item.closeRequested.connect(() => win.modeRequested("idle"));
                }
                if (item.clearAllRequested) {
                    item.clearAllRequested.connect(() => win.notifManager?.clearAll());
                }
            }
        }
    }
}
