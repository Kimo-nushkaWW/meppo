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
Generated modules use this contract:
```qml
import QtQuick
import QtQuick.Layouts
ColumnLayout {
    signal closeRequested()
    Keys.onEscapePressed: closeRequested()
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
## Check before editing
1. Read the target QML and this guide.
2. Keep screen-specific state in `Variants`/`PanelWindow` properties.
3. Use `FocusScope` and `WlrLayershell.keyboardFocus` together.
4. Run `qmllint` when available and exercise the relevant IPC call.
