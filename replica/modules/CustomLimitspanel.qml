import Quickshell
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

ColumnLayout {
    id: root
    signal closeRequested()
    property var theme: ({})
    
    spacing: 10
    padding: 15

    Text { text: "API Usage"; font.bold: true; color: theme.foreground }
    Text { text: "Limits are managed by the runtime service."; color: theme.muted; wrapMode: Text.Wrap; Layout.fillWidth: true }
    
    // Placeholder for actual limit data fetching
    Rectangle {
        Layout.fillWidth: true
        height: 80
        color: theme.surface_container
        radius: 6
        Text { anchors.centerIn: parent; text: "Data unavailable"; color: theme.muted }
    }

    Button { text: "Close"; onClicked: root.closeRequested() }
}