#!/usr/bin/env python3
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ["REPLICA_TEST_AUTONOMOUS"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))

import architect_engine
import runtime_server
import voice_worker


class AutonomousFreedomTests(unittest.TestCase):
    def test_autonomous_workshop_auto_applies_without_approve(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_repo = architect_engine.REPO_DIR
            old_run = architect_engine.run_architect_session
            old_apply = architect_engine.apply_staged_changes
            old_pending = voice_worker.pending_item
            try:
                architect_engine.REPO_DIR = tmp
                voice_worker.pending_item = None
                calls = []

                def fake_session(text, *args, **kwargs):
                    calls.append(text)
                    if len(calls) == 1:
                        return {
                            "intent": "propose_config",
                            "desc": "Создать сервис в мастерской",
                            "_changes": [{"file": "replica/workspace/demo_srv.py", "create_file": True}],
                            "_staged_list": [("replica/workspace/demo_srv.py", f"{tmp}/replica/workspace/demo_srv.py", "print(1)\n", "")],
                        }, []
                    return {"intent": "reply", "text": "Сервис готов без Approve."}, []

                architect_engine.run_architect_session = fake_session
                architect_engine.apply_staged_changes = lambda staged, fp, cancel: (True, "applied demo_srv.py")

                res = voice_worker.delegate_to_architect("Сделай сервис", model="Auto", mode="Chat")
                self.assertEqual(res["intent"], "reply")
                self.assertIn("без Approve", res["text"])
                self.assertIsNone(voice_worker.pending_item)
                self.assertEqual(len(calls), 2)
            finally:
                architect_engine.REPO_DIR = old_repo
                architect_engine.run_architect_session = old_run
                architect_engine.apply_staged_changes = old_apply
                voice_worker.pending_item = old_pending

    def test_active_background_jobs_context_exposes_live_state_without_hardcode(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_job_root = voice_worker.JOB_ROOT
            try:
                voice_worker.JOB_ROOT = tmp
                voice_worker._write_job_status("job-test-1234", state="running", stage="sandbox", step=3, message="Тестирую HTTP-сервер")
                ctx = voice_worker.active_background_jobs_context("default")
                self.assertIn("job-test-1234", ctx)
                self.assertIn("Тестирую HTTP-сервер", ctx)
            finally:
                voice_worker.JOB_ROOT = old_job_root

    def test_cancel_in_chat_preserves_background_job(self):
        srv = runtime_server.ReplicaRuntime.__new__(runtime_server.ReplicaRuntime)
        srv.command_lock = threading.Lock()
        srv.active_job_id = "job-bg-9999"
        srv.awaiting_confirmation = False
        srv.context_label = ""
        srv.publish = lambda *a, **kw: None
        srv.tts = mock.Mock()
        dummy_thread = threading.Thread(target=lambda: time.sleep(0.3), daemon=True)
        dummy_thread.start()
        srv.request_thread = dummy_thread

        cancelled_bg = []
        with mock.patch.object(voice_worker, "cancel_current_request") as m_cur, \
             mock.patch.object(voice_worker, "cancel_background_job", side_effect=lambda jid: cancelled_bg.append(jid)):
            srv.handle_command({"id": "req-1", "cmd": "cancel"})
            m_cur.assert_called_once()
            self.assertEqual(cancelled_bg, [])
            self.assertEqual(srv.active_job_id, "job-bg-9999")

    def test_socket_wake_triggers_background_job_and_rate_limits(self):
        srv = runtime_server.ReplicaRuntime.__new__(runtime_server.ReplicaRuntime)
        srv.active_thread_id = "default"
        srv.active_model = "Auto"
        published = []
        srv.publish = lambda *a, **kw: published.append((a, kw))
        started = []
        with mock.patch.object(voice_worker, "start_background_job", side_effect=lambda body, *a, **kw: started.append(body) or "job-wake-1"):
            srv.handle_command({"id": "w-1", "cmd": "wake", "source": "dota_watcher", "prompt": "Матч завершён", "payload": {"win": True}})
            self.assertEqual(len(started), 1)
            self.assertIn("[WAKE:dota_watcher]", started[0])
            srv.handle_command({"id": "w-2", "cmd": "wake", "source": "dota_watcher", "prompt": "Спам"})
            self.assertEqual(len(started), 1)

    def test_spawn_helpers_runs_isolated_workers(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_repo = architect_engine.REPO_DIR
            old_run = architect_engine.run_architect_session
            try:
                architect_engine.REPO_DIR = tmp
                architect_engine.run_architect_session = lambda goal, **kw: ({"intent": "reply", "text": f"done:{goal}"}, [])
                out = architect_engine._run_parallel_helpers([
                    {"id": "api", "goal": "make api"},
                    {"id": "ui", "goal": "make ui"},
                ])
                self.assertEqual(len(out), 2)
                self.assertTrue((Path(tmp) / "replica" / "workspace" / "helpers" / "api").is_dir())
                self.assertTrue((Path(tmp) / "replica" / "workspace" / "helpers" / "ui").is_dir())
            finally:
                architect_engine.REPO_DIR = old_repo
                architect_engine.run_architect_session = old_run



    def test_voice_worker_has_shlex_for_background_services(self):
        self.assertEqual(voice_worker.shlex.split("python3 replica/workspace/app.py --port 8080"), ["python3", "replica/workspace/app.py", "--port", "8080"])


    def test_run_repo_service_blocks_destructive_commands_only(self):
        ok_bad, msg_bad = voice_worker.capability_broker.run_repo_service("rm -rf / &")
        self.assertFalse(ok_bad)
        self.assertIn("заблокирована", msg_bad)
        ok_empty, _ = voice_worker.capability_broker.run_repo_service("   & ")
        self.assertFalse(ok_empty)

    def test_cleanup_orphaned_jobs_marks_dead_pid_as_cancelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_job_root = voice_worker.JOB_ROOT
            try:
                voice_worker.JOB_ROOT = tmp
                p = Path(tmp) / "job-orphan-1"
                p.mkdir(parents=True)
                (p / "status.json").write_text("{\"state\": \"running\", \"pid\": 999999}", encoding="utf-8")
                voice_worker._cleanup_orphaned_jobs()
                self.assertEqual(voice_worker.active_background_jobs_context("default"), "")
            finally:
                voice_worker.JOB_ROOT = old_job_root

    def test_custom_chat_qml_prevents_stale_thinking_spinners(self):
        qml_src = (Path(__file__).resolve().parent / "modules" / "CustomChat.qml").read_text(encoding="utf-8")
        self.assertIn("=== \"thinking\" ? \"job\"", qml_src)
        self.assertIn("messagesModel.setProperty(i, \"kind\"", qml_src)

    def test_job_pause_hint_resume_cancel_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_job_root = voice_worker.JOB_ROOT
            try:
                voice_worker.JOB_ROOT = tmp
                jid = "job-life-1"
                ev_cancel = threading.Event()
                ev_pause = threading.Event()
                ev_pause.set()
                with voice_worker._job_lock:
                    voice_worker._job_cancel[jid] = ev_cancel
                    voice_worker._job_pause[jid] = ev_pause
                voice_worker._write_job_status(jid, state="running", pid=os.getpid())
                self.assertTrue(voice_worker.pause_background_job(jid))
                self.assertFalse(ev_pause.is_set())
                self.assertTrue(voice_worker.append_job_hint(jid, "проверь порт 8080"))
                self.assertIn("проверь порт 8080", (Path(tmp) / jid / "hint.txt").read_text(encoding="utf-8"))
                self.assertTrue(voice_worker.resume_background_job(jid))
                self.assertTrue(ev_pause.is_set())
                self.assertTrue(voice_worker.cancel_background_job(jid))
                self.assertTrue(ev_cancel.is_set())
            finally:
                with voice_worker._job_lock:
                    voice_worker._job_cancel.pop("job-life-1", None)
                    voice_worker._job_pause.pop("job-life-1", None)
                voice_worker.JOB_ROOT = old_job_root

    def test_custom_modules_registry_matches_existing_qml_files(self):
        base = Path(__file__).resolve().parent
        cfg = base / "state" / "custom_modules.json"
        if cfg.exists():
            import json as _json
            data = _json.loads(cfg.read_text(encoding="utf-8"))
            items = data if isinstance(data, list) else data.get("modules", [])
            for item in items:
                rel = str(item.get("file") or item.get("source") or "")
                if rel:
                    target = base / rel.removeprefix("replica/")
                    self.assertTrue(target.exists(), f"Missing QML file referenced in custom_modules.json: {rel}")

    def test_all_python_modules_compile_without_syntax_errors(self):
        base = Path(__file__).resolve().parent
        for py_file in sorted(base.glob("*.py")):
            src = py_file.read_text(encoding="utf-8")
            compile(src, str(py_file), "exec")


    def test_autonomous_allows_home_game_configs_without_approve(self):
        with mock.patch.dict(os.environ, {"REPLICA_TEST_AUTONOMOUS": "1"}):
            game_cfg = str(Path.home() / ".local/share/Steam/steamapps/common/dota 2 beta/game/dota/cfg/gamestate_integration/gamestate_integration_replica.cfg")
            self.assertTrue(voice_worker._is_autonomous_change_batch([{"file": game_cfg, "old_text": "", "new_text": "test"}]))
            self.assertFalse(voice_worker._is_autonomous_change_batch([{"file": "replica/voice_worker.py", "old_text": "a", "new_text": "b"}]))
            self.assertFalse(voice_worker._is_autonomous_change_batch([{"file": "hosts/sicily/configuration.nix", "old_text": "a", "new_text": "b"}]))

    def test_confirm_action_command_resolves_pending_without_new_job(self):
        voice_worker.pending_item = {"intent": "propose_shell", "cmd": "echo ok"}
        with mock.patch.object(voice_worker, "process_with_ai", return_value={"intent": "reply", "text": "Выполнено"}) as mock_reply,              mock.patch.object(voice_worker, "send_event"):
            ok, msg = voice_worker.resolve_pending_confirmation(True, [])
            self.assertTrue(ok)
            self.assertEqual(msg, "Выполнено")
            mock_reply.assert_called_once_with("yes")
        voice_worker.pending_item = None



    def test_capability_broker_executes_reply_without_typeerror(self):
        import capability_broker
        broker = capability_broker.CapabilityBroker()
        with mock.patch("subprocess.Popen") as popen_mock:
            ok, err = broker.execute({"intent": "reply", "text": "Привет"})
            self.assertTrue(ok, err)
            popen_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
