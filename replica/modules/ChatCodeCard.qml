import QtQuick
import QtQuick.Layouts

Rectangle {
    id: root
    property var theme: ({})
    property string source: ""
    signal copyRequested(string text)

    radius: 7
    color: root.theme.surface_container
    border.width: 1
    border.color: root.theme.outline
    implicitHeight: codeText.implicitHeight + 18

    function clean(value) {
        const fence = String.fromCharCode(96).repeat(3)
        return String(value || "").replace(/\r/g, "").split("\n").filter((line) => !line.startsWith(fence)).join("\n")
    }

    Text {
        id: codeText
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: 10
        anchors.rightMargin: 10
        anchors.topMargin: 9
        text: root.clean(root.source)
        textFormat: Text.PlainText
        color: root.theme.foreground
        font.family: "monospace"
        font.pixelSize: 9
        wrapMode: Text.WrapAnywhere
    }
    Text {
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.rightMargin: 10
        anchors.bottomMargin: 5
        text: "Copy"
        color: root.theme.primary
        font.pixelSize: 8
        MouseArea { anchors.fill: parent; onClicked: root.copyRequested(root.source) }
    }
}
