"""Tests for the Google Analytics plugin: its setup check and its manifest.

Run: python3 -m unittest discover -s plugins/google-analytics/tests
The fake pipx programs are POSIX shell scripts, so the setup tests are skipped on Windows.
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
PLUGIN = Path(__file__).resolve().parent.parent
CHECK = PLUGIN / "check_google_analytics.py"


def run_check(fake_pipx=None):
    """Runs the setup check with PATH holding only a fake pipx (or nothing)."""
    with tempfile.TemporaryDirectory() as folder:
        if fake_pipx is not None:
            program = Path(folder) / "pipx"
            program.write_text("#!/bin/sh\n" + fake_pipx)
            program.chmod(0o755)
        env = {key: value for key, value in os.environ.items() if key != "PATH"}
        env["PATH"] = folder
        return subprocess.run([sys.executable, str(CHECK)], cwd=PLUGIN, env=env,
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)


@unittest.skipIf(os.name == "nt", "the fake programs are shell scripts")
class SetupCheck(unittest.TestCase):
    def assert_fails_with_fix(self, result, reason):
        self.assertEqual(result.returncode, 1, result)
        last = result.stderr.strip().splitlines()[-1]
        self.assertIn(reason, last)
        # The app shows only the last line, so the fix has to be on it.
        self.assertIn("Install pipx", last)
        self.assertIn("Set up again", last)

    def test_missing_pipx_explains_the_fix(self):
        self.assert_fails_with_fix(run_check(None), "not on PATH")

    def test_pipx_found(self):
        result = run_check('[ "$1" = "--version" ] && echo "1.7.1" && exit 0\nexit 9\n')
        self.assertEqual(result.returncode, 0, result)
        self.assertIn("pipx 1.7.1", result.stdout)

    def test_broken_pipx_fails(self):
        self.assert_fails_with_fix(run_check("exit 3\n"), "failed (exit 3)")

    def test_old_python_is_refused(self):
        spec = importlib.util.spec_from_file_location("check", CHECK)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.main(version=(3, 9, 0)), 1)


class Manifest(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())
        self.server = json.loads((PLUGIN / ".mcp.json").read_text())["mcpServers"]["google-analytics"]
        self.agentd = json.loads((PLUGIN / "agentd-plugin.json").read_text())

    def test_the_server_is_never_started_with_write_tools(self):
        self.assertEqual(self.server["command"], "pipx")
        self.assertEqual(self.server["args"], ["run", "analytics-mcp"])
        self.assertNotIn("--allow-write", json.dumps(self.server))

    def test_the_key_reaches_the_server_only_as_a_file(self):
        self.assertEqual(self.server["env"]["GOOGLE_APPLICATION_CREDENTIALS"], "${user_config.ga_credentials}")
        self.assertIn("ga_credentials", self.agentd["secretFiles"])
        # Nothing but declared settings is expanded into the server's environment.
        for value in self.server["env"].values():
            self.assertIn(value[len("${user_config."):-1], self.manifest["userConfig"])

    def test_every_setting_says_what_to_enter(self):
        for name, setting in self.manifest["userConfig"].items():
            self.assertEqual(setting["type"], "string", name)
            self.assertTrue(setting["title"] and setting["description"], name)

    def test_readme_names_each_setting_and_the_read_only_rule(self):
        readme = (PLUGIN / "README.md").read_text()
        for name in self.manifest["userConfig"]:
            self.assertIn(f"`{name}`", readme)
        self.assertIn("never passes `--allow-write`", readme)


if __name__ == "__main__":
    unittest.main()
