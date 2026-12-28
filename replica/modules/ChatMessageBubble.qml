import QtQuick
import QtQuick.Layouts

Item {
    id: root
    property var theme: ({})
    property string role: "assistant"
    property string messageText: ""
    property string kind: "reply"
    property string timestamp: ""
    property var attachments: []
    readonly property bool isDiff: ["diff", "propose_config", "propose_qml"].includes(root.kind) || /(^|\n)(diff --git |\+\+\+ |--- |@@ )/.test(root.messageText) || new RegExp(String.fromCharCode(96).repeat(3) + "(?:diff|patch)", "i").test(root.messageText)
    readonly property bool isCode: root.kind === "code" || new RegExp(String.fromCharCode(96).repeat(3) + "(?!diff|patch)", "i").test(root.messageText)
    readonly property bool boxed: root.role === "user" || root.role === "error" || root.isDiff || root.isCode
    property bool hovered: false

    signal quoteRequested(string text)
    signal copyRequested(string text)
    signal retryRequested(string text)
    signal editRequested(string text)
    signal applyRequested()
    signal rejectRequested()

    width: parent ? parent.width : 0
    implicitHeight: bodyColumn.implicitHeight + (root.boxed ? 18 : 8)

    function localTime(value) {
        const date = new Date(value)
        if (isNaN(date.getTime())) return ""
        return ("0" + date.getHours()).slice(-2) + ":" + ("0" + date.getMinutes()).slice(-2)
    }

    Rectangle {
        id: card
        width: root.role === "user" ? Math.min(root.width * 0.82, 640) : root.width
        anchors.left: root.role === "user" ? undefined : parent.left
        anchors.right: root.role === "user" ? parent.right : undefined
        radius: 9
        color: root.boxed ? (root.role === "error" ? root.theme.surface_container_high : root.theme.surface_container) : "transparent"
        border.width: root.isDiff ? 1 : 0
        border.color: root.theme.outline
        implicitHeight: bodyColumn.implicitHeight + (root.boxed ? 18 : 8)

        Column {
            id: bodyColumn
            x: root.boxed ? 10 : 0
            y: root.boxed ? 9 : 2
            width: parent.width - (root.boxed ? 20 : 0)
            spacing: 6

            RowLayout {
                width: parent.width
                spacing: 6
                Rectangle { implicitWidth: 6; implicitHeight: 6; radius: 3; color: root.role === "user" ? root.theme.primary : (root.role === "error" ? root.theme.error : root.theme.tertiary) }
                Text { text: root.role === "user" ? "You" : (root.role === "error" ? "Error" : "Replica"); color: root.theme.muted; font.pixelSize: 8; font.bold: true }
                Item { Layout.fillWidth: true }
                Text { text: root.localTime(root.timestamp); color: root.theme.muted; font.pixelSize: 8; font.family: "monospace" }
            }

            Row {
                spacing: 5
                Repeater {
                    model: root.attachments || []
                    delegate: Rectangle {
                        width: 132
                        height: 32
                        radius: 5
                        color: root.theme.surface
                        border.width: 1
                        border.color: root.theme.outline
                        Image { width: 25; height: 25; anchors.left: parent.left; anchors.leftMargin: 3; anchors.verticalCenter: parent.verticalCenter; source: modelData.preview || modelData.path || ""; fillMode: Image.PreserveAspectFit; asynchronous: true }
                        Text { anchors.left: parent.left; anchors.leftMargin: 34; anchors.right: parent.right; anchors.rightMargin: 5; anchors.verticalCenter: parent.verticalCenter; text: modelData.name || "attachment"; color: root.theme.foreground; font.pixelSize: 8; elide: Text.ElideMiddle }
                    }
                }
            }

            ChatDiffCard { visible: root.isDiff; width: parent.width; file: ""; diff: root.messageText; theme: root.theme; onCopyRequested: root.copyRequested(root.messageText); onApplyRequested: root.applyRequested(); onRejectRequested: root.rejectRequested() }
            ChatCodeCard { visible: root.isCode && !root.isDiff; width: parent.width; source: root.messageText; theme: root.theme; onCopyRequested: root.copyRequested(root.messageText) }
            ChatMarkdown { visible: !root.isDiff && !root.isCode; width: parent.width; source: root.messageText; theme: root.theme; onCopyRequested: root.copyRequested(root.messageText) }

            Row {
                property real actionOpacity: root.hovered ? 1 : 0
                visible: true
                opacity: actionOpacity
                height: implicitHeight * actionOpacity
                clip: true
                spacing: 11
                Behavior on opacity { NumberAnimation { duration: 110; easing.type: Easing.OutCubic } }
                Behavior on height { NumberAnimation { duration: 110; easing.type: Easing.OutCubic } }
                Text { text: "Copy"; color: root.theme.primary; font.pixelSize: 8; MouseArea { anchors.fill: parent; onClicked: root.copyRequested(root.messageText) } }
                Text { visible: root.role !== "user"; text: "Quote"; color: root.theme.primary; font.pixelSize: 8; MouseArea { anchors.fill: parent; onClicked: root.quoteRequested(root.messageText) } }
                Text { text: "Edit"; color: root.theme.primary; font.pixelSize: 8; MouseArea { anchors.fill: parent; onClicked: root.editRequested(root.messageText) } }
                Text { visible: root.role === "user"; text: "Retry"; color: root.theme.primary; font.pixelSize: 8; MouseArea { anchors.fill: parent; onClicked: root.retryRequested(root.messageText) } }
            }
        }
    }

    HoverHandler { onHoveredChanged: root.hovered = hovered }
}
