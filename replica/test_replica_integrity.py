import tempfile
import unittest
from pathlib import Path
from unittest import mock

import architect_staging
import architect_tools
import capability_broker
import freefall
import voice_worker


class ReplicaIntegrityTests(unittest.TestCase):
    def test_home_file_resolution_allows_user_config_but_not_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config = home / ".config" / "game"
            config.mkdir(parents=True)
            plain = config / "settings.json"
            plain.write_text("{}", encoding="utf-8")
            secret = config / ".env.local"
            secret.write_text("TOKEN=x", encoding="utf-8")
            old_home = architect_tools.HOME_DIR
            architect_tools.HOME_DIR = str(home)
            try:
                self.assertEqual(architect_tools._resolve_repo_file(str(plain)), str(plain))
                self.assertIsNone(architect_tools._resolve_repo_file(str(secret)))
            finally:
                architect_tools.HOME_DIR = old_home

    def test_fast_progress_reply_reads_live_job_status(self):
        old_root = voice_worker.JOB_ROOT
        try:
            with tempfile.TemporaryDirectory() as tmp:
                voice_worker.JOB_ROOT = tmp
                voice_worker._write_job_status("job-fast-1234", state="running", stage="sandbox", message="Рендерю виджет")
                result = voice_worker.parse_deterministic_fast_intent("как продвигается задача")
                self.assertEqual(result["intent"], "reply")
                self.assertIn("Рендерю виджет", result["text"])
        finally:
            voice_worker.JOB_ROOT = old_root

    def test_service_start_reports_journal_after_crash(self):
        def run(argv, **_kwargs):
            if argv[0] == "systemd-run":
                return mock.Mock(returncode=0, stdout="", stderr="")
            if argv[0] == "systemctl":
                return mock.Mock(returncode=3, stdout="failed\n", stderr="")
            return mock.Mock(returncode=0, stdout="Traceback: boom\n", stderr="")

        with mock.patch.object(capability_broker.subprocess, "run", side_effect=run), mock.patch.object(capability_broker.time, "sleep") as wait:
            ok, message = capability_broker.CapabilityBroker.run_repo_service("python3 app.py &")
        self.assertFalse(ok)
        wait.assert_called_once_with(0.8)
        self.assertIn("Traceback: boom", message)

    def test_custom_qml_requires_offscreen_preflight(self):
        candidate = "/tmp/CustomDemo.qml"
        good = {"ok": True, "vision": "Визуальный аудит без замечаний"}
        bad = {"ok": False, "lint": {"stderr": "import failed"}, "render": {"stdout": ""}}
        with mock.patch.object(freefall, "sandbox_qml_content", return_value=good) as sandbox:
            self.assertEqual(architect_staging._qml_offscreen_error(candidate, "ColumnLayout {}"), "")
            sandbox.assert_called_once()
        with mock.patch.object(freefall, "sandbox_qml_content", return_value=bad):
            self.assertIn("не прошла", architect_staging._qml_offscreen_error(candidate, "ColumnLayout {}"))


if __name__ == "__main__":
    unittest.main()
