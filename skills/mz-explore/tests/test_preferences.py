from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "preferences.py"


def _run_prefs(home: Path, *args: str) -> tuple[int, dict]:
    env = {**os.environ, "MZ_DEV_HOME": str(home)}
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args, "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    return proc.returncode, json.loads(proc.stdout)


class PreferencesTest(unittest.TestCase):
    def test_missing_file_returns_empty_without_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "mz-home"
            rc, data = _run_prefs(home, "get", "mz-explore", "--host", "antigravity")
            self.assertEqual(rc, 0)
            self.assertEqual(data["status"], "OK")
            self.assertEqual(data["shared"], "")
            self.assertEqual(data["host_text"], "")

    def test_set_get_unset_isolates_skills_and_hosts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "mz-home"
            self.assertEqual(
                _run_prefs(home, "set", "mz-explore", "--all-hosts", "--text", "探索子 Agent 最多 3 个。")[0], 0
            )
            self.assertEqual(
                _run_prefs(home, "set", "mz-explore", "--host", "antigravity", "--text", "优先轻量模型。")[0], 0
            )
            self.assertEqual(
                _run_prefs(home, "set", "mz-plan", "--host", "claude-code", "--text", "默认开启子 Agent 编排模式。")[0], 0
            )

            rc, exp = _run_prefs(home, "get", "mz-explore", "--host", "antigravity")
            self.assertEqual(rc, 0)
            self.assertEqual(exp["shared"], "探索子 Agent 最多 3 个。")
            self.assertEqual(exp["host_text"], "优先轻量模型。")

            rc2, plan = _run_prefs(home, "get", "mz-plan", "--host", "claude-code")
            self.assertEqual(rc2, 0)
            self.assertEqual(plan["shared"], "")
            self.assertEqual(plan["host_text"], "默认开启子 Agent 编排模式。")

            # 清除宿主小节不影响跨宿主共享正文和其他 Skill
            self.assertEqual(_run_prefs(home, "unset", "mz-explore", "--host", "antigravity")[0], 0)
            _, after = _run_prefs(home, "get", "mz-explore", "--host", "antigravity")
            self.assertEqual(after["shared"], "探索子 Agent 最多 3 个。")
            self.assertEqual(after["host_text"], "")

            _, show = _run_prefs(home, "show")
            self.assertIn("mz-plan", show["data"])
            self.assertIn("mz-explore", show["data"])


if __name__ == "__main__":
    unittest.main()
