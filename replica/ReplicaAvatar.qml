import QtQuick

Item {
    id: avatar
    property var theme: ({})
    property string mode: "idle"
    property string voiceState: "idle"
    property real micLevel: 0.0
    property bool awaitingConfirmation: false

    property real posX: 0
    property real posY: 0
    property real speakingPulse: 0.0

    // Текущее визуальное отклонение кончиков ушей и лапок
    property real bendX: 0
    property real bendY: 0

    // Скорость (импульс), которая постепенно затухает и пружинит
    property real velX: 0
    property real velY: 0

    property real lastX: posX
    property real lastY: posY
    property bool initialized: false

    // Режим записи экрана ("" | "screen" | "mic")
    property string recordingMode: ""
    readonly property bool isRecording: recordingMode !== ""

    // Динамический цвет акцента: оранжевый (с микрофоном), красный (экран), фиолетовый (обычный)
    readonly property color accentColor: recordingMode === "mic"
        ? (theme.tertiary || "#f97316")
        : (recordingMode === "screen"
            ? (theme.error || "#ef4444")
            : (awaitingConfirmation
                ? Qt.tint(theme.primary || "#78689d", "#77f59e0b")
                : (voiceState === "listening"
                    ? (theme.tertiary || "#38bdf8")
                    : (voiceState === "speaking"
                        ? Qt.lighter(theme.primary || "#78689d", 1.28)
                        : ((voiceState === "processing" || voiceState === "thinking_hard")
                            ? (theme.secondary || "#a855f7")
                            : (theme.primary || "#78689d"))))))

    onThemeChanged: {
        earsCanvas.requestPaint();
        faceCanvas.requestPaint();
    }
    onAccentColorChanged: {
        earsCanvas.requestPaint();
        faceCanvas.requestPaint();
    }

    SequentialAnimation on speakingPulse {
        running: avatar.voiceState === "speaking"
        loops: Animation.Infinite
        NumberAnimation { to: 1.0; duration: 520; easing.type: Easing.InOutSine }
        NumberAnimation { to: 0.0; duration: 520; easing.type: Easing.InOutSine }
        onRunningChanged: if (!running) avatar.speakingPulse = 0.0
    }

    // Физический цикл (60 кадров в секунду): моделирует реальную пружину с трением
    Timer {
        interval: 16
        running: true
        repeat: true
        onTriggered: {
            if (!avatar.initialized) {
                avatar.lastX = avatar.posX;
                avatar.lastY = avatar.posY;
                avatar.initialized = true;
                return;
            }

            const dx = avatar.posX - avatar.lastX;
            const dy = avatar.posY - avatar.lastY;
            avatar.lastX = avatar.posX;
            avatar.lastY = avatar.posY;

            avatar.velX += -dx * 0.45;
            avatar.velY += -dy * 0.40;

            const stiffness = 0.18;
            avatar.velX -= avatar.bendX * stiffness;
            avatar.velY -= avatar.bendY * stiffness;

            const damping = 0.78;
            avatar.velX *= damping;
            avatar.velY *= damping;

            avatar.bendX = Math.max(-24, Math.min(24, avatar.bendX + avatar.velX));
            avatar.bendY = Math.max(-18, Math.min(18, avatar.bendY + avatar.velY));

            if (Math.abs(avatar.bendX) > 0.05 || Math.abs(avatar.bendY) > 0.05 ||
                Math.abs(avatar.velX) > 0.05 || Math.abs(avatar.velY) > 0.05) {
                earsCanvas.requestPaint();
            }
        }
    }

    // Визуальное парение в невесомости
    transform: Translate {
        y: 0
        SequentialAnimation on y {
            running: avatar.mode !== "launcher"
            loops: Animation.Infinite
            NumberAnimation { to: -6; duration: 1800; easing.type: Easing.InOutSine }
            NumberAnimation { to: 6; duration: 1800; easing.type: Easing.InOutSine }
        }
    }

    property real idleTilt: 0
    SequentialAnimation on idleTilt {
        running: avatar.mode !== "launcher"
        loops: Animation.Infinite
        NumberAnimation { to: 3.5; duration: 2400; easing.type: Easing.InOutSine }
        NumberAnimation { to: -3.5; duration: 2400; easing.type: Easing.InOutSine }
    }

    rotation: idleTilt + Math.max(-18, Math.min(18, -avatar.bendX * 0.65))

    // 1. Ушки и нижние плавники
    Canvas {
        id: earsCanvas
        anchors.fill: parent
        z: -1

        property real earSpread: avatar.voiceState === "listening" ? (0.04 + avatar.micLevel * 0.08) : (avatar.voiceState === "speaking" ? 0.02 + avatar.speakingPulse * 0.04 : 0.0)
        Behavior on earSpread { NumberAnimation { duration: 250; easing.type: Easing.OutBack } }
        onEarSpreadChanged: requestPaint()

        onPaint: {
            var ctx = getContext("2d");
            ctx.clearRect(0, 0, width, height);

            ctx.fillStyle = avatar.theme.surface || "#0e1017";
            ctx.strokeStyle = avatar.accentColor; // теперь берёт динамический цвет!
            ctx.lineWidth = 2;
            ctx.lineJoin = "round";

            const s = earSpread;
            const bx = avatar.bendX;
            const by = avatar.bendY;

            // Левое верхнее ушко
            ctx.beginPath();
            ctx.moveTo(width * 0.28, height * 0.44);
            ctx.quadraticCurveTo(
                width * (0.12 - s) + bx * 0.45,
                height * 0.16 + by * 0.45,
                width * (0.06 - s) + bx,
                height * 0.04 + by
            );
            ctx.quadraticCurveTo(
                width * (0.24 - s) + bx * 0.45,
                height * 0.14 + by * 0.45,
                width * 0.36,
                height * 0.38
            );
            ctx.closePath();
            ctx.fill();
            ctx.stroke();

            // Правое верхнее ушко
            ctx.beginPath();
            ctx.moveTo(width * 0.72, height * 0.44);
            ctx.quadraticCurveTo(
                width * (0.88 + s) + bx * 0.45,
                height * 0.16 + by * 0.45,
                width * (0.94 + s) + bx,
                height * 0.04 + by
            );
            ctx.quadraticCurveTo(
                width * (0.76 + s) + bx * 0.45,
                height * 0.14 + by * 0.45,
                width * 0.64,
                height * 0.38
            );
            ctx.closePath();
            ctx.fill();
            ctx.stroke();

            // Левый нижний плавник
            ctx.beginPath();
            ctx.moveTo(width * 0.30, height * 0.78);
            ctx.quadraticCurveTo(
                width * 0.31 + bx * 0.35,
                height * 0.88 + by * 0.35,
                width * 0.33 + bx * 0.75,
                height * 0.96 + by * 0.55
            );
            ctx.lineTo(width * 0.41, height * 0.82);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();

            // Правый нижний плавник
            ctx.beginPath();
            ctx.moveTo(width * 0.70, height * 0.78);
            ctx.quadraticCurveTo(
                width * 0.69 + bx * 0.35,
                height * 0.88 + by * 0.35,
                width * 0.67 + bx * 0.75,
                height * 0.96 + by * 0.55
            );
            ctx.lineTo(width * 0.59, height * 0.82);
            ctx.closePath();
            ctx.fill();
            ctx.stroke();
        }
    }

    // 2. Основной корпус
    Rectangle {
        id: body
        anchors.horizontalCenter: parent.horizontalCenter
        y: parent.height * 0.34
        width: parent.width * 0.68
        height: parent.height * 0.52
        radius: height / 2
        color: avatar.theme.surface || "#0e1017"
        border.color: avatar.accentColor // динамическая обводка корпуса!
        border.width: (avatar.mode === "listening" || avatar.isRecording) ? 2.5 : 2
        clip: true

        Canvas {
            id: faceCanvas // добавили id, чтобы перерисовывать при смене цвета!
            anchors.fill: parent
            onPaint: {
                var ctx = getContext("2d");
                ctx.clearRect(0, 0, width, height);

                ctx.strokeStyle = avatar.accentColor; // динамический цвет линии!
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

        // Глаза со смещением по инерции и пульсацией во время записи
        Row {
            id: eyesRow
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.horizontalCenterOffset: -avatar.bendX * 0.22
            y: parent.height * 0.30 - avatar.bendY * 0.18
            spacing: parent.width * 0.22

            // Плавная пульсация глаз, пока идёт запись экрана
            SequentialAnimation on opacity {
                running: avatar.isRecording
                loops: Animation.Infinite
                NumberAnimation { to: 0.25; duration: 600; easing.type: Easing.InOutSine }
                NumberAnimation { to: 1.0; duration: 600; easing.type: Easing.InOutSine }
                onRunningChanged: {
                    if (!running) eyesRow.opacity = 1.0;
                }
            }

            Rectangle {
                id: leftEye
                width: 10
                height: avatar.voiceState === "listening" ? (4 + avatar.micLevel * 6) : (avatar.voiceState === "speaking" ? 5 + avatar.speakingPulse * 3 : 4)
                radius: 2
                color: avatar.isRecording ? avatar.accentColor : (avatar.theme.foreground || "#ffffff")
                Behavior on height { NumberAnimation { duration: 150 } }
            }

            Rectangle {
                id: rightEye
                width: 10
                height: avatar.voiceState === "listening" ? (4 + avatar.micLevel * 6) : (avatar.voiceState === "speaking" ? 5 + avatar.speakingPulse * 3 : 4)
                radius: 2
                color: avatar.isRecording ? avatar.accentColor : (avatar.theme.foreground || "#ffffff")
                Behavior on height { NumberAnimation { duration: 150 } }
            }
        }

        Timer {
            interval: 4000
            running: avatar.mode === "idle" && !avatar.isRecording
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
