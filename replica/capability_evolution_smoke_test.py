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

sys.path.insert(0, str(Path(__file__).parent))

import architect_engine
from capability_broker import CapabilityBroker, run_installed_plugins
import runtime_server
import voice_worker


def test_macro_validation() -> None:
    broker = CapabilityBroker()
    assert broker.validate_macro_actions([{"intent": "app", "target": "true"}] * 8)[0]
    assert not broker.validate_macro_actions([{"intent": "shell", "cmd": "id"}])[0]
    assert not broker.validate_macro_actions([{"intent": "reply"}] * 9)[0]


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


def main() -> None:
    test_macro_validation()
    test_confirmation_requires_an_unambiguous_reply()
    test_recording_completion_keeps_a_new_request_id()
    test_cancel_does_not_clear_a_restarted_request_id()
    test_cancel_stops_blocked_recording_and_runtime_limits_clients()
    with tempfile.TemporaryDirectory() as temp:
        temp_dir = Path(temp)
        test_plugin_timeout(temp_dir)
        test_staging_hash_and_lessons(temp_dir)
        test_code_navigation_and_range_editing(temp_dir)
    test_web_search_uses_searxng_and_falls_back()
    print("capability/evolution smoke test: OK")


if __name__ == "__main__":
    main()
