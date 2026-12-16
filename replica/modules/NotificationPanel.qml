import Quickshell
import Quickshell.Widgets
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    property var theme: ({})
    id: panel
    spacing: 12

    property var notificationsModel: []
    signal closeRequested()
    signal clearAllRequested()
        onVisibleChanged: {
        if (visible) panel.forceActiveFocus();
    }
    Keys.onEscapePressed: panel.closeRequested()


    // Шапка панели
    RowLayout {
        Layout.fillWidth: true

        Text {
            text: "Notifications (" + notifList.count + ")"
            color: (panel.theme.primary || "#78689d")
            font.family: "Monocraft"
            font.pixelSize: 13
            font.bold: true
            Layout.fillWidth: true
        }

        // Кнопка "Очистить всё"
        Rectangle {
            width: 84
            height: 26
            radius: 6
            color: clearMouse.containsMouse ? (panel.theme.surface_container_high || "#2a263d") : (panel.theme.surface_container || "#1e2230")
            border.color: (panel.theme.primary || "#78689d")
            border.width: 1
            visible: notifList.count > 0

            Text {
                anchors.centerIn: parent
                text: "CLEAR"
                color: (panel.theme.foreground || "#cbd5e1")
                font.family: "Monocraft"
                font.pixelSize: 11
            }

            MouseArea {
                id: clearMouse
                anchors.fill: parent
                hoverEnabled: true
                onClicked: panel.clearAllRequested()
            }
        }
    }

    // Заглушка, если уведомлений нет
    Item {
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: notifList.count === 0

        Text {
            anchors.centerIn: parent
            text: "NO NOTIFICATIONS"
            color: (panel.theme.muted || "#64748b")
            font.family: "Monocraft"
            font.pixelSize: 13
        }
    }

    // Список уведомлений
    ListView {
        id: notifList
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 8
        visible: count > 0

        model: panel.notificationsModel

        delegate: Rectangle {
            width: notifList.width
            height: contentCol.implicitHeight + 20
            radius: 10
            color: (panel.theme.surface_container || "#1e2230")
            border.color: (panel.theme.primary || "#78689d")
            border.width: 1

            ColumnLayout {
                id: contentCol
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: 10
                spacing: 4

                RowLayout {
                    Layout.fillWidth: true

                    Text {
                        text: modelData.appName || "Система"
                        color: (panel.theme.primary || "#78689d")
                        font.family: "Monocraft"
                        font.pixelSize: 11
                        font.bold: true
                        Layout.fillWidth: true
                    }

                    // Кнопка закрытия одного уведомления
                    Text {
                        text: "✕"
                        color: (panel.theme.muted || "#94a3b8")
                        font.family: "Monocraft"
                        font.pixelSize: 12

                        MouseArea {
                            anchors.fill: parent
                            anchors.margins: -4
                            onClicked: modelData.dismiss()
                        }
                    }
                }

                Text {
                    Layout.fillWidth: true
                    text: modelData.summary
                    color: "#ffffff"
                    font.family: "Monocraft"
                    font.pixelSize: 12
                    font.bold: true
                    wrapMode: Text.Wrap
                    visible: text !== ""
                }

                Text {
                    Layout.fillWidth: true
                    text: modelData.body
                    color: (panel.theme.foreground || "#cbd5e1")
                    font.family: "Monocraft"
                    font.pixelSize: 11
                    wrapMode: Text.Wrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                    visible: text !== ""
                }
            }
        }
    }
}
