import json
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import dota_bridge


class DotaBridgeTests(unittest.TestCase):
    def test_grid_path_honours_configured_userdata_and_account(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "userdata"
            first = root / "100" / "570/remote/cfg"
            preferred = root / "200" / "570/remote/cfg"
            first.mkdir(parents=True)
            preferred.mkdir(parents=True)
            (first / "hero_grid_config.json").write_text("{}", encoding="utf-8")
            (preferred / "hero_grid_config.json").write_text("{}", encoding="utf-8")
            with mock.patch.dict(os.environ, {"STEAM_USERDATA": str(root), "DOTA_STEAM_ACCOUNT": "200"}, clear=False):
                self.assertEqual(dota_bridge.get_grid_path(), str(preferred / "hero_grid_config.json"))

    def test_http_contract_returns_json_for_empty_state_and_grid(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            old_state = dota_bridge.STATE_FILE
            dota_bridge.STATE_FILE = str(state)
            try:
                def call(method, path, payload=b""):
                    handler = dota_bridge.GSIHandler.__new__(dota_bridge.GSIHandler)
                    handler.path = path
                    handler.rfile = io.BytesIO(payload)
                    handler.wfile = io.BytesIO()
                    handler.headers = {"Content-Length": str(len(payload))}
                    handler.send_response = lambda status: setattr(handler, "status", status)
                    handler.send_header = lambda *_args: None
                    handler.end_headers = lambda: None
                    getattr(handler, method)()
                    return handler.status, json.loads(handler.wfile.getvalue())

                self.assertEqual(call("do_GET", "/status"), (404, {"ok": False, "error": "no_state"}))
                self.assertEqual(call("do_POST", "/", b'{"map":{"game_time":42}}'), (200, {"ok": True}))
                status, payload = call("do_GET", "/status")
                self.assertEqual(status, 200)
                self.assertEqual(payload["state"]["map"]["game_time"], 42)
            finally:
                dota_bridge.STATE_FILE = old_state


if __name__ == "__main__":
    unittest.main()
