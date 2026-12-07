#!/usr/bin/env python3
"""Fast smoke tests for Replica's capability and evolution safeguards."""

import json
from pathlib import Path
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


def main() -> None:
    test_macro_validation()
    with tempfile.TemporaryDirectory() as temp:
        temp_dir = Path(temp)
        test_plugin_timeout(temp_dir)
        test_staging_hash_and_lessons(temp_dir)
    print("capability/evolution smoke test: OK")


if __name__ == "__main__":
    main()
