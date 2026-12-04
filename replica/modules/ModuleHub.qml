import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: hub
    spacing: 12

    required property var modulesModel
    signal openModuleRequested(string moduleId)
    signal toggleModuleEnabled(string moduleId)
    signal closeRequested()

    onVisibleChanged: {
        if (visible) hub.forceActiveFocus();
    }
    Keys.onEscapePressed: hub.closeRequested()

    // Шапка
    RowLayout {
        Layout.fillWidth: true

        Text {
            text: "REPLICA // МОДУЛИ"
            color: "#78689d"
            font.family: "Monocraft"
            font.pixelSize: 13
            font.bold: true
            Layout.fillWidth: true
        }

        Text {
            text: "ESC — выход"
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

        model: hub.modulesModel

        delegate: Rectangle {
            width: modList.width
            height: 58
            radius: 10
            color: rowMouse.containsMouse && modelData.enabled && modelData.type === "panel"
                ? "#252136"
                : "#1e2230"
            border.color: modelData.enabled ? "#78689d" : "#2d3246"
            border.width: 1
            opacity: modelData.enabled ? 1.0 : 0.6

            Behavior on opacity { NumberAnimation { duration: 150 } }

            RowLayout {
                anchors.fill: parent
                anchors.margins: 10
                spacing: 10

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
                            text: modelData.type === "panel" ? "[ОКНО]" : "[ФОН]"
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
                anchors.rightMargin: 60
                hoverEnabled: true
                enabled: modelData.enabled && modelData.type === "panel"
                onClicked: hub.openModuleRequested(modelData.id)
            }
        }
    }
}
