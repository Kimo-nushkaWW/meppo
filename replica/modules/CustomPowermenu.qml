import QtQuick
import QtQuick.Layouts
import Quickshell.Io

ColumnLayout {
    id: panel
    anchors.fill: parent
    anchors.margins: 15
    property var theme: ({})
    signal closeRequested()
    Keys.onEscapePressed: closeRequested()

    property string pendingAction: ""

    Process {
        id: actionProc
        command: []
        onExited: (code, status) => {
            if (code === 0) panel.closeRequested();
        }
    }

    Text {
        text: panel.pendingAction !== "" ? "Confirm: " + panel.pendingAction + "?" : "Power"
        color: panel.theme.text || "#ffffff"
        font.pixelSize: 18
        font.bold: true
        Layout.alignment: Qt.AlignHCenter
        Layout.bottomMargin: 10
    }

    ColumnLayout {
        visible: panel.pendingAction === ""
        Layout.fillWidth: true
        spacing: 8

        Loader {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            sourceComponent: buttonTemplate
            property string btnText: "Shut Down"
            property var btnAction: () => { panel.pendingAction = "poweroff"; }
        }
        Loader {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            sourceComponent: buttonTemplate
            property string btnText: "Reboot"
            property var btnAction: () => { panel.pendingAction = "reboot"; }
        }
        Loader {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            sourceComponent: buttonTemplate
            property string btnText: "Lock"
            property var btnAction: () => { panel.pendingAction = "lock"; }
        }
        Loader {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            sourceComponent: buttonTemplate
            property string btnText: "Suspend"
            property var btnAction: () => { panel.pendingAction = "suspend"; }
        }
    }

    ColumnLayout {
        visible: panel.pendingAction !== ""
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.alignment: Qt.AlignVCenter
        spacing: 12

        Text {
            text: "Are you sure?"
            color: panel.theme.subtext || "#cccccc"
            Layout.alignment: Qt.AlignHCenter
        }

        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 10
            spacing: 10

            Loader {
                Layout.preferredWidth: 80
                Layout.preferredHeight: 40
                sourceComponent: buttonTemplate
                property string btnText: "Yes"
                property var btnAction: () => {
                    let cmd = [];
                    if (panel.pendingAction === "poweroff") cmd = ["systemctl", "poweroff"];
                    else if (panel.pendingAction === "reboot") cmd = ["systemctl", "reboot"];
                    else if (panel.pendingAction === "lock") cmd = ["loginctl", "lock-session"];
                    else if (panel.pendingAction === "suspend") cmd = ["systemctl", "suspend"];
                    actionProc.command = cmd;
                    actionProc.running = true;
                }
            }
            Loader {
                Layout.preferredWidth: 80
                Layout.preferredHeight: 40
                sourceComponent: buttonTemplate
                property string btnText: "Cancel"
                property var btnAction: () => { panel.pendingAction = ""; }
            }
        }
    }

    Component {
        id: buttonTemplate
        Rectangle {
            anchors.fill: parent
            color: mouseArea.containsMouse ? (panel.theme.primary || "#333333") : (panel.theme.surface || "#222222")
            radius: 6

            Text {
                anchors.centerIn: parent
                text: btnText
                color: panel.theme.text || "#ffffff"
            }
            MouseArea {
                id: mouseArea
                anchors.fill: parent
                hoverEnabled: true
                onClicked: btnAction()
            }
        }
    }
}
