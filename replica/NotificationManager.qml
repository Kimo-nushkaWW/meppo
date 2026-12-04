import Quickshell
import Quickshell.Io
import Quickshell.Services.Notifications
import QtQuick

QtObject {
    id: manager

    readonly property var history: server.trackedNotifications

    property var latestNotification: null
    property bool popupVisible: false

    // Счётчик обновлений (нужен, чтобы облачко красиво подпрыгивало при новом уведомлении)
    property int updateTrigger: 0

    // Проигрывание кастомного звука через PipeWire
    property Process soundProc: Process {
        // Положите свой звуковой файл по этому пути (поддерживаются .wav, .ogg, .flac)
        command: ["sh", "-c", "pw-play \"$HOME/meppo/replica/sounds/notify.wav\" 2>/dev/null || true"]
    }

    property NotificationServer server: NotificationServer {
        keepOnReload: true
        bodySupported: true
        actionsSupported: true
        imageSupported: true

        onNotification: (notif) => {
            console.log("[Notif] Пришло:", notif.summary, "| popupVisible:", true);
            notif.tracked = true;

            manager.latestNotification = notif;
            manager.popupVisible = true;
            manager.updateTrigger++;
            hidePopupTimer.restart();

            // Перезапускаем звук
            soundProc.running = false;
            soundProc.running = true;
        }
    }

    property Timer hidePopupTimer: Timer {
        interval: 5000
        repeat: false
        onTriggered: manager.popupVisible = false
    }

    function clearAll(): void {
        const list = [...server.trackedNotifications.values];
        for (const n of list) {
            n.dismiss();
        }
        manager.popupVisible = false;
    }
}
