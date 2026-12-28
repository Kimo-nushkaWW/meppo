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

### Intent contracts actually accepted

The fast model can emit these schemas. `search` and `open_file` are resolved in
`voice_worker.py`; the rest either receive special runtime handling or pass through
the broker. `escalate` is deliberately not an OS action.

```text
volume(action=up|down|mute|unmute|set, value=number for set)
media(action=play-pause|next|previous)
app(target or argv)
open_file(app=codium, query=string)
niri(action=close-window|fullscreen-window|focus-workspace|move-window-to-workspace,
     target=1..100 for workspace actions)
ui(target=notifications|launcher|clock|modules)
tts(enabled=bool, text=string)
loopback_mic(enabled=bool, text=string)
observer_status(text=string) | observer_quiet(enabled=bool, text=string)
record(mode=screen|mic) | search(query=string) | reply(text=string) | escalate
```

`CapabilityBroker.execute()` permits `app`, `niri`, confirmed `run_command`,
`macro`, `volume`, `media`, `record`, `reply`, plus no-op `none`/`ui`/`search`.
Its macro actions are limited to at most eight items whose intents are only `app`,
`volume`, `media`, `niri`, `record`, `ui`, or `reply`. `run_command` rejects shell
syntax and consumes a matching confirmation SHA-256 within its TTL.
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
Unknown configuration and development tasks escalate to the cloud architect in
`architect_engine.py`. It reads a bounded README map, uses `read_file`/`search_code`,
stages edits, checks source hashes, then applies them with backups after confirmation.
The architect must inspect `replica/docs/` for unfamiliar stack APIs. It uses plans
before inspection and never assumes a third-party Python package exists in the Nix
runtime.

### Root-cause investigation contract

Bug reports that describe a failed, reverting, or non-switching action follow a
three-layer investigation before a proposal is accepted. The architect reads the
complete target file, including status reads, writes or transitions, and its callers.
It then searches the whole repository for consumers, replaced commands, and
`modules/system/*.nix` declarations. For hardware, power, network, or service bugs it
also runs the read-only environment diagnostic. That diagnostic records active
daemons and utilities, the CPU policy, the current uid, and available polkit or
non-interactive sudo permissions.

The proposal carries this evidence into local pre-validation and the staged-diff
review. A `try/except` that only hides an error, a getter-only change for a broken
write path, and a patch that ignores the active daemon or user privilege boundary
are rejected with a concrete missing-context message. Replacing a system daemon
requires checking every old CLI consumer in `replica/`, QML, Python, and the NixOS
modules for both `sicily` and `ninkear`.

### Architect-only intents and exact staging rule

`ARCHITECT_PROMPT` additionally permits `web_search`, `read_file`, `search_code`,
`file_outline`, `propose_shell`, `interview`, `propose_plugin`, `propose_config`,
`propose_qml` and `propose_skill` (or ordinary `reply`). It must
start by returning a short `thought` and a 1–3 step `plan` before its first intent.

Group dependent changes in one `propose_config` batch. Each change uses one mode:
exact `old_block`/`new_block` (or `old_text`/`new_text`), line replacement,
`insert_after_line`, or `create_file` with `new_text`. Read existing files in the
current session first. Projects under `~` are supported, subject to protected paths;
source hashes are checked again before applying, with backups and an evolution log.
Validation checks the complete staged result; availability and scope of syntax checks
vary by file type. Do not bypass validators.

### Tools and boundaries

`replica/toolbox.py` is the orthogonal read-only toolbox for work that should not
be encoded as a one-off shell command.  Its registry separates responsibilities:

- `project_check` selects a bounded Python, Go, QML, Nix or SVG verification profile;
- `parallel_checks` runs up to six independent project checks with isolated result
  records, so a long QML check does not hide a failed Python test;
- `git_history` reads status/diff/history and produces a rollback preview.  The
  `rollback` intent is a separate confirmation-gated action and restores only the
  latest evolution batch after backup/hash checks;
- `inspect_document` reads text, logs, CSV, JSON, SQLite (read-only connection)
  and PDF text when `pdftotext` is installed;
- `preview_artifact` validates SVG and exposes image metadata as an attachment,
  which the Quickshell chat already renders inline;
- `desktop_snapshot` reads Niri windows/workspaces and only reads the clipboard
  when the request explicitly enables it.
- `probe_local_api` performs bounded GET/HEAD checks against localhost or private
  LAN names for temporary services and health endpoints.

`replica/tool_registry.py` handles capabilities that Replica discovers are worth
keeping.  A `propose_tool` contains a complete Python, Go or shell implementation
with a JSON input/output contract.  The architect must run `sandbox_tool` first;
the engine also refuses an untested proposal and performs a defensive sandbox run
when needed.  After one user approval, the implementation and metadata are stored
under `~/.local/state/replica/tools/`, enabled, and appended to every future
architect context.  `tool_call` invokes an enabled entry, while `manage_tool`
requires approval to enable, disable or delete it.  These tools are separate from
phrase-matching voice plugins: a plugin recognizes input, a persistent tool does
reusable work for the architect.

All toolbox paths are constrained to `~/meppo` (or Replica state for an artifact
or document), subprocesses receive argv directly, and outputs are bounded.  Add a
new capability to the registry and `execute_tool` first, then add its JSON contract
to `architect_prompt.py`; do not grow a free-form command list in the prompt.

- `read_file`/`read_files`: up to eight paths, numbered bounded output; continue
  from the next line when truncated. `list_dir` lists entries; `search_code` searches
  regexes and `file_outline` summarizes structure.
- Absolute readable paths include home, `/nix/store` and system wrappers such as
  `/run/current-system/sw/bin`; sensitive paths and filenames are blocked, including
  credentials and `~/.config/replica`. Permissions still apply. Never assume this
  filename-based protection detects every secret in otherwise readable files.
- `run_readonly` accepts one allowlisted argv command, with limited environment
  overrides, no shell operators; `fetch_url` retrieves public HTTP(S) pages and
  `web_search` finds sources. `inspect_system` provides targeted diagnostics;
  `inspect_screen` observes the screen and `qa_widget` checks supported widgets.
- `propose_shell` requests confirmation for one simple command; it must not launch
  interactive GUI applications or lock screens. Use `propose_skill` for existing GUI
  app actions. `propose_plugin` proposes a Python `handle(text)` plugin;
  `propose_qml` proposes a registered widget; all require confirmation.
- `validate_investigation` applies heuristics to bug reports; system bugs require
  environment evidence and service search, and getter-only or error-hiding patches
  can be rejected. Nix changes are evaluated in a disposable snapshot for both
  hosts with `nix eval`; rendered Niri configurations and host isolation are checked.
  Validation is not a substitute for diagnosing the actual host.

Key interfaces (do not invent alternate names):

```python
run_architect_session(user_text, dialog_history, stop_fast_cb, start_fast_cb, ...)
validate_and_stage_config(rel_path, old_text="", new_text="", start_line=None,
                          end_line=None, insert_after_line=None, create_file=False)
apply_staged_config(full_path, updated_content, source_sha256)
search_code(query, path="", context_lines=3, _read_in_session=None)
file_outline(rel_path)
web_search_docs(query)
```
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

The runner invokes every eligible `plugins/*.py` once as
`python -I plugin_runner.py <absolute-plugin>` with JSON `{"text": "..."}` on
stdin, an 8 KiB request cap, a two-second timeout and a minimal environment. It only
accepts a returned dict whose `intent` is in the macro allowlist. Plugin filenames
starting with `_` are skipped.
## Voice macros
Voice macros are stored at:
```text
~/.local/state/replica/skills.json
```
They are for a small sequence of existing GUI app actions. A macro is not a mechanism
for modifying Replica internals, adding loops, or hiding shell scripts. Changes to
runtime behavior belong in the source chain described above.

`skills.json` is a JSON array. Existing triggers are lowercased and replace an older
entry with the same trigger. The required minimal shape is:

```json
[{"trigger":"открой терминал","desc":"Open Kitty",
  "actions":[{"intent":"app","target":"kitty"}]}]
```

## Core map and methods

| Module | Owner / public methods |
| --- | --- |
| `runtime_server.py` | Unix JSON-lines server; `ReplicaRuntime.handle_command`, `voice_event`, `publish`, `start_recording`, `serve`, `stop`. Socket defaults to `$XDG_STATE_HOME/replica/runtime.sock`; commands are `start`, `stop`, `cancel`, `text_input`, `llm_on`, `llm_off`, `tts_on`, `tts_off`, `status`, `quiet_on`, `quiet_off`, `ping`. |
| `voice_worker.py` | PipeWire capture, `listen_and_transcribe`, `parse_fast_intent`, `process_with_ai`, fast model lifecycle and architect delegation. |
| `architect_engine.py` / `architect_prompt.py` | Cloud model session and JSON-only architect policy. |
| `architect_staging.py` / `architect_tools.py` | Validated staging/apply/plugin-QML writes; bounded repository read/search, SearXNG search and lessons. |
| `capability_broker.py` | Intent validation and argv-only process launch; one-shot isolated plugin dispatch. |
| `context_broker.py` | Cached Niri focused window and on-demand normal/primary selections via `get_context_snapshot`. |
| `tts_engine.py` | `TTSEngine.speak`, `stop_speaking`, `set_loopback_enabled`, Piper/PipeWire queue and optional Sox filter. |
| `system_observer.py` | `SystemObserver.start`, `stop`, `collect_metrics`, `status_report`, `set_quiet_mode`; checks temperatures, RAM, disks, failed user units and changed Python/QML syntax. |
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

## Универсальные навыки (skills.json) и окружение пользователя
- `skills.json` поддерживает как GUI/медиа-действия (`app`, `volume`, `media`, `niri`, `record`, `ui`, `reply`), так и безопасные шаги `run_command` (одиночные команды без shell-операторов `|`, `&&`, `;`, `>`, которые при вызове навыка автоматически проходят через подтверждение пользователя).
- Для сложной логики с ветвлениями, парсингом вывода или сетевыми запросами используй `propose_plugin`.
- Перед генерацией любого навыка или команды проверяй `modules/home/*.nix`: интерактивные функции и алиасы `fish` не являются исполняемыми файлами в `PATH` и должны разворачиваться в явные бинарники с аргументами.
