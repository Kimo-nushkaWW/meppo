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
    required property string activeContextLabel
    required property bool awaitingConfirmation
    required property var interactionHistory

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

    WlrLayershell.keyboardFocus: (win.isTargetScreen && (win.isExpanded || orbitalTray.menuOpen || win.historyVisible))
        ? WlrKeyboardFocus.Exclusive
        : WlrKeyboardFocus.None

    mask: (win.isTargetScreen && (win.isExpanded || win.historyVisible || orbitalTray.menuOpen))
        ? null
        : (win.isTargetScreen ? activeScreenIdleMask : emptyMask)

    Region {
        id: emptyMask
    }

    Region {
        id: activeScreenIdleMask
        regions: [
            Region {
                // Компактный круг/квадрат вокруг аватара и иконок на орбите без лишних углов
                x: replicaBody.x - 24
                y: replicaBody.y - 24
                width: replicaBody.width + 48
                height: replicaBody.height + 48
            },
            Region {
                item: toastBubble
            }
        ]
    }




    // Закрытие по клику мимо окна
    MouseArea {
        anchors.fill: parent
        z: 10
        enabled: win.isExpanded || win.historyVisible || orbitalTray.menuOpen
        onClicked: {
            if (win.historyVisible) {
                win.historyVisible = false;
            } else if (orbitalTray.menuOpen) {
                orbitalTray.activeMenuHandle = null;
            } else {
                win.modeRequested("idle");
            }
        }
    }

    FocusScope {
        id: inputFocusScope
        anchors.fill: parent
        focus: orbitalTray.menuOpen || win.historyVisible || win.isExpanded

        Keys.priority: Keys.BeforeItem
        Keys.onPressed: (event) => {
            if (event.key !== Qt.Key_Escape) return;
            if (orbitalTray.menuOpen) {
                orbitalTray.activeMenuHandle = null;
            } else if (win.historyVisible) {
                win.historyVisible = false;
            } else if (win.isExpanded && win.isTargetScreen) {
                win.modeRequested("idle");
            } else {
                return;
            }
            event.accepted = true;
        }
    }

    OrbitalTray {
        id: orbitalTray
        z: 25
        visible: (win.replicaScreen.name === win.screen.name) && !win.isExpanded
        clockEnabled: win.clockEnabled
        statusIcon: win.awaitingConfirmation ? "?"
            : (win.voiceState === "listening" ? "●"
                : (win.voiceState === "thinking_hard" || win.voiceState === "processing" ? "⋯"
                    : (win.voiceState === "speaking" ? "▶" : "○")))
        statusColor: win.awaitingConfirmation ? "#fbbf24"
            : (win.voiceState === "listening" ? "#38bdf8"
                : (win.voiceState === "thinking_hard" || win.voiceState === "processing" ? "#c084fc"
                    : (win.voiceState === "speaking" ? "#4ade80" : "#cbd5e1")))
        statusBorderColor: win.awaitingConfirmation ? "#f59e0b"
            : (win.voiceState === "listening" ? "#38bdf8"
                : (win.voiceState === "thinking_hard" || win.voiceState === "processing" ? "#a855f7"
                    : (win.voiceState === "speaking" ? "#4ade80" : "#78689d")))

        x: replicaBody.x + (replicaBody.width / 2) - (width / 2)
        y: replicaBody.y + (replicaBody.height / 2) - (height / 2)

        onOpenClockRequested: win.focusedModeRequested("clock")
        onStatusClicked: win.historyVisible = !win.historyVisible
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

        onIsShowingChanged: {
            if (isShowing) win.historyVisible = false;
        }
        onUpdateTriggerChanged: {
            if (isShowing) win.historyVisible = false;
        }

        onClicked: {
            if (win.notifManager) win.notifManager.popupVisible = false;
            win.focusedModeRequested("notifications");
        }
    }

    Rectangle {
        id: replicaBody
        z: 30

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
            awaitingConfirmation: win.awaitingConfirmation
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

    readonly property bool assistantActive: win.voiceState === "listening"
        || win.voiceState === "processing" || win.voiceState === "thinking_hard"
        || win.awaitingConfirmation

    property bool historyVisible: false

    Rectangle {
        id: historyPopover
        visible: win.historyVisible && !win.isExpanded && win.isTargetScreen
        z: 45
        x: Math.max(8, Math.min(win.width - width - 8, orbitalTray.statusX))
        y: Math.max(8, orbitalTray.statusY - height - 8)
        width: Math.min(420, Math.max(320, win.width - 16))
        height: Math.min(360, Math.max(180, win.height - 16))
        radius: 6
        color: "#11131a"
        border.color: "#3b4052"
        border.width: 1

        Text {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.margins: 12
            text: "Последние взаимодействия"
            color: "#e6e8ef"
            font.pixelSize: 12
        }

        MouseArea {
            anchors.fill: parent
            onClicked: {}
        }

        ListView {
            z: 1
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.margins: 10
            anchors.topMargin: 34
            clip: true
            spacing: 6
            model: win.interactionHistory.slice().reverse()

            delegate: Item {
                required property var modelData
                width: ListView.view.width
                property bool expanded: false
                readonly property string requestText: {
                    const value = modelData?.request;
                    const text = value === undefined || value === null ? "" : String(value).trim();
                    return text && text !== "undefined" ? text : "[Событие системы]";
                }
                readonly property string contextText: {
                    const value = modelData?.context;
                    const text = value === undefined || value === null ? "" : String(value).trim();
                    return text === "undefined" ? "" : text;
                }
                readonly property string outcomeText: {
                    const value = modelData?.outcome;
                    const text = value === undefined || value === null ? "" : String(value).trim();
                    return text === "undefined" ? "" : text;
                }
                height: historyEntry.implicitHeight + 12

                Rectangle {
                    anchors.fill: parent
                    radius: 4
                    color: historyMouse.containsMouse ? "#1b1f2b" : "transparent"
                }

                Column {
                    id: historyEntry
                    width: parent.width - 12
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.top: parent.top
                    anchors.topMargin: 6
                    spacing: 3

                    Text {
                        width: parent.width
                        text: requestText
                        color: "#e6e8ef"
                        font.pixelSize: 11
                        font.bold: true
                        wrapMode: Text.Wrap
                    }

                    Text {
                        visible: Boolean(contextText)
                        width: parent.width
                        text: contextText
                        color: "#94a3b8"
                        font.pixelSize: 10
                        wrapMode: Text.Wrap
                    }

                    Text {
                        width: parent.width
                        text: outcomeText
                        color: modelData.kind === "error" ? "#fca5a5" : "#cbd5e1"
                        font.pixelSize: 11
                        wrapMode: Text.Wrap
                        elide: expanded ? Text.ElideNone : Text.ElideRight
                        maximumLineCount: expanded ? 0 : 3
                    }
                }

                MouseArea {
                    id: historyMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: expanded = !expanded
                }
            }
        }
    }
}
