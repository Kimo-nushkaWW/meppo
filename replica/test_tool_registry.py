import os
import tempfile
import unittest

from replica import tool_registry


class ToolRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous = os.environ.get("REPLICA_STATE_DIR")
        os.environ["REPLICA_STATE_DIR"] = self.temp.name

    def tearDown(self):
        if self.previous is None:
            os.environ.pop("REPLICA_STATE_DIR", None)
        else:
            os.environ["REPLICA_STATE_DIR"] = self.previous
        self.temp.cleanup()

    def test_tool_must_pass_sandbox_before_install_and_runs_from_catalog(self):
        code = "def run(request):\n    return {'ok': True, 'echo': request.get('value')}\n"
        tested = tool_registry.sandbox_tool("echo_tool", "python", code, {"value": 7})
        self.assertTrue(tested["ok"], tested)
        ok, message = tool_registry.install_tool("echo_tool", "Echo value", "python", code, {"value": "number"}, tested)
        self.assertTrue(ok, message)
        result = tool_registry.run_tool("echo_tool", {"value": 9})
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["echo"], 9)
        self.assertEqual(len(tool_registry.list_tools()), 1)

    def test_disable_and_delete_are_catalog_operations(self):
        code = "def run(request):\n    return {'ok': True}\n"
        tested = tool_registry.sandbox_tool("switch_tool", "python", code)
        tool_registry.install_tool("switch_tool", "Switch", "python", code, test_result=tested)
        self.assertTrue(tool_registry.manage_tool("switch_tool", "disable")[0])
        self.assertFalse(tool_registry.run_tool("switch_tool")["ok"])
        self.assertTrue(tool_registry.manage_tool("switch_tool", "delete")[0])
        self.assertFalse(tool_registry.list_tools(include_disabled=True))

    def test_shell_tool_json_contract(self):
        code = "#!/usr/bin/env bash\nprintf '{\"ok\":true,\"kind\":\"shell\"}'\n"
        tested = tool_registry.sandbox_tool("shell_tool", "shell", code)
        self.assertTrue(tested["ok"], tested)


if __name__ == "__main__":
    unittest.main()

