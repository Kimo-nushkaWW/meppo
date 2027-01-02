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
    property string statusError: ""
    property bool statusOnline: false
    property bool statusRequestPending: false
    property bool gridRequestPending: false
    property int lastRuneAlertTime: -1

    function playSound(name) {
        soundProc.command = ["pw-play", "/run/current-system/sw/share/sounds/freedesktop/stereo/" + name + ".oga"];
        soundProc.running = true;
    }

    Process { id: soundProc }

    function updateGrid() {
        if (root.gridRequestPending || root.gridLoaded) return;
        root.gridRequestPending = true;
        const xhr = new XMLHttpRequest();
        xhr.open("GET", "http://localhost:3000/grid?name=PIZDAC");
        xhr.onreadystatechange = function() {
            if (xhr.readyState === 4) {
                root.gridRequestPending = false;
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
                    }
                } else {
                    root.gridError = xhr.status === 404 ? "grid not found" : "offline";
                }
            }
        };
        xhr.onerror = function() {
            root.gridRequestPending = false;
            root.gridError = "offline";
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
        if (root.statusRequestPending) return;
        root.statusRequestPending = true;
        const xhr = new XMLHttpRequest();
        xhr.open("GET", "http://localhost:3000/status");
        xhr.onreadystatechange = function() {
            if (xhr.readyState === XMLHttpRequest.DONE) {
                root.statusRequestPending = false;
                root.statusOnline = xhr.status === 200;
                root.statusError = root.statusOnline ? "" : (xhr.status === 404 ? "no match" : "offline");
                if (xhr.status !== 200) return;
                try {
                    const res = JSON.parse(xhr.responseText);
                    if (res.ok) {
                        const newState = res.state;
                        const time = newState?.map?.game_time || 0;

                        // Пинг за 15 сек до руны (каждые 2 мин для мида)
                        if (root.role === "mid" && time > 0 && (time + 15) % 120 === 0 && root.lastRuneAlertTime !== time) {
                            root.playSound("message-new-instant");
                            root.lastRuneAlertTime = time;
                        }

                        root.gsi = newState;
                    }
                } catch(e) {}
            }
        }
        xhr.onerror = function() {
            root.statusRequestPending = false;
            root.statusOnline = false;
            root.statusError = "offline";
        };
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
        Text {
            Layout.fillWidth: true
            text: root.statusOnline ? "● live" : (root.statusError || "connecting")
            color: root.statusOnline ? "#9ece6a" : "#f7768e"
            font.pixelSize: 9
            font.family: "Monocraft"
            horizontalAlignment: Text.AlignRight
        }
    }

    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: "#3b4052" }

    RowLayout {
        Layout.fillWidth: true
        spacing: 12
        visible: !!root.gsi?.hero?.name

        Rectangle {
            Layout.preferredWidth: 44; Layout.preferredHeight: 44; radius: 6; color: "#1e2230"; border.color: "#3b4052"
            Text {
                anchors.centerIn: parent
                text: (root.gsi?.hero?.name || "").replace("npc_dota_hero_", "").substring(0, 2).toUpperCase()
                color: "#7aa2f7"; font.pixelSize: 16; font.bold: true; font.family: "Monocraft"
            }
        }

        ColumnLayout {
            spacing: 0
            Text {
                text: (root.gsi?.hero?.name || "").replace("npc_dota_hero_", "").replace(/_/g, " ")
                color: "#eceff4"; font.pixelSize: 13; font.bold: true; font.family: "Monocraft"
            }
            Text {
                text: "lvl " + (root.gsi?.hero?.level || 1) + " • " + (root.gsi?.player?.kills || 0) + "/" + (root.gsi?.player?.deaths || 0) + "/" + (root.gsi?.player?.assists || 0)
                color: "#94a3b8"; font.pixelSize: 10; font.family: "Monocraft"
            }
        }

        Item { Layout.fillWidth: true }

        ColumnLayout {
            spacing: 0; Layout.alignment: Qt.AlignRight
            Text {
                text: (root.gsi?.player?.gold || 0) + " g"
                color: "#e0af68"; font.pixelSize: 13; font.bold: true; font.family: "Monocraft"
                Layout.alignment: Qt.AlignRight
            }
            Text {
                text: (root.gsi?.player?.gpm || 0) + " gpm"
                color: "#565f89"; font.pixelSize: 9; font.family: "Monocraft"
                Layout.alignment: Qt.AlignRight
            }
        }
    }

    RowLayout {
        spacing: 40
        Layout.alignment: Qt.AlignHCenter

        ColumnLayout {
            spacing: 2
            Text { text: "next rune:"; color: "#94a3b8"; font.pixelSize: 10; font.family: "Monocraft"; Layout.alignment: Qt.AlignHCenter }
            Text {
                property int time: root.gsi?.map?.game_time || 0
                text: {
                    const next = 120 - (time % 120);
                    const min = Math.floor(next / 60);
                    const sec = next % 60;
                    return `${min}:${sec < 10 ? '0' : ''}${sec}`;
                }
                color: "#7aa2f7"; font.pixelSize: 32; font.bold: true; font.family: "Monocraft"
            }
        }

        ColumnLayout {
            spacing: 2
            Text { text: "buyback:"; color: "#94a3b8"; font.pixelSize: 10; font.family: "Monocraft"; Layout.alignment: Qt.AlignHCenter }
            Text {
                property int bb: root.gsi?.player?.buyback_cooldown || 0
                text: bb === 0 ? "ready" : bb + "s"
                color: bb === 0 ? "#9ece6a" : "#f7768e"
                font.pixelSize: 24; font.family: "Monocraft"; font.bold: true
            }
        }
    }

    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: "#3b4052"; visible: root.gridLoaded || root.gridError !== "" }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.gridLoaded || root.gridError !== ""
        spacing: 8

        Text {
            text: root.gridError !== "" ? "grid error: " + root.gridError : "hero grid: " + (root.gridData.config_name || "").toLowerCase()
            color: root.gridError !== "" ? "#f7768e" : "#565f89"
            font.pixelSize: 10
            font.family: "Monocraft"
        }

        Flow {
            Layout.fillWidth: true
            spacing: 6
            visible: root.gridLoaded && root.gridError === ""
            Repeater {
                model: (root.gridData.categories || []).filter(c => {
                    const n = c.category_name.trim();
                    // Оставляем только осмысленные названия категорий из сетки PIZDAC
                    return n.length > 1 && !n.includes("===") && !n.includes("||") && !/^\s+$/.test(n);
                })
                delegate: Rectangle {
                    width: catTxt.implicitWidth + 16; height: 22; radius: 4
                    color: root.currentCategory === modelData.category_name ? "#7aa2f7" : "#1e2230"
                    border.color: "#3b4052"
                    Text {
                        id: catTxt
                        anchors.centerIn: parent
                        // Убираем лишние символы для чистоты интерфейса
                        text: modelData.category_name.replace(/[⁂()◕ヮ✧ᗜ≧◡＃＞＜(´з`)/¯\\ツ]/g, "").trim().toLowerCase()
                        color: root.currentCategory === modelData.category_name ? "#1a1b26" : "#94a3b8"
                        font.pixelSize: 10; font.family: "Monocraft"
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: root.currentCategory = (root.currentCategory === modelData.category_name ? "none" : modelData.category_name)
                    }
                }
            }
        }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 36
        radius: 8
        color: (root.gsi?.player?.gold || 0) >= (root.gsi?.hero?.buyback_cost || 0) ? "#1a2b24" : "#2b1a1a"
        border.color: (root.gsi?.player?.gold || 0) >= (root.gsi?.hero?.buyback_cost || 0) ? "#4ade80" : "#f87171"
        visible: (root.gsi?.player?.gold || 0) > 2000

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 12; anchors.rightMargin: 12
            spacing: 8
            Text { text: "💰"; font.pixelSize: 14 }
            Text {
                text: (root.gsi?.player?.gold || 0) >= (root.gsi?.hero?.buyback_cost || 0) ? "buyback ready" : "need " + ((root.gsi?.hero?.buyback_cost || 0) - (root.gsi?.player?.gold || 0)) + " for bb"
                color: "#e6e8ef"; font.pixelSize: 11; font.bold: true; font.family: "Monocraft"
                Layout.fillWidth: true
            }
            Text {
                text: "cost: " + (root.gsi?.hero?.buyback_cost || 0)
                color: "#94a3b8"; font.pixelSize: 9; font.family: "Monocraft"
            }
        }
    }

    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 32
        radius: 8
        color: "#2d1a1a"
        border.color: "#f87171"
        // Показываем напоминание о нейтралке после 7:00, если слот пуст
        visible: (root.gsi?.map?.game_time || 0) > 420 && (root.gsi?.items?.neutral0?.name === "empty" || !root.gsi?.items?.neutral0)

        SequentialAnimation on opacity {
            loops: Animation.Infinite
            NumberAnimation { from: 1.0; to: 0.5; duration: 800; easing.type: Easing.InOutQuad }
            NumberAnimation { from: 0.5; to: 1.0; duration: 800; easing.type: Easing.InOutQuad }
        }

        RowLayout {
            anchors.centerIn: parent
            spacing: 8
            Text { text: "🎁"; font.pixelSize: 14 }
            Text {
                text: "take neutral item!"
                color: "#fca5a5"; font.pixelSize: 11; font.bold: true; font.family: "Monocraft"
            }
        }
    }

    signal closeRequested()
}
