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
        color: theme.text || "#ffffff"
        font.pixelSize: 18
        font.bold: true
        Layout.alignment: Qt.AlignHCenter
        Layout.bottomMargin: 10
    }

    // Если есть подтверждение
    ColumnLayout {
        visible: panel.pendingAction === ""
        Layout.fillWidth: true
        spacing: 8

        ButtonTemplate {
            text: "Выключить"
            onClicked: panel.pendingAction = "poweroff"
        }
        ButtonTemplate {
            text: "Перезагрузить"
            onClicked: panel.pendingAction = "reboot"
        }
        ButtonTemplate {
            text: "Заблокировать"
            onClicked: panel.pendingAction = "lock"
        }
        ButtonTemplate {
            text: "Ждущий режим"
            onClicked: panel.pendingAction = "suspend"
        }
    }

    ColumnLayout {
        visible: panel.pendingAction !== ""
        Layout.fillWidth: true
        spacing: 12

        Text {
            text: "Вы уверены?"
            color: theme.subtext || "#cccccc"
            Layout.alignment: Qt.AlignHCenter
        }

        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            spacing: 10

            ButtonTemplate {
                text: "Да"
                onClicked: {
                    let cmd = [];
                    if (panel.pendingAction === "poweroff") cmd = ["systemctl", "poweroff"];
                    else if (panel.pendingAction === "reboot") cmd = ["systemctl", "reboot"];
                    else if (panel.pendingAction === "lock") cmd = ["loginctl", "lock-session"];
                    else if (panel.pendingAction === "suspend") cmd = ["systemctl", "suspend"];
                    actionProc.command = cmd;
                    actionProc.running = true;
                }
            }
            ButtonTemplate {
                text: "Отмена"
                onClicked: panel.pendingAction = ""
            }
        }
    }

    Component {
        id: buttonTemplate
        Rectangle {
            required property string text
            signal clicked()
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            color: mouseArea.containsMouse ? (theme.primary || "#333333") : (theme.surface || "#222222")
            radius: 6

            Text {
                anchors.centerIn: parent
                text: parent.text
                color: theme.text || "#ffffff"
            }
            MouseArea {
                id: mouseArea
                anchors.fill: parent
                hoverEnabled: true
                onClicked: parent.clicked()
            }
        }
    }
}
