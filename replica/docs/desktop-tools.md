# Desktop tools: recording, clipboard, notifications

## Recording

`modules/home/soc-media.nix` creates `niri-record` and `niri-record-mic`; Niri binds
them to `Mod+Shift+R` and `Mod+Ctrl+R`. The command toggles the one `wf-recorder`
process it owns, selects the focused output with `niri msg --json focused-output`,
and writes MP4 files under `~/Videos/Recordings`.

```sh
niri-record screen  # screen audio (`wf-recorder -a`)
niri-record mic     # desktop monitor + default physical source mixed to niri_rec_mix.monitor
niri-record         # stops the active wf-recorder when one exists
```

Mic mode builds a temporary `niri_rec_mix` null sink and two loopbacks, then removes
modules whose line contains `niri_rec_mix` on stop. It must not be reused as the
Replica virtual microphone; see `pipewire-audio.md` for that independent graph.

## Screenshot and clipboard

The compositor owns `Mod+C { screenshot; }` and
`Mod+Shift+C { screenshot-screen; }`; do not replace those actions with a nonexistent
external screenshot tool. Clipboard persistence is `wl-clip-persist --clipboard
regular`; history has two `wl-paste --watch cliphist store` jobs (text and images).

```sh
cliphist list | fuzzel --dmenu | cliphist decode | wl-copy
wl-paste --type text --watch cliphist store
```

## Quickshell desktop UI

`NotificationManager.qml` is the local notification server, tracks notifications and
plays `sounds/notify.wav` using `pw-play`. `RecordingController.qml` toggles the
generated recording command. `LauncherMenu.qml` gets desktop entries from
`Quickshell.Widgets.DesktopEntries`; `OrbitalTray.qml` uses
`Quickshell.Services.SystemTray`. They are QML service APIs already imported in those
files, not shell programs to call from Python.

## Theme pipeline

`wallpaper <file>` runs `awww img <file> --transition-type grow` then
`matugen image <file>`. Matugen writes Niri focus colors, Kitty colors (then signals
Kitty), and `~/.local/state/replica/colors.json`. Edit templates in
`matugen/templates/`, never their generated targets.
