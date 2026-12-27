# Desktop tools: recording, clipboard, notifications

## Recording

`modules/home/soc-media.nix` creates `niri-record` and `niri-record-mic`; Niri binds
them to `Mod+Shift+R` and `Mod+Ctrl+R`. The command toggles matching `wf-recorder`
processes, selects the focused output with `niri msg --json focused-output`,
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


For diagnosis use `inspect_system` targets `processes` and `windows`, and `run_readonly` for status or journal queries. Recording commands modify state and are not read-only diagnostics.

## Recording implementation and investigation

The actual `recordScript` in `modules/home/soc-media.nix` is wrapped with
`pkgs.writeShellApplication`; its runtime inputs include `wf-recorder`, `jq`, Niri,
Pulse tools, Quickshell and notification tools. The relevant flow is:

```sh
OUTPUT=$(niri msg --json focused-output | jq -r '.name')
pactl load-module module-null-sink sink_name=niri_rec_mix
pactl load-module module-loopback source="@DEFAULT_SINK@.monitor" sink=niri_rec_mix latency_msec=1
pactl load-module module-loopback source="@DEFAULT_SOURCE@" sink=niri_rec_mix latency_msec=1
wf-recorder -o "$OUTPUT" -a="niri_rec_mix.monitor" -f "$FILE"
```

This excerpt illustrates mic mode, not a standalone read-only command. The actual
script checks the output, names the file, notifies the user and sets Replica IPC
state. Its EXIT/INT/TERM path unloads matching mix modules and clears that state.
The toggle uses `pgrep -x wf-recorder` and signals matching processes; it does not
track exclusive ownership of a particular recorder PID. Consider other recordings
before invoking it. `niri-record-mic` simply invokes `niri-record mic`.

For read-only inspection, use separate calls:

```json
{"intent":"inspect_system","target":"audio"}
{"intent":"inspect_system","target":"processes","query":"wf-recorder"}
{"intent":"run_readonly","cmd":"niri msg focused-output"}
{"intent":"run_readonly","cmd":"pgrep -a wf-recorder"}
```

`niri msg -j ...` is valid interactively but this implementation of `run_readonly`
requires the message subcommand immediately after `msg`; use the form above.
Recording, loading/unloading Pulse modules and stopping a process change state.

## Screenshot and selection overlay

The built-in Niri binds above initiate screenshots. `replica-overlay` is a generated
wrapper in `modules/home/niri.nix`: it sets `REPLICA_BIN_PATH` and
`REPLICA_STATE_DIR`, then executes `screen_overlay_helper.py`. Its tools include
`grim`, `slurp`, `tesseract`, `translate-shell`, `wl-clipboard` and Niri. Shared KDL
binds Mod+Y/G/U/I/B to translate, selection translation, explain, OCR and clear;
Home Manager rewrites the executable to the wrapper's store path. A screenshot
problem can therefore be in the binding, wrapper PATH, selection, capture or OCR;
inspect each layer rather than editing an unrelated tool.

## Clipboard investigation

The Niri startup jobs persist the regular clipboard and store both text and images
in `cliphist`. The pipeline above is an interactive recipe, not a single allowed
`run_readonly` command. `context_broker.py` retrieves clipboard/primary selection
on demand; `replica/modules/Clipboard.qml` is the panel. Do not log clipboard
contents or assume that clipboard history and current primary selection are the
same data. `inspect_system` target `processes` can confirm whether the watcher jobs
are alive, without changing or reading clipboard contents.

## Matugen and application lifecycle

`modules/home/shell.nix` defines Fish `wallpaper`: it calls `awww img` and only on
success runs `matugen image`. `matugen/config.toml` maps the three templates to
`~/.config/niri/colors.kdl`, `~/.config/kitty/colors.conf` and
`~/.local/state/replica/colors.json`. Its Kitty post-hook sends SIGUSR1. The Niri
color file is initially ensured by Home Manager activation; generated outputs are
runtime state, so inspect the template and the output when debugging stale colors.
`wallpaper` and Matugen modify state and should not be used as read-only probes.

The no-argument `replica-quickshell` wrapper writes `/tmp/quickshell.log`; the
`replica-runtime.service` user unit has a separate journal and explicit PATH.
Inspect both when a panel or notification fails:

```json
{"intent":"inspect_system","target":"logs","query":"quickshell"}
{"intent":"run_readonly","cmd":"journalctl --user -u replica-runtime.service -n 100 --no-pager"}
{"intent":"run_readonly","cmd":"systemctl --user status replica-runtime.service"}
```
