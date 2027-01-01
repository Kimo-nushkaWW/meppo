pragma ComponentBehavior: Bound

import Quickshell
import Quickshell.Io
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

ColumnLayout {
    id: root
    signal closeRequested()
    property var theme: ({})
    
    spacing: 12

    property var apiData: ({})
    property var keys: root.apiData.keys || []

    function refresh() {
        refreshProc.running = false;
        refreshProc.running = true;
    }

    Process {
        id: refreshProc
        command: ["python3", Quickshell.shellPath("api_limits_helper.py")]
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const data = JSON.parse(this.text);
                    if (data.ok) root.apiData = data;
                } catch (e) {}
            }
        }
    }

    Timer {
        interval: 5000
        running: root.visible
        repeat: true
        triggeredOnStart: true
        onTriggered: root.refresh()
    }

    RowLayout {
        Layout.fillWidth: true
        Text {
            text: "API QUOTAS"
            font.family: "Monocraft"
            font.pixelSize: 14
            font.bold: true
            color: root.theme.primary || "#7aa2f7"
            Layout.fillWidth: true
        }
        
        Rectangle {
            Layout.preferredWidth: 22
            Layout.preferredHeight: 22
            radius: 11
            color: root.theme.surface_container_high || "#252834"
            Text {
                anchors.centerIn: parent
                text: "✕"
                font.family: "Monocraft"
                font.pixelSize: 10
                color: root.theme.foreground || "#e6e8ef"
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.closeRequested()
            }
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 10
        
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            radius: 10
            color: root.theme.surface_container || "#1b1d24"
            ColumnLayout {
                anchors.centerIn: parent; spacing: 0
                Text { text: "READY"; font.family: "Monocraft"; font.pixelSize: 8; color: root.theme.muted; Layout.alignment: Qt.AlignHCenter }
                Text { text: String(root.apiData.total_ready || 0); font.family: "Monocraft"; font.pixelSize: 16; font.bold: true; color: root.theme.tertiary || "#9ece6a"; Layout.alignment: Qt.AlignHCenter }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 40
            radius: 10
            color: root.theme.surface_container || "#1b1d24"
            ColumnLayout {
                anchors.centerIn: parent; spacing: 0
                Text { text: "COOLDOWN"; font.family: "Monocraft"; font.pixelSize: 8; color: root.theme.muted; Layout.alignment: Qt.AlignHCenter }
                Text { text: String(root.apiData.total_cooldown || 0); font.family: "Monocraft"; font.pixelSize: 16; font.bold: true; color: root.theme.error || "#f7768e"; Layout.alignment: Qt.AlignHCenter }
            }
        }
    }

    ScrollView {
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff

        ColumnLayout {
            width: parent.width
            spacing: 8

            Repeater {
                model: root.keys

                delegate: Rectangle {
                    id: keyDelegate
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: 54; radius: 12
                    color: root.theme.surface_container || "#1b1d24"
                    border.color: keyDelegate.modelData.cooldown > 0 ? (root.theme.error || "#f7768e") : (root.theme.outline || "#3b4052")
                    border.width: keyDelegate.modelData.cooldown > 0 ? 1 : 0

                    RowLayout {
                        anchors.fill: parent; anchors.margins: 12; spacing: 12
                        
                        Rectangle {
                            Layout.preferredWidth: 32
                            Layout.preferredHeight: 32
                            radius: 16
                            color: keyDelegate.modelData.ready > 0 ? (root.theme.tertiary || "#9ece6a") : (root.theme.surface_container_high || "#252834")
                            Text {
                                anchors.centerIn: parent
                                text: "K" + keyDelegate.modelData.index
                                font.family: "Monocraft"; font.pixelSize: 12; font.bold: true
                                color: keyDelegate.modelData.ready > 0 ? (root.theme.on_primary || "#11131a") : root.theme.muted
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 2
                            Text {
                                text: "Key Slot " + keyDelegate.modelData.index
                                font.family: "Monocraft"; font.pixelSize: 11; font.bold: true
                                color: root.theme.foreground
                            }
                            Text {
                                text: keyDelegate.modelData.cooldown > 0 ? "Cooldown: " + keyDelegate.modelData.remaining + "s" : "All models ready"
                                font.family: "Monocraft"; font.pixelSize: 9
                                color: keyDelegate.modelData.cooldown > 0 ? root.theme.error : root.theme.muted
                            }
                        }

                        Row {
                            spacing: 4
                            Repeater {
                                model: keyDelegate.modelData.models
                                delegate: Rectangle {
                                    id: modelDot
                                    required property var modelData
                                    width: 8; height: 8; radius: 4
                                    color: modelDot.modelData.status === "ready" ? (root.theme.tertiary || "#9ece6a") : (root.theme.error || "#f7768e")
                                    ToolTip.visible: modelMouse.containsMouse
                                    ToolTip.text: modelDot.modelData.model + (modelDot.modelData.remaining > 0 ? " (" + modelDot.modelData.remaining + "s)" : "")
                                    MouseArea { id: modelMouse; anchors.fill: parent; hoverEnabled: true }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    Text {
        text: "Auto-refreshing every 5s"
        font.family: "Monocraft"; font.pixelSize: 8; color: root.theme.muted
        Layout.alignment: Qt.AlignRight
    }
}