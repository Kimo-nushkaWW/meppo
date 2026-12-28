import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

from replica import toolbox


class ToolboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.previous = os.environ.get("REPLICA_REPO_DIR")
        self.previous_state = os.environ.get("REPLICA_STATE_DIR")
        self.previous_preview = os.environ.get("REPLICA_PREVIEW_DIR")
        os.environ["REPLICA_REPO_DIR"] = str(self.root)
        os.environ["REPLICA_STATE_DIR"] = str(self.root / "state")
        os.environ["REPLICA_PREVIEW_DIR"] = str(self.root / "preview")

    def tearDown(self):
        if self.previous is None:
            os.environ.pop("REPLICA_REPO_DIR", None)
        else:
            os.environ["REPLICA_REPO_DIR"] = self.previous
        if self.previous_state is None:
            os.environ.pop("REPLICA_STATE_DIR", None)
        else:
            os.environ["REPLICA_STATE_DIR"] = self.previous_state
        if self.previous_preview is None:
            os.environ.pop("REPLICA_PREVIEW_DIR", None)
        else:
            os.environ["REPLICA_PREVIEW_DIR"] = self.previous_preview
        self.temp.cleanup()

    def test_catalog_is_explicit_and_paths_are_bounded(self):
        names = {item["name"] for item in toolbox.tool_catalog()}
        self.assertIn("parallel_checks", names)
        self.assertFalse(toolbox.preview_artifact("/etc/hosts")["ok"])

    def test_svg_project_and_parallel_checks(self):
        (self.root / "icon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        result = toolbox.project_check(".", "svg")
        self.assertTrue(result["ok"])
        parallel = toolbox.parallel_checks([{"path": ".", "profile": "svg"}, {"path": ".", "profile": "svg"}])
        self.assertTrue(parallel["ok"])

    def test_python_profile_reports_syntax_without_creating_bytecode(self):
        source = self.root / "module.py"
        source.write_text("value = 42\n", encoding="utf-8")
        result = toolbox.project_check(".", "python", checks=["syntax"])
        self.assertTrue(result["ok"])
        self.assertFalse((self.root / "__pycache__").exists())
        source.write_text("value = (\n", encoding="utf-8")
        self.assertFalse(toolbox.project_check(".", "python", checks=["syntax"])["ok"])

    def test_document_formats_and_artifact_attachment(self):
        (self.root / "icon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
        (self.root / "rows.csv").write_text("name,value\nalpha,1\n", encoding="utf-8")
        self.assertEqual(toolbox.inspect_document("rows.csv", "csv")["rows"][1], ["alpha", "1"])
        (self.root / "state.json").write_text(json.dumps({"ready": True}), encoding="utf-8")
        self.assertTrue(toolbox.inspect_document("state.json", "json")["data"]["ready"])
        database = self.root / "data.sqlite"
        with sqlite3.connect(database) as db:
            db.execute("create table events (name text)")
            db.execute("insert into events values ('boot')")
            db.commit()
        sqlite_result = toolbox.inspect_document("data.sqlite", "sqlite")
        self.assertEqual(sqlite_result["tables"]["events"][0][0], "boot")
        attachment = toolbox.preview_artifact("icon.svg")["attachment"]
        self.assertTrue(attachment["preview"].startswith("file://"))
        proposal = toolbox.execute_tool("preview_artifact", {"name": "generated.svg", "content": '<svg xmlns="http://www.w3.org/2000/svg"/>'})
        self.assertTrue(proposal["ok"])
        self.assertEqual(proposal["attachment"]["name"], "generated.svg")

    def test_git_history_is_read_only_and_rollback_is_preview(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / "note.txt").write_text("hello\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "note.txt"], check=True)
        subprocess.run(["git", "-C", str(self.root), "-c", "user.name=Replica", "-c", "user.email=replica@example.invalid", "commit", "-qm", "initial"], check=True)
        status = toolbox.git_history("status")
        self.assertTrue(status["ok"])
        preview = toolbox.git_history("rollback_preview")
        self.assertTrue(preview["ok"])
        self.assertIn("подтверждённым", preview["message"])

    def test_local_api_rejects_public_hosts(self):
        self.assertFalse(toolbox.probe_local_api("https://example.com/health")["ok"])
        self.assertFalse(toolbox.probe_local_api("http://127.0.0.1:8000/health", "POST")["ok"])


if __name__ == "__main__":
    unittest.main()

