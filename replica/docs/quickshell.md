# Quickshell: QML surfaces and services
Read this before modifying `replica/*.qml` or `replica/modules/*.qml`.
## Root and imports
The entry point is `replica/shell.qml`; it is a `ShellRoot`, not an `ApplicationWindow`.
```qml
// @ pragma UseQApplication
import Quickshell
import Quickshell.Io
import QtQuick
ShellRoot {
    id: root
}
```
The pragma is required when the shell needs QApplication behavior. Import
`Quickshell.Wayland` in files that use `PanelWindow`, `WlrLayershell`, or Wayland types.
## One surface per screen
Use `Variants` with `Quickshell.screens`; do not hard-code a single output.
```qml
Variants {
    model: Quickshell.screens
    ScreenOverlay {
        required property var modelData
        targetScreen: modelData
    }
}
```
`modelData` is the current screen object. A child surface must receive it through a
required property. Test on every connected screen; coordinates are global whereas a
`PanelWindow` child uses its local screen coordinates.
## PanelWindow and layers
```qml
import Quickshell
import Quickshell.Wayland
import QtQuick
PanelWindow {
    required property var targetScreen
    screen: targetScreen
    anchors { top: true; left: true; right: true; bottom: true }
    color: "transparent"
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None
}
```
`PanelWindow` is layer-shell, so it is not positioned like a normal Qt window.
Set the layer deliberately. A full-screen transparent panel can still consume input
unless its input region/mask is narrowed.
## Keyboard focus and FocusScope
Set `WlrLayershell.keyboardFocus`; do not use a fictional `focus` property on the
window to request Wayland keyboard focus. Focus key handling belongs in a child
`FocusScope`.
```qml
WlrLayershell.keyboardFocus: popupOpen
    ? WlrKeyboardFocus.Exclusive
    : WlrKeyboardFocus.None
FocusScope {
    id: keyScope
    anchors.fill: parent
    focus: popupOpen
    Keys.priority: Keys.BeforeItem
    Keys.onPressed: (event) => {
        if (event.key === Qt.Key_Escape) {
            root.closeRequested()
            event.accepted = true
        }
    }
}
```
`FocusScope.focus` is valid because this is an item. Do not leave exclusive keyboard
focus enabled after the popup closes, or normal clients lose keyboard input.
## Input masks
`mask` accepts a `Region`. An empty region makes the unused screen area click-through.
```qml
mask: popupOpen ? null : activeMask
Region { id: emptyMask }
Region {
    id: activeMask
    regions: [Region { item: avatar }, Region { item: toast }]
}
```
`mask: null` means the whole surface accepts input. Use it only while a modal panel is
shown. Do not write CSS-style strings or a rectangle literal in place of `Region`.
## IPC exported to Niri
`IpcHandler` maps `quickshell ipc call replica method arguments` to QML functions.
```qml
IpcHandler {
    target: "replica"
    function toggleMenu(): void { root.mode = "launcher"; }
    function toggle(targetMode: string): void {
        root.mode = root.mode === targetMode ? "idle" : targetMode;
    }
}
```
For example, Niri can run:
```sh
quickshell ipc call replica toggleMenu
quickshell ipc call replica toggle modules
```
Match function spelling, arity, and target exactly. IPC handlers are public UI APIs;
preserve compatibility with existing Niri binds whenever possible.
## Processes
Use `Quickshell.Io.Process` for argv processes. Never concatenate a shell command
when arguments can be expressed as an array.
```qml
Process {
    id: focusedOutput
    command: ["niri", "msg", "-j", "focused-output"]
    stdout: SplitParser {
        splitMarker: ""
        onRead: (data) => {
            const output = JSON.parse(data);
            root.activeScreenName = output.name;
        }
    }
}
```
JSON parsing must be protected when an external command can fail or emit no data.
Set `running = true` only after any state needed by the callback is prepared.

`NiriWatcher.qml` uses `StdioCollector` when it must receive the complete output of
two JSON commands before parsing them. Use `SplitParser` for JSON-lines event streams
and `StdioCollector` for finite output; do not parse a partial collector buffer.

```qml
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import QtQuick
import QtQuick.Layouts

Process {
    command: ["niri", "msg", "-j", "windows"]
    stdout: StdioCollector {
        onStreamFinished: {
            try { console.log(JSON.parse(this.text).length); }
            catch (error) { console.warn("niri JSON failed", error); }
        }
    }
}
```
## Files and state
`FileView` reads and watches a file; this project uses it for widget state.
```qml
FileView {
    id: customModulesFile
    path: Quickshell.env("HOME") + "/.local/state/replica/custom_modules.json"
    blockLoading: true
    watchChanges: true
    onFileChanged: reload()
    onLoaded: {
        const entries = JSON.parse(customModulesFile.text());
    }
}
```
Handle malformed or missing JSON with `try/catch`. Avoid writing a state file at every
animation frame. `setText()` is appropriate for explicit state changes such as pinning.
## Component boundaries
`shell.qml` owns shared state, registry, IPC, and `Variants`. `ScreenOverlay.qml` owns
a screen surface, input/focus, avatar, and panel placement. Module files are panels,
not new shell roots. Pass state through required properties and signals rather than
reaching across IDs from unrelated QML files.
Generated modules use this contract (always bind colors to `theme` from Matugen):
```qml
import QtQuick
import QtQuick.Layouts
ColumnLayout {
    id: panel
    property var theme: ({})
    signal closeRequested()
    Keys.onEscapePressed: closeRequested()

    Rectangle {
        Layout.fillWidth: true
        color: panel.theme.surface_container || "#1e2230"
        border.color: panel.theme.primary || "#78689d"
        radius: 10
        Text { anchors.centerIn: parent; color: panel.theme.foreground || "#ffffff"; font.family: "Monocraft" }
    }
}
```
The hub expects dimensions and metadata from `custom_modules.json`; a module must not
assume it owns the full screen or changes `root.mode` directly.
## Frequent mistakes
- `ApplicationWindow` does not replace `PanelWindow` in a Wayland overlay.
- `focus: true` on `PanelWindow` does not configure layer-shell keyboard focus.
- A full mask steals pointer input across the entire output.
- A single overlay ignores displays added after startup.
- Calling an IPC function that is not in `IpcHandler` silently breaks the Niri bind.
- Reading `FileView.text()` before `onLoaded` can use stale or empty data.
- `Quickshell.Services` is not a valid import module (use `Quickshell.Io` for `Process`/`FileView`, or specific submodules like `Quickshell.Services.Pipewire`).
- Remove unused `import` lines (such as `import Quickshell` when only `Quickshell.Io` is used) so `qmllint -E` does not reject the file on `[unused-imports]`.
## Check before editing
1. Read the target QML and this guide.
2. Keep screen-specific state in `Variants`/`PanelWindow` properties.
3. Use `FocusScope` and `WlrLayershell.keyboardFocus` together.
4. Run `qmllint` when available and exercise the relevant IPC call.

## Hub registration contract
`validate_and_save_qml()` writes `replica/modules/Custom<Name>.qml` and appends this
shape to `~/.local/state/replica/custom_modules.json`; `shell.qml` watches that exact
file. Do not register in `modules.json`, which stores enabled/pinned state for the
built-in registry.

```json
{
  "id": "custom_cpu",
  "name": "CPU",
  "desc": "Short description",
  "type": "panel",
  "file": "modules/CustomCpu.qml",
  "w": 360,
  "h": 320,
  "enabled": true,
  "pinned": false
}
```

The writer clamps width to 280–700 and height to 240–650. Keep the module root a
`ColumnLayout`, declare `property var theme: ({})`, expose `signal closeRequested()`, use Monocraft and Matugen theme tokens (`theme.surface`, `theme.surface_container`, `theme.surface_container_high`, `theme.primary`, `theme.secondary`, `theme.foreground`, `theme.muted`, `theme.border`, `theme.outline`, `theme.error` with dark fallbacks), and leave screen/focus/layer
ownership to `ScreenOverlay.qml`.

## Запуск приложений из DesktopEntry в Niri
- В Quickshell метод `DesktopEntry.execute()` наследует внутреннее Qt-окружение `.quickshell-wrapped`, из-за чего Electron/Chromium-приложения (например, `codium`) могут молча не запускаться.
- Для надёжного запуска любых `.desktop`-записей в Niri используй `Quickshell.execDetached(["niri", "msg", "action", "spawn", "--"].concat(cmd))`, отфильтровав field codes (`%f`, `%F`, `%u`, `%U`) из `entry.command`.

## Правила qmllint для новых QML-компонентов (Unqualified access)
- В начале любого нового `.qml`-файла указывай `pragma ComponentBehavior: Bound` и всегда обращайся к свойствам/методам корня через явный корневой `id` (например, `root.theme`, `root.closeRequested()`), а внутри `delegate` объявляй `required property var modelData` и `required property int index`.

## Регистрация панелей в shell.qml
- Любой кастомный виджет в `replica/modules/Custom*.qml` регистрируется ТОЛЬКО добавлением записи в `replica/state/custom_modules.json` (`~/.local/state/replica/custom_modules.json`) с полями `id`, `name`, `desc`, `type`, `file`, `w`, `h`, `enabled`, `pinned`. Не редактируй `replica/shell.qml` для регистрации кастомных панелей: `shell.qml` подхватывает `custom_modules.json` автоматически и содержит легаси-строки, на которых `qmllint` отклоняет патч.
- Внутри `delegate` у `ListView` всегда задавай явный `height` (и `width: listView.width`), а не `Layout.preferredHeight` — `ListView` не является `Layout` и игнорирует `Layout.*` свойства.

## Асинхронные процессы и файлы в QML (Process vs execDetached)
- Не используй `Quickshell.execDetached` для генерации файлов (превью изображений, кеша), которые сразу читаются в `Image.source` — QML откроет пустой/недописанный файл до завершения команды.
- Для подготовки файлов перед отображением используй `Process` (`onExited`) или выполняй декодирование внутри одного `sh -c` процесса перед выдачей списка в `StdioCollector`.
- В QML `Component { id: myButton ... }` НЕ создаёт новый тег `MyButton { }` — для повторяющихся кнопок используй `Repeater` с `model` или обычные `Rectangle`.
- Язык интерфейса и метаданных новых модулей: `title` (`name`), `desc` и подписи кнопок/заголовков в UI пиши на коротком, простом английском в едином стиле с остальными панелями (`Timer`, `Apps`, `Clipboard`, `Power`), а по-русски отвечай только пользователю в чате.


## Отладка Qt6/Quickshell-обёрток и lockscreen в NixOS
- Сплошной красный экран в Niri при блокировке может указывать на падение клиента `ext-session-lock-v1`; проверь журналы и загрузку QML, прежде чем устанавливать причину.
- В сторонних Qt6/Quickshell-пакетах скрипты-обёртки часто экспортируют только устаревший `QML2_IMPORT_PATH`, который Qt 6 игнорирует при заданном `QML_IMPORT_PATH` (из-за чего не находятся локальные QML-модули из `share/<пакет>/imports`).
- При диагностике сначала прочитай обёртку `/run/current-system/sw/bin/<имя>` и запускаемый скрипт в `/nix/store/` через `read_file`, а затем проверь `.qml` с нужным `QML_IMPORT_PATH` через `run_readonly` (`qmllint`).
- Декларативно такие импорты лечатся пробросом каталога в `environment.sessionVariables.QML_IMPORT_PATH` или обёрткой `pkgs.symlinkJoin` + `makeWrapper` (`--prefix QML_IMPORT_PATH : ...`).

### Практический разбор wrapper и session lock

При `ext-session-lock-v1` композитор должен оставаться заблокированным, даже если
клиент блокировки аварийно завершился: поэтому Niri может показывать красную
поверхность вместо экрана входа. Красный экран сам по себе не доказывает причину:
проверь ошибки QML, журналы и цепочку запуска. Не запускай блокировщик через
`propose_shell` для эксперимента.

1. `which qylock-lock`, затем `read_file` для найденной обёртки и `list_dir` для
   указанного ею `/nix/store/...`. Следуй по каждому `exec` и проверь, где реально
   лежат QML и `qmldir`; не придумывай путь к теме.
2. Сопоставь экспорты и порядок обёрток: устаревший `QML2_IMPORT_PATH` может не
   доставить локальные импорты в Qt6, особенно когда уже задан `QML_IMPORT_PATH`.
   Проверь фактические пути, а не считай оба имени взаимозаменяемыми.
3. Выполни `qmllint` с диагностическим окружением (замени оба пути наблюдёнными;
   сохраняй также нужные каталоги Qt и Quickshell):

```json
{"intent":"run_readonly","cmd":"qmllint /nix/store/OBSERVED-PACKAGE/share/PACKAGE/Main.qml","env":{"QML_IMPORT_PATH":"/nix/store/OBSERVED-PACKAGE/share/PACKAGE/imports:/nix/store/OBSERVED-QT/lib/qt-6/qml:/nix/store/OBSERVED-QUICKSHELL/lib/qt-6/qml"}}
```

`run_readonly` принимает одну команду без пайпа и запускает её с указанными `env`
поверх окружения процесса. `qmllint` не воспроизводит весь runtime и может требовать
других QML-модулей; найденные им ошибки нужно сопоставить с журналом приложения.

Если подтверждено, что только wrapper теряет каталог импортов, возможен локальный
Nix-паттерн. Это шаблон, не утверждение о составе qylock: уточни фактические
атрибуты пакета, имя бинарника и путь до предложения правки.

```nix
pkgs.symlinkJoin {
  name = "wrapped-example";
  paths = [ package ];
  nativeBuildInputs = [ pkgs.makeWrapper ];
  postBuild = ''
    wrapProgram "$out/bin/PROGRAM" \
      --prefix QML_IMPORT_PATH : "${package}/share/PROGRAM/imports"
  '';
}
```

Проверь, что именно обёрнутый пакет попадает в сервис или bind, и что порядок
`--prefix` сохраняет остальные пути. Повторно проверь оба хоста и сообщи, что
проверено статически, а что ещё требует пользовательского теста после активации.
