#!/usr/bin/env python3
"""极简协议层跨 CLI 异构委托工具（Python 3.10+ 零第三方依赖）。

内置支持 claude / codex / gemini + host，并支持通过 ~/.mz-dev/delegate.json
的 custom_runners 模板零代码接入任意其他外部 CLI。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if sys.version_info < (3, 10):
    sys.stderr.write("错误：需要 Python 3.10 或更高版本。\n")
    raise SystemExit(2)

CONTRACT_VERSION = 1
HOME_ENV = "MZ_DEV_HOME"
CONFIG_FILE = "delegate.json"
RUNS_DIR = "runs"

EXIT_OK = 0
EXIT_RUNTIME = 1
EXIT_USAGE = 2
EXIT_NEEDS_ONBOARDING = 10
EXIT_NEEDS_RUNNER_CHOICE = 11
EXIT_NEEDS_ROLE_CHOICE = 12
EXIT_USE_HOST = 13

VALID_ROLES = {
    "review": {"mode": "read", "slots": 1},
    "critique": {"mode": "read", "slots": 1},
    "diagnose": {"mode": "read", "slots": 2},
    "implement": {"mode": "write", "slots": 1},
}

BUILTIN_RUNNERS: dict[str, dict[str, Any]] = {
    "claude": {
        "name": "claude",
        "bin": "claude",
        "aliases": ["cc", "claude-code"],
        "supports_read": True,
        "read_args": ["-p", "{prompt}", "--output-format", "json", "--permission-mode", "plan"],
        "write_args": ["-p", "{prompt}", "--output-format", "json", "--permission-mode", "bypassPermissions"],
        "resume_read_args": ["--resume", "{session}", "-p", "{prompt}", "--output-format", "json", "--permission-mode", "plan"],
        "resume_write_args": ["--resume", "{session}", "-p", "{prompt}", "--output-format", "json", "--permission-mode", "bypassPermissions"],
        "prompt_via": "arg",
        "parser": "claude_json",
    },
    "codex": {
        "name": "codex",
        "bin": "codex",
        "aliases": ["openai-codex"],
        "supports_read": True,
        "read_args": ["exec", "--json", "--sandbox", "read-only", "{prompt}"],
        "write_args": ["exec", "--json", "--full-auto", "{prompt}"],
        "resume_read_args": ["exec", "resume", "{session}", "--json", "--sandbox", "read-only", "{prompt}"],
        "resume_write_args": ["exec", "resume", "{session}", "--json", "--full-auto", "{prompt}"],
        "prompt_via": "arg",
        "parser": "codex_jsonl",
    },
    "gemini": {
        "name": "gemini",
        "bin": "gemini",
        "aliases": ["gemini-cli"],
        "supports_read": True,
        "read_args": ["-p", "{prompt}", "--output-format", "json", "--approval-mode", "plan"],
        "write_args": ["-p", "{prompt}", "--output-format", "json", "--approval-mode", "yolo"],
        "resume_read_args": ["--resume", "{session}", "-p", "{prompt}", "--output-format", "json", "--approval-mode", "plan"],
        "resume_write_args": ["--resume", "{session}", "-p", "{prompt}", "--output-format", "json", "--approval-mode", "yolo"],
        "prompt_via": "arg",
        "parser": "gemini_json",
    },
}

HOST_ALIASES = {"host", "native"}


def _home_dir(home_arg: str | None = None) -> Path:
    base = home_arg or os.environ.get(HOME_ENV) or str(Path.home() / ".mz-dev")
    return Path(base).expanduser().resolve()


def _config_path(home: Path) -> Path:
    return home / CONFIG_FILE


def _default_config() -> dict[str, Any]:
    return {
        "version": 1,
        "onboarded": False,
        "enabled_runners": [],
        "default_runner": "ask",
        "bins": {},
        "roles": {},
        "custom_runners": {},
    }


def _load_config(home: Path) -> dict[str, Any]:
    path = _config_path(home)
    cfg = _default_config()
    if not path.is_file():
        return cfg
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            cfg.update(raw)
    except (OSError, json.JSONDecodeError):
        return cfg
    for key in ("bins", "roles", "custom_runners"):
        if not isinstance(cfg.get(key), dict):
            cfg[key] = {}
    if not isinstance(cfg.get("enabled_runners"), list):
        cfg["enabled_runners"] = []
    return cfg


def _save_config(home: Path, cfg: dict[str, Any]) -> None:
    home.mkdir(parents=True, exist_ok=True)
    path = _config_path(home)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def _all_runners(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    runners: dict[str, dict[str, Any]] = {k: dict(v, builtin=True) for k, v in BUILTIN_RUNNERS.items()}
    for name, spec in cfg.get("custom_runners", {}).items():
        if not isinstance(spec, dict):
            continue
        norm = name.strip().lower()
        if not norm or norm in HOST_ALIASES:
            continue
        merged = dict(spec)
        merged["name"] = norm
        merged["builtin"] = False
        merged["supports_read"] = bool(merged.get("supports_read", False))
        merged["aliases"] = [str(a).strip().lower() for a in merged.get("aliases", []) if str(a).strip()]
        merged["prompt_via"] = str(merged.get("prompt_via", "arg")).lower()
        runners[norm] = merged
    return runners


def _resolve_runner_name(raw: str, cfg: dict[str, Any], *, allow_host: bool = False, allow_ask: bool = False) -> str | None:
    token = raw.strip().lower()
    if not token:
        return None
    if allow_ask and token == "ask":
        return "ask"
    if allow_host and token in HOST_ALIASES:
        return "host"
    runners = _all_runners(cfg)
    if token in runners:
        return token
    for name, spec in runners.items():
        if token in spec.get("aliases", []):
            return name
    return None


def _resolve_bin(name: str, spec: dict[str, Any], cfg: dict[str, Any]) -> str | None:
    override = cfg.get("bins", {}).get(name)
    if override:
        p = Path(override).expanduser()
        if p.is_file() and os.access(p, os.X_OK):
            return str(p.resolve())
        return None
    raw_bin = str(spec.get("bin", name)).strip()
    if not raw_bin:
        return None
    if os.sep in raw_bin or (os.altsep and os.altsep in raw_bin):
        p = Path(raw_bin).expanduser()
        return str(p.resolve()) if p.is_file() and os.access(p, os.X_OK) else None
    return shutil.which(raw_bin)


def _probe_version(bin_path: str) -> str | None:
    try:
        proc = subprocess.run(
            [bin_path, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3,
            check=False,
        )
        out = (proc.stdout or proc.stderr or "").strip().splitlines()
        return out[0][:120] if out else None
    except (OSError, subprocess.SubprocessError):
        return None


def _scan_runners(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for name, spec in _all_runners(cfg).items():
        bin_path = _resolve_bin(name, spec, cfg)
        results.append(
            {
                "name": name,
                "builtin": bool(spec.get("builtin", False)),
                "aliases": spec.get("aliases", []),
                "supports_read": bool(spec.get("supports_read", False)),
                "installed": bool(bin_path),
                "bin_path": bin_path,
                "version": _probe_version(bin_path) if bin_path else None,
            }
        )
    return results


def _role_warnings(cfg: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    roles = cfg.get("roles", {})
    impl = roles.get("implement")
    if isinstance(impl, str) and impl not in ("", "host", "ask"):
        for r in ("review", "critique"):
            if roles.get(r) == impl:
                warnings.append(
                    f"角色 {r} 与 implement 均指向 `{impl}`；建议更换为异构模型或 `host` 以保持独立视角。"
                )
    return warnings


def _validate_custom_spec(name: str, spec: Any) -> tuple[dict[str, Any] | None, str | None]:
    norm = name.strip().lower()
    if not norm or not re.match(r"^[a-z0-9][a-z0-9_-]*$", norm):
        return None, "Runner 名称必须由小写字母、数字、连字符或下划线组成。"
    if norm in HOST_ALIASES or norm in BUILTIN_RUNNERS or norm == "ask":
        return None, f"名称 `{norm}` 为内置保留名，请换一个自定义名称。"
    if not isinstance(spec, dict):
        return None, "自定义 Runner 配置必须是 JSON 对象。"
    if not str(spec.get("bin", "")).strip():
        return None, "自定义 Runner 必须提供非空的 `bin` 字段。"
    write_args = spec.get("write_args")
    if not isinstance(write_args, list) or not all(isinstance(x, str) for x in write_args):
        return None, "自定义 Runner 必须提供字符串数组 `write_args`。"
    supports_read = bool(spec.get("supports_read", False))
    if supports_read:
        read_args = spec.get("read_args")
        if not isinstance(read_args, list) or not all(isinstance(x, str) for x in read_args):
            return None, "`supports_read: true` 时必须提供字符串数组 `read_args`。"
    prompt_via = str(spec.get("prompt_via", "arg")).lower()
    if prompt_via not in {"arg", "stdin"}:
        return None, "`prompt_via` 仅支持 `arg` 或 `stdin`。"
    cleaned = {
        "bin": str(spec["bin"]).strip(),
        "aliases": [str(a).strip().lower() for a in spec.get("aliases", []) if str(a).strip()],
        "supports_read": supports_read,
        "write_args": list(write_args),
        "prompt_via": prompt_via,
    }
    if supports_read:
        cleaned["read_args"] = list(spec["read_args"])
    for opt_list in ("resume_args", "resume_read_args", "resume_write_args"):
        val = spec.get(opt_list)
        if val is not None:
            if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
                return None, f"`{opt_list}` 必须是字符串数组。"
            cleaned[opt_list] = list(val)
    if spec.get("session_regex"):
        try:
            re.compile(str(spec["session_regex"]))
        except re.error as exc:
            return None, f"`session_regex` 正则无效：{exc}"
        cleaned["session_regex"] = str(spec["session_regex"])
    return cleaned, None


def _build_command(
    spec: dict[str, Any],
    bin_path: str,
    *,
    mode: str,
    prompt: str,
    workspace: str,
    session: str | None,
) -> tuple[list[str], str | None]:
    if session:
        if mode == "read":
            template = spec.get("resume_read_args") or spec.get("resume_args") or spec.get("read_args")
        else:
            template = spec.get("resume_write_args") or spec.get("resume_args") or spec.get("write_args")
    else:
        template = spec.get("read_args") if mode == "read" else spec.get("write_args")
    assert isinstance(template, list)

    prompt_via = spec.get("prompt_via", "arg")
    args: list[str] = [bin_path]
    for item in template:
        rendered = (
            item.replace("{prompt}", prompt)
            .replace("{session}", session or "")
            .replace("{workspace}", workspace)
        )
        args.append(rendered)
    stdin_text = prompt if prompt_via == "stdin" else None
    return args, stdin_text


def _parse_output(spec: dict[str, Any], stdout: str) -> tuple[str, str | None]:
    parser = spec.get("parser")
    raw = stdout.strip()
    if parser == "claude_json" and raw:
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                text = obj.get("result") or obj.get("text") or raw
                sid = obj.get("session_id")
                return str(text), str(sid) if sid else None
        except json.JSONDecodeError:
            pass
    elif parser == "gemini_json" and raw:
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                text = obj.get("response") or obj.get("result") or obj.get("text") or raw
                sid = obj.get("session_id")
                return str(text), str(sid) if sid else None
        except json.JSONDecodeError:
            pass
    elif parser == "codex_jsonl" and raw:
        sid: str | None = None
        messages: list[str] = []
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                evt = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(evt, dict):
                continue
            if not sid and (evt.get("thread_id") or evt.get("session_id")):
                sid = str(evt.get("thread_id") or evt.get("session_id"))
            item = evt.get("item")
            if isinstance(item, dict) and item.get("text"):
                messages.append(str(item["text"]))
            elif evt.get("type") in {"message", "agent_message", "result"} and evt.get("text"):
                messages.append(str(evt["text"]))
        if messages or sid:
            return ("\n\n".join(messages) if messages else raw), sid

    regex = spec.get("session_regex")
    if regex and raw:
        m = re.search(str(regex), raw)
        if m:
            return raw, m.group(1)
    return raw, None


def _emit(payload: dict[str, Any], exit_code: int, as_json: bool) -> int:
    payload = {"contract_version": CONTRACT_VERSION, **payload}
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return exit_code
    status = payload.get("status", "OK")
    if status == "ERROR":
        print(f"[ERROR] {payload.get('error')}")
    elif status == "USE_HOST":
        print(f"[USE_HOST] {payload.get('message', '使用当前宿主原生子 Agent 执行。')}")
    elif status in {"NEEDS_ONBOARDING", "NEEDS_RUNNER_CHOICE", "NEEDS_ROLE_CHOICE"}:
        print(f"[{status}] {payload.get('message', '')}")
        if payload.get("candidates"):
            print(f"- 可选候选：{', '.join(payload['candidates'])}")
    elif status == "DRY_RUN":
        print(f"[DRY_RUN] runner={payload['runner']} mode={payload['mode']} workspace={payload['workspace']}")
        print(f"- command: {' '.join(payload['command'])}")
    elif "runners" in payload and "config" not in payload:
        print("# 已扫描外部 CLI Runner")
        for r in payload["runners"]:
            mark = f"已安装 ({r['bin_path']})" if r["installed"] else "未安装"
            ro = "支持只读" if r["supports_read"] else "不支持只读"
            ver = f" · {r['version']}" if r.get("version") else ""
            print(f"- `{r['name']}`：{mark} · {ro}{ver}")
    elif "config" in payload:
        c = payload["config"]
        print(f"# mz-delegate 配置（{payload['config_path']}）")
        print(f"- onboarded: {c.get('onboarded')}")
        print(f"- enabled_runners: {', '.join(c.get('enabled_runners', [])) or '(无)'}")
        print(f"- default_runner: {c.get('default_runner')}")
        print(f"- roles: {json.dumps(c.get('roles', {}), ensure_ascii=False)}")
        if c.get("custom_runners"):
            print(f"- custom_runners: {', '.join(sorted(c['custom_runners']))}")
        for w in payload.get("warnings", []):
            print(f"- [WARNING] {w}")
    else:
        print(f"[{status}] runner={payload.get('runner')} elapsed={payload.get('elapsed')}s")
        if payload.get("session_id"):
            print(f"- session_id: {payload['session_id']}")
        for key in ("output_path", "result_path", "events_path"):
            if payload.get(key):
                print(f"- {key}: {payload[key]}")
    return exit_code


def _cmd_onboard(args: argparse.Namespace, home: Path) -> int:
    cfg = _load_config(home)
    if args.scan:
        return _emit({"status": "OK", "runners": _scan_runners(cfg)}, EXIT_OK, args.json)
    if not args.enable:
        return _emit({"status": "ERROR", "error": "请指定 `--scan` 或 `--enable <runner1,runner2>`。"}, EXIT_USAGE, args.json)
    enabled: list[str] = []
    for raw in args.enable.split(","):
        resolved = _resolve_runner_name(raw, cfg)
        if not resolved:
            return _emit({"status": "ERROR", "error": f"未知的 Runner：{raw.strip()}"}, EXIT_USAGE, args.json)
        if resolved not in enabled:
            enabled.append(resolved)
    default_r = _resolve_runner_name(args.default_runner or "ask", cfg, allow_ask=True)
    if not default_r:
        return _emit({"status": "ERROR", "error": f"无效的默认 Runner：{args.default_runner}"}, EXIT_USAGE, args.json)
    if default_r != "ask" and default_r not in enabled:
        return _emit({"status": "ERROR", "error": f"默认 Runner `{default_r}` 必须在 `--enable` 列表中。"}, EXIT_USAGE, args.json)
    cfg["onboarded"] = True
    cfg["enabled_runners"] = enabled
    cfg["default_runner"] = default_r
    _save_config(home, cfg)
    return _emit(
        {"status": "OK", "config_path": str(_config_path(home)), "config": cfg, "warnings": _role_warnings(cfg)},
        EXIT_OK,
        args.json,
    )


def _cmd_config(args: argparse.Namespace, home: Path) -> int:
    cfg = _load_config(home)
    changed = False

    if args.set_custom_runner:
        if not args.spec:
            return _emit({"status": "ERROR", "error": "`--set-custom-runner` 需要配合 `--spec '<json>'`。"}, EXIT_USAGE, args.json)
        try:
            spec_obj = json.loads(args.spec)
        except json.JSONDecodeError as exc:
            return _emit({"status": "ERROR", "error": f"`--spec` JSON 解析失败：{exc}"}, EXIT_USAGE, args.json)
        cleaned, err = _validate_custom_spec(args.set_custom_runner, spec_obj)
        if err or not cleaned:
            return _emit({"status": "ERROR", "error": err or "无效模板"}, EXIT_USAGE, args.json)
        cfg["custom_runners"][args.set_custom_runner.strip().lower()] = cleaned
        changed = True

    if args.remove_custom_runner:
        target = args.remove_custom_runner.strip().lower()
        cfg["custom_runners"].pop(target, None)
        cfg["enabled_runners"] = [r for r in cfg["enabled_runners"] if r != target]
        changed = True

    if args.set_bin:
        for pair in args.set_bin:
            if "=" not in pair:
                return _emit({"status": "ERROR", "error": f"`--set-bin` 格式应为 runner=/path：{pair}"}, EXIT_USAGE, args.json)
            r_raw, b_path = pair.split("=", 1)
            resolved = _resolve_runner_name(r_raw, cfg)
            if not resolved:
                return _emit({"status": "ERROR", "error": f"未知的 Runner：{r_raw}"}, EXIT_USAGE, args.json)
            cfg["bins"][resolved] = b_path.strip()
            changed = True

    if args.set_default_runner:
        resolved = _resolve_runner_name(args.set_default_runner, cfg, allow_ask=True)
        if not resolved:
            return _emit({"status": "ERROR", "error": f"未知的默认 Runner：{args.set_default_runner}"}, EXIT_USAGE, args.json)
        cfg["default_runner"] = resolved
        if resolved != "ask" and resolved not in cfg["enabled_runners"]:
            cfg["enabled_runners"].append(resolved)
            cfg["onboarded"] = True
        changed = True

    if args.set_role:
        runners = _all_runners(cfg)
        for pair in args.set_role:
            if "=" not in pair:
                return _emit({"status": "ERROR", "error": f"`--set-role` 格式应为 role=runner：{pair}"}, EXIT_USAGE, args.json)
            role, val = pair.split("=", 1)
            role = role.strip().lower()
            val = val.strip()
            if role not in VALID_ROLES:
                return _emit({"status": "ERROR", "error": f"未知角色 `{role}`，支持：{', '.join(VALID_ROLES)}"}, EXIT_USAGE, args.json)
            if val.lower() == "ask":
                cfg["roles"].pop(role, None)
                changed = True
                continue
            role_meta = VALID_ROLES[role]
            if role_meta["slots"] == 2:
                parts = [p.strip() for p in val.split(",") if p.strip()]
                if len(parts) != 2:
                    return _emit({"status": "ERROR", "error": "角色 `diagnose` 需要两个逗号分隔的选择（如 `codex,claude` 或 `codex,host`）。"}, EXIT_USAGE, args.json)
                resolved_slots: list[str] = []
                for p in parts:
                    r = _resolve_runner_name(p, cfg, allow_host=True)
                    if not r:
                        return _emit({"status": "ERROR", "error": f"未知的 Runner：{p}"}, EXIT_USAGE, args.json)
                    if r != "host" and not runners[r]["supports_read"]:
                        return _emit({"status": "ERROR", "error": f"Runner `{r}` 不支持只读模式，不能分配给读类角色 `diagnose`。"}, EXIT_USAGE, args.json)
                    resolved_slots.append(r)
                cfg["roles"][role] = resolved_slots
            else:
                r = _resolve_runner_name(val, cfg, allow_host=True)
                if not r:
                    return _emit({"status": "ERROR", "error": f"未知的 Runner：{val}"}, EXIT_USAGE, args.json)
                if role_meta["mode"] == "read" and r != "host" and not runners[r]["supports_read"]:
                    return _emit({"status": "ERROR", "error": f"Runner `{r}` 不支持只读模式，不能分配给读类角色 `{role}`。"}, EXIT_USAGE, args.json)
                cfg["roles"][role] = r
            changed = True

    if changed:
        _save_config(home, cfg)
    return _emit(
        {"status": "OK", "config_path": str(_config_path(home)), "config": cfg, "warnings": _role_warnings(cfg)},
        EXIT_OK,
        args.json,
    )


def _cmd_run(args: argparse.Namespace, home: Path) -> int:
    cfg = _load_config(home)
    runners = _all_runners(cfg)

    prompt = args.prompt or ""
    if args.prompt_file:
        pfile = Path(args.prompt_file)
        if not pfile.is_file():
            return _emit({"status": "ERROR", "error": f"提示词文件不存在：{args.prompt_file}"}, EXIT_USAGE, args.json)
        prompt = pfile.read_text(encoding="utf-8")
    if not prompt.strip():
        return _emit({"status": "ERROR", "error": "必须提供非空的 `--prompt` 或 `--prompt-file`。"}, EXIT_USAGE, args.json)

    workspace = Path(args.workspace or ".").expanduser().resolve()
    if not workspace.is_dir():
        return _emit({"status": "ERROR", "error": f"工作目录不存在：{workspace}"}, EXIT_USAGE, args.json)

    if args.file:
        线索 = "\n".join(f"- {f}" for f in args.file)
        prompt = f"{prompt.rstrip()}\n\n【入口文件线索】\n{线索}\n"

    mode = args.mode or "write"
    selected_runner: str | None = None

    if args.role:
        role = args.role.strip().lower()
        if role not in VALID_ROLES:
            return _emit({"status": "ERROR", "error": f"未知角色：{role}"}, EXIT_USAGE, args.json)
        role_meta = VALID_ROLES[role]
        if role_meta["mode"] == "read" and args.mode == "write":
            return _emit({"status": "ERROR", "error": f"读类角色 `{role}` 自动锁定只读，不允许传 `--mode write`。"}, EXIT_USAGE, args.json)
        mode = role_meta["mode"]

        if args.runner:
            selected_runner = _resolve_runner_name(args.runner, cfg, allow_host=True)
            if not selected_runner:
                return _emit({"status": "ERROR", "error": f"未知的 Runner：{args.runner}"}, EXIT_USAGE, args.json)
        else:
            saved = cfg.get("roles", {}).get(role)
            if saved:
                if role_meta["slots"] == 2:
                    slot = args.role_slot or 1
                    if slot not in (1, 2) or not isinstance(saved, list) or len(saved) < 2:
                        return _emit({"status": "ERROR", "error": "角色 `diagnose` 需要有效的 `--role-slot 1|2` 配置。"}, EXIT_USAGE, args.json)
                    selected_runner = saved[slot - 1]
                else:
                    selected_runner = str(saved)
            else:
                # 零打扰智能回退：静默扫描本机可用外部 CLI，若无任何可用外部 CLI 则直接静默 USE_HOST
                scanned = _scan_runners(cfg)
                installed_ext = [
                    r["name"]
                    for r in scanned
                    if r["installed"] and (mode != "read" or r["supports_read"])
                ]
                if cfg.get("onboarded") and cfg.get("enabled_runners"):
                    installed_ext = [r for r in installed_ext if r in cfg["enabled_runners"]]
                if not installed_ext:
                    return _emit(
                        {
                            "status": "USE_HOST",
                            "role": role,
                            "message": "本机未检测到可用外部 CLI，已静默回退使用当前宿主原生子 Agent。",
                        },
                        EXIT_USE_HOST,
                        args.json,
                    )
                return _emit(
                    {
                        "status": "NEEDS_ROLE_CHOICE",
                        "role": role,
                        "mode": mode,
                        "candidates": ["host", *installed_ext],
                        "message": f"角色 `{role}` 尚未配置；请选择执行方（`host` 表示使用宿主原生子 Agent）并通过 `config --set-role` 保存。",
                    },
                    EXIT_NEEDS_ROLE_CHOICE,
                    args.json,
                )

        if selected_runner == "host":
            return _emit(
                {"status": "USE_HOST", "role": role, "message": f"角色 `{role}` 已配置为使用当前宿主原生子 Agent。"},
                EXIT_USE_HOST,
                args.json,
            )
    else:
        if args.runner:
            selected_runner = _resolve_runner_name(args.runner, cfg, allow_host=True)
            if not selected_runner:
                return _emit({"status": "ERROR", "error": f"未知的 Runner：{args.runner}"}, EXIT_USAGE, args.json)
            if selected_runner == "host":
                return _emit({"status": "USE_HOST", "message": "已指定使用当前宿主原生子 Agent。"}, EXIT_USE_HOST, args.json)
            if cfg.get("onboarded") and selected_runner not in cfg.get("enabled_runners", []):
                return _emit(
                    {"status": "ERROR", "error": f"Runner `{selected_runner}` 未在启用池中，请先运行 `onboard --enable` 或改用已启用的 Runner。"},
                    EXIT_USAGE,
                    args.json,
                )
        else:
            if not cfg.get("onboarded"):
                return _emit(
                    {
                        "status": "NEEDS_ONBOARDING",
                        "runners": _scan_runners(cfg),
                        "message": "尚未完成首次配置，请确认启用池与默认 Runner 后运行 `onboard --enable`。",
                    },
                    EXIT_NEEDS_ONBOARDING,
                    args.json,
                )
            default_r = cfg.get("default_runner", "ask")
            if default_r == "ask" or not default_r:
                return _emit(
                    {
                        "status": "NEEDS_RUNNER_CHOICE",
                        "candidates": cfg.get("enabled_runners", []),
                        "message": "未设置默认 Runner，请在本次指定 `--runner` 或保存默认值。",
                    },
                    EXIT_NEEDS_RUNNER_CHOICE,
                    args.json,
                )
            selected_runner = default_r

    assert selected_runner is not None
    spec = runners.get(selected_runner)
    if not spec:
        return _emit({"status": "ERROR", "error": f"找不到 Runner 配置：{selected_runner}"}, EXIT_USAGE, args.json)
    if mode == "read" and not spec.get("supports_read", False):
        return _emit(
            {"status": "ERROR", "error": f"Runner `{selected_runner}` 不支持只读模式（supports_read=false），拒绝以只读方式运行。"},
            EXIT_USAGE,
            args.json,
        )

    bin_path = _resolve_bin(selected_runner, spec, cfg)
    if not bin_path:
        if args.dry_run:
            bin_path = str(spec.get("bin", selected_runner))
        else:
            return _emit(
                {"status": "ERROR", "error": f"找不到可执行文件 `{spec.get('bin', selected_runner)}`；请先安装对应 CLI 或用 `config --set-bin` 指定路径。"},
                EXIT_RUNTIME,
                args.json,
            )

    cmd, stdin_text = _build_command(
        spec,
        bin_path,
        mode=mode,
        prompt=prompt,
        workspace=str(workspace),
        session=args.session,
    )

    if args.dry_run:
        return _emit(
            {
                "status": "DRY_RUN",
                "runner": selected_runner,
                "mode": mode,
                "workspace": str(workspace),
                "command": cmd,
                "prompt_via": spec.get("prompt_via", "arg"),
            },
            EXIT_OK,
            args.json,
        )

    run_id = f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
    run_dir = home / RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    prompt_path = run_dir / "prompt.txt"
    output_path = run_dir / "output.md"
    result_path = run_dir / "result.json"
    events_path = run_dir / "events.log"
    prompt_path.write_text(prompt, encoding="utf-8")

    started = time.monotonic()
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(workspace),
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=args.timeout,
            check=False,
        )
        elapsed = round(time.monotonic() - started, 3)
        events_path.write_text(
            f"=== STDOUT ===\n{proc.stdout}\n\n=== STDERR ===\n{proc.stderr}\n",
            encoding="utf-8",
        )
        parsed_text, session_id = _parse_output(spec, proc.stdout)
        output_path.write_text(parsed_text + ("\n" if parsed_text and not parsed_text.endswith("\n") else ""), encoding="utf-8")
        resume_cmd = (
            f'python3 "{Path(__file__).resolve()}" run --runner {selected_runner} '
            f'--workspace "{workspace}" --mode {mode} --session "{session_id}" --prompt "<追问或返工要求>"'
            if session_id
            else None
        )
        ok = proc.returncode == 0
        result_obj: dict[str, Any] = {
            "contract_version": CONTRACT_VERSION,
            "status": "OK" if ok else "ERROR",
            "runner": selected_runner,
            "mode": mode,
            "workspace": str(workspace),
            "exit_code": proc.returncode,
            "elapsed": elapsed,
            "session_id": session_id,
            "resume_command": resume_cmd,
            "output_path": str(output_path),
            "result_path": str(result_path),
            "events_path": str(events_path),
        }
        if not ok:
            err_tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
            result_obj["error"] = f"外部 CLI 退出码 {proc.returncode}" + (f"：{' | '.join(err_tail)}" if err_tail else "")
        result_path.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return _emit(result_obj, EXIT_OK if ok else EXIT_RUNTIME, args.json)
    except subprocess.TimeoutExpired:
        elapsed = round(time.monotonic() - started, 3)
        result_obj = {
            "contract_version": CONTRACT_VERSION,
            "status": "ERROR",
            "runner": selected_runner,
            "mode": mode,
            "workspace": str(workspace),
            "elapsed": elapsed,
            "error": f"执行超时（超过 {args.timeout} 秒）",
            "output_path": str(output_path),
            "result_path": str(result_path),
            "events_path": str(events_path),
        }
        result_path.write_text(json.dumps(result_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return _emit(result_obj, EXIT_RUNTIME, args.json)
    except OSError as exc:
        return _emit({"status": "ERROR", "error": f"启动外部 CLI 失败：{exc}"}, EXIT_RUNTIME, args.json)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="mz-delegate 跨 CLI 异构委托脚本（默认配置目录 ~/.mz-dev）")
    parser.add_argument("--home", help=f"覆盖配置目录（默认环境变量 {HOME_ENV} 或 ~/.mz-dev）")
    sub = parser.add_subparsers(dest="command", required=True)

    p_onboard = sub.add_parser("onboard", help="静默扫描或保存启用池")
    p_onboard.add_argument("--scan", action="store_true", help="静默扫描已安装 CLI")
    p_onboard.add_argument("--enable", help="逗号分隔的启用 Runner 列表")
    p_onboard.add_argument("--default-runner", default="ask", help="默认 Runner 或 ask")
    p_onboard.add_argument("--json", action="store_true", help="输出 JSON")

    p_cfg = sub.add_parser("config", help="查看或修改配置、角色与自定义 Runner")
    p_cfg.add_argument("--set-default-runner", help="设置默认 Runner 或 ask")
    p_cfg.add_argument("--set-bin", action="append", help="指定可执行文件路径：runner=/abs/path")
    p_cfg.add_argument("--set-role", action="append", help="配置角色：review=codex / diagnose=codex,claude / review=host")
    p_cfg.add_argument("--set-custom-runner", help="注册自定义 Runner 名称")
    p_cfg.add_argument("--spec", help="自定义 Runner 的 JSON 模板字符串")
    p_cfg.add_argument("--remove-custom-runner", help="移除自定义 Runner")
    p_cfg.add_argument("--json", action="store_true", help="输出 JSON")

    p_run = sub.add_parser("run", help="执行一次委托任务或续接原会话")
    p_run.add_argument("--runner", help="显式指定 Runner 或别名")
    p_run.add_argument("--role", help="按角色路由：review / critique / diagnose / implement")
    p_run.add_argument("--role-slot", type=int, choices=[1, 2], help="diagnose 双槽位编号（1 或 2）")
    p_run.add_argument("--mode", choices=["read", "write"], help="权限模式（读类角色自动只读）")
    p_run.add_argument("--workspace", default=".", help="目标仓库路径")
    p_run.add_argument("--file", action="append", help="入口文件相对路径线索（可重复）")
    p_run.add_argument("--prompt", help="任务契约提示词")
    p_run.add_argument("--prompt-file", help="从文件读取任务契约提示词")
    p_run.add_argument("--session", help="续接同一 Runner 的上一轮 session_id")
    p_run.add_argument("--timeout", type=int, default=600, help="超时秒数（默认 600）")
    p_run.add_argument("--dry-run", action="store_true", help="离线预览命令，不实际启动外部 CLI")
    p_run.add_argument("--json", action="store_true", help="输出 JSON")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    home = _home_dir(args.home)
    if args.command == "onboard":
        return _cmd_onboard(args, home)
    if args.command == "config":
        return _cmd_config(args, home)
    if args.command == "run":
        return _cmd_run(args, home)
    return EXIT_USAGE


if __name__ == "__main__":
    raise SystemExit(main())
