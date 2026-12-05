import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: hub
    spacing: 12

    required property var modulesModel
    signal openModuleRequested(string moduleId)
    signal toggleModuleEnabled(string moduleId)
    signal togglePinRequested(string moduleId)
    signal closeRequested()

    // Автоматически сортируем список: закреплённые (pinned) всегда наверху!
    readonly property var sortedModules: {
        if (!hub.modulesModel) return [];
        return [...hub.modulesModel].sort((a, b) => {
            if (a.pinned === b.pinned) return 0;
            return a.pinned ? -1 : 1;
        });
    }

    onVisibleChanged: {
        if (visible) hub.forceActiveFocus();
    }
    Keys.onEscapePressed: hub.closeRequested()

    // Шапка
    RowLayout {
        Layout.fillWidth: true

        Text {
            text: "REPLICA // MODULES"
            color: "#78689d"
            font.family: "Monocraft"
            font.pixelSize: 13
            font.bold: true
            Layout.fillWidth: true
        }

        Text {
            text: "ESC — close"
            color: "#64748b"
            font.family: "Monocraft"
            font.pixelSize: 10
        }
    }

    // Список модулей
    ListView {
        id: modList
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 8

        model: hub.sortedModules

        delegate: Rectangle {
            width: modList.width
            height: 58
            radius: 10
            color: rowMouse.containsMouse && modelData.enabled && modelData.type === "panel"
                ? "#252136"
                : "#1e2230"
            // У закреплённых модулей более яркая фиолетовая рамка
            border.color: modelData.pinned ? "#a855f7" : (modelData.enabled ? "#78689d" : "#2d3246")
            border.width: modelData.pinned ? 1.5 : 1
            opacity: modelData.enabled ? 1.0 : 0.6

            Behavior on opacity { NumberAnimation { duration: 150 } }

            RowLayout {
                anchors.fill: parent
                anchors.margins: 10
                spacing: 8

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    RowLayout {
                        spacing: 6
                        Text {
                            text: modelData.name
                            color: "#ffffff"
                            font.family: "Monocraft"
                            font.pixelSize: 12
                            font.bold: true
                        }

                        Text {
                            text: modelData.type === "panel" ? "[PANEL]" : "[BG]"
                            color: "#78689d"
                            font.family: "Monocraft"
                            font.pixelSize: 9
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: modelData.desc
                        color: "#94a3b8"
                        font.family: "Monocraft"
                        font.pixelSize: 10
                        elide: Text.ElideRight
                    }
                }

                // Кнопка закрепления (звёздочка)
                Rectangle {
                    width: 26
                    height: 24
                    radius: 6
                    color: pinMouse.containsMouse ? "#2a263d" : "transparent"
                    border.color: modelData.pinned ? "#a855f7" : "#2d3246"
                    border.width: 1

                    Text {
                        anchors.centerIn: parent
                        text: modelData.pinned ? "★" : "☆"
                        color: modelData.pinned ? "#a855f7" : "#64748b"
                        font.family: "Monocraft"
                        font.pixelSize: 13
                    }

                    MouseArea {
                        id: pinMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        onClicked: hub.togglePinRequested(modelData.id)
                    }
                }

                // Тумблер включения/выключения модуля
                Rectangle {
                    width: 44
                    height: 24
                    radius: 12
                    color: modelData.enabled ? "#78689d" : "#11131a"
                    border.color: "#78689d"
                    border.width: 1

                    Behavior on color { ColorAnimation { duration: 150 } }

                    Rectangle {
                        width: 18
                        height: 18
                        radius: 9
                        y: 3
                        x: modelData.enabled ? 23 : 3
                        color: "#ffffff"

                        Behavior on x { NumberAnimation { duration: 150; easing.type: Easing.OutCubic } }
                    }

                    MouseArea {
                        anchors.fill: parent
                        onClicked: hub.toggleModuleEnabled(modelData.id)
                    }
                }
            }

            // Клик по карточке открывает окно модуля
            MouseArea {
                id: rowMouse
                anchors.fill: parent
                anchors.rightMargin: 92 // оставляем место для звёздочки и тумблера справа
                hoverEnabled: true
                enabled: modelData.enabled && modelData.type === "panel"
                onClicked: hub.openModuleRequested(modelData.id)
            }
        }
    }
}
