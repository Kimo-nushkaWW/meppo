import QtQuick
import QtQuick.Controls

TextField {
    id: control
    property var theme: ({})
    implicitHeight: 30
    leftPadding: 9
    rightPadding: 9
    font.pixelSize: 13
    color: control.theme.foreground
    placeholderTextColor: control.theme.muted
    selectionColor: control.theme.primary
    selectedTextColor: control.theme.on_primary
    background: Rectangle {
        radius: 6
        color: control.theme.surface
        border.width: 1
        border.color: control.activeFocus ? control.theme.primary : control.theme.outline
        Behavior on color { ColorAnimation { duration: 120; easing.type: Easing.OutCubic } }
    }
}
