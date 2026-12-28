import QtQuick
import QtQuick.Controls

ComboBox {
    id: control
    property var theme: ({})
    implicitHeight: 26
    leftPadding: 8
    rightPadding: 22
    font.pixelSize: 10

    contentItem: Text {
        text: control.displayText
        font: control.font
        color: control.theme.foreground
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Text {
        x: control.width - width - 7
        y: (control.height - height) / 2
        text: "⌄"
        color: control.theme.muted
    }
    background: Rectangle {
        radius: 6
        color: control.hovered || control.pressed ? control.theme.surface_container_high : control.theme.surface_container
        border.width: control.activeFocus ? 1 : 0
        border.color: control.theme.primary
        Behavior on color { ColorAnimation { duration: 120; easing.type: Easing.OutCubic } }
    }
    delegate: ItemDelegate {
        id: option
        required property var modelData
        required property int index
        width: control.width
        text: String(modelData)
        highlighted: control.highlightedIndex === index
        contentItem: Text {
            text: option.text
            color: control.theme.foreground
            font: control.font
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 5
            color: option.highlighted || option.hovered ? control.theme.surface_container_high : control.theme.surface_container
            Behavior on color { ColorAnimation { duration: 100; easing.type: Easing.OutCubic } }
        }
    }
    popup: Popup {
        id: popup
        y: -height - 2
        width: control.width
        transformOrigin: Item.Bottom
        padding: 4
        implicitHeight: Math.min(contentItem.implicitHeight + 8, 240)
        contentItem: ListView {
            implicitHeight: contentHeight
            clip: true
            model: popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            ScrollIndicator.vertical: ScrollIndicator {}
        }
        background: Rectangle {
            radius: 7
            color: control.theme.surface_container
            border.width: 1
            border.color: control.theme.outline
        }
        enter: Transition {
            ParallelAnimation {
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120; easing.type: Easing.OutCubic }
                NumberAnimation { property: "scale"; from: 0.96; to: 1; duration: 120; easing.type: Easing.OutCubic }
            }
        }
        exit: Transition {
            ParallelAnimation {
                NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 90; easing.type: Easing.InCubic }
                NumberAnimation { property: "scale"; from: 1; to: 0.96; duration: 90; easing.type: Easing.InCubic }
            }
        }
    }
}
