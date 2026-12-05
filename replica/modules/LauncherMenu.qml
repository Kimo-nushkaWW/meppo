import Quickshell
import Quickshell.Widgets
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: launcher
    spacing: 12

    signal closeRequested()

    Component.onCompleted: {
        searchInput.text = "";
        updateFilter();
        searchInput.forceActiveFocus();
    }

    onVisibleChanged: {
        if (visible) {
            searchInput.text = "";
            updateFilter();
            searchInput.forceActiveFocus();
        }
    }

    property var filteredApps: []

    function updateFilter(): void {
        const query = searchInput.text.toLowerCase().trim();
        const allApps = DesktopEntries.applications.values;

        if (query === "") {
            filteredApps = allApps;
        } else {
            filteredApps = allApps.filter(app =>
                app.name.toLowerCase().includes(query) ||
                (app.genericName && app.genericName.toLowerCase().includes(query))
            );
        }
        appList.currentIndex = 0;
    }

    function launchCurrent(): void {
        if (appList.count > 0 && appList.currentIndex >= 0) {
            const app = filteredApps[appList.currentIndex];
            if (app) {
                app.execute();
                launcher.closeRequested();
            }
        }
    }

    Text {
        text: "REPLICA // LAUNCHER"
        color: '#78689d'
        font.family: "Monocraft"
        Layout.alignment: Qt.AlignHCenter
        font.pixelSize: 13
        font.bold: true
    }

    Rectangle {
        Layout.fillWidth: true
        height: 40
        radius: 10
        color: "#1e2230"
        border.color: '#78689d'
        border.width: 1

        TextInput {
            id: searchInput
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            color: "#78689d"
            font.family: "Monocraft"
            font.pixelSize: 14
            clip: true

            onTextChanged: launcher.updateFilter()

            Keys.onEscapePressed: launcher.closeRequested()
            Keys.onReturnPressed: launcher.launchCurrent()
            Keys.onEnterPressed: launcher.launchCurrent()
            Keys.onDownPressed: {
                if (appList.currentIndex < appList.count - 1)
                    appList.currentIndex++;
            }
            Keys.onUpPressed: {
                if (appList.currentIndex > 0)
                    appList.currentIndex--;
            }
        }
    }

    ListView {
        id:appList
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        spacing: 4

        model: launcher.filteredApps

        delegate: Rectangle {
            width: appList.width
            height: 42
            radius: 8

            readonly property bool isSelected: ListView.isCurrentItem
            color: isSelected ? "#2a263d" : "transparent"
            border.color: isSelected ? "#78689d" : "transparent"
            border.width: 1

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 10
                anchors.rightMargin: 10
                spacing: 10

                IconImage {
                    Layout.preferredWidth: 24
                    Layout.preferredHeight: 24
                    source: Quickshell.iconPath(modelData.icon, true)
                    visible: modelData.icon !== ""
                }

                Text {
                    Layout.fillWidth: true
                    text: modelData.name
                    color: isSelected ? "#ffffff" : "#cbd5e1"
                    font.family: "Monocraft"
                    font.pixelSize: 13
                    elide: Text.ElideRight
                }
            }

            MouseArea {
                anchors.fill : parent
                hoverEnabled: true
                onEntered: appList.currentIndex = index
                onClicked: {
                    modelData.execute();
                    launcher.closeRequested();
                }
            }
        }
    }   
}