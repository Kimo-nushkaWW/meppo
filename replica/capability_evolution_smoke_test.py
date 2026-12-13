#!/usr/bin/env python3
"""Fast smoke tests for Replica's capability and evolution safeguards."""

import json
import io
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import time
import urllib.error

sys.path.insert(0, str(Path(__file__).parent))

import architect_engine
import architect_staging
import architect_tools
from capability_broker import CapabilityBroker, run_installed_plugins
import runtime_server
import voice_worker


def test_macro_validation() -> None:
    broker = CapabilityBroker()
    assert broker.validate_macro_actions([{"intent": "app", "target": "true"}] * 8)[0]
    assert not broker.validate_macro_actions([{"intent": "shell", "cmd": "id"}])[0]
    assert not broker.validate_macro_actions([{"intent": "reply"}] * 9)[0]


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
    old_apply = architect_engine.apply_staged_config
    old_send_event = voice_worker.send_event
    calls = []
    try:
        voice_worker.chat_history = []
        voice_worker.send_event = lambda *args, **kwargs: None
        architect_engine.apply_staged_config = lambda *_args: "applied"

        def run_session(text, *_args, **kwargs):
            calls.append((text, kwargs))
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
        continuation_text, continuation_args = calls[0]
        assert "Исходная задача пользователя: Добавь функцию и команду" in continuation_text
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
        architect_engine.apply_staged_config = old_apply
        voice_worker.send_event = old_send_event


def test_recording_completion_keeps_a_new_request_id() -> None:
    runtime = runtime_server.ReplicaRuntime.__new__(runtime_server.ReplicaRuntime)
    old_listen = voice_worker.listen_and_transcribe
    try:
        voice_worker.listen_and_transcribe = lambda: None
        runtime.active_request_id = "new-request"
        runtime._run_recording("cancelled-request")
        assert runtime.active_request_id == "new-request"
    finally:
        voice_worker.listen_and_transcribe = old_listen


def test_cancel_does_not_clear_a_restarted_request_id() -> None:
    runtime = runtime_server.ReplicaRuntime.__new__(runtime_server.ReplicaRuntime)
    old_cancel = voice_worker.cancel_current_request
    runtime.active_request_id = "cancelled-request"
    runtime.awaiting_confirmation = True
    runtime.context_label = "context"
    runtime.tts = type("Tts", (), {"stop_speaking": lambda self: None})()
    runtime.publish = lambda *args, **kwargs: None
    try:
        voice_worker.cancel_current_request = lambda: setattr(runtime, "active_request_id", "new-request")
        runtime.handle_command({"id": "cancel-command", "cmd": "cancel"})
        assert runtime.active_request_id == "new-request"
    finally:
        voice_worker.cancel_current_request = old_cancel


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
            return io.StringIO(self.source)

        def close(self):
            self.closed = True

        def settimeout(self, timeout):
            self.timeout = timeout

        def sendall(self, _data):
            raise TimeoutError("stalled")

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
        assert len(lessons) == 2 and ".qml" in lessons[0]
    finally:
        for name, value in old_values.items():
            setattr(architect_engine, name, value)


def test_code_navigation_and_range_editing(temp_dir: Path) -> None:
    project = temp_dir / "project"
    source_dir = project / "src"
    source_dir.mkdir(parents=True)
    (project / ".git").mkdir()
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


def test_groq_success_keeps_fast_server_running(temp_dir: Path) -> None:
    class Response:
        def __init__(self, payload):
            self.payload = json.dumps({"choices": [{"message": {"content": json.dumps(payload)}}]}).encode()

        def read(self):
            return self.payload

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    old_key = os.environ.get("REPLICA_GROQ_API_KEY")
    old_model = os.environ.get("REPLICA_GROQ_MODEL")
    old_urlopen = architect_engine.urllib.request.urlopen
    old_popen = architect_engine.subprocess.Popen
    requests = []
    try:
        os.environ["REPLICA_GROQ_API_KEY"] = "test-key"
        os.environ["REPLICA_GROQ_MODEL"] = "test-model"
        architect_engine.subprocess.Popen = lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("local server started"))

        def urlopen(request, *_args, **_kwargs):
            requests.append(json.loads(request.data.decode()))
            return Response({"intent": "reply", "text": "cloud"})

        architect_engine.urllib.request.urlopen = urlopen
        callbacks = []
        result, _ = architect_engine.run_architect_session(
            "Проверь задачу", [], lambda: callbacks.append("stop"), lambda: callbacks.append("start"),
            cancel_event=threading.Event(),
        )
        assert result == {"intent": "reply", "text": "cloud"}
        assert requests[0]["model"] == "test-model"
        assert requests[0]["response_format"] == {"type": "json_object"}
        assert callbacks == []
    finally:
        architect_engine.urllib.request.urlopen = old_urlopen
        architect_engine.subprocess.Popen = old_popen
        if old_key is None:
            os.environ.pop("REPLICA_GROQ_API_KEY", None)
        else:
            os.environ["REPLICA_GROQ_API_KEY"] = old_key
        if old_model is None:
            os.environ.pop("REPLICA_GROQ_MODEL", None)
        else:
            os.environ["REPLICA_GROQ_MODEL"] = old_model


def test_groq_429_switches_models_and_falls_back_to_local(temp_dir: Path) -> None:
    class Process:
        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    class Response:
        def read(self):
            return json.dumps({"choices": [{"message": {"content": json.dumps({"intent": "reply", "text": "local"})}}]}).encode()

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    models_dir = temp_dir / "models"
    models_dir.mkdir()
    (models_dir / "coder-7b.gguf").write_text("model", encoding="utf-8")
    old_key = os.environ.get("REPLICA_GROQ_API_KEY")
    old_model = os.environ.get("REPLICA_GROQ_MODEL")
    old_models_dir = architect_engine.MODELS_DIR
    old_urlopen = architect_engine.urllib.request.urlopen
    old_popen = architect_engine.subprocess.Popen
    responses = []
    try:
        os.environ["REPLICA_GROQ_API_KEY"] = "test-key"
        os.environ.pop("REPLICA_GROQ_MODEL", None)
        architect_engine.MODELS_DIR = str(models_dir)
        architect_engine.subprocess.Popen = lambda *_args, **_kwargs: Process()

        def urlopen(request, *_args, **_kwargs):
            payload = json.loads(request.data.decode("utf-8"))
            responses.append((request.full_url, payload.get("model")))
            if len(responses) < 3:
                raise urllib.error.HTTPError(request.full_url, 429, "quota", {}, None)
            return Response()

        architect_engine.urllib.request.urlopen = urlopen
        callbacks = []
        result, _ = architect_engine.run_architect_session(
            "Проверь задачу", [], lambda: callbacks.append("stop"), lambda: callbacks.append("start"),
            cancel_event=threading.Event(),
        )
        assert result == {"intent": "reply", "text": "local"}
        assert [model for _url, model in responses] == architect_engine.GROQ_MODELS
        assert all(url.startswith("https://api.groq.com/") for url, _model in responses)
        assert callbacks == []

        responses.clear()
        callbacks.clear()

        def all_groq_models_fail(request, *_args, **_kwargs):
            payload = json.loads(request.data.decode("utf-8"))
            responses.append((request.full_url, payload.get("model")))
            if request.full_url.startswith("https://api.groq.com/"):
                raise urllib.error.HTTPError(request.full_url, 429, "quota", {}, None)
            return Response()

        architect_engine.urllib.request.urlopen = all_groq_models_fail
        result, _ = architect_engine.run_architect_session(
            "Проверь задачу", [], lambda: callbacks.append("stop"), lambda: callbacks.append("start"),
            cancel_event=threading.Event(),
        )
        assert result == {"intent": "reply", "text": "local"}
        assert [model for _url, model in responses[:-1]] == architect_engine.GROQ_MODELS
        assert responses[-1][0].startswith("http://127.0.0.1:")
        assert callbacks == ["stop", "start"]
    finally:
        architect_engine.MODELS_DIR = old_models_dir
        architect_engine.urllib.request.urlopen = old_urlopen
        architect_engine.subprocess.Popen = old_popen
        if old_key is None:
            os.environ.pop("REPLICA_GROQ_API_KEY", None)
        else:
            os.environ["REPLICA_GROQ_API_KEY"] = old_key
        if old_model is None:
            os.environ.pop("REPLICA_GROQ_MODEL", None)
        else:
            os.environ["REPLICA_GROQ_MODEL"] = old_model


def test_groq_compacts_read_history_and_switches_to_qwen(temp_dir: Path) -> None:
    class Response:
        def __init__(self, payload):
            self.payload = json.dumps({"choices": [{"message": {"content": json.dumps(payload)}}]}).encode()

        def read(self):
            return self.payload

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    project = temp_dir / "project"
    project.mkdir()
    (project / "README.md").write_text("r" * 3_000, encoding="utf-8")
    (project / "large.py").write_text("x = '" + "y" * 8_000 + "'\n", encoding="utf-8")
    old_key = os.environ.get("REPLICA_GROQ_API_KEY")
    old_model = os.environ.get("REPLICA_GROQ_MODEL")
    old_repo_dir = architect_engine.REPO_DIR
    old_urlopen = architect_engine.urllib.request.urlopen
    requests = []
    try:
        os.environ["REPLICA_GROQ_API_KEY"] = "test-key"
        os.environ.pop("REPLICA_GROQ_MODEL", None)
        architect_engine.REPO_DIR = str(project)

        def urlopen(request, *_args, **_kwargs):
            payload = json.loads(request.data.decode("utf-8"))
            requests.append(payload)
            if payload["model"] == "openai/gpt-oss-120b":
                raise urllib.error.HTTPError(request.full_url, 404, "missing", {}, io.BytesIO(b"model unavailable"))
            if len(requests) == 2:
                return Response({"intent": "read_file", "files": ["large.py"]})
            return Response({"intent": "reply", "text": "cloud"})

        architect_engine.urllib.request.urlopen = urlopen
        result, _ = architect_engine.run_architect_session(
            "Проверь файл", [], lambda: None, lambda: None, cancel_event=threading.Event(),
        )
        assert result == {"intent": "reply", "text": "cloud"}
        assert [payload["model"] for payload in requests] == [
            "openai/gpt-oss-120b", "qwen/qwen3.8-27b",
            "openai/gpt-oss-120b", "qwen/qwen3.8-27b",
        ]
        assert requests[0]["reasoning_effort"] == "low"
        assert "reasoning_effort" not in requests[1]
        assert requests[2]["reasoning_effort"] == "low"
        assert "reasoning_effort" not in requests[3]
        readme_context = requests[1]["messages"][0]["content"].split(
            "--- КАРТА РЕПОЗИТОРИЯ (README.md) ---\n", 1,
        )[1]
        assert len(readme_context) <= architect_engine.GROQ_README_CHAR_LIMIT
        read_history = next(
            message["content"] for message in requests[3]["messages"]
            if message["content"].startswith("Содержимое запрошенных файлов:")
        )
        assert len(read_history) <= architect_engine.GROQ_READ_HISTORY_CHAR_LIMIT
        assert sum(len(message["content"]) for message in requests[3]["messages"]) <= architect_engine.GROQ_MESSAGE_CHAR_LIMIT
    finally:
        architect_engine.REPO_DIR = old_repo_dir
        architect_engine.urllib.request.urlopen = old_urlopen
        if old_key is None:
            os.environ.pop("REPLICA_GROQ_API_KEY", None)
        else:
            os.environ["REPLICA_GROQ_API_KEY"] = old_key
        if old_model is None:
            os.environ.pop("REPLICA_GROQ_MODEL", None)
        else:
            os.environ["REPLICA_GROQ_MODEL"] = old_model


def test_scout_handoff_starts_surgeon_and_closes_servers(temp_dir: Path) -> None:
    class Process:
        def __init__(self, args):
            self.args = args
            self.terminated = False
            self.killed = False

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return 0

        def kill(self):
            self.killed = True

    class Response:
        def __init__(self, payload):
            self.payload = json.dumps({"choices": [{"message": {"content": json.dumps(payload)}}]}).encode("utf-8")

        def read(self):
            return self.payload

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    models_dir = temp_dir / "models"
    models_dir.mkdir()
    for model in ("coder-7b.gguf", "coder-14b.gguf"):
        (models_dir / model).write_text("model", encoding="utf-8")
    project = temp_dir / "project"
    project.mkdir()
    (project / "one.py").write_text("value = 1\n", encoding="utf-8")

    old_models_dir = architect_engine.MODELS_DIR
    old_repo_dir = architect_engine.REPO_DIR
    old_popen = architect_engine.subprocess.Popen
    old_urlopen = architect_engine.urllib.request.urlopen
    processes = []
    fast_callbacks = []
    responses = iter([
        {"intent": "read_file", "files": ["one.py"]},
        {"intent": "handoff_to_14b", "refined_task": "Change the value safely", "files": ["one.py"]},
        {"intent": "reply", "text": "done"},
    ])
    try:
        architect_engine.MODELS_DIR = str(models_dir)
        architect_engine.REPO_DIR = str(project)
        architect_engine.subprocess.Popen = lambda args, **_kwargs: processes.append(Process(args)) or processes[-1]
        architect_engine.urllib.request.urlopen = lambda *_args, **_kwargs: Response(next(responses))
        result, _history = architect_engine.run_architect_session(
            "update", [], lambda: fast_callbacks.append("stop"), lambda: fast_callbacks.append("start"),
            cancel_event=threading.Event(),
        )
        assert result == {"intent": "reply", "text": "done"}, result
        assert len(processes) == 2 and all(process.terminated for process in processes)
        assert processes[0].args[processes[0].args.index("-m") + 1].endswith("coder-7b.gguf")
        assert processes[1].args[processes[1].args.index("-m") + 1].endswith("coder-14b.gguf")
        assert processes[0].args[processes[0].args.index("-ngl") + 1] == "99"
        assert processes[1].args[processes[1].args.index("-ngl") + 1] == "22"
        assert fast_callbacks == ["stop", "start"]

        processes.clear()
        fast_callbacks.clear()
        responses = iter([
            {"intent": "read_file", "files": ["one.py"]},
            {"intent": "propose_config", "desc": "Break syntax", "changes": [{"file": "one.py", "start_line": 1, "end_line": 1, "new_text": "def broken("}]},
            {"intent": "reply", "text": "fixed"},
        ])
        result, _history = architect_engine.run_architect_session(
            "update", [], lambda: fast_callbacks.append("stop"), lambda: fast_callbacks.append("start"),
            cancel_event=threading.Event(),
        )
        assert result == {"intent": "reply", "text": "fixed"}, result
        assert len(processes) == 2 and all(process.terminated for process in processes)
        assert fast_callbacks == ["stop", "start"]
    finally:
        architect_engine.MODELS_DIR = old_models_dir
        architect_engine.REPO_DIR = old_repo_dir
        architect_engine.subprocess.Popen = old_popen
        architect_engine.urllib.request.urlopen = old_urlopen


def test_interview_duplicate_and_limit_are_blocked(temp_dir: Path) -> None:
    class Process:
        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    class Response:
        def __init__(self, payload):
            self.payload = json.dumps({"choices": [{"message": {"content": json.dumps(payload)}}]}).encode("utf-8")

        def read(self):
            return self.payload

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    models_dir = temp_dir / "models"
    models_dir.mkdir()
    (models_dir / "coder-14b.gguf").write_text("model", encoding="utf-8")
    old_models_dir = architect_engine.MODELS_DIR
    old_popen = architect_engine.subprocess.Popen
    old_urlopen = architect_engine.urllib.request.urlopen
    try:
        architect_engine.MODELS_DIR = str(models_dir)
        architect_engine.subprocess.Popen = lambda *_args, **_kwargs: Process()

        def run_session(responses, turns, last_question):
            messages_seen = []
            response_iter = iter(responses)

            def urlopen(request, *_args, **_kwargs):
                messages_seen.append(json.loads(request.data.decode("utf-8"))["messages"])
                return Response(next(response_iter))

            architect_engine.urllib.request.urlopen = urlopen
            result, _ = architect_engine.run_architect_session(
                "Сделай виджет", [], lambda: None, lambda: None,
                cancel_event=threading.Event(), interview_turns=turns,
                last_interview_question=last_question,
            )
            assert result == {"intent": "reply", "text": "Продолжаю без вопроса"}
            assert len(messages_seen) == 2
            assert any(
                message["role"] == "system"
                and "Этот вопрос уже задан или лимит уточнений (2) исчерпан" in message["content"]
                for message in messages_seen[-1]
            )

        run_session(
            [
                {"intent": "interview", "text": "Какой виджет вы хотите?"},
                {"intent": "reply", "text": "Продолжаю без вопроса"},
            ],
            1,
            "Какой виджет вы хотите создать?",
        )
        run_session(
            [
                {"intent": "interview", "text": "Укажите размер виджета"},
                {"intent": "reply", "text": "Продолжаю без вопроса"},
            ],
            2,
            "Другой вопрос",
        )
    finally:
        architect_engine.MODELS_DIR = old_models_dir
        architect_engine.subprocess.Popen = old_popen
        architect_engine.urllib.request.urlopen = old_urlopen


def test_scout_interview_handoff_and_safe_staging(temp_dir: Path) -> None:
    class Process:
        def terminate(self):
            self.terminated = True
        def wait(self, timeout=None):
            return 0
        def kill(self):
            self.terminated = True

    class Response:
        def __init__(self, payload):
            self.payload = json.dumps({"choices": [{"message": {"content": json.dumps(payload)}}]}).encode()
        def read(self):
            return self.payload
        def close(self):
            pass
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            return False

    project = temp_dir / "project"
    project.mkdir()
    target = project / "sample.py"
    target.write_text("if ready:\n    value = 1\n", encoding="utf-8")
    models = temp_dir / "models"
    models.mkdir()
    (models / "coder-7b.gguf").write_text("model", encoding="utf-8")
    (models / "coder-14b.gguf").write_text("model", encoding="utf-8")
    old = architect_engine.MODELS_DIR, architect_engine.REPO_DIR, architect_engine.subprocess.Popen, architect_engine.urllib.request.urlopen
    requests = []
    responses = iter([
        {"intent": "read_file", "files": ["sample.py"]},
        {"intent": "interview", "text": "Изучи формат файла"},
        {"intent": "reply", "text": "Передано хирургу"},
    ])
    try:
        architect_engine.MODELS_DIR = str(models)
        architect_engine.REPO_DIR = str(project)
        architect_engine.subprocess.Popen = lambda *_args, **_kwargs: Process()
        def urlopen(request, *_args, **_kwargs):
            requests.append(json.loads(request.data.decode()))
            return Response(next(responses))
        architect_engine.urllib.request.urlopen = urlopen
        result, _ = architect_engine.run_architect_session(
            "Сделай правку", [], lambda: None, lambda: None, cancel_event=threading.Event()
        )
        assert result["text"] == "Передано хирургу"
        assert len(requests) == 3
        assert any("Соображения разведчика" in message["content"] for message in requests[2]["messages"])

        invalid, error, _, _ = architect_engine.validate_and_stage_config(
            "sample.py", new_text="else:", insert_after_line=1
        )
        assert not invalid and "Нельзя вставлять ветку" in error
        ok, _, staged, _ = architect_engine.validate_and_stage_config(
            "sample.py", new_text="value = 2", insert_after_line=1
        )
        assert ok and "    value = 2" in staged

        ok, new_path, content, source_hash = architect_engine.validate_and_stage_config(
            "new.py", new_text="value = 3", create_file=True
        )
        assert ok and source_hash == "" and not Path(new_path).exists()
        assert "value = 3" in content
    finally:
        architect_engine.MODELS_DIR, architect_engine.REPO_DIR, architect_engine.subprocess.Popen, architect_engine.urllib.request.urlopen = old


def test_architect_guardrails(temp_dir: Path) -> None:
    class Process:
        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    class Response:
        def __init__(self, payload):
            self.payload = json.dumps({"choices": [{"message": {"content": json.dumps(payload)}}]}).encode()

        def read(self):
            return self.payload

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    project = temp_dir / "project"
    project.mkdir()
    (project / "one.py").write_text("value = 1\n", encoding="utf-8")
    models = temp_dir / "models"
    models.mkdir()
    (models / "coder-14b.gguf").write_text("model", encoding="utf-8")
    old = architect_engine.MODELS_DIR, architect_engine.REPO_DIR, architect_engine.subprocess.Popen, architect_engine.urllib.request.urlopen
    try:
        architect_engine.MODELS_DIR = str(models)
        architect_engine.REPO_DIR = str(project)
        architect_engine.subprocess.Popen = lambda *_args, **_kwargs: Process()

        responses = iter([
            {"intent": "read_file", "files": ["one.py"]},
            {"intent": "read_file", "files": ["one.py"]},
            {"intent": "read_file", "files": ["one.py"]},
            {"intent": "read_file", "files": ["one.py"]},
            {"intent": "read_file", "files": ["one.py"]},
            {"intent": "reply", "text": "шестой шаг"},
        ])
        architect_engine.urllib.request.urlopen = lambda *_args, **_kwargs: Response(next(responses))
        result, _ = architect_engine.run_architect_session(
            "Проверь файл", [], lambda: None, lambda: None, cancel_event=threading.Event()
        )
        assert result == {"intent": "reply", "text": "шестой шаг"}

        responses = iter([
            {"plan": ["Создать файл", "Подключить вызов"], "intent": "propose_config", "changes": [{
                "file": "new.py", "create_file": True, "start_line": 999,
                "end_line": 999, "insert_after_line": 999, "new_text": "value = 3",
            }]},
        ])
        architect_engine.urllib.request.urlopen = lambda *_args, **_kwargs: Response(next(responses))
        result, _ = architect_engine.run_architect_session(
            "Создай файл", [], lambda: None, lambda: None, cancel_event=threading.Event()
        )
        assert result["intent"] == "propose_config"
        assert result["_changes"][0]["old_text"] == ""
        assert result["_continuation_task"] == "Создай файл"
        assert result["_continuation_plan"] == ["Создать файл", "Подключить вызов"]
        assert result["_applied_steps"] == []
        assert result["_continuation_depth"] == 0
        assert not (project / "new.py").exists()
    finally:
        architect_engine.MODELS_DIR, architect_engine.REPO_DIR, architect_engine.subprocess.Popen, architect_engine.urllib.request.urlopen = old


def test_scout_propose_shell_handoff_for_development(temp_dir: Path) -> None:
    class Process:
        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

        def kill(self):
            pass

    class Response:
        def __init__(self, payload):
            self.payload = json.dumps({"choices": [{"message": {"content": json.dumps(payload)}}]}).encode()

        def read(self):
            return self.payload

        def close(self):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    project = temp_dir / "project"
    project.mkdir()
    (project / "one.py").write_text("value = 1\n", encoding="utf-8")
    models = temp_dir / "models"
    models.mkdir()
    for model in ("coder-7b.gguf", "coder-14b.gguf"):
        (models / model).write_text("model", encoding="utf-8")
    old = architect_engine.MODELS_DIR, architect_engine.REPO_DIR, architect_engine.subprocess.Popen, architect_engine.urllib.request.urlopen
    try:
        architect_engine.MODELS_DIR = str(models)
        architect_engine.REPO_DIR = str(project)
        architect_engine.subprocess.Popen = lambda *_args, **_kwargs: Process()

        def run_session(user_text, payloads):
            processes = []
            architect_engine.subprocess.Popen = lambda *_args, **_kwargs: processes.append(Process()) or processes[-1]
            responses = iter(payloads)
            architect_engine.urllib.request.urlopen = lambda *_args, **_kwargs: Response(next(responses))
            result, _ = architect_engine.run_architect_session(
                user_text, [], lambda: None, lambda: None, cancel_event=threading.Event()
            )
            return result, processes

        result, processes = run_session(
            "Добавь функцию в Реплику",
            [
                {"intent": "read_file", "files": ["one.py"]},
                {"intent": "propose_shell", "cmd": "echo unsafe"},
                {"intent": "reply", "text": "передано хирургу"},
            ],
        )
        assert result == {"intent": "reply", "text": "передано хирургу"}
        assert len(processes) == 2

        result, processes = run_session(
            "Выполни команду",
            [{"intent": "propose_shell", "cmd": "echo unsafe"}, {"intent": "reply", "text": "пустой контекст"}],
        )
        assert result == {"intent": "reply", "text": "пустой контекст"}
        assert len(processes) == 2
    finally:
        architect_engine.MODELS_DIR, architect_engine.REPO_DIR, architect_engine.subprocess.Popen, architect_engine.urllib.request.urlopen = old


def _run_smoke_tests() -> None:
    test_macro_validation()
    test_confirmation_requires_an_unambiguous_reply()
    test_config_continuation_starts_next_stage_and_stops_at_depth_limit()
    test_recording_completion_keeps_a_new_request_id()
    test_cancel_does_not_clear_a_restarted_request_id()
    test_cancel_stops_blocked_recording_and_runtime_limits_clients()
    with tempfile.TemporaryDirectory() as temp:
        temp_dir = Path(temp)
        test_plugin_timeout(temp_dir)
        test_split_modules_keep_engine_path_overrides(temp_dir)
        test_staging_hash_and_lessons(temp_dir)
        test_code_navigation_and_range_editing(temp_dir)
    test_web_search_uses_searxng_and_falls_back()
    with tempfile.TemporaryDirectory() as temp:
        test_groq_success_keeps_fast_server_running(Path(temp))
        test_groq_429_switches_models_and_falls_back_to_local(Path(temp))
        test_groq_compacts_read_history_and_switches_to_qwen(Path(temp))
    with tempfile.TemporaryDirectory() as temp:
        test_scout_handoff_starts_surgeon_and_closes_servers(Path(temp))
    with tempfile.TemporaryDirectory() as temp:
        test_interview_duplicate_and_limit_are_blocked(Path(temp))
    with tempfile.TemporaryDirectory() as temp:
        test_scout_interview_handoff_and_safe_staging(Path(temp))
    with tempfile.TemporaryDirectory() as temp:
        test_architect_guardrails(Path(temp))
    with tempfile.TemporaryDirectory() as temp:
        test_scout_propose_shell_handoff_for_development(Path(temp))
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
