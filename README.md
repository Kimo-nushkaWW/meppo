# Sicily NixOS Flake

Personal NixOS flake for an x86_64 desktop running Niri, Home Manager and a Quickshell-based Replica shell. Replica is inspired by Replica from *World Trigger* and is a local voice assistant, desktop control layer and self-extending workspace interface for this machine.

The project is intentionally local-first: speech recognition and the fast router run on the desktop; the architect uses a cloud API, while Replica can control the session, inspect the repository, propose changes and add approved plugins or QML panels.

## What Replica Does

Replica combines a Quickshell UI with a resident Python runtime:

1. `replica/runtime_server.py` is a persistent systemd user daemon. It owns the Unix socket, turns worker output into JSON-lines events and coordinates TTS, context and observation.
2. `replica/AssistantController.qml` connects to that socket, sends commands, presents state/context/confirmation feedback and persists the last 30 completed interactions in `~/.local/state/replica/history.json`.
3. `replica/voice_worker.py` records audio through PipeWire, transcribes it with Whisper and routes recognized text through a fast 3B parser or the architect.
4. Common desktop commands are handled quickly: volume, media, applications, Niri window actions, recording, panels and local file search.
5. Unknown requests, feature ideas, complaints about Replica and development requests are escalated to the stronger architect model; actions that change the system, repository or Replica itself require a spoken confirmation before they are applied.

The architect can also ask for repository files listed in this README or retrieve documentation from the web before producing a final action. This keeps the README useful as both human documentation and a compact map for the architect.

## Assistant Workflow

The fast router is optional; the architect uses the configured cloud provider pool:

- Fast router: port `11435`.
- Architect: cloud API, configured through the runtime environment.
- Whisper model: `~/.local/share/replica/models/ggml-small.bin`.

The architect supports these action types:

- `propose_shell` - propose a one-time Linux command and wait for confirmation.
- `interview` - ask for missing personal preferences before designing a feature.
- `propose_plugin` - create a Python plugin with `handle(text: str) -> dict | None`.
- `propose_config` - replace exact text fragments in one or more files under the home directory after validating the complete change set.
- `propose_qml` - create a panel widget for the Replica module hub.
- `read_file` and `web_search` - gather code or documentation context before making a proposal.

Configuration and code edits are staged as one in-memory change set, validated and only then applied. Niri KDL, Nix, Python and QML files have format-specific validation when the corresponding tools are available. Before applying a repository change, Replica verifies each source SHA-256 and saves a timestamped copy under `~/.local/state/replica/backups/`.

## Custom Plugins And Widgets

Approved Python plugins are stored in `~/.local/state/replica/plugins/` and loaded dynamically when voice input is processed. A plugin should expose `handle(text: str)` and return either a Replica intent dictionary or `None` when it does not match the input. Python syntax is checked before a plugin is saved.

An approved QML widget is written to `replica/modules/Custom<Name>.qml` and registered in `~/.local/state/replica/custom_modules.json`. `replica/shell.qml` watches that JSON file, merges custom entries into the module registry and makes them available to `ModuleHub.qml`. The metadata stores the module id, title, description, dimensions and enabled/pinned state. Generated panels can therefore be opened, enabled and pinned through the same hub as built-in modules.

For generated panels, the expected root shape is a `ColumnLayout` with a `closeRequested()` signal and Escape-key handling. The generated code is checked with `qmllint` when it is installed.

### UI Modules

- `replica/modules/CustomChat.qml` - Text interface for interacting with Replica, viewing history, and system status.

## Multi-Host Architecture (`sicily` Desktop & `ninkear` Laptop)

This repository manages two NixOS machines under `hosts/`:
- `sicily` (`hosts/sicily/hardware-configuration.nix`): Main AMD desktop with dual monitors, LACT GPU tuning, Jellyfin, Steam, and a local fast router.
- `ninkear` (`hosts/ninkear/hardware-configuration.nix`): Ninkear A15 Pro laptop (Ryzen 5 5500U, Radeon Vega 7, 16GB RAM, single `eDP-1` 1080p display, touchpad gestures, `brightnessctl`, `zramSwap`).
- Cross-device file transfer: `send-to <path>` transfers files directly to `~/Drop/` on the peer machine (`sicily.local` <-> `ninkear.local`) over SSH/rsync, or via `localsend`.
- Cross-device config sync: validate both hosts with `check-all` and push via `sync-push`; `sicily` pulls updates automatically via `meppo-git-pull.timer`.

## Repository Map

- `.gitignore` - Ignores generated theme and local audit output.
- `LICENSE` - Project license.
- `flake.nix` - Declares flake inputs, both NixOS configurations, and the local flake audit tool.
- `flake.lock` - Pins all flake inputs to exact revisions.
- `configuration.nix` - Main NixOS configuration and system-wide packages.
- `hosts/sicily/hardware-configuration.nix`, `hosts/ninkear/hardware-configuration.nix` - Per-host filesystems and detected hardware settings.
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
- `niri/colors.kdl` - Tracked fallback included before Matugen generates runtime colors.

### Matugen

- `matugen/config.toml` - Matugen input/output paths and Kitty reload hook.
- `matugen/templates/colors.json` - Quickshell color data template.
- `matugen/templates/kitty-colors.conf` - Kitty color template.
- `matugen/templates/niri-colors.kdl` - Niri focus-ring color template.

### Replica Quickshell

- `replica/AssistantController.qml` - Socket client and UI state owner; handles runtime events, context labels, confirmation state and the persistent 30-item interaction history.
- `replica/ReplicaAvatar.qml` - Draws and animates the avatar; its accent reflects listening, processing, speaking and pending confirmation.
- `replica/shell.qml` - Replica root, module registry, global state, IPC and screen variants; forwards assistant state into each overlay.
- `replica/ScreenOverlay.qml` - Hosts the avatar, orbital tray container, expanded panels and on-demand history popover; manages overlay focus and Escape/click-outside closing.
- `replica/RecordingController.qml` - Screen recording state and stop-process control.
- `replica/NiriWatcher.qml` - Watches Niri events and moves Replica away from windows.
- `replica/NotificationManager.qml` - Receives, stores and plays sounds for notifications.
- `replica/NotificationToast.qml` - Renders the latest notification bubble.
- `replica/sounds/notify.wav` - Notification sound asset.
- `replica/modules/ClockPanel.qml` - Clock, timer and stopwatch panel.
- `replica/modules/LauncherMenu.qml` - Application search and launcher panel.
- `replica/modules/ModuleHub.qml` - Module enable/pin management panel.
- `replica/modules/NotificationPanel.qml` - Notification history panel.
- `replica/modules/OrbitalTray.qml` - Animated rotating orbit around the avatar; hosts the status/history chip, clock and system tray icons, and pauses rotation on hover.

### Replica AI Runtime

- `replica/runtime_server.py` - Persistent `replica-runtime` systemd user daemon. It exposes a private Unix socket and publishes JSON-lines `state`, `context`, `confirmation_required`, `proactive`, `result` and `error` events.
- `replica/voice_worker.py` - Voice loop: PipeWire capture, Whisper transcription, fast 3B parsing/routing, context capture and escalation to the architect.
- `replica/architect_engine.py` - Cloud architect: gathers bounded repository context, prepares batch edits, verifies source SHA-256 before applying them, writes `evolution_log.json` and selects relevant lessons from `lessons.json`.
- `replica/docs/` - Local architect references:
  - `niri.md` - active KDL, IPC, workspace/window rules and Wayland clipboard.
  - `quickshell.md` - verified QML imports, surfaces, processes and widget-hub contract.
  - `pipewire-audio.md` - PipeWire/Pulse virtual microphone, mix and `pw-cat` recipes.
  - `nixos-hm.md` - declared Nix packages, user service, Python and search services.
  - `replica-arch.md` - runtime intent contracts, staging, plugins, macros and core APIs.
  - `desktop-tools.md` - recording, screenshots, clipboard, notifications and Matugen workflow.
  - `system-hardware.md` - AMD/GPU, Bluetooth/PipeWire and observer boundaries.
  - `external-packages.md` - flake integrations, package wrappers, dictionaries and Docker.
  - `karpathy-coding.md` - focused implementation guidelines.
  - `systematic-debugging.md` - investigation workflow.
  - `verification-checklist.md` - verification before reporting results.
- `replica/context_broker.py` - Caches the active Niri window and retrieves Wayland primary selection and clipboard text only when a request needs context.
- `replica/capability_broker.py` and `replica/plugin_runner.py` - Validate and execute narrow desktop actions; user plugins run one-shot in an isolated subprocess.
- `replica/toolbox.py` - Orthogonal bounded tools for project checks (Python/Go/QML/Nix/SVG), parallel verification, Git history and rollback previews, PDF/log/SQLite/table inspection, image artifact previews, local API probes and Niri desktop snapshots.
- `replica/tool_registry.py` and `replica/tool_runner.py` - Confirmation-gated reusable tools created by Replica, sandbox-tested before installation and loaded into future architect contexts.
- `replica/tts_engine.py` - Piper TTS queue, sentence shaping, optional `sox` voice filter and barge-in cancellation.
- `replica/system_observer.py` - Proactively monitors temperatures, failed services, resource pressure and Python syntax in the Replica repository.
- `replica/capability_evolution_smoke_test.py` - Standalone smoke test for macro limits, plugin timeouts, staged-edit hash protection, backups and lesson selection.
- `replica/test_system_observer.py` - Unit tests for observer metrics, duplicate/quiet-mode suppression and changed-file syntax-error reporting.
- `~/.local/state/replica/skills.json` - User-created voice skills and macros.
- `~/.local/state/replica/plugins/` - Validated Python plugins installed by Replica (reads are subject to sensitive-path restrictions; never place plugins inside `~/meppo/plugins/`).
- `~/.local/state/replica/tools/` and `~/.local/state/replica/tools.json` - Persistent sandbox-tested architect tools; each entry can be enabled, disabled or deleted through a confirmation-gated `manage_tool` action.
- `~/.local/state/replica/custom_modules.json` - Runtime registry for generated QML panels.
- `~/.local/state/replica/backups/` - Backups created before applying repository changes.
- `~/.local/state/replica/evolution_log.json` - Audit trail for applied repository edits, including hashes, backups and rollback commands.
- `~/.local/state/replica/history.json` - Last 30 requests, captured context labels and outcomes, viewable from the Context Chip.
- `~/.local/state/replica/lessons.json` - Persisted lessons from rejected or failed architect proposals, selected by relevance for later tasks.
- `~/.local/state/replica/observer_config.json` - Persistent thresholds, polling interval and quiet-mode settings for `SystemObserver`.

## Useful Commands

```bash
nix run .#flake-audit
nix run .#flake-audit -- --check
sudo nixos-rebuild switch --flake .#sicily
```
