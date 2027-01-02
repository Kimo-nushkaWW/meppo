# Sicily NixOS Flake

Personal NixOS flake for x86_64 desktops and laptops running Niri, Home Manager, and a Quickshell-based Replica shell. Replica is a voice and chat desktop assistant, automation layer, and self-extending workspace runtime inspired by *World Trigger*.

## Three-Head Architecture

Replica pairs a Quickshell overlay (`replica/shell.qml`) with a resident Python runtime (`replica/runtime_server.py`):

1. **Conversational Head (`call_flash_chat` on `gemini-3.1-flash-lite`)**:
   - Handles fast natural-language chat and live progress narration while background helpers run, without touching repository files.
2. **Main Architect Head (`replica/architect_engine.py` on `gemini-4-helium` / `gemini-3-flash-preview`)**:
   - Plans multi-step engineering tasks, inspects code and APIs, stages validated edits via `propose_config`, registers reusable tools via `propose_tool`, and runs commands via `propose_shell`.
3. **Parallel Helpers (`start_background_job` & `spawn_helpers`)**:
   - Executes long tasks asynchronously under `~/.local/state/replica/jobs/<job_id>/` without blocking chat, and fans out up to 4 isolated workers in `replica/workspace/helpers/<id>/`.

## Autonomous Workshop & Approval Boundaries

- **Applied automatically without manual confirmation**:
  - Any scripts, services, or prototypes under `replica/workspace/` (including `helpers/` and `tools/`).
  - Custom QML panel widgets `replica/modules/Custom*.qml` and `replica/state/custom_modules.json`, verified offscreen via `replica/freefall.py` + Gemini Vision before activation.
  - Companion bridge scripts `replica/*_bridge.py` and reusable tools via `propose_tool`.
  - Background workspace services launched via `propose_shell` with trailing `&` (`systemd-run --user` unit `replica-bg-*.service`).
- **Requires explicit confirmation (`Approve`)**:
  - Core shell and runtime files (`replica/shell.qml`, `replica/ScreenOverlay.qml`, `replica/AssistantController.qml`, `replica/runtime_server.py`, `replica/voice_worker.py`, `replica/architect_*.py`).
  - NixOS and Home Manager configurations (`*.nix`, `niri/config.kdl`).
  - One-shot system commands without trailing `&` or outside `~/meppo`.

## Socket Wake-Up (`wake`)

External watchers, scripts, or delayed timers can send `{"cmd": "wake", "source": "...", "prompt": "...", "payload": {}, "delay_sec": 0}` to the runtime Unix socket (`~/.local/state/replica/runtime.sock`) to trigger a rate-limited background job.

## Repository Layout

- `flake.nix`, `configuration.nix`, `home.nix` — System and Home Manager entry points for `sicily` and `ninkear`.
- `hosts/` — Per-host hardware and environment configurations (`sicily` desktop, `ninkear` laptop).
- `modules/system/`, `modules/home/` — Modular NixOS and Home Manager configuration modules.
- `niri/` — Niri compositor layout, keybindings, and Matugen color templates (`matugen/`).
- `replica/` — Quickshell UI (`shell.qml`, `ScreenOverlay.qml`, `AssistantController.qml`, `modules/`), Python runtime (`runtime_server.py`, `voice_worker.py`, `architect_*.py`, `capability_broker.py`, `toolbox.py`, `freefall.py`, `system_observer.py`), reference docs (`replica/docs/`), and autonomous workshop (`replica/workspace/`).
- `tools/flake-audit.py` — Local dependency graph and structural audit tool (`nix run .#flake-audit`).
