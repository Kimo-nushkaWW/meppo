#!/usr/bin/env python3
"""Fast smoke tests for Replica's capability and evolution safeguards."""

import json
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))

import architect_engine
import architect_staging
import architect_tools
import architect_validation
import computer_use
import freefall
import screen_overlay_helper
from atomic_json import atomic_update_json
from process_utils import stop_process_group
from capability_broker import CapabilityBroker, run_installed_plugins
import runtime_server
import voice_worker


def test_macro_validation() -> None:
    broker = CapabilityBroker()
    assert broker.validate_macro_actions([{"intent": "app", "target": "true"}] * 8)[0]
    assert not broker.validate_macro_actions([{"intent": "shell", "cmd": "id"}])[0]
    assert not broker.validate_macro_actions([{"intent": "reply"}] * 9)[0]


def test_shell_policy_and_repository_boundaries() -> None:
    broker = CapabilityBroker()
    assert not broker.validate_run_command("echo swaylock")[0]
    assert not broker.validate_run_command("quickshell --version")[0]
    assert broker.validate_run_command("echo ok")[0]
    assert architect_tools._resolve_repo_file("/tmp/not-a-repository-file") is None
    assert "недоступна" in architect_tools.search_code("needle", "/tmp")


def test_split_modules_keep_engine_path_overrides(temp_dir: Path) -> None:
    project = temp_dir / "split-project"
    project.mkdir()
    (project / "sample.py").write_text("value = 1\n", encoding="utf-8")
    old_repo_dir = architect_engine.REPO_DIR
    old_state_dir = architect_engine.STATE_DIR
    try:
        architect_engine.REPO_DIR = str(project)
        architect_engine.STATE_DIR = str(temp_dir / "state")
        assert architect_tools._resolve_repo_file("sample.py") == str(project / "sample.py")
        assert architect_staging._cfg("STATE_DIR", architect_staging.STATE_DIR) == str(temp_dir / "state")
    finally:
        architect_engine.REPO_DIR = old_repo_dir
        architect_engine.STATE_DIR = old_state_dir


def test_plugin_timeout(temp_dir: Path) -> None:
    plugins = temp_dir / "plugins"
    plugins.mkdir()
    (plugins / "hang.py").write_text(
        "import time\ndef handle(text):\n    time.sleep(5)\n    return {'intent': 'reply'}\n",
        encoding="utf-8",
    )
    started = time.monotonic()
    assert run_installed_plugins("test", str(plugins), timeout=0.2) is None
    assert time.monotonic() - started < 1.5


def test_confirmation_requires_an_unambiguous_reply() -> None:
    old_pending = voice_worker.pending_item
    old_save_plugin = architect_engine.save_validated_plugin
    old_delegate = voice_worker.delegate_to_architect
    old_send_event = voice_worker.send_event
    old_save_lesson = architect_engine.save_lesson
    installed = []
    lessons = []
    delegated = []
    try:
        architect_engine.save_validated_plugin = lambda name, code: (installed.append(name) is not None, "installed")
        architect_engine.save_lesson = lessons.append
        voice_worker.delegate_to_architect = lambda text, request_context=None: delegated.append(text) or {"intent": "reply", "text": "clarify"}
        voice_worker.send_event = lambda *args, **kwargs: None
        voice_worker.pending_item = {"intent": "propose_plugin", "name": "demo", "code": "pass"}
        assert "Действие отменено" in voice_worker.process_with_ai("давай не будем")["text"]
        assert installed == []
        assert lessons and delegated == []
        voice_worker.pending_item = {"intent": "propose_plugin", "name": "demo", "code": "pass"}
        assert voice_worker.process_with_ai("да")["text"] == "installed"
        assert installed == ["demo"]
    finally:
        voice_worker.pending_item = old_pending
        architect_engine.save_validated_plugin = old_save_plugin
        voice_worker.delegate_to_architect = old_delegate
        voice_worker.send_event = old_send_event
        architect_engine.save_lesson = old_save_lesson


def test_config_continuation_starts_next_stage_and_stops_at_depth_limit() -> None:
    old_pending = voice_worker.pending_item
    old_history = voice_worker.chat_history
    old_run_session = architect_engine.run_architect_session
    old_apply = architect_engine.apply_staged_changes
    old_send_event = voice_worker.send_event
    calls = []
    try:
        voice_worker.chat_history = []
        voice_worker.send_event = lambda *args, **kwargs: None
        architect_engine.apply_staged_changes = lambda *_args: (True, "applied")

        def run_session(text, *_args, **kwargs):
            calls.append((text, kwargs, _args))
            return {
                "intent": "propose_config",
                "desc": "Подключить команду",
                "_staged_list": [("next.py", "/tmp/next.py", "value = 2\n", "hash")],
                "_changes": [],
            }, []

        architect_engine.run_architect_session = run_session
        voice_worker.pending_item = {
            "intent": "propose_config",
            "desc": "Добавить функцию",
            "_staged_list": [("first.py", "/tmp/first.py", "value = 1\n", "hash")],
            "_changes": [],
            "_continuation_task": "Добавь функцию и команду",
            "_continuation_plan": ["Добавить функцию", "Подключить команду"],
            "_applied_steps": [],
            "_continuation_depth": 0,
        }
        result = voice_worker.process_with_ai("да")
        assert result["intent"] == "reply"
        assert voice_worker.pending_item["desc"] == "Подключить команду"
        assert len(calls) == 1
        continuation_text, continuation_args, positional = calls[0]
        assert continuation_text == "Добавь функцию и команду"
        assert "Исходная задача пользователя: Добавь функцию и команду" in positional[3]
        assert continuation_args["_continuation_task"] == "Добавь функцию и команду"
        assert continuation_args["_applied_steps"] == ["Добавить функцию"]
        assert continuation_args["_continuation_depth"] == 1

        voice_worker.pending_item = {
            "intent": "propose_config",
            "desc": "Последний этап",
            "_staged_list": [("last.py", "/tmp/last.py", "value = 3\n", "hash")],
            "_changes": [],
            "_continuation_task": "Добавь функцию и команду",
            "_continuation_depth": 3,
        }
        assert voice_worker.process_with_ai("да")["text"] == "applied"
        assert len(calls) == 1
    finally:
        voice_worker.pending_item = old_pending
        voice_worker.chat_history = old_history
        architect_engine.run_architect_session = old_run_session
        architect_engine.apply_staged_changes = old_apply
        voice_worker.send_event = old_send_event


def test_recording_completion_keeps_a_new_request_id() -> None:
    runtime = runtime_server.ReplicaRuntime.__new__(runtime_server.ReplicaRuntime)
    runtime.command_lock = threading.Lock()
    old_listen = voice_worker.listen_and_transcribe
    try:
        voice_worker.listen_and_transcribe = lambda: None
        runtime.active_request_id = "new-request"
        runtime._run_recording("cancelled-request")
        assert runtime.active_request_id == "new-request"
    finally:
        voice_worker.listen_and_transcribe = old_listen


def test_cancel_drains_request_before_accepting_text() -> None:
    runtime = runtime_server.ReplicaRuntime.__new__(runtime_server.ReplicaRuntime)
    runtime.command_lock = threading.Lock()
    runtime.active_request_id = "original"
    runtime.request_thread = threading.current_thread()
    runtime.awaiting_confirmation = True
    runtime.context_label = "context"
    runtime.state = "cancelling"
    runtime.cancel_event = threading.Event()
    runtime.tts = type("Tts", (), {"stop_speaking": lambda self: None, "is_active": lambda self: False})()
    events = []
    runtime.publish = lambda event, rid=None, **data: events.append((event, rid, data))
    with patch.object(voice_worker, "cancel_current_request", runtime.cancel_event.set):
        runtime.handle_command({"id": "cancel-command", "cmd": "cancel"})
        runtime.handle_command({"id": "text", "cmd": "text_input", "text": "hello"})
    assert runtime.active_request_id == "original"
    assert events[0][2]["state"] == "cancelling"
    assert events[-1][2]["error"] == "Runtime is busy"
    assert not runtime.awaiting_confirmation
    with patch.object(voice_worker, "listen_and_transcribe"):
        runtime._run_recording("original")
    assert runtime.active_request_id is None and runtime.request_thread is None
    assert events[-1][2]["state"] == "idle"


def test_cancel_stops_blocked_recording_and_runtime_limits_clients() -> None:
    class BlockingOutput:
        def __init__(self):
            self.started = threading.Event()
            self.stopped = threading.Event()

        def read(self, _size):
            self.started.set()
            self.stopped.wait()
            return b""

    class RecordingProcess:
        def __init__(self):
            self.stdout = BlockingOutput()
            self._done = False

        def poll(self):
            return 0 if self._done else None

        def terminate(self):
            self._done = True
            self.stdout.stopped.set()

        def wait(self, timeout=None):
            self._done = True
            return 0

        def kill(self):
            self.terminate()

    old_popen = voice_worker.subprocess.Popen
    old_send_event = voice_worker.send_event
    old_recording = voice_worker.is_recording
    old_process = voice_worker.record_process
    old_cancel = voice_worker.cancel_event
    process = RecordingProcess()
    try:
        voice_worker.subprocess.Popen = lambda *args, **kwargs: process
        voice_worker.send_event = lambda *args, **kwargs: None
        voice_worker.cancel_event = threading.Event()
        voice_worker.is_recording = True
        worker = threading.Thread(target=voice_worker.listen_and_transcribe)
        worker.start()
        assert process.stdout.started.wait(1)
        voice_worker.cancel_current_request()
        worker.join(1)
        assert not worker.is_alive()
    finally:
        voice_worker.subprocess.Popen = old_popen
        voice_worker.send_event = old_send_event
        voice_worker.is_recording = old_recording
        voice_worker.record_process = old_process
        voice_worker.cancel_event = old_cancel

    class Client:
        def __init__(self, source=""):
            self.source = source
            self.closed = False

        def makefile(self, *args, **kwargs):
            return io.BytesIO(self.source.encode())

        def close(self):
            self.closed = True

        def shutdown(self, _how):
            pass

        def send(self, _data, _flags):
            raise BlockingIOError("stalled")

    runtime = runtime_server.ReplicaRuntime.__new__(runtime_server.ReplicaRuntime)
    runtime.clients = set()
    runtime.clients_lock = threading.Lock()
    runtime.send_lock = threading.Lock()
    runtime.payload = lambda *args, **kwargs: {}
    runtime.send = lambda *args: True
    errors = []
    commands = []
    runtime.report_error = lambda *args: errors.append(args)
    runtime.handle_command = commands.append
    runtime.handle_client(Client("{" + "x" * (runtime_server.MAX_COMMAND_BYTES + 1)))
    assert errors and commands == []

    stalled = Client()
    runtime.clients = {stalled}
    runtime.send = runtime_server.ReplicaRuntime.send.__get__(runtime)
    runtime.publish("debug", message="test")
    assert stalled.closed


def test_staging_hash_and_lessons(temp_dir: Path) -> None:
    project = temp_dir / "project"
    project.mkdir()
    target = project / "sample.py"
    target.write_text("value = 1\n", encoding="utf-8")
    old_values = {
        "REPO_DIR": architect_engine.REPO_DIR,
        "STATE_DIR": architect_engine.STATE_DIR,
        "BACKUPS_DIR": architect_engine.BACKUPS_DIR,
        "EVOLUTION_LOG_FILE": architect_engine.EVOLUTION_LOG_FILE,
        "LESSONS_FILE": architect_engine.LESSONS_FILE,
    }
    state_dir = temp_dir / "state"
    try:
        architect_engine.REPO_DIR = str(project)
        architect_engine.STATE_DIR = str(state_dir)
        architect_engine.BACKUPS_DIR = str(state_dir / "backups")
        architect_engine.EVOLUTION_LOG_FILE = str(state_dir / "evolution_log.json")
        architect_engine.LESSONS_FILE = str(state_dir / "lessons.json")

        ok, full_path, staged, source_hash = architect_engine.validate_and_stage_config(
            "sample.py", "value = 1", "value = 2"
        )
        assert ok
        target.write_text("value = 9\n", encoding="utf-8")
        assert "изменился после проверки" in architect_engine.apply_staged_config(full_path, staged, source_hash)
        assert target.read_text(encoding="utf-8") == "value = 9\n"

        ok, full_path, staged, source_hash = architect_engine.validate_and_stage_config(
            "sample.py", "value = 9", "value = 2"
        )
        assert ok
        architect_engine.apply_staged_config(full_path, staged, source_hash)
        journal = json.loads(Path(architect_engine.EVOLUTION_LOG_FILE).read_text(encoding="utf-8"))
        assert journal and journal[-1]["backup_path"] and journal[-1]["rollback_command"]

        state_dir.mkdir(exist_ok=True)
        Path(architect_engine.LESSONS_FILE).write_text(
            json.dumps([
                "Для .nix проверяй nix-instantiate.",
                "В .qml панели проверяй парность скобок.",
                "В .py проверяй импорт и отступы.",
            ]),
            encoding="utf-8",
        )
        lessons = architect_engine.load_lessons("Добавь .qml панель", max_lessons=2)
        assert len(lessons) == 1 and ".qml" in lessons[0]
    finally:
        for name, value in old_values.items():
            setattr(architect_engine, name, value)


def test_code_navigation_and_range_editing(temp_dir: Path) -> None:
    project = temp_dir / "project"
    source_dir = project / "src"
    source_dir.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    target = source_dir / "sample.py"
    target.write_text("first = 1\nneedle = 2\nthird = 3\n", encoding="utf-8")
    insertion_target = source_dir / "insertion.py"
    insertion_target.write_text(
        "class Demo:\n    def run(self):\n        self.value = 1\n",
        encoding="utf-8",
    )
    (source_dir / "exact_indent.py").write_text(
        "class Demo:\n    def run(self):\n        if self.ready:\n            self.value = 1\n",
        encoding="utf-8",
    )
    (source_dir / "fallback.txt").write_text("Literal [ token\n", encoding="utf-8")
    outline_target = source_dir / "outline.py"
    outline_target.write_text("class Demo:\n    async def run(self):\n        return 1\n", encoding="utf-8")
    (project / ".git" / "ignored.py").write_text("needle = 0\n", encoding="utf-8")
    (source_dir / "ignored.bin").write_bytes(b"needle\x00")

    old_values = {
        "REPO_DIR": architect_engine.REPO_DIR,
        "STATE_DIR": architect_engine.STATE_DIR,
        "BACKUPS_DIR": architect_engine.BACKUPS_DIR,
        "EVOLUTION_LOG_FILE": architect_engine.EVOLUTION_LOG_FILE,
    }
    state_dir = temp_dir / "state"
    try:
        architect_engine.REPO_DIR = str(project)
        architect_engine.STATE_DIR = str(state_dir)
        architect_engine.BACKUPS_DIR = str(state_dir / "backups")
        architect_engine.EVOLUTION_LOG_FILE = str(state_dir / "evolution_log.json")

        read_paths = set()
        search_result = architect_engine.search_code("NEE(?:DLE|D)", context_lines=12, _read_in_session=read_paths)
        assert "=== src/sample.py:2 ===" in search_result
        assert "   2 | needle = 2" in search_result
        assert ".git" not in search_result and "ignored.bin" not in search_result
        assert "   1 | first = 1" in search_result and "   3 | third = 3" in search_result
        assert str(target.resolve()) in read_paths
        assert "Literal [ token" in architect_engine.search_code("[", path="src")

        outline = architect_engine.file_outline("src/sample.py")
        assert "Объявления не найдены." in outline
        py_outline = architect_engine.file_outline("src/outline.py")
        assert "class Demo" in py_outline and "async def run" in py_outline

        diff_preview = architect_engine._diff_preview("src/sample.py", "needle = 2", "needle = 20")
        assert diff_preview == "-needle = 2\n+needle = 20"

        numbered, end_line = architect_engine._format_numbered_lines(
            ["one\n", "two\n"], 1, 100
        )
        assert numbered == "   1 | one\n   2 | two\n" and end_line == 2

        ok, full_path, staged, source_hash = architect_engine.validate_and_stage_config(
            "src/sample.py", new_text="needle = 20", start_line=2, end_line=2
        )
        assert ok and "needle = 20\n" in staged
        assert target.read_text(encoding="utf-8") == "first = 1\nneedle = 2\nthird = 3\n"

        invalid, error, _, _ = architect_engine.validate_and_stage_config(
            "src/sample.py", new_text="def broken(", start_line=2, end_line=2
        )
        assert not invalid and "синтаксиса Python" in error

        invalid, error, _, _ = architect_engine.validate_and_stage_config(
            "src/broken_new.py", new_text="def broken(", create_file=True
        )
        assert not invalid
        assert "синтаксиса Python" in error and "Фрагмент с ошибкой:" in error

        ok, _, insertion_staged, _ = architect_engine.validate_and_stage_config(
            "src/insertion.py", new_text="if self.ready:\n    self.value = 2", insert_after_line=3
        )
        assert ok
        assert insertion_staged == (
            "class Demo:\n    def run(self):\n        self.value = 1\n"
            "        if self.ready:\n            self.value = 2\n"
        )
        assert architect_engine._diff_preview(
            "src/insertion.py", "", "        if self.ready:\n            self.value = 2"
        ) == "+        if self.ready:\n+            self.value = 2"

        trailing_target = source_dir / "trailing.py"
        trailing_target.write_text(
            "class Demo:\n    def run(self):\n        self.value = 1\n\noutside = True\n",
            encoding="utf-8",
        )
        ok, _, trailing_staged, _ = architect_engine.validate_and_stage_config(
            "src/trailing.py", new_text="self.value = 2", insert_after_line=4
        )
        assert ok
        assert trailing_staged == (
            "class Demo:\n    def run(self):\n        self.value = 1\n\n"
            "        self.value = 2\noutside = True\n"
        )

        ok, _, top_insertion_staged, _ = architect_engine.validate_and_stage_config(
            "src/insertion.py", new_text="# generated\n", insert_after_line=0
        )
        assert ok and top_insertion_staged.startswith("# generated\nclass Demo:\n")

        invalid, error, _, _ = architect_engine.validate_and_stage_config(
            "src/insertion.py", new_text="def added(self):\n    return 2", start_line=2, end_line=2
        )
        assert not invalid
        assert error == "Строка 2 будет удалена! Для вставки нового кода после неё используй insert_after_line: 2"

        ok, _, exact_indent_staged, _ = architect_engine.validate_and_stage_config(
            "src/exact_indent.py", new_text="        if self.ready:\n            self.value = 2", start_line=3, end_line=4
        )
        assert ok
        assert exact_indent_staged == (
            "class Demo:\n    def run(self):\n"
            "        if self.ready:\n            self.value = 2\n"
        )

        architect_engine.apply_staged_config(full_path, staged, source_hash)
        journal = json.loads(Path(architect_engine.EVOLUTION_LOG_FILE).read_text(encoding="utf-8"))
        backup_path = Path(journal[-1]["backup_path"])
        assert target.read_text(encoding="utf-8") == "first = 1\nneedle = 20\nthird = 3\n"
        shutil.copy2(backup_path, target)
        assert target.read_text(encoding="utf-8") == "first = 1\nneedle = 2\nthird = 3\n"
    finally:
        for name, value in old_values.items():
            setattr(architect_engine, name, value)


def test_web_search_uses_searxng_and_falls_back() -> None:
    class Response:
        def __init__(self, payload: str):
            self.payload = payload.encode("utf-8")

        def read(self):
            return self.payload

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    old_open = architect_engine._open_search_request
    old_search_url = os.environ.pop("REPLICA_SEARCH_URL", None)
    requested_urls = []
    try:
        architect_engine._open_search_request = lambda request, timeout, use_https_proxy=False: Response(json.dumps({
            "results": [{
                "title": "<b>SearXNG</b> guide",
                "url": "https://example.test/guide",
                "content": "Use <em>JSON</em> output.",
            }],
        }))
        result = architect_engine.web_search_docs("searxng json")
        assert "SearXNG guide" in result and "https://example.test/guide" in result
        assert "<b>" not in result and "Use JSON output." in result

        def fallback_open(request, timeout, use_https_proxy=False):
            requested_urls.append(request.full_url)
            if request.full_url.startswith("http://127.0.0.1:8888/"):
                raise OSError("SearXNG is unavailable")
            if "wikipedia.org" in request.full_url:
                return Response(json.dumps({"query": {"search": [{
                    "title": "Тестовая статья",
                    "snippet": "<span>Свежий факт</span>",
                }]}}))
            return Response(
                "<a href='//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.test%2Ffresh' "
                "class='result-link'>Duck <b>result</b></a>"
                "<td class='result-snippet'>Fresh <em>source</em></td>"
            )

        architect_engine._open_search_request = fallback_open
        result = architect_engine.web_search_docs("тестовый факт")
        assert "Тестовая статья" in result and "Свежий факт" in result
        assert "Duck result" in result and "https://example.test/fresh" in result
        assert any("wikipedia.org/w/api.php" in url for url in requested_urls)
        assert any("lite.duckduckgo.com/lite/" in url for url in requested_urls)
    finally:
        architect_engine._open_search_request = old_open
        if old_search_url is not None:
            os.environ["REPLICA_SEARCH_URL"] = old_search_url


def test_cloud_rotates_rate_limited_models() -> None:
    providers = [{
        "name": "smoke", "url": "https://example.invalid/completions",
        "keys": ["test-key"], "models": ["limited", "available"],
        "history_limit": 1000, "max_tokens": 100,
    }]
    requests = []

    def open_request(request, timeout):
        payload = json.loads(request.data)
        requests.append(payload["model"])
        if payload["model"] == "limited":
            raise urllib.error.HTTPError(request.full_url, 429, "rate limited", {}, io.BytesIO(b"rate limited"))
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode())

    with patch.object(architect_engine, "_open_cloud_request", open_request), patch.object(
        architect_engine, "_SLOT_COOLDOWNS", {},
    ):
        raw, provider, error = architect_engine._request_cloud_pool([], 0, providers, 0, threading.Event())
    assert raw == "ok" and provider == providers[0] and not error
    assert requests == ["limited", "available"]


def test_cloud_plan_revalidates_and_reviews_revisions(temp_dir: Path) -> None:
    project = temp_dir / "project"
    docs = project / "replica" / "docs"
    docs.mkdir(parents=True)
    (docs / "replica-arch.md").write_text("Read before proposing changes.")
    source = project / "one.py"
    source.write_text("value = 1\n")

    def proposal(text):
        return {"intent": "propose_config", "changes": [
            {"file": "one.py", "old_block": "value = 1", "new_block": text},
        ]}

    responses = iter([
        proposal("value = 2"),
        {"intent": "read_files", "files": ["one.py", "replica/docs/replica-arch.md"], "plan": ["Read", "Stage"]},
        proposal("return 2"),
        proposal("value = 2"),
        {"ok": False, "reason": "Wrong value"},
        proposal("value = 3"),
        {"ok": True},
    ])

    def request_pool(*_args, **_kwargs):
        return json.dumps(next(responses)), {}, ""

    with patch.object(architect_engine, "REPO_DIR", str(project)), patch.object(
        architect_engine, "_get_cloud_providers", return_value=[{}],
    ), patch.object(architect_engine, "_request_cloud_pool", request_pool):
        result, _ = architect_engine.run_architect_session(
            "Измени значение", [], None, None, cancel_event=threading.Event(),
        )
    assert result["intent"] == "propose_config"
    assert result["_staged_list"][0][2] == "value = 3\n"
    assert source.read_text() == "value = 1\n"


def test_lessons_and_panel_registration(temp_dir: Path) -> None:
    state = temp_dir / "lessons"
    state.mkdir()
    with patch.object(architect_engine, "STATE_DIR", str(state)), patch.object(
        architect_engine, "LESSONS_FILE", str(state / "lessons.json"),
    ):
        architect_tools.save_lesson("В .qml панели проверяй высоту делегата.")
        architect_tools.save_lesson("В .QML панели проверяй высоту делегата!")
        architect_tools.save_lesson("Для .nix проверяй конфигурацию хостов.")
        assert len(architect_tools._read_lessons()) == 2
        assert all(".nix" not in item for item in architect_tools.load_lessons("Добавь .qml панель"))
        assert not architect_tools.load_lessons("не связанная задача")

    snapshot = temp_dir / "snapshot"
    shell = snapshot / "replica/shell.qml"
    shell.parent.mkdir(parents=True)
    shell.write_text("Item {}")
    path = Path("replica/modules/NewPanel.qml")
    changes = [(str(path), str(snapshot / path), "Item { signal closeRequested() }", "")]
    try:
        architect_validation._check_new_panel_registration(snapshot, [path], changes)
        raise AssertionError("unregistered panel accepted")
    except architect_validation.ValidationError:
        pass
    shell.write_text('Item { property var panels: [{ file: "modules/NewPanel.qml" }] }')
    architect_validation._check_new_panel_registration(snapshot, [path], changes)


def test_staged_batch_rejects_drift_and_rolls_back(temp_dir: Path) -> None:
    project = temp_dir / "project"
    project.mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True)
    first, second, dependency = (project / name for name in ("first.py", "second.py", "dependency.py"))
    first.write_text("value = 1\n")
    dependency.write_text("value = 1\n")
    subprocess.run(["git", "-C", str(project), "add", "first.py", "dependency.py"], check=True)
    changes = [
        (first.name, str(first), "value = 2\n", architect_staging._file_sha256(first)),
        (second.name, str(second), "value = 3\n", ""),
    ]
    backups = temp_dir / "backups"
    with patch.object(architect_engine, "REPO_DIR", str(project)), patch.object(
        architect_engine, "BACKUPS_DIR", str(backups),
    ), patch.object(architect_engine, "EVOLUTION_LOG_FILE", str(temp_dir / "journal.json")):
        fingerprint, _ = architect_staging.validate_staged_changes(changes)
        dependency.write_text("value = 2\n")
        assert not architect_staging.apply_staged_changes(changes, fingerprint)[0]
        assert first.read_text() == "value = 1\n" and not second.exists()

        fingerprint, _ = architect_staging.validate_staged_changes(changes)
        with patch.object(architect_staging, "_write_evolution_log", side_effect=OSError("disk full")):
            assert not architect_staging.apply_staged_changes(changes, fingerprint)[0]
        assert first.read_text() == "value = 1\n" and not second.exists()
        assert architect_staging.apply_staged_changes(changes, fingerprint)[0]
        assert first.read_text() == "value = 2\n" and second.read_text() == "value = 3\n"
        second.write_text("value = 4\n")
        assert not architect_staging.rollback_last_change()[0]
        assert first.read_text() == "value = 2\n"
        second.write_text("value = 3\n")
        assert architect_staging.rollback_last_change()[0]
        assert first.read_text() == "value = 1\n" and not second.exists()


def test_reviewer_requires_affirmative_verdict() -> None:
    for response in ("", "{}", '{"ok":"false"}', '[]', '{"ok":false}'):
        with patch.object(architect_engine, "_request_cloud_pool", return_value=(response, {}, "")):
            assert not architect_engine._review_staged_diff("task", "file", "diff", providers=[{}])[0]


def test_cloud_interview_repetition_and_cancellation() -> None:
    responses = iter([
        {"intent": "interview", "text": "Какой вариант?"},
        {"intent": "reply", "text": "Готово"},
    ])
    with patch.object(architect_engine, "_get_cloud_providers", return_value=[{}]), patch.object(
        architect_engine, "_request_cloud_pool", side_effect=lambda *_: (json.dumps(next(responses)), {}, ""),
    ) as request:
        result, _ = architect_engine.run_architect_session(
            "Проверь", [], None, None, cancel_event=threading.Event(),
            interview_turns=2, last_interview_question="Какой вариант?",
            _pre_read={"replica/docs/replica-arch.md"},
        )
        assert result["intent"] == "reply"
        cancelled = threading.Event()
        cancelled.set()
        result, _ = architect_engine.run_architect_session("Проверь", [], None, None, cancel_event=cancelled)
    assert request.call_count == 2
    assert result["intent"] == "cancelled"


def test_architect_stops_identical_json_failure() -> None:
    calls = []
    with patch.object(architect_engine, "_get_cloud_providers", return_value=[{}]), patch.object(
        architect_engine, "_request_cloud_pool", side_effect=lambda *_args, **_kwargs: (calls.append(1) or "not-json", {}, ""),
    ):
        result, _ = architect_engine.run_architect_session(
            "Проверь", [], None, None, cancel_event=threading.Event(),
        )
    assert result["intent"] == "reply"
    assert "застрял" in result["text"]
    assert len(calls) == 3


def test_deterministic_fast_route_can_run_while_busy() -> None:
    runtime = runtime_server.ReplicaRuntime.__new__(runtime_server.ReplicaRuntime)
    events = []
    runtime.voice_event = lambda event, **data: events.append((event, data))
    old_pending = voice_worker.pending_item
    try:
        voice_worker.pending_item = None
        assert runtime.try_fast_busy_request("fast", "пауза")
        assert events and events[0][1]["intent"] == "media"
        assert not runtime.try_fast_busy_request("slow", "проверь виджет chat")
    finally:
        voice_worker.pending_item = old_pending


def test_atomic_json_update_serializes_read_modify_write(temp_dir: Path) -> None:
    target = temp_dir / "counter.json"

    def increment() -> None:
        for _ in range(50):
            atomic_update_json(target, lambda value: {"count": int(value.get("count", 0)) + 1} if isinstance(value, dict) else {"count": 1}, dict)

    threads = [threading.Thread(target=increment) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert json.loads(target.read_text(encoding="utf-8"))["count"] == 200


def test_freefall_cancel_terminates_process_group(temp_dir: Path) -> None:
    cancelled = threading.Event()
    result = []

    def run() -> None:
        result.append(freefall._run_isolated([sys.executable, "-c", "import time; time.sleep(10)"], str(temp_dir), timeout=30, cancel_event=cancelled))

    worker = threading.Thread(target=run)
    worker.start()
    time.sleep(0.1)
    cancelled.set()
    worker.join(2)
    assert not worker.is_alive()
    assert result and result[0]["cancelled"]


def test_screen_overlay_uses_architect_cloud_pool() -> None:
    with patch.object(architect_engine, "_get_cloud_providers", return_value=[{"name": "gemini"}]), patch.object(
        architect_engine, "_request_cloud_pool", return_value=("облачный ответ", {}, ""),
    ) as request:
        assert screen_overlay_helper.ask_cloud_llm("system", "user") == "облачный ответ"
    assert request.call_count == 1


def test_wave3_process_and_input_guards() -> None:
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"], start_new_session=True)
    stop_process_group(process, grace=0.1)
    assert process.poll() is not None
    clipboard = Path(__file__).with_name("modules") / "Clipboard.qml"
    helper = Path(__file__).with_name("net_bt_helper.py")
    clipboard_text = clipboard.read_text(encoding="utf-8")
    helper_text = helper.read_text(encoding="utf-8")
    assert 'decoderProc.command = ["sh", "-c"' not in clipboard_text
    assert "sys.argv[3]" not in helper_text
    assert "sys.stdin.readline()" in helper_text


def test_screen_geometry_and_in_place_state(temp_dir: Path) -> None:
    output = {"name": "DP-2", "x": -1920, "y": 120, "width": 1920, "height": 1080}
    assert computer_use.grid_to_global(0, 0, output) == (-1920, 120)
    assert computer_use.grid_to_global(1000, 1000, output) == (-1, 1199)
    with patch.object(computer_use.socket, "gethostname", return_value="ninkear"), patch.object(
        computer_use, "capture_screen_b64", side_effect=AssertionError("capture on ninkear"),
    ):
        assert "sicily" in computer_use.run_task("find clock")
        assert "sicily" in computer_use.qa_widget("chat")
        assert "sicily" in computer_use.inspect_screen()
    state = temp_dir / "screen_overlays.json"
    with patch.object(screen_overlay_helper, "STATE_DIR", str(temp_dir)), patch.object(
        screen_overlay_helper, "STATE_FILE", str(state),
    ):
        screen_overlay_helper.update_items(lambda _: [{"id": "translation"}])
        computer_use.set_pointer_marker(-1, 1199, "Clock", "DP-2")
        assert state.is_file()
        computer_use.set_pointer_marker(None, None)
        assert screen_overlay_helper.load_items() == [{"id": "translation"}]


def _run_smoke_tests() -> None:
    test_macro_validation()
    test_shell_policy_and_repository_boundaries()
    test_confirmation_requires_an_unambiguous_reply()
    test_config_continuation_starts_next_stage_and_stops_at_depth_limit()
    test_recording_completion_keeps_a_new_request_id()
    test_cancel_drains_request_before_accepting_text()
    test_cancel_stops_blocked_recording_and_runtime_limits_clients()
    with tempfile.TemporaryDirectory() as temp:
        temp_dir = Path(temp)
        test_plugin_timeout(temp_dir)
        test_split_modules_keep_engine_path_overrides(temp_dir)
        test_staging_hash_and_lessons(temp_dir)
        test_code_navigation_and_range_editing(temp_dir)
    test_web_search_uses_searxng_and_falls_back()
    test_cloud_rotates_rate_limited_models()
    test_cloud_interview_repetition_and_cancellation()
    test_architect_stops_identical_json_failure()
    test_deterministic_fast_route_can_run_while_busy()
    with tempfile.TemporaryDirectory() as temp:
        test_cloud_plan_revalidates_and_reviews_revisions(Path(temp))
    with tempfile.TemporaryDirectory() as temp:
        test_lessons_and_panel_registration(Path(temp))
    with tempfile.TemporaryDirectory() as temp:
        test_staged_batch_rejects_drift_and_rolls_back(Path(temp))
        test_screen_geometry_and_in_place_state(Path(temp))
        test_atomic_json_update_serializes_read_modify_write(Path(temp))
        test_freefall_cancel_terminates_process_group(Path(temp))
    test_screen_overlay_uses_architect_cloud_pool()
    test_wave3_process_and_input_guards()
    test_reviewer_requires_affirmative_verdict()
    print("capability/evolution smoke test: OK")


def main() -> None:
    old_home = os.environ.get("HOME")
    with tempfile.TemporaryDirectory() as isolated_home:
        os.environ["HOME"] = isolated_home
        try:
            _run_smoke_tests()
        finally:
            if old_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = old_home


if __name__ == "__main__":
    main()
