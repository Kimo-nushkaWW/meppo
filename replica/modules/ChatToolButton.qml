import QtQuick
import QtQuick.Controls

ToolButton {
    id: control
    property var theme: ({})
    implicitWidth: 28
    implicitHeight: 28
    padding: 0
    contentItem: Text {
        text: control.text
        font.pixelSize: 16
        color: control.enabled ? control.theme.foreground : control.theme.muted
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
    background: Rectangle {
        radius: 6
        color: control.hovered || control.down ? control.theme.surface_container_high : "transparent"
        border.width: control.activeFocus ? 1 : 0
        border.color: control.theme.primary
        Behavior on color { ColorAnimation { duration: 120; easing.type: Easing.OutCubic } }
    }
}
