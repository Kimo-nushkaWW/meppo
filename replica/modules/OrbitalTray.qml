import Quickshell
import Quickshell.Services.SystemTray
import Quickshell.Widgets
import QtQuick

Item {
    id: orbit

    // Размеры контейнера с запасом под радиус орбиты (76px от центра)
    width: 220
    height: 220

    // Угол вращения всей орбиты (от 0 до 360 градусов)
    property real orbitAngle: 0
    property bool isHovered: false

    // Плавное вращение вокруг Реплики (замедляется или ставится на паузу при наведении мыши)
    NumberAnimation on orbitAngle {
        id: orbitAnim
        from: 0
        to: 360
        duration: 24000
        loops: Animation.Infinite
        running: orbit.visible && trayRepeater.count > 0
        paused: orbit.isHovered
    }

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

            readonly property real stepAngle: (2 * Math.PI) / Math.max(1, trayRepeater.count)
            readonly property real currentRad: (orbit.orbitAngle * Math.PI / 180) + (index * stepAngle)
            readonly property real orbitRadius: 72

            x: (orbit.width / 2) + Math.cos(currentRad) * orbitRadius - (width / 2)
            y: (orbit.height / 2) + Math.sin(currentRad) * orbitRadius - (height / 2)

            scale: satMouse.containsMouse ? 1.2 : 1.0
            Behavior on scale { NumberAnimation { duration: 150; easing.type: Easing.OutBack } }

            // Встроенный якорь меню Wayland для конкретного элемента трея
            QsMenuAnchor {
                id: trayMenuAnchor
                menu: satellite.modelData.menu
                anchor.item: satellite
                anchor.edges: Edges.Bottom
            }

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
                    if (mouse.button === Qt.LeftButton) {
                        // Если у приложения нет действия по ЛКМ (как у некоторых версий Steam), открываем меню
                        if (satellite.modelData.onlyMenu && satellite.modelData.hasMenu) {
                            trayMenuAnchor.open();
                        } else {
                            satellite.modelData.activate();
                        }
                    } else if (mouse.button === Qt.RightButton && satellite.modelData.hasMenu) {
                        trayMenuAnchor.open();
                    }
                }
            }
        }
    }
}
