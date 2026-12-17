import QtQuick
import QtQuick.Layouts

Rectangle {
    property var theme: ({})
    id: toast

    required property var notification
    required property bool isShowing
    required property int updateTrigger
    required property real anchorX
    required property real anchorY
    required property real anchorWidth
    required property real anchorHeight
    required property real screenWidth
    required property real screenHeight

    signal clicked()

    readonly property real maxToastWidth: Math.min(360, Math.max(80, screenWidth - 32))
    readonly property real contentMaxW: maxToastWidth - 20

    // Фиксируем надёжную ширину и высоту по контенту
    width: Math.min(maxToastWidth, Math.max(160, Math.max(appText.implicitWidth, summaryText.implicitWidth, bodyText.implicitWidth) + 24))
    height: Math.max(48, toastCol.implicitHeight + 20)

    // Приоритет СВЕРХУ, если не помещается — СНИЗУ
    readonly property bool fitsAbove: (anchorY - height - 12) >= 12
    y: fitsAbove
        ? (anchorY - height - 12)
        : Math.min(screenHeight - height - 12, anchorY + anchorHeight + 12)

    x: Math.max(0, Math.min(screenWidth - width - 16, Math.max(16, anchorX + (anchorWidth - width) / 2)))

    Behavior on x { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
    Behavior on y { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    Behavior on width { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    Behavior on height { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

    radius: 12
    color: (theme.surface || "#11131a")
    border.color: (theme.primary || "#78689d")
    border.width: 1.5

    opacity: isShowing ? 1.0 : 0.0
    scale: isShowing ? 1.0 : 0.85
    visible: opacity > 0.01

    Behavior on opacity { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    Behavior on scale { NumberAnimation { duration: 260; easing.type: Easing.OutBack; easing.overshoot: 1.1 } }

    onUpdateTriggerChanged: {
        if (isShowing) {
            pulseAnim.restart();
        }
    }

    SequentialAnimation {
        id: pulseAnim
        NumberAnimation { target: toast; property: "scale"; to: 1.06; duration: 110; easing.type: Easing.OutQuad }
        NumberAnimation { target: toast; property: "scale"; to: 1.0; duration: 180; easing.type: Easing.OutBack }
    }

    ColumnLayout {
        id: toastCol
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.margins: 10
        spacing: 4

        Text {
            id: appText
            text: toast.notification ? (toast.notification.appName || "Уведомление") : ""
            color: (theme.primary || "#78689d")
            font.family: "Monocraft"
            font.pixelSize: 10
            font.bold: true
            elide: Text.ElideRight
            Layout.maximumWidth: toast.contentMaxW
        }

        Text {
            id: summaryText
            text: toast.notification ? toast.notification.summary : ""
            color: (theme.foreground || "#ffffff")
            font.family: "Monocraft"
            font.pixelSize: 12
            font.bold: true
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
            Layout.maximumWidth: toast.contentMaxW
        }

        Text {
            id: bodyText
            text: toast.notification ? toast.notification.body : ""
            color: (theme.muted || "#cbd5e1")
            font.family: "Monocraft"
            font.pixelSize: 11
            wrapMode: Text.Wrap
            textFormat: Text.PlainText
            maximumLineCount: 5
            elide: Text.ElideRight
            visible: text !== ""
            Layout.maximumWidth: toast.contentMaxW
        }
    }

    MouseArea {
        anchors.fill: parent
        enabled: toast.isShowing
        onClicked: toast.clicked()
    }
}
