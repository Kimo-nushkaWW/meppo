# Replica Architecture Contract

## Three-Head Architecture
1. **Conversational Head (`call_flash_chat` on `gemini-3.1-flash-lite`)**:
   - Fast natural-language responses and live progress narration (`describe_active_background_progress`) while background helpers run.
   - Never used for coding or repository mutations.
2. **Main Architect Head (`architect_engine.py` on `gemini-4-helium` / `gemini-3-flash-preview`)**:
   - Plans and executes multi-step engineering tasks, inspects code/logs/APIs, edits files via `propose_config`, creates reusable tools via `propose_tool`, and runs commands via `propose_shell`.
3. **Parallel Helpers (`start_background_job` & `spawn_helpers`)**:
   - Long tasks run asynchronously in background jobs (`~/.local/state/replica/jobs/<job_id>/`) without blocking chat.
   - Complex multi-part tasks can fan out up to 4 isolated parallel workers in `replica/workspace/helpers/<id>/` via `spawn_helpers`.

## Autonomous Workshop & Approval Boundaries
- **Auto-applied without manual confirmation**:
  - Any new or updated files under `replica/workspace/` (including `helpers/` and `tools/`).
  - Custom QML panel widgets `replica/modules/Custom*.qml` and `replica/state/custom_modules.json` (automatically verified offscreen via `freefall.py` + Gemini Vision before activation).
  - Companion bridge scripts `replica/*_bridge.py` and reusable tools via `propose_tool`.
  - Background repo services launched via `propose_shell` with trailing `&` (`systemd-run --user` unit `replica-bg-*.service`).
- **Requires explicit user confirmation (`Approve`)**:
  - Core shell/runtime files (`replica/shell.qml`, `replica/ScreenOverlay.qml`, `replica/AssistantController.qml`, `replica/runtime_server.py`, `replica/voice_worker.py`, `replica/architect_*.py`).
  - System and Home Manager Nix configurations (`*.nix`, `niri/config.kdl`).
  - One-shot system shell commands without `&` or outside `~/meppo`.

## Free Wake-Up & External Triggers (`wake`)
- Any script, widget, or delayed timer can send `{"cmd":"wake","source":"...","prompt":"...","payload":{},"delay_sec":0}` to `/tmp/replica.sock` to trigger a background job (rate-limited per source).
