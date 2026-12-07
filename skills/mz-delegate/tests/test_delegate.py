from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "delegate.py"


def _make_fake_cli(directory: Path, name: str, body: str) -> Path:
    path = directory / name
    path.write_text(f"#!{sys.executable}\n{body}\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _run_cli(home: Path, *args: str, extra_env: dict[str, str] | None = None) -> tuple[int, dict]:
    env = {**os.environ, "MZ_DEV_HOME": str(home)}
    if extra_env:
        env.update(extra_env)
    proc = subprocess.run(
        [sys.executable, str(SCRIPT_PATH), *args, "--json"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    return proc.returncode, json.loads(proc.stdout)


class DelegateTest(unittest.TestCase):
    def test_role_silently_falls_back_to_use_host_when_no_external_cli_installed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            empty_path = root / "empty_bin"
            empty_path.mkdir()
            rc, data = _run_cli(
                home,
                "run",
                "--role",
                "review",
                "--workspace",
                str(root),
                "--prompt",
                "check diff",
                extra_env={"PATH": str(empty_path)},
            )
            self.assertEqual(rc, 13)
            self.assertEqual(data["status"], "USE_HOST")

    def test_role_prompts_once_when_external_cli_detected_and_executes_once_configured(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            bin_dir = root / "bin"
            bin_dir.mkdir()
            _make_fake_cli(
                bin_dir,
                "codex",
                (
                    "import json, sys\n"
                    "if '--version' in sys.argv: print('codex 1.0.0'); raise SystemExit(0)\n"
                    "print(json.dumps({'type': 'thread.started', 'thread_id': 'th_123'}))\n"
                    "print(json.dumps({'type': 'item.completed', 'item': {'text': 'PASS: clean diff'}}))\n"
                ),
            )
            path_env = {"PATH": str(bin_dir)}

            # 未配置但检测到 codex 时应提示 NEEDS_ROLE_CHOICE（含 host）
            rc, data = _run_cli(
                home, "run", "--role", "review", "--workspace", str(root), "--prompt", "review it", extra_env=path_env
            )
            self.assertEqual(rc, 12)
            self.assertEqual(data["status"], "NEEDS_ROLE_CHOICE")
            self.assertEqual(data["candidates"], ["host", "codex"])

            # 配置 review=codex 与 implement=codex 会发出异构视角警告
            rc_cfg, cfg_data = _run_cli(
                home, "config", "--set-role", "review=codex", "--set-role", "implement=codex", extra_env=path_env
            )
            self.assertEqual(rc_cfg, 0)
            self.assertTrue(any("异构" in w for w in cfg_data["warnings"]))

            # 运行 review 角色并验证产物与 session_id 提取
            rc_run, run_data = _run_cli(
                home, "run", "--role", "review", "--workspace", str(root), "--prompt", "review it", extra_env=path_env
            )
            self.assertEqual(rc_run, 0)
            self.assertEqual(run_data["status"], "OK")
            self.assertEqual(run_data["mode"], "read")
            self.assertEqual(run_data["session_id"], "th_123")
            self.assertIn("PASS: clean diff", Path(run_data["output_path"]).read_text(encoding="utf-8"))

    def test_builtin_claude_and_gemini_dry_run_and_resume_execution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            bin_dir = root / "bin"
            bin_dir.mkdir()
            _make_fake_cli(
                bin_dir,
                "claude",
                (
                    "import json, sys\n"
                    "if '--version' in sys.argv: print('claude 2.0'); raise SystemExit(0)\n"
                    "print(json.dumps({'result': 'ARGS:' + ' '.join(sys.argv[1:]), 'session_id': 'cl_99'}))\n"
                ),
            )
            path_env = {"PATH": str(bin_dir)}

            # 别名 cc 应解析为 claude，并支持 --session 续接
            rc, data = _run_cli(
                home,
                "run",
                "--runner",
                "cc",
                "--mode",
                "read",
                "--workspace",
                str(root),
                "--session",
                "cl_88",
                "--prompt",
                "follow up",
                extra_env=path_env,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(data["runner"], "claude")
            self.assertEqual(data["session_id"], "cl_99")
            out = Path(data["output_path"]).read_text(encoding="utf-8")
            self.assertIn("--resume cl_88", out)
            self.assertIn("--permission-mode plan", out)

            # gemini 离线 --dry-run 校验
            rc_g, g_data = _run_cli(
                home,
                "run",
                "--runner",
                "gemini-cli",
                "--mode",
                "read",
                "--workspace",
                str(root),
                "--prompt",
                "audit",
                "--dry-run",
                extra_env=path_env,
            )
            self.assertEqual(rc_g, 0)
            self.assertEqual(g_data["status"], "DRY_RUN")
            self.assertEqual(g_data["runner"], "gemini")
            self.assertIn("--approval-mode", g_data["command"])

    def test_custom_runner_template_and_read_only_enforcement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            bin_dir = root / "bin"
            bin_dir.mkdir()
            fake_bin = _make_fake_cli(
                bin_dir,
                "mycli",
                (
                    "import sys\n"
                    "text = sys.stdin.read()\n"
                    "print('GOT:' + text.strip() + ' SID=custom_42')\n"
                ),
            )
            # 1. 不支持只读的自定义 CLI 禁止分配给 review 或 --mode read
            no_ro_spec = json.dumps({"bin": str(fake_bin), "supports_read": False, "write_args": ["exec"]})
            rc_add, _ = _run_cli(home, "config", "--set-custom-runner", "kimi-like", "--spec", no_ro_spec)
            self.assertEqual(rc_add, 0)

            rc_bad_role, bad_role = _run_cli(home, "config", "--set-role", "review=kimi-like")
            self.assertEqual(rc_bad_role, 2)
            self.assertEqual(bad_role["status"], "ERROR")

            rc_bad_mode, _ = _run_cli(
                home, "run", "--runner", "kimi-like", "--mode", "read", "--workspace", str(root), "--prompt", "hi"
            )
            self.assertEqual(rc_bad_mode, 2)

            # 2. 支持只读 + stdin + session_regex 的自定义 CLI 正常执行
            ro_spec = json.dumps(
                {
                    "bin": str(fake_bin),
                    "aliases": ["mc"],
                    "supports_read": True,
                    "read_args": ["--ro"],
                    "write_args": ["--rw"],
                    "prompt_via": "stdin",
                    "session_regex": r"SID=([A-Za-z0-9_]+)",
                }
            )
            rc_ok_add, _ = _run_cli(home, "config", "--set-custom-runner", "myrunner", "--spec", ro_spec)
            self.assertEqual(rc_ok_add, 0)

            rc_run, run_data = _run_cli(
                home, "run", "--runner", "mc", "--mode", "read", "--workspace", str(root), "--prompt", "hello world"
            )
            self.assertEqual(rc_run, 0)
            self.assertEqual(run_data["session_id"], "custom_42")
            self.assertIn("GOT:hello world", Path(run_data["output_path"]).read_text(encoding="utf-8"))

    def test_diagnose_dual_slots_with_mixed_external_and_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            rc_cfg, _ = _run_cli(home, "config", "--set-role", "diagnose=codex,host")
            self.assertEqual(rc_cfg, 0)

            rc1, d1 = _run_cli(
                home,
                "run",
                "--role",
                "diagnose",
                "--role-slot",
                "1",
                "--workspace",
                str(root),
                "--prompt",
                "find root cause",
                "--dry-run",
            )
            self.assertEqual(rc1, 0)
            self.assertEqual(d1["runner"], "codex")
            self.assertEqual(d1["mode"], "read")

            rc2, d2 = _run_cli(
                home,
                "run",
                "--role",
                "diagnose",
                "--role-slot",
                "2",
                "--workspace",
                str(root),
                "--prompt",
                "find root cause",
            )
            self.assertEqual(rc2, 13)
            self.assertEqual(d2["status"], "USE_HOST")


if __name__ == "__main__":
    unittest.main()
