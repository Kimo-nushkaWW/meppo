# Sicily NixOS Flake

Personal NixOS flake for an x86_64 desktop running Niri, Home Manager and a Quickshell-based Replica shell. Replica is inspired by Replica from *World Trigger* and is a local voice assistant, desktop control layer and self-extending workspace interface for this machine.

The project is intentionally local-first: speech recognition and language models run on the desktop, while Replica can control the session, inspect the repository, propose changes and add approved plugins or QML panels.

## What Replica Does

Replica combines a Quickshell UI with a Python voice worker:

1. `replica/AssistantController.qml` starts `voice_worker.py`, sends microphone commands to it and turns JSON events into UI actions.
2. `replica/voice_worker.py` records audio through PipeWire, transcribes it with Whisper and routes the recognized text.
3. Common desktop commands are handled quickly by the small local model: volume, media, applications, Niri window actions, recording, panels and local file search.
4. Unknown requests, feature ideas, complaints about Replica and development requests are escalated to the stronger architect model.
5. Actions that change the system, repository or Replica itself require a spoken confirmation before they are applied.

The architect can also ask for repository files listed in this README or retrieve documentation from the web before producing a final action. This keeps the README useful as both human documentation and a compact map for the local model.

## Assistant Workflow

The fast and strong models use separate local `llama-server` instances:

- Fast router: port `11435`.
- Architect: port `11436`, using a matching `*coder-7b*.gguf` model with an 8192-token context.
- Whisper model: `~/.local/share/replica/models/ggml-small.bin`.

The architect supports these action types:

- `propose_shell` - propose a one-time Linux command and wait for confirmation.
- `interview` - ask for missing personal preferences before designing a feature.
- `propose_plugin` - create a Python plugin with `handle(text: str) -> dict | None`.
- `propose_config` - replace an exact text fragment in a repository file after syntax validation.
- `propose_qml` - create a panel widget for the Replica module hub.
- `read_file` and `web_search` - gather code or documentation context before making a proposal.

Configuration and code edits are staged in memory, validated and only then applied. Niri KDL, Nix, Python and QML files have format-specific validation when the corresponding tools are available. Before applying a repository change, Replica saves a timestamped copy under `~/.local/state/replica/backups/`.

## Custom Plugins And Widgets

Approved Python plugins are stored in `~/.local/state/replica/plugins/` and loaded dynamically when voice input is processed. A plugin should expose `handle(text: str)` and return either a Replica intent dictionary or `None` when it does not match the input. Python syntax is checked before a plugin is saved.

An approved QML widget is written to `replica/modules/Custom<Name>.qml` and registered in `~/.local/state/replica/custom_modules.json`. `replica/shell.qml` watches that JSON file, merges custom entries into the module registry and makes them available to `ModuleHub.qml`. The metadata stores the module id, title, description, dimensions and enabled/pinned state. Generated panels can therefore be opened, enabled and pinned through the same hub as built-in modules.

For generated panels, the expected root shape is a `ColumnLayout` with a `closeRequested()` signal and Escape-key handling. The generated code is checked with `qmllint` when it is installed.

## Repository Map

- `.gitignore` - Ignores generated theme and local audit output.
- `LICENSE` - Project license.
- `flake.nix` - Declares flake inputs, the `sicily` NixOS configuration, and the local flake audit tool.
- `flake.lock` - Pins all flake inputs to exact revisions.
- `configuration.nix` - Main NixOS configuration and system-wide packages.
- `hardware-configuration.nix` - Machine-specific filesystems and detected hardware settings.
- `home.nix` - Home Manager entry point for user `kimo`.
- `tools/flake-audit.py` - Deterministic local dependency graph and structural audit for this flake.

### System Modules

- `modules/system/default.nix` - Imports all system modules.
- `modules/system/hardware.nix` - Niri, bootloader, GPU, graphics, fonts, locale and hardware settings.
- `modules/system/networking.nix` - Hostname, NetworkManager and firewall rules.
- `modules/system/nix-user.nix` - User account, Fish, Nix features and garbage collection.
- `modules/system/services.nix` - Display manager, Jellyfin, audio, Bluetooth, Steam and desktop services.

### Home Modules

- `modules/home/default.nix` - Imports all Home Manager modules.
- `modules/home/browsers.nix` - Zen Browser and browser policies.
- `modules/home/desktop.nix` - Cursor theme and pointer settings.
- `modules/home/dev.nix` - Git, SSH, VSCodium, language tooling and development packages.
- `modules/home/kitty.nix` - Kitty terminal configuration and keybindings.
- `modules/home/niri.nix` - Niri, Quickshell and Matugen packages/configuration.
- `modules/home/shell.nix` - Fish setup, aliases and wallpaper helper.
- `modules/home/soc-media.nix` - Discord, Telegram and screen recording commands.

### Niri

- `niri/config.kdl` - Active Niri layout, outputs, startup programs, rules and keybindings.
- `niri/config.example.kdl` - Upstream-style example Niri configuration kept for reference.
- `niri/colors.kdl` - Tracked fallback included before Matugen generates runtime colors.

### Matugen

- `matugen/config.toml` - Matugen input/output paths and Kitty reload hook.
- `matugen/templates/colors.json` - Quickshell color data template.
- `matugen/templates/kitty-colors.conf` - Kitty color template.
- `matugen/templates/niri-colors.kdl` - Niri focus-ring color template.

### Replica Quickshell

- `replica/AssistantController.qml` - Runs the voice worker, receives JSON events and maps assistant intents to desktop actions.
- `replica/shell.qml` - Replica root, module registry, global state, IPC and screen variants.
- `replica/RecordingController.qml` - Screen recording state and stop-process control.
- `replica/NiriWatcher.qml` - Watches Niri events and moves Replica away from windows.
- `replica/NotificationManager.qml` - Receives, stores and plays sounds for notifications.
- `replica/NotificationToast.qml` - Renders the latest notification bubble.
- `replica/ReplicaAvatar.qml` - Draws and animates the Replica avatar.
- `replica/ScreenOverlay.qml` - Hosts Replica and expanded panels on each screen.
- `replica/sounds/notify.wav` - Notification sound asset.
- `replica/modules/ClockPanel.qml` - Clock, timer and stopwatch panel.
- `replica/modules/LauncherMenu.qml` - Application search and launcher panel.
- `replica/modules/ModuleHub.qml` - Module enable/pin management panel.
- `replica/modules/NotificationPanel.qml` - Notification history panel.
- `replica/modules/OrbitalTray.qml` - Animated system tray and clock orbit.

### Replica AI Runtime

- `replica/voice_worker.py` - Captures and transcribes voice input, handles common intents, runs installed plugins and delegates complex requests to the architect.
- `replica/architect_engine.py` - Runs the stronger local model, reads repository context, searches documentation, validates proposed changes and saves approved plugins or custom QML widgets.
- `~/.local/state/replica/skills.json` - User-created voice skills and macros.
- `~/.local/state/replica/plugins/` - Validated Python plugins installed by Replica.
- `~/.local/state/replica/custom_modules.json` - Runtime registry for generated QML panels.
- `~/.local/state/replica/backups/` - Backups created before applying repository changes.

## Useful Commands

```bash
nix run .#flake-audit
nix run .#flake-audit -- --check
sudo nixos-rebuild switch --flake .#sicily
```
