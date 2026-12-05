import Quickshell
import Quickshell.Services.SystemTray
import Quickshell.Widgets
import QtQuick
import QtQuick.Layouts

Item {
    id: orbit

    width: 480
    height: 440

    property real orbitAngle: 0
    property bool isHovered: false

    property var activeMenuHandle: null
    property real menuX: 0
    property real menuY: 0
    readonly property bool menuOpen: activeMenuHandle !== null

    // Экспортируем список только реальных круглых иконок для точечной маски кликов!
    readonly property var interactiveItems: {
        const list = [];
        for (let i = 0; i < trayRepeater.count; i++) {
            const item = trayRepeater.itemAt(i);
            if (item) list.push(item);
        }
        return list;
    }

    NumberAnimation on orbitAngle {
        id: orbitAnim
        from: 0
        to: 360
        duration: 24000
        loops: Animation.Infinite
        running: orbit.visible && trayRepeater.count > 0
        paused: orbit.isHovered || orbit.menuOpen
    }

    // Спутники вокруг Реплики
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
                            // Определяем, в какой половине орбиты (левой или правой) находится иконка,
                            // чтобы меню открывалось НАРУЖУ от Реплики и не перекрывало её!
                            const centerX = orbit.width / 2;
                            const isRightSide = (satellite.x + satellite.width / 2) >= centerX;

                            // Внешняя граница орбиты с запасом, чтобы не задеть ушки Реплики
                            orbit.menuX = isRightSide
                                ? (centerX + orbitRadius + 24)
                                : (centerX - orbitRadius - 24); // в customMenu учтём ширину меню для левой стороны
                            orbit.menuY = satellite.y;
                            orbit.isLeftSideMenu = !isRightSide;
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

    property bool isLeftSideMenu: false

    QsMenuOpener {
        id: menuOpener
        menu: orbit.activeMenuHandle
    }

    // Кастомное меню в стиле Реплики (открывается снаружи орбиты!)
    Rectangle {
        id: customMenu
        visible: orbit.menuOpen && menuOpener.children.values.length > 0
        z: 50

        readonly property real rawX: orbit.isLeftSideMenu ? (orbit.menuX - width) : orbit.menuX
        x: Math.max(8, Math.min(orbit.width - width - 8, rawX))
        y: Math.max(8, Math.min(orbit.height - height - 8, orbit.menuY))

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
