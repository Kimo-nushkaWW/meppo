import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Services
import Quickshell.Io

ColumnLayout {
    id: root
    spacing: 12
    
    property var gsi: ({})
    property string role: "mid"
    property var gridData: ({})
    property string currentCategory: "none"
    property string gridError: ""
    property bool gridLoaded: false
    
    function playSound(name) {
        soundProc.command = ["pw-play", "/run/current-system/sw/share/sounds/freedesktop/stereo/" + name + ".oga"];
        soundProc.running = true;
    }

    Process { id: soundProc }

    function updateGrid() {
        const xhr = new XMLHttpRequest();
        xhr.open("GET", "http://localhost:3000/grid?name=PIZDAC");
        xhr.onreadystatechange = function() {
            if (xhr.readyState === 4) {
                if (xhr.status === 200) {
                    try {
                        const res = JSON.parse(xhr.responseText);
                        if (res.ok) {
                            root.gridData = res.grid;
                            root.gridError = "";
                            root.gridLoaded = true;
                        } else {
                            root.gridError = res.error || "unknown error";
                        }
                    } catch(e) {
                        root.gridError = "parse error";
                        console.log("Dota Grid Error: " + e.toString());
                    }
                } else {
                    root.gridError = "offline";
                }
            }
        };
        xhr.send();
    }

    Timer {
        id: gridRetryTimer
        interval: 10000
        running: !root.gridLoaded
        repeat: true
        onTriggered: root.updateGrid()
    }

    Component.onCompleted: updateGrid()

    function update() {
        const xhr = new XMLHttpRequest();
        xhr.open("GET", "http://localhost:3000/status");
        xhr.onreadystatechange = function() {
            if (xhr.readyState === XMLHttpRequest.DONE && xhr.status === 200) {
                try {
                    const res = JSON.parse(xhr.responseText);
                    if (res.ok) {
                        const newState = res.state;
                        const time = newState?.map?.game_time || 0;
                        
                        // Пинг за 15 сек до руны (каждые 2 мин для мида)
                        if (root.role === "mid" && time > 0 && (time + 15) % 120 === 0) {
                            root.playSound("message-new-instant");
                        }
                        
                        root.gsi = newState;
                    }
                } catch(e) {}
            }
        }
        xhr.send();
    }

    Timer { interval: 1000; running: true; repeat: true; onTriggered: root.update() }

    RowLayout {
        Layout.fillWidth: true
        spacing: 8
        Text { text: "role:"; color: "#94a3b8"; font.pixelSize: 11; font.family: "Monocraft" }
        
        Repeater {
            model: ["mid", "safe", "off", "sup"]
            delegate: Rectangle {
                width: 40; height: 20; radius: 4
                color: root.role === modelData ? "#7aa2f7" : "#2e3440"
                border.color: "#4c566a"
                Text {
                    anchors.centerIn: parent
                    text: modelData.toUpperCase()
                    color: root.role === modelData ? "#1a1b26" : "#d8dee9"
                    font.pixelSize: 9; font.bold: true; font.family: "Monocraft"
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: root.role = modelData
                }
            }
        }
    }

    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: "#3b4052" }

    RowLayout {
        spacing: 30
        Layout.alignment: Qt.AlignHCenter

        ColumnLayout {
            spacing: 4
            Text { text: "next rune:"; color: "#94a3b8"; font.pixelSize: 10; font.family: "Monocraft"; Layout.alignment: Qt.AlignHCenter }
            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: "#3b4052"; visible: root.gridLoaded || root.gridError !== "" }

            ColumnLayout {
                Layout.fillWidth: true
                visible: root.gridLoaded || root.gridError !== ""
                spacing: 4

                Text {
                    text: root.gridError !== "" ? "grid error: " + root.gridError : "hero grid: " + (root.gridData.config_name || "")
                    color: root.gridError !== "" ? "#f7768e" : "#94a3b8"
                    font.pixelSize: 10
                    font.family: "Monocraft"
                }

                Flow {
                    Layout.fillWidth: true
                    spacing: 4
                    visible: root.gridLoaded && root.gridError === ""
                    Repeater {
                        model: (root.gridData.categories || []).filter(c => !c.category_name.includes("===") && c.category_name.trim().length > 0)
                        delegate: Rectangle {
                            width: catTxt.implicitWidth + 12; height: 18; radius: 4
                            color: root.currentCategory === modelData.category_name ? "#7aa2f7" : "#1e2230"
                            Text {
                                id: catTxt
                                anchors.centerIn: parent
                                text: modelData.category_name.toLowerCase()
                                color: root.currentCategory === modelData.category_name ? "#1a1b26" : "#94a3b8"
                                font.pixelSize: 9; font.family: "Monocraft"
                            }
                            MouseArea {
                                anchors.fill: parent
                                onClicked: root.currentCategory = (root.currentCategory === modelData.category_name ? "none" : modelData.category_name)
                            }
                        }
                    }
                }
            }
            Text {
                property int time: root.gsi?.map?.game_time || 0
                text: {
                    const next = 120 - (time % 120);
                    const min = Math.floor(next / 60);
                    const sec = next % 60;
                    return `${min}:${sec < 10 ? '0' : ''}${sec}`;
                }
                color: "#7aa2f7"; font.pixelSize: 28; font.bold: true; font.family: "Monocraft"
            }
        }

        ColumnLayout {
            spacing: 4
            Text { text: "buyback:"; color: "#94a3b8"; font.pixelSize: 10; font.family: "Monocraft"; Layout.alignment: Qt.AlignHCenter }
            Text {
                property int bb: root.gsi?.player?.buyback_cooldown || 0
                text: bb === 0 ? "ready" : bb + "s"
                color: bb === 0 ? "#9ece6a" : "#f7768e"
                font.pixelSize: 20; font.family: "Monocraft"; font.bold: true
            }
        }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 32
        radius: 8
        color: "#252834"
        visible: (root.gsi?.player?.gold || 0) > 3000
        
        RowLayout {
            anchors.centerIn: parent
            spacing: 8
            Text { text: "⚠"; color: "#e0af68"; font.pixelSize: 14 }
            Text {
                text: "high gold: " + (root.gsi?.player?.gold || 0)
                color: "#e6e8ef"; font.pixelSize: 11; font.bold: true; font.family: "Monocraft"
            }
        }
    }

    signal closeRequested()
}