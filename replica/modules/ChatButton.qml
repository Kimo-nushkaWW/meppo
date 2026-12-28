import QtQuick
import QtQuick.Controls

Button {
    id: control
    property var theme: ({})
    implicitHeight: 28
    implicitWidth: label.implicitWidth + 20
    padding: 0
    font.pixelSize: 10
    contentItem: Text {
        id: label
        text: control.text
        font: control.font
        color: control.enabled ? control.theme.foreground : control.theme.muted
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    background: Rectangle {
        radius: 6
        color: control.down || control.hovered ? control.theme.surface_container_high : control.theme.surface_container
        border.width: control.activeFocus ? 1 : 0
        border.color: control.theme.primary
        Behavior on color { ColorAnimation { duration: 120; easing.type: Easing.OutCubic } }
    }
}
