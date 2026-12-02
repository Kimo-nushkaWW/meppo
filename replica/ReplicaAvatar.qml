import QtQuick

Item {
    id: avatar
    property string mode: "idle"

    transform: Translate {
        id: floatTransform
        y: 0

        SequentialAnimation on y {
            // Парит, пока не открыто меню; при захвате мышью или в меню плавно останавливается
            running: avatar.mode !== "launcher"
            loops: Animation.Infinite

            NumberAnimation {
                to: -7
                duration: 1800
                easing.type: Easing.InOutSine
            }
            NumberAnimation {
                to: 7
                duration: 1800
                easing.type: Easing.InOutSine
            }
        }
    }

    SequentialAnimation on rotation {
        running: avatar.mode !== "launcher"
        loops: Animation.Infinite

        NumberAnimation {
            to: 5
            duration: 2400
            easing.type: Easing.InOutSine
        }
        NumberAnimation {
            to: -5
            duration: 2400
            easing.type: Easing.InOutSine
        }
    }

    // 1. Ушки и нижние плавники (рисуются позади тела)
    Canvas {
        id: earsCanvas
        anchors.fill: parent
        z: -1

        property real earSpread: avatar.mode === "listening" ? 0.04 : 0.0
        Behavior on earSpread { NumberAnimation { duration: 250; easing.type: Easing.OutBack } }
        onEarSpreadChanged: requestPaint()

        onPaint: {
            var ctx = getContext("2d");
            ctx.clearRect(0, 0, width, height);

            ctx.fillStyle = "#0e1017";
            ctx.strokeStyle = "#78689d";
            ctx.lineWidth = 2;
            ctx.lineJoin = "round";

            const s = earSpread;

            // Левое верхнее ушко
            ctx.beginPath();
            ctx.moveTo(width * 0.28, height * 0.44);
            ctx.quadraticCurveTo(width * (0.12 - s), height * 0.16, width * (0.06 - s), height * 0.04);
            ctx.quadraticCurveTo(width * (0.24 - s), height * 0.14, width * 0.36, height * 0.38);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();

            // Правое верхнее ушко
            ctx.beginPath();
            ctx.moveTo(width * 0.72, height * 0.44);
            ctx.quadraticCurveTo(width * (0.88 + s), height * 0.16, width * (0.94 + s), height * 0.04);
            ctx.quadraticCurveTo(width * (0.76 + s), height * 0.14, width * 0.64, height * 0.38);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();

            // Левый нижний плавник
            ctx.beginPath();
            ctx.moveTo(width * 0.30, height * 0.78);
            ctx.lineTo(width * 0.33, height * 0.96);
            ctx.lineTo(width * 0.41, height * 0.82);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();

            // Правый нижний плавник
            ctx.beginPath();
            ctx.moveTo(width * 0.70, height * 0.78);
            ctx.lineTo(width * 0.67, height * 0.96);
            ctx.lineTo(width * 0.59, height * 0.82);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();
        }
    }

    // 2. Основной корпус (смещён ниже, чтобы сверху поместились ушки)
    Rectangle {
        id: body
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height * 0.34
        width: parent.width * 0.68
        height: parent.height * 0.52
        radius: height / 2
        color: "#0e1017"
        border.color: "#78689d"
        border.width: avatar.mode === "listening" ? 2.5 : 2
        clip: true

        Canvas {
            anchors.fill: parent
            onPaint: {
                var ctx = getContext("2d");
                ctx.clearRect(0, 0, width, height);

                ctx.strokeStyle = "#78689d";
                ctx.lineWidth = 2.5;
                ctx.lineCap = "round";
                ctx.lineJoin = "round";

                ctx.beginPath();
                ctx.moveTo(0, height * 0.52);
                ctx.lineTo(width * 0.25, height * 0.52);
                ctx.lineTo(width * 0.35, height * 0.60);
                ctx.lineTo(width * 0.65, height * 0.60);
                ctx.lineTo(width * 0.75, height * 0.52);
                ctx.lineTo(width, height * 0.52);
                ctx.stroke();
            }
        }

        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            y: parent.height * 0.30
            spacing: parent.width * 0.22

            Rectangle {
                id: leftEye
                width: 10
                height: avatar.mode === "listening" ? 5 : 4
                radius: 2
                color: "#ffffff"
                Behavior on height { NumberAnimation { duration: 150 } }
            }

            Rectangle {
                id: rightEye
                width: 10
                height: avatar.mode === "listening" ? 5 : 4
                radius: 2
                color: "#ffffff"
                Behavior on height { NumberAnimation { duration: 150 } }
            }
        }

        Timer {
            interval: 4000
            running: avatar.mode === "idle"
            repeat: true
            onTriggered: blinkAnim.start()
        }

        SequentialAnimation {
            id: blinkAnim
            NumberAnimation { targets: [leftEye, rightEye]; property: "scale"; to: 0.1; duration: 80 }
            NumberAnimation { targets: [leftEye, rightEye]; property: "scale"; to: 1.0; duration: 100 }
        }
    }
}
