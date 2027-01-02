pragma ComponentBehavior: Bound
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
    property var activity: []
    property bool activityExpanded: false
    property bool diffExpanded: false
    readonly property bool isDiff: ["diff", "propose_config", "propose_qml"].includes(root.kind) || /(^|\n)(diff --git |\+\+\+ |--- |@@ )/.test(root.messageText) || /(^|\n)\[[^\]]+\]\n[+-]/.test(root.messageText) || /(^|\n)\+[^\n]*\n(?:[^\n]*\n)?-/.test(root.messageText) || /(^|\n)-[^\n]*\n(?:[^\n]*\n)?\+/.test(root.messageText) || new RegExp(String.fromCharCode(96).repeat(3) + "(?:diff|patch)", "i").test(root.messageText)
    readonly property bool isCode: root.kind === "code" || new RegExp(String.fromCharCode(96).repeat(3) + "(?!diff|patch)", "i").test(root.messageText)
    readonly property bool boxed: root.role === "user" || root.role === "error" || root.isDiff || root.isCode
    property bool hovered: false

    signal quoteRequested(string text)
    signal copyRequested(string text)
    signal retryRequested(string text)
    signal editRequested(string text)
    signal applyRequested()
    signal rejectRequested()
    signal cancelRequested()
    signal activityToggleRequested()
    signal diffToggleRequested()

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
                Text { text: root.role === "user" ? "You" : (root.role === "error" ? "Error" : "Replica"); color: root.theme.muted; font.pixelSize: 10; font.bold: true }
                Item { Layout.fillWidth: true }
                Text { text: root.localTime(root.timestamp); color: root.theme.muted; font.pixelSize: 10; font.family: "monospace" }
            }

            Row {
                spacing: 5
                Repeater {
                    model: root.attachments || []
                    delegate: Rectangle {
                        id: attachmentDelegate
                        required property var modelData
                        width: 180
                        height: 122
                        radius: 5
                        color: root.theme.surface
                        border.width: 1
                        border.color: root.theme.outline
                        Image { anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: label.top; anchors.margins: 4; source: attachmentDelegate.modelData.preview || attachmentDelegate.modelData.path || ""; fillMode: Image.PreserveAspectFit; asynchronous: true }
                        Text { id: label; anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 5; text: attachmentDelegate.modelData.name || "attachment"; color: root.theme.foreground; font.pixelSize: 10; elide: Text.ElideMiddle }
                    }
                }
            }

            ChatTimeline {
                visible: root.role !== "user" && root.activity && (root.activity.count > 0 || root.activity.length > 0)
                width: parent.width
                theme: root.theme
                entries: root.activity
                expanded: root.activityExpanded
                running: root.kind === "thinking"
                topSpacing: 2
                bottomSpacing: 4
                onHintRequested: root.retryRequested(root.messageText)
                onCancelRequested: root.cancelRequested()
                onToggleRequested: root.activityToggleRequested()
            }

            ChatDiffCard { 
                visible: root.isDiff; 
                width: parent.width; 
                file: ""; 
                diff: root.messageText; 
                theme: root.theme; 
                expanded: root.diffExpanded;
                onToggleRequested: root.diffToggleRequested()
                onCopyRequested: root.copyRequested(root.messageText); 
                onApplyRequested: root.applyRequested(); 
                onRejectRequested: root.rejectRequested() 
            }
            ChatCodeCard { visible: root.isCode && !root.isDiff; width: parent.width; source: root.messageText; theme: root.theme; onCopyRequested: root.copyRequested(root.messageText) }
            ChatMarkdown { visible: !root.isDiff && !root.isCode; width: parent.width; source: root.messageText; theme: root.theme; onCopyRequested: root.copyRequested(root.messageText) }

            Row {
                visible: root.messageText.trim().length > 0
                readonly property real actionLineHeight: 14
                opacity: root.hovered ? 1 : 0
                height: actionLineHeight
                spacing: 11
                Behavior on opacity { NumberAnimation { duration: 110; easing.type: Easing.OutCubic } }
                Text { text: "Copy"; color: root.theme.primary; font.pixelSize: 10; MouseArea { anchors.fill: parent; onClicked: root.copyRequested(root.messageText) } }
                Text { visible: root.role !== "user"; text: "Quote"; color: root.theme.primary; font.pixelSize: 10; MouseArea { anchors.fill: parent; onClicked: root.quoteRequested(root.messageText) } }
                Text { text: "Edit"; color: root.theme.primary; font.pixelSize: 10; MouseArea { anchors.fill: parent; onClicked: root.editRequested(root.messageText) } }
                Text { visible: root.role === "user"; text: "Retry"; color: root.theme.primary; font.pixelSize: 10; MouseArea { anchors.fill: parent; onClicked: root.retryRequested(root.messageText) } }
            }
        }
    }

    HoverHandler { onHoveredChanged: root.hovered = hovered }
}
