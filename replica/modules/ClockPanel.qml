import Quickshell
import Quickshell.Io
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    property var theme: ({})
    property var assistantController: null
    id: panel
    spacing: 12

    signal closeRequested()

    onVisibleChanged: {
        if (visible) panel.forceActiveFocus();
    }
    Component.onCompleted: panel.forceActiveFocus()
    Keys.onEscapePressed: panel.closeRequested()

    // Текущая подвкладка: "timer" или "stopwatch"
    property string subTab: "timer"

    // Состояние таймера (в секундах)
    property int timerTotalSec: 1500 // 25 минут по умолчанию
    property int timerLeftSec: 1500
    property bool timerRunning: false

    // Состояние секундомера (в десятых долях секунды)
    property int swTenths: 0
    property bool swRunning: false

    function saveClockState() {
        if (!panel.assistantController) return;
        panel.assistantController.clockState = {
            subTab: panel.subTab,
            timerTotalSec: panel.timerTotalSec,
            timerLeftSec: panel.timerLeftSec,
            timerRunning: panel.timerRunning,
            swTenths: panel.swTenths,
            swRunning: panel.swRunning
        };
    }

    function restoreClockState() {
        const saved = panel.assistantController?.clockState || {};
        if (saved.subTab) panel.subTab = saved.subTab;
        if (Number.isFinite(saved.timerTotalSec)) panel.timerTotalSec = saved.timerTotalSec;
        if (Number.isFinite(saved.timerLeftSec)) panel.timerLeftSec = saved.timerLeftSec;
        if (saved.timerRunning !== undefined) panel.timerRunning = Boolean(saved.timerRunning);
        if (Number.isFinite(saved.swTenths)) panel.swTenths = saved.swTenths;
        if (saved.swRunning !== undefined) panel.swRunning = Boolean(saved.swRunning);
    }

    onAssistantControllerChanged: restoreClockState()
    onSubTabChanged: saveClockState()
    onTimerTotalSecChanged: saveClockState()
    onTimerLeftSecChanged: saveClockState()
    onTimerRunningChanged: saveClockState()
    onSwTenthsChanged: saveClockState()
    onSwRunningChanged: saveClockState()

    SystemClock {
        id: liveClock
        precision: SystemClock.Seconds
    }

    // Системное уведомление по окончании таймера
    Process {
        id: alarmNotifyProc
        command: ["notify-send", "REPLICA // TIMER", "Time is up!"]
    }

    // Движок таймера (тик каждую секунду)
    Timer {
        interval: 1000
        running: panel.timerRunning
        repeat: true
        onTriggered: {
            if (panel.timerLeftSec > 0) {
                panel.timerLeftSec--;
            }
            if (panel.timerLeftSec === 0) {
                panel.timerRunning = false;
                alarmNotifyProc.running = true;
            }
        }
    }

    // Движок секундомера (тик каждые 100 мс)
    Timer {
        interval: 100
        running: panel.swRunning
        repeat: true
        onTriggered: panel.swTenths++
    }

    function formatDuration(sec) {
        const m = Math.floor(sec / 60);
        const s = sec % 60;
        return (m < 10 ? "0" + m : m) + ":" + (s < 10 ? "0" + s : s);
    }

    function formatStopwatch(tenths) {
        const totalSec = Math.floor(tenths / 10);
        const m = Math.floor(totalSec / 60);
        const s = totalSec % 60;
        const t = tenths % 10;
        return (m < 10 ? "0" + m : m) + ":" + (s < 10 ? "0" + s : s) + "." + t;
    }

    // 2. Блок текущих часов и даты
    Rectangle {
        Layout.fillWidth: true
        height: 82
        radius: 12
        color: (panel.theme.surface_container || "#1e2230")
        border.color: (panel.theme.primary || "#78689d")
        border.width: 1

        ColumnLayout {
            anchors.centerIn: parent
            spacing: 2

            Text {
                Layout.alignment: Qt.AlignHCenter
                text: Qt.formatTime(liveClock.date, "hh:mm:ss")
                color: "#ffffff"
                font.family: "Monocraft"
                font.pixelSize: 28
                font.bold: true
            }

            Text {
                Layout.alignment: Qt.AlignHCenter
                text: Qt.formatDate(liveClock.date, "dddd // dd MMM yyyy").toUpperCase()
                color: (panel.theme.muted || "#94a3b8")
                font.family: "Monocraft"
                font.pixelSize: 10
            }
        }
    }

    // 3. Переключатель режимов (TIMER / STOPWATCH)
    RowLayout {
        Layout.fillWidth: true
        spacing: 8

        Rectangle {
            Layout.fillWidth: true
            height: 30
            radius: 8
            color: panel.subTab === "timer" ? (panel.theme.primary || "#78689d") : (panel.theme.surface_container || "#1e2230")
            border.color: (panel.theme.primary || "#78689d")
            border.width: 1

            Text {
                anchors.centerIn: parent
                text: "TIMER"
                color: "#ffffff"
                font.family: "Monocraft"
                font.pixelSize: 11
                font.bold: true
            }
            MouseArea {
                anchors.fill: parent
                onClicked: panel.subTab = "timer"
            }
        }

        Rectangle {
            Layout.fillWidth: true
            height: 30
            radius: 8
            color: panel.subTab === "stopwatch" ? (panel.theme.primary || "#78689d") : (panel.theme.surface_container || "#1e2230")
            border.color: (panel.theme.primary || "#78689d")
            border.width: 1

            Text {
                anchors.centerIn: parent
                text: "STOPWATCH"
                color: "#ffffff"
                font.family: "Monocraft"
                font.pixelSize: 11
                font.bold: true
            }
            MouseArea {
                anchors.fill: parent
                onClicked: panel.subTab = "stopwatch"
            }
        }
    }

    // 4. Вкладка ТАЙМЕРА
    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: panel.subTab === "timer"
        spacing: 10

        Text {
            Layout.alignment: Qt.AlignHCenter
            text: panel.formatDuration(panel.timerLeftSec)
            color: panel.timerRunning ? (panel.theme.secondary || "#a855f7") : "#ffffff"
            font.family: "Monocraft"
            font.pixelSize: 32
            font.bold: true
        }

        // Быстрые пресеты времени
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            spacing: 8

            Repeater {
                model: [5, 15, 25, 45]
                delegate: Rectangle {
                    required property int modelData
                    width: 48
                    height: 26
                    radius: 6
                    color: (panel.theme.surface_container || "#1e2230")
                    border.color: (panel.theme.primary || "#78689d")
                    border.width: 1

                    Text {
                        anchors.centerIn: parent
                        text: modelData + "m"
                        color: (panel.theme.foreground || "#cbd5e1")
                        font.family: "Monocraft"
                        font.pixelSize: 11
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: {
                            panel.timerRunning = false;
                            panel.timerTotalSec = modelData * 60;
                            panel.timerLeftSec = modelData * 60;
                        }
                    }
                }
            }
        }

        // Кнопки Start / Reset
        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            Rectangle {
                Layout.fillWidth: true
                height: 34
                radius: 8
                color: panel.timerRunning ? (panel.theme.surface_container_high || "#2a263d") : (panel.theme.primary || "#78689d")
                border.color: (panel.theme.primary || "#78689d")
                border.width: 1

                Text {
                    anchors.centerIn: parent
                    text: panel.timerRunning ? "PAUSE" : "START"
                    color: "#ffffff"
                    font.family: "Monocraft"
                    font.pixelSize: 12
                    font.bold: true
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        if (panel.timerLeftSec === 0) panel.timerLeftSec = panel.timerTotalSec;
                        panel.timerRunning = !panel.timerRunning;
                    }
                }
            }

            Rectangle {
                width: 80
                height: 34
                radius: 8
                color: (panel.theme.surface_container || "#1e2230")
                border.color: (panel.theme.primary || "#78689d")
                border.width: 1

                Text {
                    anchors.centerIn: parent
                    text: "RESET"
                    color: (panel.theme.foreground || "#cbd5e1")
                    font.family: "Monocraft"
                    font.pixelSize: 11
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        panel.timerRunning = false;
                        panel.timerLeftSec = panel.timerTotalSec;
                    }
                }
            }
        }
    }

    // 5. Вкладка СЕКУНДОМЕРА
    ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: panel.subTab === "stopwatch"
        spacing: 12

        Item { Layout.fillHeight: true }

        Text {
            Layout.alignment: Qt.AlignHCenter
            text: panel.formatStopwatch(panel.swTenths)
            color: panel.swRunning ? (panel.theme.secondary || "#a855f7") : "#ffffff"
            font.family: "Monocraft"
            font.pixelSize: 32
            font.bold: true
        }

        Item { Layout.fillHeight: true }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            Rectangle {
                Layout.fillWidth: true
                height: 34
                radius: 8
                color: panel.swRunning ? (panel.theme.surface_container_high || "#2a263d") : (panel.theme.primary || "#78689d")
                border.color: (panel.theme.primary || "#78689d")
                border.width: 1

                Text {
                    anchors.centerIn: parent
                    text: panel.swRunning ? "STOP" : "START"
                    color: "#ffffff"
                    font.family: "Monocraft"
                    font.pixelSize: 12
                    font.bold: true
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: panel.swRunning = !panel.swRunning
                }
            }

            Rectangle {
                width: 80
                height: 34
                radius: 8
                color: (panel.theme.surface_container || "#1e2230")
                border.color: (panel.theme.primary || "#78689d")
                border.width: 1

                Text {
                    anchors.centerIn: parent
                    text: "RESET"
                    color: (panel.theme.foreground || "#cbd5e1")
                    font.family: "Monocraft"
                    font.pixelSize: 11
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        panel.swRunning = false;
                        panel.swTenths = 0;
                    }
                }
            }
        }
    }
}
