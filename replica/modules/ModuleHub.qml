import Quickshell
import Quickshell.Io
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: hub
    property var theme: ({})
    spacing: 12

    required property var modulesModel
    signal openModuleRequested(string moduleId)
    signal toggleModuleEnabled(string moduleId)
    signal togglePinRequested(string moduleId)
    signal closeRequested()

    property string viewMode: "main"
    function toggleSettingsView() { hub.viewMode = (hub.viewMode === "settings" ? "main" : "settings"); }
    property bool hasBattery: false
    property int batteryPercent: 100
    property string batteryStatus: "Unknown"
    property int screenBrightness: 100
    property string powerProfile: "balanced"

    function enqueueProcess(proc, command, inputText) {
        if (proc.running) {
            proc.pendingCommand = command;
            proc.pendingInput = inputText || "";
            return;
        }
        proc.command = command;
        proc.pendingInput = inputText || "";
        proc.running = true;
        if (proc.pendingInput) Qt.callLater(() => proc.write(proc.pendingInput + "\n"));
    }

    function pumpProcess(proc) {
        if (!proc.pendingCommand || proc.pendingCommand.length === 0) return;
        const next = proc.pendingCommand;
        const inputText = proc.pendingInput || "";
        proc.pendingCommand = [];
        proc.pendingInput = "";
        proc.command = next;
        proc.running = true;
        if (inputText) Qt.callLater(() => proc.write(inputText + "\n"));
    }

    function applyLaptopJson(raw) {
        try {
            const d = JSON.parse(raw.trim());
            hub.hasBattery = Boolean(d.has_battery);
            hub.batteryPercent = d.battery_percent !== undefined ? d.battery_percent : 100;
            hub.batteryStatus = d.battery_status || "Unknown";
            hub.screenBrightness = d.brightness !== undefined ? d.brightness : 100;
            hub.powerProfile = d.power_profile || "balanced";
        } catch (e) {}
    }

    Process {
        id: laptopStatusProc
        command: ["python3", Quickshell.shellPath("laptop_helper.py"), "status"]
        stdout: StdioCollector { onStreamFinished: hub.applyLaptopJson(this.text) }
    }

    Process {
        id: laptopCmdProc
        stdinEnabled: true
        property var pendingCommand: []
        property string pendingInput: ""
        stdout: StdioCollector { onStreamFinished: hub.applyLaptopJson(this.text) }
        onExited: hub.pumpProcess(laptopCmdProc)
    }

    function setBrightness(val) {
        const pct = Math.max(5, Math.min(100, Math.round(val * 100)));
        hub.screenBrightness = pct;
        hub.enqueueProcess(laptopCmdProc, ["python3", Quickshell.shellPath("laptop_helper.py"), "set-brightness", String(pct)]);
    }

    function setPowerProfile(prof) {
        hub.powerProfile = prof;
        hub.enqueueProcess(laptopCmdProc, ["python3", Quickshell.shellPath("laptop_helper.py"), "set-profile", prof]);
    }

    property bool wifiEnabled: false
    property string wifiName: "Off"
    property var wifiNetworks: []

    property bool btEnabled: false
    property string btDeviceName: "Off"
    property var btDevices: []

    function applyNetBtJson(raw) {
        try {
            const d = JSON.parse(raw.trim());
            hub.wifiEnabled = Boolean(d.wifi_on);
            hub.wifiName = d.wifi_name || "Off";
            hub.wifiNetworks = d.wifi_list || [];
            hub.btEnabled = Boolean(d.bt_on);
            hub.btDeviceName = d.bt_name || "Off";
            hub.btDevices = d.bt_list || [];
        } catch (e) {}
    }

    Process {
        id: netBtStatusProc
        command: ["python3", Quickshell.shellPath("net_bt_helper.py"), "status"]
        stdout: StdioCollector {
            onStreamFinished: hub.applyNetBtJson(this.text)
        }
    }

    Process {
        id: netBtCmdProc
        stdinEnabled: true
        property var pendingCommand: []
        property string pendingInput: ""
        stdout: StdioCollector {
            onStreamFinished: hub.applyNetBtJson(this.text)
        }
        onExited: hub.pumpProcess(netBtCmdProc)
    }

    function toggleWifi() {
        hub.enqueueProcess(netBtCmdProc, ["python3", Quickshell.shellPath("net_bt_helper.py"), "wifi-toggle"]);
    }

    property string pendingWifiSsid: ""
    property bool wifiPasswordVisible: false

    function openWifiPassword(ssid) {
        hub.pendingWifiSsid = ssid;
        hub.wifiPasswordVisible = false;
        wifiPassInput.text = "";
        hub.viewMode = "wifi-password";
        wifiPassFocusTimer.restart();
    }

    function connectWifi(ssid, password) {
        const cmd = ["python3", Quickshell.shellPath("net_bt_helper.py"), "wifi-connect", ssid];
        hub.enqueueProcess(netBtCmdProc, cmd, password && String(password).length > 0 ? String(password) : "");
        hub.pendingWifiSsid = "";
        hub.wifiPasswordVisible = false;
        wifiPassInput.text = "";
        hub.viewMode = "main";
    }

    function toggleBluetooth() {
        hub.enqueueProcess(netBtCmdProc, ["python3", Quickshell.shellPath("net_bt_helper.py"), "bt-toggle"]);
    }

    function toggleBtDevice(mac, connected) {
        hub.enqueueProcess(netBtCmdProc, ["python3", Quickshell.shellPath("net_bt_helper.py"), connected ? "bt-disconnect" : "bt-connect", mac]);
        hub.viewMode = "main";
    }
    property real audioVolume: 0.5
    property bool audioMuted: false
    property string audioSinkName: "Output"
    property var audioSinks: []

    Process {
        id: audioGetProc
        command: ["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"]
        stdout: SplitParser {
            onRead: (line) => {
                const m = line.match(/Volume:\s*([0-9.]+)/);
                if (m) hub.audioVolume = Math.max(0, Math.min(1.0, parseFloat(m[1])));
                hub.audioMuted = line.includes("[MUTED]");
            }
        }
    }

    Process {
        id: audioSinksProc
        command: ["python3", "-c", "import subprocess, re; out = subprocess.check_output(['wpctl', 'status'], text=True); m = re.search(r'Sinks:(.*?)(?:Sources:|Filters:|Streams:|$)', out, re.S); lines = m.group(1).splitlines() if m else []; res = []; [res.append({'id': int(x.group(2)), 'name': x.group(3).split('[vol:')[0].strip(), 'active': bool(x.group(1))}) for l in lines if (x := re.search(r'(\*?)\s*(\d+)\.\s+(.+)', l))]; active = next((s['name'] for s in res if s['active']), 'Output'); import json; print(json.dumps({'sinks': res, 'active': active}))"]
        stdout: SplitParser {
            onRead: (line) => {
                try {
                    const data = JSON.parse(line);
                    hub.audioSinks = data.sinks || [];
                    if (data.active) hub.audioSinkName = data.active;
                } catch (e) {}
            }
        }
    }

    Process {
        id: audioCmdProc
        property var pendingCommand: []
        property string pendingInput: ""
        onExited: {
            audioGetProc.running = true;
            audioSinksProc.running = true;
            hub.pumpProcess(audioCmdProc);
        }
    }

    function setVolume(val) {
        const clamped = Math.max(0.0, Math.min(1.0, val));
        hub.audioVolume = clamped;
        hub.enqueueProcess(audioCmdProc, ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", clamped.toFixed(2)]);
    }

    function toggleMute() {
        hub.enqueueProcess(audioCmdProc, ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]);
    }

    function selectSink(sinkId) {
        hub.enqueueProcess(audioCmdProc, ["wpctl", "set-default", String(sinkId)]);
        hub.viewMode = "main";
    }

    Timer {
        interval: 2000
        running: hub.visible
        repeat: true
        triggeredOnStart: true
        onTriggered: {
            if (!audioGetProc.running) audioGetProc.running = true;
            if (!audioSinksProc.running) audioSinksProc.running = true;
            if (!netBtStatusProc.running) netBtStatusProc.running = true;
            if (!laptopStatusProc.running) laptopStatusProc.running = true;
        }
    }
    readonly property var panelModules: hub.modulesModel ? hub.modulesModel.filter(m => m.type === "panel" && m.enabled) : []
    readonly property var pinnedPanels: panelModules.filter(m => m.pinned)
    readonly property var unpinnedPanels: panelModules.filter(m => !m.pinned)

    onVisibleChanged: if (visible) { hub.viewMode = "main"; hub.forceActiveFocus(); }
    Keys.onEscapePressed: {
        if (hub.viewMode === "wifi-password") {
            hub.pendingWifiSsid = "";
            hub.wifiPasswordVisible = false;
            wifiPassInput.text = "";
            hub.viewMode = "wifi";
        } else if (hub.viewMode !== "main") {
            hub.viewMode = "main";
        } else {
            hub.closeRequested();
        }
    }

    RowLayout {
        visible: hub.viewMode !== "main"
        Layout.fillWidth: true
        spacing: 8
        Rectangle {
            visible: true
            implicitWidth: 26; implicitHeight: 26; radius: 13
            color: backMouse.containsMouse ? (hub.theme.surface_container_high || "#252834") : (hub.theme.surface_container || "#1b1d24")
            Text { anchors.centerIn: parent; text: "←"; color: hub.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 12 }
            MouseArea {
                id: backMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    if (hub.viewMode === "wifi-password") {
                        hub.pendingWifiSsid = "";
                        hub.wifiPasswordVisible = false;
                        wifiPassInput.text = "";
                        hub.viewMode = "wifi";
                    } else {
                        hub.viewMode = "main";
                    }
                }
            }
        }
        Text {
            Layout.fillWidth: true
            text: hub.viewMode === "settings" ? "Module Settings" : (hub.viewMode === "all" ? "All Modules" : (hub.viewMode === "audio" ? "Audio Output" : (hub.viewMode === "wifi" ? "Wi-Fi Networks" : (hub.viewMode === "wifi-password" ? "Wi-Fi Password" : (hub.viewMode === "bluetooth" ? "Bluetooth Devices" : "")))))
            color: hub.theme.muted || "#94a3b8"; font.family: "Monocraft"; font.pixelSize: 10; font.bold: true
        }
    }

    ColumnLayout {
        visible: hub.viewMode === "main"
        Layout.fillWidth: true; Layout.fillHeight: true; spacing: 10

        RowLayout {
            Layout.fillWidth: true; spacing: 8
            Rectangle {
                Layout.fillWidth: true; implicitHeight: 62; radius: 16
                color: wifiTileMouse.containsMouse ? (hub.theme.surface_container_high || "#252834") : (hub.theme.surface_container || "#1b1d24")
                RowLayout {
                    anchors.fill: parent; anchors.margins: 10; spacing: 10
                    Rectangle {
                        implicitWidth: 34; implicitHeight: 34; radius: 17; z: 2
                        color: hub.wifiEnabled ? (hub.theme.primary || "#7aa2f7") : (hub.theme.surface_container_high || "#252834")
                        Text { anchors.centerIn: parent; text: "◈"; font.family: "Monocraft"; font.bold: true; color: hub.wifiEnabled ? (hub.theme.on_primary || "#11131a") : (hub.theme.muted || "#94a3b8"); font.pixelSize: 15 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hub.toggleWifi() }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 1
                        Text { text: "Wi-Fi"; color: hub.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 11; font.bold: true }
                        Text { Layout.fillWidth: true; text: hub.wifiName + " ›"; color: hub.theme.muted || "#94a3b8"; font.family: "Monocraft"; font.pixelSize: 9; elide: Text.ElideRight }
                    }
                }
                MouseArea { id: wifiTileMouse; anchors.fill: parent; anchors.leftMargin: 46; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: hub.viewMode = "wifi" }
            }
            Rectangle {
                Layout.fillWidth: true; implicitHeight: 62; radius: 16
                color: btTileMouse.containsMouse ? (hub.theme.surface_container_high || "#252834") : (hub.theme.surface_container || "#1b1d24")
                RowLayout {
                    anchors.fill: parent; anchors.margins: 10; spacing: 10
                    Rectangle {
                        implicitWidth: 34; implicitHeight: 34; radius: 17; z: 2
                        color: hub.btEnabled ? (hub.theme.primary || "#7aa2f7") : (hub.theme.surface_container_high || "#252834")
                        Text { anchors.centerIn: parent; text: "ᛒ"; font.family: "Monocraft"; font.bold: true; color: hub.btEnabled ? (hub.theme.on_primary || "#11131a") : (hub.theme.muted || "#94a3b8"); font.pixelSize: 15 }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hub.toggleBluetooth() }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 1
                        Text { text: "Bluetooth"; color: hub.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 11; font.bold: true }
                        Text { Layout.fillWidth: true; text: hub.btDeviceName + " ›"; color: hub.theme.muted || "#94a3b8"; font.family: "Monocraft"; font.pixelSize: 9; elide: Text.ElideRight }
                    }
                }
                MouseArea { id: btTileMouse; anchors.fill: parent; anchors.leftMargin: 46; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: hub.viewMode = "bluetooth" }
            }
        }
        Rectangle {
            Layout.fillWidth: true; implicitHeight: 68; radius: 16; color: hub.theme.surface_container || "#1b1d24"
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 10; spacing: 6
                RowLayout {
                    Layout.fillWidth: true; spacing: 6
                    Text {
                        text: hub.audioMuted ? "Muted" : ("Audio · " + Math.round(hub.audioVolume * 100) + "%")
                        color: hub.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 11; font.bold: true
                    }
                    Item { Layout.fillWidth: true }
                    Rectangle {
                        implicitHeight: 20; implicitWidth: outLbl.implicitWidth + 14; radius: 10
                        color: outMouse.containsMouse ? (hub.theme.surface_container_high || "#252834") : "transparent"
                        Text {
                            id: outLbl; anchors.centerIn: parent
                            width: Math.min(180, implicitWidth)
                            text: hub.audioSinkName + " ›"
                            color: hub.theme.muted || "#94a3b8"; font.family: "Monocraft"; font.pixelSize: 9; elide: Text.ElideRight
                        }
                        MouseArea { id: outMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: hub.viewMode = "audio" }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    Rectangle {
                        implicitWidth: 24; implicitHeight: 24; radius: 12
                        color: hub.audioMuted ? (hub.theme.error || "#f7768e") : (hub.theme.primary || "#7aa2f7")
                        Text {
                            anchors.centerIn: parent
                            text: hub.audioMuted ? "✕" : "♪"
                            font.family: "Monocraft"; font.bold: true
                            color: hub.theme.on_primary || "#11131a"; font.pixelSize: 11
                        }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hub.toggleMute() }
                    }
                    Rectangle {
                        id: volTrack
                        Layout.fillWidth: true; implicitHeight: 22; radius: 11
                        color: hub.theme.surface_container_high || "#252834"
                        clip: true
                        Rectangle {
                            width: Math.max(12, parent.width * (hub.audioMuted ? 0 : hub.audioVolume))
                            height: parent.height; radius: 11
                            color: hub.audioMuted ? (hub.theme.muted || "#64748b") : (hub.theme.primary || "#7aa2f7")
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onPressed: (mouse) => hub.setVolume(mouse.x / width)
                            onPositionChanged: (mouse) => { if (pressed) hub.setVolume(mouse.x / width); }
                        }
                    }
                }
            }
        }

        Rectangle {
            visible: hub.hasBattery
            Layout.fillWidth: true; implicitHeight: 64; radius: 16; color: hub.theme.surface_container || "#1b1d24"
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 10; spacing: 6
                RowLayout {
                    Layout.fillWidth: true; spacing: 6
                    Text {
                        text: "Brightness · " + hub.screenBrightness + "%"
                        color: hub.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 11; font.bold: true
                    }
                    Item { Layout.fillWidth: true }
                    Text {
                        text: (hub.batteryStatus === "Charging" ? "⚡ " : "🔋 ") + hub.batteryPercent + "%"
                        color: (hub.batteryPercent <= 20 && hub.batteryStatus !== "Charging") ? (hub.theme.error || "#f7768e") : (hub.theme.primary || "#7aa2f7")
                        font.family: "Monocraft"; font.pixelSize: 10; font.bold: true
                    }
                }
                RowLayout {
                    Layout.fillWidth: true; spacing: 8
                    Rectangle {
                        id: brightTrack
                        Layout.fillWidth: true; implicitHeight: 22; radius: 11
                        color: hub.theme.surface_container_high || "#252834"
                        clip: true
                        Rectangle {
                            width: Math.max(12, parent.width * (hub.screenBrightness / 100.0))
                            height: parent.height; radius: 11
                            color: hub.theme.primary || "#7aa2f7"
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onPressed: (mouse) => hub.setBrightness(mouse.x / width)
                            onPositionChanged: (mouse) => { if (pressed) hub.setBrightness(mouse.x / width); }
                        }
                    }
                    RowLayout {
                        spacing: 4
                        Repeater {
                            model: [
                                { id: "power-saver", label: "Eco" },
                                { id: "balanced", label: "Bal" },
                                { id: "performance", label: "Max" }
                            ]
                            delegate: Rectangle {
                                required property var modelData
                                width: 34; height: 22; radius: 8
                                color: hub.powerProfile === modelData.id ? (hub.theme.primary || "#7aa2f7") : (hub.theme.surface_container_high || "#252834")
                                Text {
                                    anchors.centerIn: parent
                                    text: modelData.label
                                    color: hub.powerProfile === modelData.id ? (hub.theme.on_primary || "#11131a") : (hub.theme.muted || "#94a3b8")
                                    font.family: "Monocraft"; font.pixelSize: 8; font.bold: true
                                }
                                MouseArea {
                                    anchors.fill: parent
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: hub.setPowerProfile(modelData.id)
                                }
                            }
                        }
                    }
                }
            }
        }


        Item { Layout.fillHeight: true }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            Repeater {
                model: hub.pinnedPanels
                delegate: Rectangle {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: 34
                    radius: 17
                    color: pinItemMouse.containsMouse ? (hub.theme.surface_container_high || "#252834") : (hub.theme.surface_container || "#1b1d24")

                    RowLayout {
                        anchors.centerIn: parent
                        spacing: 6
                        Text {
                            text: modelData.name
                            color: hub.theme.foreground || "#e6e8ef"
                            font.family: "Monocraft"
                            font.pixelSize: 10
                            font.bold: true
                            elide: Text.ElideRight
                        }
                    }

                    MouseArea {
                        id: pinItemMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: hub.openModuleRequested(modelData.id)
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                radius: 17
                color: allBtnMouse.containsMouse ? (hub.theme.primary || "#7aa2f7") : (hub.theme.surface_container_high || "#252834")

                RowLayout {
                    anchors.centerIn: parent
                    spacing: 6
                    Text {
                        text: "⊞"
                        color: allBtnMouse.containsMouse ? (hub.theme.on_primary || "#11131a") : (hub.theme.foreground || "#e6e8ef")
                        font.family: "Monocraft"
                        font.pixelSize: 10
                    }
                    Text {
                        text: "All"
                        color: allBtnMouse.containsMouse ? (hub.theme.on_primary || "#11131a") : (hub.theme.foreground || "#e6e8ef")
                        font.family: "Monocraft"
                        font.pixelSize: 10
                        font.bold: true
                    }
                }

                MouseArea {
                    id: allBtnMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: hub.viewMode = "all"
                }
            }
        }
    }
    GridView {
        visible: hub.viewMode === "all"
        Layout.fillWidth: true; Layout.fillHeight: true; clip: true
        cellWidth: width / 2; cellHeight: 52
        model: hub.unpinnedPanels.length > 0 ? hub.unpinnedPanels : hub.panelModules
        delegate: Item {
            required property var modelData
            width: GridView.view.cellWidth; height: GridView.view.cellHeight
            Rectangle {
                anchors.fill: parent; anchors.margins: 4; radius: 14
                color: allCardMouse.containsMouse ? (hub.theme.surface_container_high || "#252834") : (hub.theme.surface_container || "#1b1d24")
                Text { anchors.centerIn: parent; width: parent.width - 16; horizontalAlignment: Text.AlignHCenter; text: modelData.name; color: hub.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 11; elide: Text.ElideRight }
                MouseArea { id: allCardMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: hub.openModuleRequested(modelData.id) }
            }
        }
    }

    ListView {
        visible: hub.viewMode === "settings"
        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
        model: hub.modulesModel
        delegate: Rectangle {
            required property var modelData
            width: ListView.view.width; height: 46; radius: 12
            color: hub.theme.surface_container || "#1b1d24"
            opacity: modelData.enabled ? 1.0 : 0.55
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 10; spacing: 8
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 1
                    Text { text: modelData.name; color: hub.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 11; font.bold: true }
                    Text { Layout.fillWidth: true; text: modelData.desc; color: hub.theme.muted || "#94a3b8"; font.family: "Monocraft"; font.pixelSize: 9; elide: Text.ElideRight }
                }
                Rectangle {
                    visible: modelData.type === "panel"
                    implicitWidth: 26; implicitHeight: 24; radius: 8
                    color: modelData.pinned ? (hub.theme.primary || "#7aa2f7") : "transparent"
                    Text { anchors.centerIn: parent; text: modelData.pinned ? "★" : "☆"; color: modelData.pinned ? (hub.theme.on_primary || "#11131a") : (hub.theme.muted || "#94a3b8"); font.pixelSize: 12 }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hub.togglePinRequested(modelData.id) }
                }
                Rectangle {
                    implicitWidth: 38; implicitHeight: 20; radius: 10
                    color: modelData.enabled ? (hub.theme.primary || "#7aa2f7") : (hub.theme.surface_container_high || "#252834")
                    Rectangle { width: 14; height: 14; radius: 7; y: 3; x: modelData.enabled ? 21 : 3; color: modelData.enabled ? (hub.theme.on_primary || "#11131a") : (hub.theme.foreground || "#e6e8ef"); Behavior on x { NumberAnimation { duration: 140 } } }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hub.toggleModuleEnabled(modelData.id) }
                }
            }
        }
    }

    ListView {
        visible: hub.viewMode === "audio"
        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
        model: hub.audioSinks
        delegate: Rectangle {
            required property var modelData
            width: ListView.view.width; height: 42; radius: 12
            color: modelData.active ? (hub.theme.surface_container_high || "#252834") : (hub.theme.surface_container || "#1b1d24")
            border.color: modelData.active ? (hub.theme.primary || "#7aa2f7") : "transparent"
            border.width: modelData.active ? 1.5 : 0
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 8
                Rectangle { implicitWidth: 8; implicitHeight: 8; radius: 4; color: modelData.active ? (hub.theme.primary || "#7aa2f7") : (hub.theme.muted || "#64748b") }
                Text { Layout.fillWidth: true; text: modelData.name; color: hub.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 11; elide: Text.ElideRight }
            }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hub.selectSink(modelData.id) }
        }
    }

    ListView {
        visible: hub.viewMode === "wifi"
        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
        model: hub.wifiNetworks
        delegate: Rectangle {
            id: wifiRow
            required property var modelData
            width: ListView.view.width; height: 42; radius: 12
            color: wifiRow.modelData.active ? (hub.theme.surface_container_high || "#252834") : (hub.theme.surface_container || "#1b1d24")
            border.color: wifiRow.modelData.active ? (hub.theme.primary || "#7aa2f7") : "transparent"
            border.width: wifiRow.modelData.active ? 1.5 : 0
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 8
                Text { Layout.fillWidth: true; text: wifiRow.modelData.ssid; color: hub.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 11; elide: Text.ElideRight }
                Text { visible: Boolean(wifiRow.modelData.secure && !wifiRow.modelData.known); text: "locked"; color: hub.theme.muted || "#94a3b8"; font.family: "Monocraft"; font.pixelSize: 8 }
                Text { text: wifiRow.modelData.signal + "%"; color: hub.theme.muted || "#94a3b8"; font.family: "Monocraft"; font.pixelSize: 9 }
            }
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: {
                    if (wifiRow.modelData.secure && !wifiRow.modelData.known) {
                        hub.openWifiPassword(wifiRow.modelData.ssid);
                    } else {
                        hub.connectWifi(wifiRow.modelData.ssid, "");
                    }
                }
            }
        }
    }

    Timer {
        id: wifiPassFocusTimer
        interval: 20
        repeat: false
        onTriggered: {
            if (hub.viewMode === "wifi-password") {
                wifiPassInput.forceActiveFocus();
            }
        }
    }

    ColumnLayout {
        visible: hub.viewMode === "wifi-password"
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 10

        Text {
            Layout.fillWidth: true
            text: "Password for " + hub.pendingWifiSsid
            color: hub.theme.foreground || "#e6e8ef"
            font.family: "Monocraft"
            font.pixelSize: 11
            font.bold: true
            elide: Text.ElideRight
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 40
                radius: 10
                color: hub.theme.surface_container_high || "#252834"
                border.color: wifiPassInput.activeFocus ? (hub.theme.primary || "#7aa2f7") : (hub.theme.outline || "#475569")
                border.width: 1

                TextInput {
                    id: wifiPassInput
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 12
                    verticalAlignment: TextInput.AlignVCenter
                    color: hub.theme.foreground || "#e6e8ef"
                    font.family: "Monocraft"
                    font.pixelSize: 12
                    echoMode: hub.wifiPasswordVisible ? TextInput.Normal : TextInput.Password
                    clip: true
                    Keys.onReturnPressed: {
                        if (wifiPassInput.text.length > 0) {
                            hub.connectWifi(hub.pendingWifiSsid, wifiPassInput.text);
                        }
                    }
                    Keys.onEnterPressed: {
                        if (wifiPassInput.text.length > 0) {
                            hub.connectWifi(hub.pendingWifiSsid, wifiPassInput.text);
                        }
                    }
                    Keys.onEscapePressed: {
                        hub.pendingWifiSsid = "";
                        hub.wifiPasswordVisible = false;
                        wifiPassInput.text = "";
                        hub.viewMode = "wifi";
                    }
                }
            }

            Rectangle {
                implicitWidth: 56
                implicitHeight: 40
                radius: 10
                color: hub.theme.surface_container || "#1b1d24"
                border.color: hub.theme.outline || "#475569"
                border.width: 1
                Text {
                    anchors.centerIn: parent
                    text: hub.wifiPasswordVisible ? "Hide" : "Show"
                    color: hub.theme.muted || "#94a3b8"
                    font.family: "Monocraft"
                    font.pixelSize: 10
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        hub.wifiPasswordVisible = !hub.wifiPasswordVisible;
                        wifiPassInput.forceActiveFocus();
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 36
                radius: 10
                color: cancelPassMouse.containsMouse ? (hub.theme.surface_container_high || "#252834") : (hub.theme.surface_container || "#1b1d24")
                Text {
                    anchors.centerIn: parent
                    text: "Cancel"
                    color: hub.theme.foreground || "#e6e8ef"
                    font.family: "Monocraft"
                    font.pixelSize: 10
                }
                MouseArea {
                    id: cancelPassMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        hub.pendingWifiSsid = "";
                        hub.wifiPasswordVisible = false;
                        wifiPassInput.text = "";
                        hub.viewMode = "wifi";
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 36
                radius: 10
                opacity: wifiPassInput.text.length > 0 ? 1.0 : 0.5
                color: hub.theme.primary || "#7aa2f7"
                Text {
                    anchors.centerIn: parent
                    text: "Connect"
                    color: hub.theme.on_primary || "#11131a"
                    font.family: "Monocraft"
                    font.pixelSize: 10
                    font.bold: true
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: wifiPassInput.text.length > 0
                    cursorShape: Qt.PointingHandCursor
                    onClicked: hub.connectWifi(hub.pendingWifiSsid, wifiPassInput.text)
                }
            }
        }

        Item { Layout.fillHeight: true }
    }

    ListView {
        visible: hub.viewMode === "bluetooth"
        Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 6
        model: hub.btDevices
        delegate: Rectangle {
            required property var modelData
            width: ListView.view.width; height: 42; radius: 12
            color: modelData.connected ? (hub.theme.surface_container_high || "#252834") : (hub.theme.surface_container || "#1b1d24")
            border.color: modelData.connected ? (hub.theme.primary || "#7aa2f7") : "transparent"
            border.width: modelData.connected ? 1.5 : 0
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 8
                Text { Layout.fillWidth: true; text: modelData.name; color: hub.theme.foreground || "#e6e8ef"; font.family: "Monocraft"; font.pixelSize: 11; elide: Text.ElideRight }
                Text { text: modelData.connected ? "● Connected" : "Connect"; color: modelData.connected ? (hub.theme.primary || "#7aa2f7") : (hub.theme.muted || "#94a3b8"); font.family: "Monocraft"; font.pixelSize: 9 }
            }
            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hub.toggleBtDevice(modelData.mac, modelData.connected) }
        }
    }
}
