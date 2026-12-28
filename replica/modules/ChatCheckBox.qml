import QtQuick
import QtQuick.Controls

CheckBox {
    id: control
    property var theme: ({})
    implicitHeight: 24
    spacing: 7
    leftPadding: 0
    font.pixelSize: 10
    indicator: Rectangle {
        x: control.leftPadding
        y: (control.height - height) / 2
        width: 15
        height: 15
        radius: 4
        color: control.checked ? control.theme.primary : control.theme.surface
        border.width: control.activeFocus || !control.checked ? 1 : 0
        border.color: control.activeFocus ? control.theme.primary : control.theme.outline
        Text { anchors.centerIn: parent; text: control.checked ? "✓" : ""; color: control.theme.on_primary; font.pixelSize: 11 }
    }
    contentItem: Text {
        leftPadding: control.indicator.width + control.spacing
        text: control.text
        font: control.font
        color: control.theme.foreground
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideMiddle
    }
}
