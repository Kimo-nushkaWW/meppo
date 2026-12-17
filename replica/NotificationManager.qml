import Quickshell
import Quickshell.Io
import Quickshell.Services.Notifications
import QtQuick

QtObject {
    id: manager

    readonly property var history: server.trackedNotifications

    property var latestNotification: null
    property double lastSoundAt: 0
    property bool popupVisible: false

    // Счётчик обновлений (нужен, чтобы облачко красиво подпрыгивало при новом уведомлении)
    property int updateTrigger: 0

    // Проигрывание кастомного звука через PipeWire
    property Process soundProc: Process {
        // Звук находится рядом с Quickshell-конфигурацией Home Manager.
        command: ["pw-play", Quickshell.shellPath("sounds/notify.wav")]
    }

    property NotificationServer server: NotificationServer {
        keepOnReload: true
        bodySupported: true
        actionsSupported: true
        imageSupported: true

        onNotification: (notif) => {
            notif.tracked = true;

            manager.latestNotification = notif;
            manager.popupVisible = true;
            manager.updateTrigger++;
            hidePopupTimer.restart();

            const now = Date.now();
            if (!manager.soundProc.running && now - manager.lastSoundAt >= 1200) {
                manager.lastSoundAt = now;
                manager.soundProc.running = true;
            }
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
