import QtQuick
import QtQuick.Layouts
import Quickshell.Io

ColumnLayout {
    id: panel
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
        text: panel.pendingAction !== "" ? "Подтвердить: " + panel.pendingAction + "?" : "Питание"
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
            property string btnText: "Выключить"
            property var btnAction: () => { panel.pendingAction = "poweroff"; }
        }
        Loader {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            sourceComponent: buttonTemplate
            property string btnText: "Перезагрузить"
            property var btnAction: () => { panel.pendingAction = "reboot"; }
        }
        Loader {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            sourceComponent: buttonTemplate
            property string btnText: "Заблокировать"
            property var btnAction: () => { panel.pendingAction = "lock"; }
        }
        Loader {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            sourceComponent: buttonTemplate
            property string btnText: "Ждущий режим"
            property var btnAction: () => { panel.pendingAction = "suspend"; }
        }
    }

    ColumnLayout {
        visible: panel.pendingAction !== ""
        Layout.fillWidth: true
        spacing: 12

        Text {
            text: "Вы уверены?"
            color: panel.theme.subtext || "#cccccc"
            Layout.alignment: Qt.AlignHCenter
        }

        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            spacing: 10

            Loader {
                Layout.preferredWidth: 80
                Layout.preferredHeight: 40
                sourceComponent: buttonTemplate
                property string btnText: "Да"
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
                property string btnText: "Отмена"
                property var btnAction: () => { panel.pendingAction = ""; }
            }
        }
    }

    Component {
        id: buttonTemplate
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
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
