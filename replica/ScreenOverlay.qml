import Quickshell
import Quickshell.Wayland
import QtQuick
import "modules"

PanelWindow {
    id: win

    required property var assistantController
    required property bool clockEnabled
    required property var targetScreen
    required property string mode
    required property var theme
    required property bool isExpanded
    required property var activeModule
    required property string activeScreenName
    required property var replicaScreen
    required property real globalX
    required property real globalY
    required property var notifManager
    required property var modulesRegistry
    required property var savedWindowGeometry
    required property var screenOverlays
    signal removeOverlayRequested(string ovId)
    signal copyOverlayRequested(string txt)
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
    signal saveGeometryRequested(string modId, real w, real h, real offsetX, real offsetY)
    signal resetGeometryRequested(string modId)
    signal toggleVoiceRequested()
    signal stopRecordingRequested()

    property var overlayDelegates: []
    function overlayInputRect(index) {
        const card = win.overlayDelegates[index];
        if (!card || !card.visible || card.isPoint) return Qt.rect(0, 0, 0, 0);
        const control = card.isInline ? card.inlineControls : card;
        return Qt.rect(card.x + (card.isInline ? control.x : 0),
            card.y + (card.isInline ? control.y : 0), control.width, control.height);
    }

    readonly property var overlayMask0: overlayInputRect(0)
    readonly property var overlayMask1: overlayInputRect(1)
    readonly property var overlayMask2: overlayInputRect(2)
    readonly property var overlayMask3: overlayInputRect(3)
    readonly property var overlayMask4: overlayInputRect(4)
    readonly property var overlayMask5: overlayInputRect(5)
    readonly property var overlayMask6: overlayInputRect(6)
    readonly property var overlayMask7: overlayInputRect(7)
    readonly property var overlayMask8: overlayInputRect(8)
    readonly property var overlayMask9: overlayInputRect(9)

    screen: targetScreen

    readonly property bool isTargetScreen: win.isExpanded
        ? (win.screen.name === win.activeScreenName)
        : (win.replicaScreen?.name === win.screen.name)

    readonly property string currentWindowId: win.isExpanded ? win.mode : ""
    readonly property var currentGeom: (win.currentWindowId && win.savedWindowGeometry && win.savedWindowGeometry[win.currentWindowId])
        ? win.savedWindowGeometry[win.currentWindowId]
        : null

    readonly property real defaultWidth: win.activeModule ? Math.max(win.activeModule.w, win.mode === "chat" ? 760 : 440) : 450
    readonly property real defaultHeight: win.activeModule ? Math.max(win.activeModule.h, win.mode === "chat" ? 720 : (win.mode === "launcher" ? 480 : 420)) : 255

    property real customWidth: currentGeom && currentGeom.w ? currentGeom.w : defaultWidth
    property real customHeight: currentGeom && currentGeom.h ? currentGeom.h : defaultHeight
    property real customOffsetX: currentGeom && currentGeom.offsetX !== undefined ? currentGeom.offsetX : 0
    property real customOffsetY: currentGeom && currentGeom.offsetY !== undefined ? currentGeom.offsetY : 0

    onCurrentGeomChanged: {
        customWidth = currentGeom && currentGeom.w ? currentGeom.w : defaultWidth;
        customHeight = currentGeom && currentGeom.h ? currentGeom.h : defaultHeight;
        customOffsetX = currentGeom && currentGeom.offsetX !== undefined ? currentGeom.offsetX : 0;
        customOffsetY = currentGeom && currentGeom.offsetY !== undefined ? currentGeom.offsetY : 0;
    }

    readonly property var moduleItem: dynamicModuleLoader.item
    readonly property real contentMinHeight: (win.mode !== "modules" && win.moduleItem?.implicitHeight > 0)
        ? (win.moduleItem.implicitHeight + 62)
        : (win.mode === "modules" ? (moduleHubItem.hasBattery ? Math.max(335, moduleHubItem.implicitHeight + 62) : 255) : 320)
    readonly property real minWinWidth: Math.min(340, Math.max(96, win.width - 24))
    readonly property real minWinHeight: Math.min(Math.max(96, win.height - 24), Math.max(255, win.contentMinHeight))

    readonly property real targetWidth: Math.max(win.minWinWidth, Math.min(win.width - 32, win.customWidth))
    readonly property real targetHeight: Math.max(win.minWinHeight, Math.min(win.height - 32, win.customHeight))
    readonly property bool isWindowInteracting: windowDragArea.pressed || resizeRightArea.pressed || resizeBottomArea.pressed || resizeCornerArea.pressed

    function commitWindowGeometry() {
        if (!win.currentWindowId) return;
        win.saveGeometryRequested(win.currentWindowId, win.customWidth, win.customHeight, win.customOffsetX, win.customOffsetY);
    }

    anchors { top: true; left: true; right: true; bottom: true }
    color: "transparent"

    WlrLayershell.keyboardFocus: (win.isTargetScreen && (win.isExpanded || orbitalTray.menuOpen || win.historyVisible))
        ? ((win.mode === "launcher" || win.mode === "chat") ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.OnDemand)
        : WlrKeyboardFocus.None

    mask: win.isTargetScreen ? activeScreenInputMask : secondaryOverlayMask

    Region {
        id: secondaryOverlayMask
        Region { x: win.overlayMask0.x; y: win.overlayMask0.y; width: win.overlayMask0.width; height: win.overlayMask0.height }
        Region { x: win.overlayMask1.x; y: win.overlayMask1.y; width: win.overlayMask1.width; height: win.overlayMask1.height }
        Region { x: win.overlayMask2.x; y: win.overlayMask2.y; width: win.overlayMask2.width; height: win.overlayMask2.height }
        Region { x: win.overlayMask3.x; y: win.overlayMask3.y; width: win.overlayMask3.width; height: win.overlayMask3.height }
        Region { x: win.overlayMask4.x; y: win.overlayMask4.y; width: win.overlayMask4.width; height: win.overlayMask4.height }
        Region { x: win.overlayMask5.x; y: win.overlayMask5.y; width: win.overlayMask5.width; height: win.overlayMask5.height }
        Region { x: win.overlayMask6.x; y: win.overlayMask6.y; width: win.overlayMask6.width; height: win.overlayMask6.height }
        Region { x: win.overlayMask7.x; y: win.overlayMask7.y; width: win.overlayMask7.width; height: win.overlayMask7.height }
        Region { x: win.overlayMask8.x; y: win.overlayMask8.y; width: win.overlayMask8.width; height: win.overlayMask8.height }
        Region { x: win.overlayMask9.x; y: win.overlayMask9.y; width: win.overlayMask9.width; height: win.overlayMask9.height }
    }

    Region {
        id: activeScreenInputMask
        Region { item: replicaBody; radius: Math.round(replicaBody.radius) }
        Region {
            item: orbitalTray.visible ? orbitalTray : null
            shape: RegionShape.Ellipse
        }
        Region {
            x: orbitalTray.x + orbitalTray.menuRect.x
            y: orbitalTray.y + orbitalTray.menuRect.y
            width: orbitalTray.visible ? orbitalTray.menuRect.width : 0
            height: orbitalTray.visible ? orbitalTray.menuRect.height : 0
        }
        Region { item: historyPopover.visible ? historyPopover : null }
        Region { item: toastBubble.isShowing ? toastBubble : null }

        // Карточки оверлея остаются единственными дополнительными областями,
        // принимающими ввод: незанятая часть прозрачного PanelWindow сквозная.
        Region { x: win.overlayMask0.x; y: win.overlayMask0.y; width: win.overlayMask0.width; height: win.overlayMask0.height }
        Region { x: win.overlayMask1.x; y: win.overlayMask1.y; width: win.overlayMask1.width; height: win.overlayMask1.height }
        Region { x: win.overlayMask2.x; y: win.overlayMask2.y; width: win.overlayMask2.width; height: win.overlayMask2.height }
        Region { x: win.overlayMask3.x; y: win.overlayMask3.y; width: win.overlayMask3.width; height: win.overlayMask3.height }
        Region { x: win.overlayMask4.x; y: win.overlayMask4.y; width: win.overlayMask4.width; height: win.overlayMask4.height }
        Region { x: win.overlayMask5.x; y: win.overlayMask5.y; width: win.overlayMask5.width; height: win.overlayMask5.height }
        Region { x: win.overlayMask6.x; y: win.overlayMask6.y; width: win.overlayMask6.width; height: win.overlayMask6.height }
        Region { x: win.overlayMask7.x; y: win.overlayMask7.y; width: win.overlayMask7.width; height: win.overlayMask7.height }
        Region { x: win.overlayMask8.x; y: win.overlayMask8.y; width: win.overlayMask8.width; height: win.overlayMask8.height }
        Region { x: win.overlayMask9.x; y: win.overlayMask9.y; width: win.overlayMask9.width; height: win.overlayMask9.height }
    }




    FocusScope {
        id: inputFocusScope
        anchors.fill: parent
        focus: win.isTargetScreen && (orbitalTray.menuOpen || win.historyVisible || (win.isExpanded && !["chat", "launcher", "modules"].includes(win.mode)))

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
        theme: win.theme
        z: 25
        visible: (win.replicaScreen?.name === win.screen.name) && !win.isExpanded
        clockEnabled: win.clockEnabled
        jobAlive: win.assistantController?.jobAlive ?? false
        statusIcon: win.awaitingConfirmation ? "?"
            : (win.voiceState === "listening" ? "●"
                : (win.voiceState === "thinking_hard" || win.voiceState === "processing" ? "⋯"
                    : (win.voiceState === "speaking" ? "▶" : "○")))
        statusColor: win.awaitingConfirmation ? Qt.tint(win.theme.primary || "#78689d", "#77fbbf24")
            : (win.voiceState === "listening" ? (win.theme.tertiary || "#38bdf8")
                : (win.voiceState === "thinking_hard" || win.voiceState === "processing" ? (win.theme.secondary || "#c084fc")
                    : (win.voiceState === "speaking" ? Qt.lighter(win.theme.primary || "#78689d", 1.28) : (win.theme.foreground || "#cbd5e1"))))
        statusBorderColor: win.awaitingConfirmation ? Qt.tint(win.theme.primary || "#78689d", "#77f59e0b")
            : (win.voiceState === "listening" ? (win.theme.tertiary || "#38bdf8")
                : (win.voiceState === "thinking_hard" || win.voiceState === "processing" ? (win.theme.secondary || "#a855f7")
                    : (win.voiceState === "speaking" ? Qt.lighter(win.theme.primary || "#78689d", 1.28) : (win.theme.primary || "#78689d"))))

        x: replicaBody.x + (replicaBody.width / 2) - (width / 2)
        y: replicaBody.y + (replicaBody.height / 2) - (height / 2)

        onOpenClockRequested: win.focusedModeRequested("clock")
        onStatusClicked: win.historyVisible = !win.historyVisible
    }


    // Облачко уведомлений (показывается только если включён модуль уведомлений)
    NotificationToast {
        id: toastBubble
        theme: win.theme
        isShowing: win.notificationsEnabled && Boolean(win.notifManager?.popupVisible) && (win.replicaScreen?.name === win.screen.name) && !win.isExpanded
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

        visible: win.isTargetScreen

        x: (win.isExpanded && win.isTargetScreen)
            ? Math.max(12, Math.min(win.width - win.targetWidth - 12, ((win.width - win.targetWidth) / 2) + win.customOffsetX))
            : (win.globalX - win.screen.x)

        y: (win.isExpanded && win.isTargetScreen)
            ? Math.max(12, Math.min(win.height - win.targetHeight - 12, ((win.height - win.targetHeight) / 2) + win.customOffsetY))
            : (win.globalY - win.screen.y)

        width: (win.isExpanded && win.isTargetScreen) ? win.targetWidth : 86
        height: (win.isExpanded && win.isTargetScreen) ? win.targetHeight : 76
        radius: (win.isExpanded && win.isTargetScreen) ? 18 : replicaBody.height / 2
        clip: win.isExpanded && win.isTargetScreen

        color: (win.isExpanded && win.isTargetScreen) ? (win.theme.surface || "#11131a") : "transparent"
        border.color: (win.isExpanded && win.isTargetScreen) ? (win.theme.outline || "#2d3246") : "transparent"
        border.width: (win.isExpanded && win.isTargetScreen) ? 1 : 0

        Behavior on x {
            enabled: !dragArea.pressed && !win.isWindowInteracting
            NumberAnimation { duration: 340; easing.type: Easing.OutCubic }
        }
        Behavior on y {
            enabled: !dragArea.pressed && !win.isWindowInteracting
            NumberAnimation { duration: 340; easing.type: Easing.OutCubic }
        }
        Behavior on width {
            enabled: !win.isWindowInteracting
            NumberAnimation { duration: 340; easing.type: Easing.OutCubic }
        }
        Behavior on height {
            enabled: !win.isWindowInteracting
            NumberAnimation { duration: 340; easing.type: Easing.OutCubic }
        }
        Behavior on radius { NumberAnimation { duration: 350; easing.type: Easing.OutCubic } }
        Behavior on color { ColorAnimation { duration: 250 } }

        MouseArea {
            anchors.fill: parent
            enabled: win.isExpanded
        }

        ReplicaAvatar {
            anchors.fill: parent
            theme: win.theme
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

        Rectangle {
            id: windowHeader
            visible: win.isExpanded && win.isTargetScreen
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: 36
            color: "transparent"
            z: 40

            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.leftMargin: 14
                anchors.rightMargin: 14
                height: 1
                color: win.theme.outline || "#2d3246"
                opacity: 0.6
            }

            MouseArea {
                id: windowDragArea
                anchors.fill: parent
                anchors.rightMargin: 110
                cursorShape: Qt.SizeAllCursor
                property real startMouseX: 0
                property real startMouseY: 0
                property real startOffX: 0
                property real startOffY: 0
                onPressed: (mouse) => {
                    const g = mapToGlobal(mouse.x, mouse.y);
                    startMouseX = g.x;
                    startMouseY = g.y;
                    startOffX = win.customOffsetX;
                    startOffY = win.customOffsetY;
                }
                onPositionChanged: (mouse) => {
                    if (pressed) {
                        const g = mapToGlobal(mouse.x, mouse.y);
                        win.customOffsetX = startOffX + (g.x - startMouseX);
                        win.customOffsetY = startOffY + (g.y - startMouseY);
                    }
                }
                onReleased: win.commitWindowGeometry()
            }

            Row {
                anchors.left: parent.left
                anchors.leftMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                spacing: 8

                Rectangle {
                    width: 6
                    height: 6
                    radius: 3
                    anchors.verticalCenter: parent.verticalCenter
                    color: win.theme.primary || "#78689d"
                }

                Text {
                    text: win.mode === "modules" ? "Control Center" : (win.activeModule ? win.activeModule.name : win.mode)
                    color: win.theme.foreground || "#e6e8ef"
                    font.family: "Monocraft"
                    font.pixelSize: 10
                    font.bold: true
                }
            }

            Row {
                anchors.right: parent.right
                anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6

                Rectangle {
                    visible: win.mode === "modules"
                    width: 22
                    height: 20
                    radius: 5
                    color: hubCfgMouse.containsMouse ? (win.theme.surface_container_high || "#252136") : (win.theme.surface_container || "#1e2230")
                    border.color: win.theme.outline || "#3b4052"
                    border.width: 1

                    Text {
                        anchors.centerIn: parent
                        text: "⚙"
                        color: win.theme.foreground || "#e6e8ef"
                        font.pixelSize: 11
                    }

                    MouseArea {
                        id: hubCfgMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: moduleHubItem.toggleSettingsView()
                    }
                }

                Rectangle {
                    visible: win.currentGeom !== null
                    width: resetLabel.implicitWidth + 12
                    height: 20
                    radius: 5
                    color: resetSizeMouse.containsMouse ? (win.theme.surface_container_high || "#252136") : (win.theme.surface_container || "#1e2230")
                    border.color: win.theme.outline || "#3b4052"
                    border.width: 1

                    Text {
                        id: resetLabel
                        anchors.centerIn: parent
                        text: "RESET"
                        color: win.theme.muted || "#94a3b8"
                        font.family: "Monocraft"
                        font.pixelSize: 9
                    }

                    MouseArea {
                        id: resetSizeMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: win.resetGeometryRequested(win.currentWindowId)
                    }
                }

                Rectangle {
                    width: 22
                    height: 20
                    radius: 5
                    color: closeWinMouse.containsMouse ? (win.theme.error || "#f7768e") : (win.theme.surface_container || "#1e2230")
                    border.color: win.theme.outline || "#3b4052"
                    border.width: 1

                    Text {
                        anchors.centerIn: parent
                        text: "✕"
                        color: closeWinMouse.containsMouse ? (win.theme.on_primary || "#11131a") : (win.theme.foreground || "#e6e8ef")
                        font.family: "Monocraft"
                        font.pixelSize: 10
                    }

                    MouseArea {
                        id: closeWinMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: win.modeRequested("idle")
                    }
                }
            }
        }

        MouseArea {
            id: resizeRightArea
            visible: win.isExpanded && win.isTargetScreen
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.topMargin: 36
            anchors.bottomMargin: 16
            width: 8
            z: 45
            cursorShape: Qt.SizeHorCursor
            property real startX: 0
            property real startW: 0
            onPressed: (mouse) => {
                startX = mapToGlobal(mouse.x, mouse.y).x;
                startW = win.targetWidth;
            }
            onPositionChanged: (mouse) => {
                if (pressed) {
                    const dx = mapToGlobal(mouse.x, mouse.y).x - startX;
                    win.customWidth = Math.max(win.minWinWidth, Math.min(win.width - 32, startW + dx));
                }
            }
            onReleased: win.commitWindowGeometry()
        }

        MouseArea {
            id: resizeBottomArea
            visible: win.isExpanded && win.isTargetScreen
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.leftMargin: 16
            anchors.rightMargin: 16
            height: 8
            z: 45
            cursorShape: Qt.SizeVerCursor
            property real startY: 0
            property real startH: 0
            onPressed: (mouse) => {
                startY = mapToGlobal(mouse.x, mouse.y).y;
                startH = win.targetHeight;
            }
            onPositionChanged: (mouse) => {
                if (pressed) {
                    const dy = mapToGlobal(mouse.x, mouse.y).y - startY;
                    win.customHeight = Math.max(win.minWinHeight, Math.min(win.height - 32, startH + dy));
                }
            }
            onReleased: win.commitWindowGeometry()
        }

        Item {
            visible: win.isExpanded && win.isTargetScreen
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            width: 18
            height: 18
            z: 46

            Text {
                anchors.centerIn: parent
                text: ""
                color: resizeCornerArea.containsMouse || resizeCornerArea.pressed ? (win.theme.primary || "#78689d") : (win.theme.muted || "#64748b")
                font.pixelSize: 11
            }

            MouseArea {
                id: resizeCornerArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.SizeFDiagCursor
                property real startX: 0
                property real startY: 0
                property real startW: 0
                property real startH: 0
                onPressed: (mouse) => {
                    const g = mapToGlobal(mouse.x, mouse.y);
                    startX = g.x;
                    startY = g.y;
                    startW = win.targetWidth;
                    startH = win.targetHeight;
                }
                onPositionChanged: (mouse) => {
                    if (pressed) {
                        const g = mapToGlobal(mouse.x, mouse.y);
                        win.customWidth = Math.max(win.minWinWidth, Math.min(win.width - 32, startW + (g.x - startX)));
                        win.customHeight = Math.max(win.minWinHeight, Math.min(win.height - 32, startH + (g.y - startY)));
                    }
                }
                onReleased: win.commitWindowGeometry()
            }
        }

        // Хаб выбора и настройки модулей (открывается по ПКМ)
        ModuleHub {
            id: moduleHubItem
            theme: win.theme
            anchors.fill: parent
            anchors.margins: 16
            anchors.topMargin: 44
            modulesModel: win.modulesRegistry
            readonly property bool shown: win.mode === "modules" && win.isTargetScreen
            visible: opacity > 0.01
            opacity: shown ? 1.0 : 0.0
            scale: shown ? 1.0 : 0.97
            Behavior on opacity { NumberAnimation { duration: 320; easing.type: Easing.InOutCubic } }
            Behavior on scale { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }

            onOpenModuleRequested: (modId) => win.modeRequested(modId)
            onToggleModuleEnabled: (modId) => win.toggleModuleRequested(modId)
            onCloseRequested: win.modeRequested("idle")
            onTogglePinRequested: (modId) => win.togglePinRequested(modId)
        }

        // Универсальный загрузчик активного модуля-панели
        Loader {
            id: dynamicModuleLoader
            property string retainedSource: ""
            property var currentModule: win.activeModule
            anchors.fill: parent
            anchors.margins: 16
            anchors.topMargin: 44
            readonly property bool shown: Boolean(win.activeModule) && win.isTargetScreen
            visible: opacity > 0.01
            active: win.isTargetScreen && retainedSource !== ""
            source: retainedSource

            opacity: shown ? 1.0 : 0.0
            scale: shown ? 1.0 : 0.97
            Behavior on opacity { NumberAnimation { duration: 320; easing.type: Easing.InOutCubic } }
            Behavior on scale { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }

            onShownChanged: {
                if (shown && win.activeModule) retainedSource = win.activeModule.file;
            }
            onCurrentModuleChanged: {
                if (currentModule && win.isTargetScreen) retainedSource = currentModule.file;
            }

            onLoaded: {
                const panel = win.moduleItem;
                if (panel.hasOwnProperty("assistantController")) {
                    panel.assistantController = win.assistantController;
                }
                if (panel.hasOwnProperty("theme")) {
                    panel.theme = Qt.binding(() => win.theme);
                }
                if (panel.hasOwnProperty("notificationsModel")) {
                    panel.notificationsModel = Qt.binding(() => win.notifManager?.history?.values ?? []);
                }
                if (panel.hasOwnProperty("interactionHistory")) {
                    panel.interactionHistory = Qt.binding(() => win.interactionHistory);
                }
                if (panel.closeRequested) panel.closeRequested.connect(() => win.modeRequested("idle"));
                if (panel.clearAllRequested) panel.clearAllRequested.connect(() => win.notifManager?.clearAll());
            }
        }
    }

    readonly property bool assistantActive: win.voiceState === "listening"
        || win.voiceState === "processing" || win.voiceState === "thinking_hard"
        || win.awaitingConfirmation

    property bool historyVisible: false
    onIsTargetScreenChanged: {
        if (!win.isTargetScreen) {
            win.historyVisible = false;
            orbitalTray.activeMenuHandle = null;
        }
    }
    onIsExpandedChanged: {
        if (win.isExpanded) {
            win.historyVisible = false;
            orbitalTray.activeMenuHandle = null;
        }
    }

    Rectangle {
        id: historyPopover
        visible: win.historyVisible && !win.isExpanded && win.isTargetScreen
        z: 45
        x: Math.max(8, Math.min(win.width - width - 8, orbitalTray.statusX))
        y: Math.max(8, orbitalTray.statusY - height - 8)
        width: Math.min(420, Math.max(320, win.width - 16))
        height: Math.min(360, Math.max(180, win.height - 16))
        radius: 6
        color: win.theme.surface || "#11131a"
        border.color: win.theme.outline || "#3b4052"
        border.width: 1

        Text {
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.margins: 12
            text: "Последние взаимодействия"
            color: win.theme.foreground || "#e6e8ef"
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
                    color: historyMouse.containsMouse ? (win.theme.surface_container_high || "#1b1f2b") : "transparent"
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
                        color: win.theme.foreground || "#e6e8ef"
                        font.pixelSize: 11
                        font.bold: true
                        wrapMode: Text.Wrap
                    }

                    Text {
                        visible: Boolean(contextText)
                        width: parent.width
                        text: contextText
                        color: win.theme.muted || "#94a3b8"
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

    // Слой экранного наложения (нативный inline-перевод поверх строк как в Яндекс/Google по фото)
    Repeater {
        id: overlayCards
        model: win.screenOverlays.slice(-10)
        onItemAdded: (index, item) => {
            const next = win.overlayDelegates.slice();
            next[index] = item;
            win.overlayDelegates = next;
        }
        onItemRemoved: (index, item) => {
            const next = win.overlayDelegates.slice();
            if (next[index] === item) next[index] = null;
            win.overlayDelegates = next;
        }
        delegate: Item {
            id: ovCard
            required property var modelData
            readonly property var itemData: modelData
            property bool showSource: false
            property bool copiedFlash: false
            property alias inlineControls: inlineToolbar

            readonly property var lineList: (itemData && itemData.lines && itemData.lines.length !== undefined) ? itemData.lines : []
            readonly property bool isPoint: itemData && itemData.kind === "point"
            readonly property bool isInline: !isPoint && itemData && itemData.kind === "translate" && lineList.length > 0
            readonly property string displayBody: (showSource && itemData && itemData.source) ? itemData.source : ((itemData && itemData.text) || "")
            readonly property string badgeText: (itemData && itemData.kind === "explain") ? "AI EXPLAIN" : ((itemData && itemData.kind === "ocr") ? "OCR COPY" : "TRANSLATE")
            readonly property real localX: ((itemData && itemData.x) || 0) - win.targetScreen.x
            readonly property real localY: ((itemData && itemData.y) || 0) - win.targetScreen.y
            readonly property real cardWidth: isPoint ? 44 : isInline ? ((itemData && itemData.w) || 240) : Math.max(280, Math.min(440, (itemData && itemData.w) || 360))
            readonly property real cardHeight: isPoint ? 44 : isInline ? ((itemData && itemData.h) || 64) : (ovCol.implicitHeight + 22)
            readonly property real anchorX: localX + (isPoint ? 0 : (itemData.w || 210) * 0.5)
            readonly property real anchorY: localY + (isPoint ? 0 : (itemData.h || 64) * 0.5)
            readonly property bool onThisScreen: itemData.screen
                ? itemData.screen === win.targetScreen.name
                : anchorX >= 0 && anchorX < win.targetScreen.width
                    && anchorY >= 0 && anchorY < win.targetScreen.height

            visible: onThisScreen
            x: isInline ? localX : (isPoint ? localX - width / 2 : Math.max(12, Math.min(win.width - width - 12, localX)))
            y: isInline ? localY : (isPoint ? localY - height / 2 : Math.max(12, Math.min(win.height - height - 12, localY)))
            width: cardWidth
            height: cardHeight
            z: 980

            Timer {
                id: copiedTimer
                interval: 1200
                onTriggered: ovCard.copiedFlash = false
            }

            // Построчный inline-рендер прямо поверх оригинальных строк (без тёмной общей подложки!)
            Repeater {
                model: ovCard.isInline ? ovCard.lineList : []
                delegate: Rectangle {
                    id: lineBox
                    required property var modelData
                    readonly property real maxAllowedW: Math.max(40, ovCard.width - x)
                    readonly property real basePx: Math.max(10, Math.min(24, Math.round((modelData.h || 16) * 0.85)))
                    readonly property real fitRatio: lineMeasure.width > (maxAllowedW - 8) ? Math.max(0.55, (maxAllowedW - 8) / Math.max(1, lineMeasure.width)) : 1.0
                    x: Math.max(0, (modelData.x || 0) - 4)
                    y: Math.max(0, (modelData.y || 0) - 2)
                    width: Math.min(maxAllowedW, Math.max((modelData.w || 40) + 8, lineMeasure.width * fitRatio + 8))
                    height: Math.max((modelData.h || 16) + 4, inlineLineTxt.implicitHeight + 2)
                    radius: 3
                    color: modelData.bg || "#ffffff"

                    TextMetrics {
                        id: lineMeasure
                        font.family: "sans-serif"
                        font.pixelSize: lineBox.basePx
                        text: ovCard.showSource ? (modelData.source || "") : (modelData.translated || "")
                    }

                    Text {
                        id: inlineLineTxt
                        anchors.left: parent.left
                        anchors.leftMargin: 4
                        anchors.verticalCenter: parent.verticalCenter
                        text: lineMeasure.text
                        color: modelData.fg || "#111318"
                        font.family: "sans-serif"
                        font.pixelSize: Math.max(9, Math.floor(lineBox.basePx * lineBox.fitRatio))
                    }
                }
            }

            // Компактная пилюля управления над выделенной областью (для inline)
            Rectangle {
                id: inlineToolbar
                visible: ovCard.isInline
                x: Math.max(-ovCard.x, Math.min(ovCard.width - width, win.width - ovCard.x - width))
                y: ovCard.y >= height + 4 ? -height - 4 : ovCard.height + 4
                height: 24
                width: inlineBarRow.implicitWidth + 10
                radius: 8
                color: Qt.rgba(Qt.color(win.theme.surface_container || "#161821").r, Qt.color(win.theme.surface_container || "#161821").g, Qt.color(win.theme.surface_container || "#161821").b, 0.92)
                border.color: win.theme.outline || "#3b4052"
                border.width: 1

                Row {
                    id: inlineBarRow
                    anchors.centerIn: parent
                    spacing: 4

                    Rectangle {
                        width: 18; height: 18; radius: 5
                        color: ovCard.showSource ? (win.theme.primary || "#7aa2f7") : "transparent"
                        Text { anchors.centerIn: parent; text: "⇄"; color: ovCard.showSource ? (win.theme.on_primary || "#111318") : (win.theme.foreground || "#e6e8ef"); font.pixelSize: 10 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: ovCard.showSource = !ovCard.showSource }
                    }
                    Rectangle {
                        width: 18; height: 18; radius: 5
                        color: ovCard.copiedFlash ? (win.theme.primary || "#7aa2f7") : "transparent"
                        Text { anchors.centerIn: parent; text: ovCard.copiedFlash ? "✓" : "⎘"; color: ovCard.copiedFlash ? (win.theme.on_primary || "#111318") : (win.theme.foreground || "#e6e8ef"); font.pixelSize: 10 }
                        MouseArea {
                            anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                            onClicked: { win.copyOverlayRequested(ovCard.displayBody); ovCard.copiedFlash = true; copiedTimer.restart(); }
                        }
                    }
                    Rectangle {
                        width: 18; height: 18; radius: 5
                        color: closeInlineMouse.containsMouse ? (win.theme.error || "#f7768e") : "transparent"
                        Text { anchors.centerIn: parent; text: "×"; color: win.theme.foreground || "#e6e8ef"; font.pixelSize: 11; font.bold: true }
                        MouseArea { id: closeInlineMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.removeOverlayRequested(ovCard.itemData.id) }
                    }
                }
            }


            // Визуальный прицел / маркер действия ИИ (стиль Freefall Guide/Drive)
            Item {
                visible: ovCard.isPoint
                x: -22
                y: -22
                width: 44
                height: 44

                Rectangle {
                    anchors.centerIn: parent
                    width: 38; height: 38; radius: 19
                    color: "transparent"
                    border.color: win.theme.primary || "#7aa2f7"
                    border.width: 2.5
                    opacity: 0.9
                }

                Rectangle {
                    anchors.centerIn: parent
                    width: 10; height: 10; radius: 5
                    color: win.theme.tertiary || "#9ece6a"
                }

                Rectangle {
                    visible: Boolean(ovCard.displayBody)
                    anchors.left: parent.right
                    anchors.leftMargin: 6
                    anchors.verticalCenter: parent.verticalCenter
                    height: 26
                    width: pointLbl.implicitWidth + 16
                    radius: 8
                    color: Qt.rgba(Qt.color(win.theme.surface_container || "#161821").r, Qt.color(win.theme.surface_container || "#161821").g, Qt.color(win.theme.surface_container || "#161821").b, 0.95)
                    border.color: win.theme.primary || "#7aa2f7"
                    border.width: 1

                    Text {
                        id: pointLbl
                        anchors.centerIn: parent
                        text: ovCard.displayBody
                        color: win.theme.foreground || "#e6e8ef"
                        font.family: "Monocraft"
                        font.pixelSize: 10
                        font.bold: true
                    }
                }
            }

            // Карточка для AI Explain и OCR Copy (без обрезания текста)
            Rectangle {
                visible: !ovCard.isInline && !ovCard.isPoint
                anchors.fill: parent
                radius: 14
                color: Qt.rgba(Qt.color(win.theme.surface_container || "#161821").r, Qt.color(win.theme.surface_container || "#161821").g, Qt.color(win.theme.surface_container || "#161821").b, 0.96)
                border.color: win.theme.primary || "#7aa2f7"
                border.width: 1.5

                Column {
                    id: ovCol
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 11
                    spacing: 8

                    Item {
                        width: parent.width; height: 22
                        Rectangle {
                            anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                            height: 18; width: badgeLbl.implicitWidth + 12; radius: 6
                            color: win.theme.surface_container_high || "#252834"
                            Text { id: badgeLbl; anchors.centerIn: parent; text: ovCard.badgeText; color: win.theme.primary || "#7aa2f7"; font.family: "Monocraft"; font.pixelSize: 8; font.bold: true }
                        }
                        Row {
                            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; spacing: 5
                            Rectangle {
                                width: 22; height: 22; radius: 7
                                color: ovCard.copiedFlash ? (win.theme.primary || "#7aa2f7") : (win.theme.surface_container_high || "#252834")
                                Text { anchors.centerIn: parent; text: ovCard.copiedFlash ? "✓" : "⎘"; color: ovCard.copiedFlash ? (win.theme.on_primary || "#111318") : (win.theme.foreground || "#e6e8ef"); font.pixelSize: 11 }
                                MouseArea {
                                    anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                    onClicked: { win.copyOverlayRequested(ovCard.displayBody); ovCard.copiedFlash = true; copiedTimer.restart(); }
                                }
                            }
                            Rectangle {
                                width: 22; height: 22; radius: 7
                                color: closeCardMouse.containsMouse ? (win.theme.error || "#f7768e") : (win.theme.surface_container_high || "#252834")
                                Text { anchors.centerIn: parent; text: "×"; color: win.theme.foreground || "#e6e8ef"; font.pixelSize: 12; font.bold: true }
                                MouseArea { id: closeCardMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.removeOverlayRequested(ovCard.itemData.id) }
                            }
                        }
                    }

                    Text {
                        id: ovText
                        width: parent.width
                        text: ovCard.displayBody
                        color: win.theme.foreground || "#e6e8ef"
                        font.family: "sans-serif"
                        font.pixelSize: 12
                        lineHeight: 1.25
                        wrapMode: Text.Wrap
                    }
                }
            }
        }
    }
}
