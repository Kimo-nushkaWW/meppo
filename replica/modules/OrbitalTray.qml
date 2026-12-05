import Quickshell
import Quickshell.Services.SystemTray
import Quickshell.Widgets
import QtQuick
import QtQuick.Layouts

Item {
    id: orbit

    width: 180
    height: 180

    // Принимаем из ScreenOverlay флаг, включён ли модуль часов
    property bool clockEnabled: false
    signal openClockRequested()

    property real orbitAngle: 0
    property bool isHovered: false

    property var activeMenuHandle: null
    property real menuY: 0
    property bool isLeftSideMenu: false
    readonly property bool menuOpen: activeMenuHandle !== null

    // Общее число спутников на орбите (часы + приложения трея)
    readonly property int totalCount: trayRepeater.count + (orbit.clockEnabled ? 1 : 0)
    readonly property real orbitRadius: 72

    SystemClock {
        id: clock
        precision: SystemClock.Minutes
    }

    NumberAnimation on orbitAngle {
        id: orbitAnim
        from: 0
        to: 360
        duration: 24000
        loops: Animation.Infinite
        running: orbit.visible && orbit.totalCount > 0
        paused: orbit.isHovered || orbit.menuOpen
    }

    // 1. Главный спутник — КАПСУЛА ВРЕМЕНИ (индекс 0, если часы включены)
    Rectangle {
        id: clockSatellite
        visible: orbit.clockEnabled

        width: 46
        height: 24
        radius: 12
        color: clockMouse.containsMouse ? "#252136" : "#11131a"
        border.color: clockMouse.containsMouse ? "#a855f7" : "#78689d"
        border.width: 1.5

        readonly property real currentRad: orbit.orbitAngle * Math.PI / 180
        x: (orbit.width / 2) + Math.cos(currentRad) * orbit.orbitRadius - (width / 2)
        y: (orbit.height / 2) + Math.sin(currentRad) * orbit.orbitRadius - (height / 2)

        scale: clockMouse.containsMouse ? 1.15 : 1.0
        Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutBack } }

        Text {
            anchors.centerIn: parent
            text: Qt.formatTime(clock.date, "hh:mm")
            color: clockMouse.containsMouse ? "#ffffff" : "#e2e8f0"
            font.family: "Monocraft"
            font.pixelSize: 10
            font.bold: true
        }

        MouseArea {
            id: clockMouse
            anchors.fill: parent
            hoverEnabled: true

            onEntered: orbit.isHovered = true
            onExited: orbit.isHovered = false
            onClicked: {
                orbit.activeMenuHandle = null;
                orbit.openClockRequested();
            }
        }
    }

    // 2. Остальные спутники — ИКОНКИ СИСТЕМНОГО ТРЕЯ
    Repeater {
        id: trayRepeater
        model: SystemTray.items

        delegate: Rectangle {
            id: satellite
            required property var modelData
            required property int index

            width: 30
            height: 30
            radius: 15
            color: satMouse.containsMouse ? "#252136" : "#11131a"
            border.color: satMouse.containsMouse ? "#a855f7" : "#78689d"
            border.width: 1.5

            // Сдвигаем индекс на +1, если 0-й слот занят капсулой времени
            readonly property int slotIndex: index + (orbit.clockEnabled ? 1 : 0)
            readonly property real stepAngle: (2 * Math.PI) / Math.max(1, orbit.totalCount)
            readonly property real currentRad: (orbit.orbitAngle * Math.PI / 180) + (slotIndex * stepAngle)

            x: (orbit.width / 2) + Math.cos(currentRad) * orbit.orbitRadius - (width / 2)
            y: (orbit.height / 2) + Math.sin(currentRad) * orbit.orbitRadius - (height / 2)

            scale: satMouse.containsMouse ? 1.2 : 1.0
            Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutBack } }

            IconImage {
                anchors.centerIn: parent
                width: 18
                height: 18
                source: satellite.modelData.icon
            }

            MouseArea {
                id: satMouse
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton | Qt.RightButton

                onEntered: orbit.isHovered = true
                onExited: orbit.isHovered = false

                onClicked: (mouse) => {
                    const openCustomMenu = () => {
                        if (orbit.activeMenuHandle === satellite.modelData.menu) {
                            orbit.activeMenuHandle = null;
                        } else {
                            const isRightSide = (satellite.x + satellite.width / 2) >= (orbit.width / 2);
                            orbit.isLeftSideMenu = !isRightSide;
                            orbit.menuY = satellite.y;
                            orbit.activeMenuHandle = satellite.modelData.menu;
                        }
                    };

                    if (mouse.button === Qt.LeftButton) {
                        if (satellite.modelData.onlyMenu && satellite.modelData.hasMenu) {
                            openCustomMenu();
                        } else {
                            orbit.activeMenuHandle = null;
                            satellite.modelData.activate();
                        }
                    } else if (mouse.button === Qt.RightButton && satellite.modelData.hasMenu) {
                        openCustomMenu();
                    }
                }
            }
        }
    }

    QsMenuOpener {
        id: menuOpener
        menu: orbit.activeMenuHandle
    }

    // Всплывающее меню приложений трея
    Rectangle {
        id: customMenu
        visible: orbit.menuOpen && menuOpener.children.values.length > 0
        z: 100

        x: orbit.isLeftSideMenu ? (-width - 8) : (orbit.width + 8)
        y: Math.max(-80, Math.min(orbit.height - 40, orbit.menuY))

        width: Math.max(170, menuCol.implicitWidth + 16)
        height: menuCol.implicitHeight + 16
        radius: 12
        color: "#11131a"
        border.color: "#78689d"
        border.width: 1.5

        MouseArea {
            anchors.fill: parent
        }

        ColumnLayout {
            id: menuCol
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.margins: 8
            spacing: 4

            Repeater {
                model: menuOpener.children

                delegate: Item {
                    required property var modelData
                    Layout.fillWidth: true
                    implicitWidth: modelData.isSeparator ? 140 : (itemText.implicitWidth + 20)
                    implicitHeight: modelData.isSeparator ? 6 : 28

                    Rectangle {
                        anchors.centerIn: parent
                        width: parent.width - 8
                        height: 1
                        color: "#2d3246"
                        visible: modelData.isSeparator
                    }

                    Rectangle {
                        anchors.fill: parent
                        radius: 6
                        visible: !modelData.isSeparator
                        color: itemMouse.containsMouse && modelData.enabled ? "#252136" : "transparent"

                        Text {
                            id: itemText
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left
                            anchors.leftMargin: 8
                            text: modelData.text.replace(/&/g, "")
                            color: modelData.enabled ? (itemMouse.containsMouse ? "#ffffff" : "#cbd5e1") : "#475569"
                            font.family: "Monocraft"
                            font.pixelSize: 11
                        }

                        MouseArea {
                            id: itemMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            enabled: modelData.enabled
                            onClicked: {
                                modelData.triggered();
                                orbit.activeMenuHandle = null;
                            }
                        }
                    }
                }
            }
        }
    }
}
