import Quickshell
import Quickshell.Io
import QtQuick

Item {
    id: watcher

    // Входные данные от главного shell.qml
    required property string currentReplicaScreenName
    required property bool isBusy // true, если пользователь тащит Реплику мышью или открыто меню

    // Внутреннее состояние уклонения
    property bool isDodging: false

    // Сигналы, которые мы отправляем в shell.qml
    signal dodgeRequested(real targetX, real targetY)
    signal restoreRequested()

    // Постоянный поток событий Niri
    Process {
        id: eventStream
        command: ["niri", "msg", "-j", "event-stream"]
        running: true

        stdout: SplitParser {
            onRead: (line) => {
                try {
                    const event = JSON.parse(line);
                    if (event.WindowFocusChanged || event.WindowOpenedOrChanged || event.WindowClosed) {
                        checkWindowProc.running = true;
                    }
                } catch (e) {}
            }
        }
    }

    // Проверка активного окна на полноэкранный режим или игру
    Process {
        id: checkWindowProc
        command: ["niri", "msg", "-j", "focused-window"]

        stdout: SplitParser {
            splitMarker: ""
            onRead: (data) => {
                try {
                    const win = JSON.parse(data);
                    if (!win) return;

                    const isGameOrFullscreen = win.is_fullscreen ||
                        (win.app_id && (win.app_id.startsWith("steam_app_") || win.app_id === "dota2"));

                    if (isGameOrFullscreen && !watcher.isBusy) {
                        // Ищем свободный монитор (не тот, на котором открыта игра)
                        const freeScreen = Quickshell.screens.find(s => s.name !== win.output);

                        if (freeScreen && watcher.currentReplicaScreenName === win.output) {
                            watcher.isDodging = true;
                            // Вычисляем координаты правого верхнего угла свободного экрана
                            const targetX = freeScreen.x + freeScreen.width - 140;
                            const targetY = freeScreen.y + 40;
                            watcher.dodgeRequested(targetX, targetY);
                        }
                    } else if (!isGameOrFullscreen && watcher.isDodging && !watcher.isBusy) {
                        watcher.isDodging = false;
                        watcher.restoreRequested();
                    }
                } catch (e) {}
            }
        }
    }
}
