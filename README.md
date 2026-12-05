# Sicily NixOS Flake

Personal NixOS flake for an x86_64 desktop running Niri, Home Manager and a Quickshell-based Replica shell. Replica is inspired by Replica from *World Trigger* and is intended to grow into a local voice assistant for this machine.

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

## Useful Commands

```bash
nix run .#flake-audit
nix run .#flake-audit -- --check
sudo nixos-rebuild switch --flake .#sicily
```
