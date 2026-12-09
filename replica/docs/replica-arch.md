# Replica architecture
Read this before adding voice behavior, capabilities, Python plugins, or Quickshell
widgets. Follow the existing intent flow instead of adding ad-hoc string checks.
## Main process boundaries
```text
microphone / socket command
  -> replica/voice_worker.py
  -> replica/runtime_server.py
  -> replica/capability_broker.py
  -> argv process or UI event
  -> Quickshell client
```
`voice_worker.py` owns capture, STT, fast intent routing, architect escalation, and
pending confirmations. `runtime_server.py` owns the local socket/runtime state and
publishes events. `capability_broker.py` validates and executes narrow desktop actions.
## Add a semantic voice command
For a new class of phrases, change all three layers deliberately:
1. Add the intent schema and examples to `FAST_SYSTEM_PROMPT` in `voice_worker.py`.
2. Teach `ReplicaRuntime.voice_event()` in `runtime_server.py` how to handle/publish it.
3. Add strict validation and execution in `CapabilityBroker.execute()` in `capability_broker.py`.
Do not add a loose `if "word" in text` rule to simulate semantic understanding. The
fast model returns JSON and escalation exists for anything beyond its explicit schema.
Example intent contract:
```json
{"intent":"media","action":"play-pause"}
```
The prompt must constrain valid `action` values. The broker must reject every other
value. Runtime event code must not bypass broker validation for desktop effects.
## Fast router
`FAST_SYSTEM_PROMPT` is a tightly scoped JSON-only contract. Its known intents include
volume, media, app, Niri, UI, record, search, reply, and escalation. `parse_fast_intent`
first gives approved plugins a chance to match, then routes the remaining text through
the fast model and validation path.
When adding examples:
```python
'- {"intent": "ui", "target": "notifications" | "launcher" | "clock" | "modules"}\n'
```
Keep the JSON shape consistent with the code that consumes it. An LLM prompt change
without parsing/validation support causes a user-facing failed action.
## Runtime dispatch
`ReplicaRuntime.voice_event(event, **data)` receives worker events. For `result`
events it handles special runtime concerns, then invokes:
```python
executed, error = self.capability_broker.execute(data)
```
It publishes errors to connected Quickshell clients and can speak textual results.
New effects should travel as data fields in a validated intent rather than reaching
into a QML object from a worker thread.
## Capability broker
`CapabilityBroker` is the enforcement point for OS actions. It converts validated
intents to argv tuples and starts them with `subprocess.Popen`, never a shell.
```python
if kind == "niri":
    valid, operation = self.validate_niri_action(intent.get("action"), intent.get("target"))
    if not valid:
        return False, str(operation)
    return self._spawn(("niri", "msg", "action", operation.action))
```
Add a validator first. Bound numeric inputs, enum values, argv length, and executable
resolution. Do not let a new voice field become a shell command. Use a confirmation
hash for intentionally general `run_command` operations.
## Architect path
Unknown configuration and development tasks escalate to the 14B architect in
`architect_engine.py`. It reads a bounded README map, uses `read_file`/`search_code`,
stages edits, checks source hashes, then applies them with backups after confirmation.
The architect must inspect `replica/docs/` for unfamiliar stack APIs. It uses plans
before inspection and never assumes a third-party Python package exists in the Nix
runtime.
## Plugins
Approved plugin files live outside the repository:
```text
~/.local/state/replica/plugins/<name>.py
```
Each plugin exposes exactly this interface:
```python
def handle(text: str) -> dict | None:
    if text.lower() == "open terminal":
        return {"intent": "app", "target": "kitty"}
    return None
```
`run_installed_plugins` delegates to `capability_broker.run_installed_plugins`, which
runs each plugin through `plugin_runner.py` in a separate isolated interpreter with a
timeout. Plugins return an intent; they do not execute arbitrary commands themselves.
Keep plugin code dependency-free unless that dependency is explicitly added to Nix.
## Voice macros
Voice macros are stored at:
```text
~/.local/state/replica/skills.json
```
They are for a small sequence of existing GUI app actions. A macro is not a mechanism
for modifying Replica internals, adding loops, or hiding shell scripts. Changes to
runtime behavior belong in the source chain described above.
## Quickshell widget hub
Built-in modules live in `replica/modules/`; `shell.qml` owns `modulesRegistry`.
`ModuleHub.qml` enables/pins entries, and `ScreenOverlay.qml` selects a panel for the
active screen. State is persisted in `~/.local/state/replica/modules.json`.
Generated widgets are written as:
```text
replica/modules/Custom<Name>.qml
~/.local/state/replica/custom_modules.json
```
`shell.qml` watches the custom metadata with `FileView`, merges it into the registry,
and renders it through the same hub. Metadata supplies id, title, description, width,
height, enabled state, and pinned state.
## Widget contract
Generated QML has a `ColumnLayout` root and a close signal:
```qml
import QtQuick
import QtQuick.Layouts
ColumnLayout {
    signal closeRequested()
    Keys.onEscapePressed: closeRequested()
}
```
The widget should render content only. It must not create its own `ShellRoot`, own a
fullscreen `PanelWindow`, or assume a fixed physical output. The overlay supplies
screen placement, focus behavior, size, and close routing.
## Safe extension checklist
1. Read the relevant source and stack guide before naming an API.
2. Define the exact JSON intent in the fast prompt.
3. Validate it in the broker before process/UI effects.
4. Publish it through `ReplicaRuntime.voice_event()`.
5. Test rejection cases as well as the happy path.
