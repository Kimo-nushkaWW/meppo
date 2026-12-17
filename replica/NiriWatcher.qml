import Quickshell
import Quickshell.Io
import QtQuick

QtObject {
    id: watcher

    required property real replicaX
    required property real replicaY
    required property real replicaWidth
    required property real replicaHeight
    required property bool isBusy

    signal dodgeRequested(real targetX, real targetY)

    property var workspaces: []
    property var windows: ({})
    onIsBusyChanged: if (!watcher.isBusy) debounceTimer.restart()

    property Process eventStream: Process {
        command: ["niri", "msg", "-j", "event-stream"]
        running: true
        onStarted: {
            watcher.workspaces = [];
            watcher.windows = ({});
        }
        onExited: retryTimer.restart()

        stdout: SplitParser {
            onRead: (line) => {
                try {
                    const event = JSON.parse(line);
                    if (event.WorkspacesChanged) {
                        watcher.workspaces = event.WorkspacesChanged.workspaces;
                    } else if (event.WorkspaceActivated) {
                        const active = watcher.workspaces.find(ws => ws.id === event.WorkspaceActivated.id);
                        if (active) watcher.workspaces = watcher.workspaces.map(ws =>
                            ws.output === active.output ? Object.assign({}, ws, {is_active: ws.id === active.id}) : ws);
                    } else if (event.WindowsChanged) {
                        const next = {};
                        for (const win of event.WindowsChanged.windows) next[win.id] = win;
                        watcher.windows = next;
                    } else if (event.WindowOpenedOrChanged) {
                        const win = event.WindowOpenedOrChanged.window;
                        watcher.windows[win.id] = win;
                    } else if (event.WindowClosed) {
                        delete watcher.windows[event.WindowClosed.id];
                    } else if (event.WindowLayoutsChanged) {
                        for (const [id, layout] of event.WindowLayoutsChanged.changes) {
                            if (watcher.windows[id]) watcher.windows[id].layout = layout;
                        }
                    } else {
                        return;
                    }
                    if (!watcher.isBusy) debounceTimer.restart();
                } catch (e) {}
            }
        }
    }

    property Timer retryTimer: Timer {
        interval: 2000
        onTriggered: watcher.eventStream.running = true
    }

    property Timer debounceTimer: Timer {
        interval: 120
        onTriggered: if (!watcher.isBusy) watcher.adjustPosition()
    }

    function adjustPosition() {
        // 1. Находим активные воркспейсы на каждом мониторе
        const activeWsMap = {};
        for (const ws of watcher.workspaces) {
            if (ws.is_active && ws.output) {
                const scr = Quickshell.screens.find(s => s.name === ws.output);
                if (scr) {
                    activeWsMap[ws.id] = scr;
                }
            }
        }

        // 2. Собираем координаты всех видимых окон
        const obstacles = [];
        for (const win of Object.values(watcher.windows)) {
            const scr = activeWsMap[win.workspace_id];
            if (!scr || !win.layout || !win.layout.window_size) continue;

            const w = win.layout.window_size[0];
            const h = win.layout.window_size[1];

            // Если окно не в fullscreen и у него нет позиции во вьюпорте — оно за кадром ленты
            const isFullscreen = (w >= scr.width && h >= scr.height);
            if (!win.layout.tile_pos_in_workspace_view && !isFullscreen) {
                continue;
            }

            let localX = win.layout.tile_pos_in_workspace_view ? win.layout.tile_pos_in_workspace_view[0] : 0;
            let localY = win.layout.tile_pos_in_workspace_view ? win.layout.tile_pos_in_workspace_view[1] : 0;

            if (win.layout.window_offset_in_tile) {
                localX += win.layout.window_offset_in_tile[0];
                localY += win.layout.window_offset_in_tile[1];
            }

            // Отсекаем окна, которые ушли за край монитора
            if (localX + w <= 0 || localX >= scr.width || localY + h <= 0 || localY >= scr.height) {
                continue;
            }

            obstacles.push({
                x: scr.x + localX,
                y: scr.y + localY,
                w: w,
                h: h
            });
        }

        const isOverlapping = (rx, ry, rw, rh) => {
            const pad = 8;
            for (const obs of obstacles) {
                const noOverlap =
                    (rx + rw + pad) <= obs.x ||
                    (rx - pad) >= (obs.x + obs.w) ||
                    (ry + rh + pad) <= obs.y ||
                    (ry - pad) >= (obs.y + obs.h);
                if (!noOverlap) return true;
            }
            return false;
        };

        // 3. Проверяем, накрыта ли сейчас Реплика
        const onAnyScreen = Quickshell.screens.some(s =>
            (watcher.replicaX + 43) >= s.x && (watcher.replicaX + 43) < (s.x + s.width) &&
            (watcher.replicaY + 38) >= s.y && (watcher.replicaY + 38) < (s.y + s.height)
        );
        const covered = !onAnyScreen || isOverlapping(watcher.replicaX, watcher.replicaY, watcher.replicaWidth, watcher.replicaHeight);

        if (!covered) return;

        // 4. Ищем ближайшую свободную точку по сетке на всех мониторах
        let bestX = null;
        let bestY = null;
        let minDist = Infinity;
        const step = 40;
        const margin = 20;

        for (const scr of Quickshell.screens) {
            const maxX = scr.x + scr.width - watcher.replicaWidth - margin;
            const maxY = scr.y + scr.height - watcher.replicaHeight - margin;

            for (let cx = scr.x + margin; cx <= maxX; cx += step) {
                for (let cy = scr.y + margin; cy <= maxY; cy += step) {
                    if (!isOverlapping(cx, cy, watcher.replicaWidth, watcher.replicaHeight)) {
                        const dist = Math.hypot(cx - watcher.replicaX, cy - watcher.replicaY);
                        if (dist < minDist) {
                            minDist = dist;
                            bestX = cx;
                            bestY = cy;
                        }
                    }
                }
            }
        }

        if (bestX !== null && bestY !== null) {
            watcher.dodgeRequested(bestX, bestY);
        }
    }
}
