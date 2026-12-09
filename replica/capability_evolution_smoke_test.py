#!/usr/bin/env python3
"""Fast smoke tests for Replica's capability and evolution safeguards."""

import json
from pathlib import Path
import shutil
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).parent))

import architect_engine
from capability_broker import CapabilityBroker, run_installed_plugins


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


def main() -> None:
    test_macro_validation()
    with tempfile.TemporaryDirectory() as temp:
        temp_dir = Path(temp)
        test_plugin_timeout(temp_dir)
        test_staging_hash_and_lessons(temp_dir)
        test_code_navigation_and_range_editing(temp_dir)
    print("capability/evolution smoke test: OK")


if __name__ == "__main__":
    main()
