pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Quickshell.Io

ColumnLayout {
    id: panel
    property var theme: ({})
    spacing: 10
    signal closeRequested()

    property string pendingAction: ""

    readonly property var powerActions: [
        { id: "poweroff", label: "SHUT DOWN", desc: "Power off system", danger: true },
        { id: "reboot", label: "REBOOT", desc: "Restart system", danger: true },
        { id: "lock", label: "LOCK", desc: "Lock current session", danger: false },
        { id: "suspend", label: "SUSPEND", desc: "Sleep to memory", danger: false }
    ]

    readonly property var pendingMeta: {
        for (let i = 0; i < panel.powerActions.length; i++) {
            if (panel.powerActions[i].id === panel.pendingAction) return panel.powerActions[i];
        }
        return null;
    }

    onVisibleChanged: {
        if (panel.visible) {
            panel.pendingAction = "";
            panel.forceActiveFocus();
        }
    }
    Component.onCompleted: panel.forceActiveFocus()

    Keys.onEscapePressed: {
        if (panel.pendingAction !== "") {
            panel.pendingAction = "";
        } else {
            panel.closeRequested();
        }
    }

    function runAction(action) {
        let cmd = [];
        if (action === "poweroff") cmd = ["systemctl", "poweroff"];
        else if (action === "reboot") cmd = ["systemctl", "reboot"];
        else if (action === "lock") cmd = ["loginctl", "lock-session"];
        else if (action === "suspend") cmd = ["systemctl", "suspend"];
        if (cmd.length === 0) return;
        actionProc.command = cmd;
        actionProc.running = true;
    }

    Process {
        id: actionProc
        command: []
        onExited: (code, status) => {
            if (code === 0) {
                panel.pendingAction = "";
                panel.closeRequested();
            }
        }
    }

    RowLayout {
        visible: panel.pendingMeta !== null
        Layout.fillWidth: true
        spacing: 8

        Rectangle {
            implicitWidth: 6
            implicitHeight: 6
            radius: 3
            color: (panel.pendingMeta && panel.pendingMeta.danger)
                ? (panel.theme.error || "#f7768e")
                : (panel.theme.primary || "#7aa2f7")
        }

        Text {
            Layout.fillWidth: true
            text: panel.pendingMeta ? ("CONFIRM // " + panel.pendingMeta.label) : ""
            color: (panel.pendingMeta && panel.pendingMeta.danger)
                ? (panel.theme.error || "#f7768e")
                : (panel.theme.primary || "#7aa2f7")
            font.family: "Monocraft"
            font.pixelSize: 11
            font.bold: true
            elide: Text.ElideRight
        }
    }

    ColumnLayout {
        visible: panel.pendingAction === ""
        Layout.fillWidth: true
        spacing: 8

        Repeater {
            model: panel.powerActions
            delegate: Rectangle {
                id: actionBtn
                required property var modelData
                readonly property color accentColor: actionBtn.modelData.danger
                    ? (panel.theme.error || "#f7768e")
                    : (panel.theme.primary || "#7aa2f7")

                Layout.fillWidth: true
                Layout.preferredHeight: 46
                radius: 10
                color: actionMouse.containsMouse
                    ? (panel.theme.surface_container_high || "#252834")
                    : (panel.theme.surface_container || "#1b1d24")
                border.color: actionMouse.containsMouse
                    ? actionBtn.accentColor
                    : (panel.theme.outline || "#3b4052")
                border.width: 1

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 12
                    spacing: 10

                    Rectangle {
                        implicitWidth: 8
                        implicitHeight: 8
                        radius: 4
                        color: actionBtn.accentColor
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1

                        Text {
                            text: actionBtn.modelData.label
                            color: actionMouse.containsMouse
                                ? actionBtn.accentColor
                                : (panel.theme.foreground || "#e6e8ef")
                            font.family: "Monocraft"
                            font.pixelSize: 12
                            font.bold: true
                        }

                        Text {
                            text: actionBtn.modelData.desc
                            color: panel.theme.muted || "#94a3b8"
                            font.family: "Monocraft"
                            font.pixelSize: 9
                            elide: Text.ElideRight
                        }
                    }

                    Text {
                        text: ">"
                        color: actionMouse.containsMouse
                            ? actionBtn.accentColor
                            : (panel.theme.muted || "#94a3b8")
                        font.family: "Monocraft"
                        font.pixelSize: 12
                        font.bold: true
                    }
                }

                MouseArea {
                    id: actionMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: panel.pendingAction = actionBtn.modelData.id
                }
            }
        }
    }

    Rectangle {
        visible: panel.pendingAction !== ""
        Layout.fillWidth: true
        Layout.fillHeight: true
        radius: 12
        color: panel.theme.surface_container || "#1b1d24"
        border.color: (panel.pendingMeta && panel.pendingMeta.danger)
            ? (panel.theme.error || "#f7768e")
            : (panel.theme.primary || "#7aa2f7")
        border.width: 1

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 16
            spacing: 12

            Item { Layout.fillHeight: true }

            Text {
                Layout.alignment: Qt.AlignHCenter
                text: panel.pendingMeta ? panel.pendingMeta.label : ""
                color: (panel.pendingMeta && panel.pendingMeta.danger)
                    ? (panel.theme.error || "#f7768e")
                    : (panel.theme.primary || "#7aa2f7")
                font.family: "Monocraft"
                font.pixelSize: 18
                font.bold: true
            }

            Text {
                Layout.alignment: Qt.AlignHCenter
                text: "Are you sure?"
                color: panel.theme.muted || "#94a3b8"
                font.family: "Monocraft"
                font.pixelSize: 11
            }

            Item { Layout.fillHeight: true }

            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 36
                    radius: 8
                    color: confirmCancelMouse.containsMouse
                        ? (panel.theme.surface_container_high || "#252834")
                        : (panel.theme.surface || "#11131a")
                    border.color: panel.theme.outline || "#3b4052"
                    border.width: 1

                    Text {
                        anchors.centerIn: parent
                        text: "CANCEL"
                        color: panel.theme.foreground || "#e6e8ef"
                        font.family: "Monocraft"
                        font.pixelSize: 11
                        font.bold: true
                    }

                    MouseArea {
                        id: confirmCancelMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: panel.pendingAction = ""
                    }
                }

                Rectangle {
                    id: confirmYesBtn
                    readonly property color accentColor: (panel.pendingMeta && panel.pendingMeta.danger)
                        ? (panel.theme.error || "#f7768e")
                        : (panel.theme.primary || "#7aa2f7")

                    Layout.fillWidth: true
                    Layout.preferredHeight: 36
                    radius: 8
                    color: confirmYesMouse.containsMouse
                        ? confirmYesBtn.accentColor
                        : (panel.theme.surface_container_high || "#252834")
                    border.color: confirmYesBtn.accentColor
                    border.width: 1

                    Text {
                        anchors.centerIn: parent
                        text: "YES"
                        color: confirmYesMouse.containsMouse
                            ? (panel.theme.on_primary || "#11131a")
                            : confirmYesBtn.accentColor
                        font.family: "Monocraft"
                        font.pixelSize: 11
                        font.bold: true
                    }

                    MouseArea {
                        id: confirmYesMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: panel.runAction(panel.pendingAction)
                    }
                }
            }
        }
    }

    Item {
        visible: panel.pendingAction === ""
        Layout.fillHeight: true
    }
}
