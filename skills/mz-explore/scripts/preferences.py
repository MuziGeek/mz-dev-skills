#!/usr/bin/env python3
"""读写 mz-dev 系列 Skill 的本机个人偏好（默认 ~/.mz-dev/preferences.md，仅使用 Python 3.10+ 标准库）。

项目级、团队共享的约定写在目标仓库 AGENTS.md 的 mz-dev 小节，不放这里；
这里只放与用户本人相关的跨项目个人习惯，按 `## <skill>` 与可选 `### <host>` 分节。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

if sys.version_info < (3, 10):
    sys.stderr.write("错误：需要 Python 3.10 或更高版本。\n")
    raise SystemExit(2)

CONTRACT_VERSION = 1
HOME_ENV = "MZ_DEV_HOME"
PREFS_FILE = "preferences.md"
HEADER = (
    "# mz-dev 个人偏好\n\n"
    "> 本机个人习惯配置（不写入项目仓库）。每个 Skill 一节（`## <skill>`），"
    "紧跟其下对所有宿主生效，`### <host>` 仅对指定宿主生效。\n"
)

SKILL_RE = re.compile(r"^##\s+([A-Za-z0-9][A-Za-z0-9_-]*)\s*$")
HOST_RE = re.compile(r"^###\s+([A-Za-z0-9][A-Za-z0-9_-]*)\s*$")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def _prefs_path(home: str | None = None) -> Path:
    base = home or os.environ.get(HOME_ENV) or str(Path.home() / ".mz-dev")
    return Path(base).expanduser().resolve() / PREFS_FILE


def _parse_markdown(text: str) -> dict[str, dict[str, Any]]:
    """解析为 {skill: {"shared": str, "hosts": {host: str}}}。"""
    data: dict[str, dict[str, Any]] = {}
    cur_skill: str | None = None
    cur_host: str | None = None
    buf: list[str] = []
    in_fence = False

    def flush() -> None:
        nonlocal buf
        if cur_skill is None:
            buf = []
            return
        body = "\n".join(buf).strip()
        if cur_host is None:
            if body:
                data[cur_skill]["shared"] = body
        else:
            if body:
                data[cur_skill]["hosts"][cur_host] = body
        buf = []

    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            if cur_skill is not None:
                buf.append(line)
            continue
        if not in_fence:
            m_skill = SKILL_RE.match(line)
            if m_skill:
                flush()
                cur_skill = m_skill.group(1).lower()
                cur_host = None
                data.setdefault(cur_skill, {"shared": "", "hosts": {}})
                continue
            m_host = HOST_RE.match(line)
            if m_host and cur_skill is not None:
                flush()
                cur_host = m_host.group(1).lower()
                continue
        if cur_skill is not None:
            buf.append(line)
    flush()
    return data


def _render_markdown(data: dict[str, dict[str, Any]]) -> str:
    parts = [HEADER.rstrip()]
    for skill in sorted(data):
        sec = data[skill]
        shared = str(sec.get("shared", "")).strip()
        hosts = {h: str(t).strip() for h, t in sec.get("hosts", {}).items() if str(t).strip()}
        if not shared and not hosts:
            continue
        block = [f"## {skill}"]
        if shared:
            block.append("")
            block.append(shared)
        for host in sorted(hosts):
            block.append("")
            block.append(f"### {host}")
            block.append("")
            block.append(hosts[host])
        parts.append("\n".join(block))
    return "\n\n".join(parts) + "\n"


def _load(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    return _parse_markdown(path.read_text(encoding="utf-8", errors="replace"))


def _save(path: Path, data: dict[str, dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(_render_markdown(data), encoding="utf-8")
    tmp.replace(path)


def _valid_name(val: str, label: str) -> tuple[str | None, str | None]:
    norm = val.strip().lower()
    if not NAME_RE.match(norm):
        return None, f"{label} 仅支持小写字母、数字、连字符和下划线：{val}"
    return norm, None


def _emit(payload: dict[str, Any], exit_code: int, as_json: bool) -> int:
    payload = {"contract_version": CONTRACT_VERSION, **payload}
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return exit_code
    if payload.get("status") == "ERROR":
        print(f"[ERROR] {payload.get('error')}")
        return exit_code
    cmd = payload.get("action")
    if cmd == "get":
        shared = payload.get("shared") or "(未设置)"
        host_text = payload.get("host_text") or "(未设置)"
        print(f"# 个人偏好：{payload['skill']}（宿主：{payload.get('host') or 'all'}）")
        print(f"- shared: {shared}")
        if payload.get("host"):
            print(f"- host_text: {host_text}")
    elif cmd == "show":
        raw = payload.get("raw", "").strip()
        print(raw if raw else f"# 尚未配置个人偏好（路径：{payload['path']}）")
    else:
        print(f"[OK] 已更新 {payload['path']}")
    return exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="读写 mz-dev 系列 Skill 的个人偏好（默认 ~/.mz-dev/preferences.md）")
    parser.add_argument("--home", help=f"偏好目录，默认读取环境变量 {HOME_ENV}，否则为 ~/.mz-dev")
    sub = parser.add_subparsers(dest="action", required=True)

    p_get = sub.add_parser("get", help="读取指定 Skill 的偏好")
    p_get.add_argument("skill", help="Skill 名称，例如 mz-explore、mz-plan")
    p_get.add_argument("--host", default="", help="宿主名称，例如 antigravity、claude-code、codex")
    p_get.add_argument("--json", action="store_true", help="输出 JSON")

    p_set = sub.add_parser("set", help="写入或替换指定 Skill 的偏好")
    p_set.add_argument("skill", help="Skill 名称")
    scope_set = p_set.add_mutually_exclusive_group(required=True)
    scope_set.add_argument("--host", help="仅对指定宿主生效")
    scope_set.add_argument("--all-hosts", action="store_true", help="对所有宿主生效")
    p_set.add_argument("--text", required=True, help="偏好正文内容")
    p_set.add_argument("--json", action="store_true", help="输出 JSON")

    p_unset = sub.add_parser("unset", help="清除指定 Skill 的偏好")
    p_unset.add_argument("skill", help="Skill 名称")
    scope_unset = p_unset.add_mutually_exclusive_group(required=True)
    scope_unset.add_argument("--host", help="仅清除指定宿主小节")
    scope_unset.add_argument("--all-hosts", action="store_true", help="清除跨宿主共享正文")
    p_unset.add_argument("--json", action="store_true", help="输出 JSON")

    p_show = sub.add_parser("show", help="查看全部本机个人偏好")
    p_show.add_argument("--json", action="store_true", help="输出 JSON")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    path = _prefs_path(args.home)

    if args.action == "show":
        data = _load(path)
        raw = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
        return _emit({"status": "OK", "action": "show", "path": str(path), "data": data, "raw": raw}, 0, args.json)

    skill, err = _valid_name(args.skill, "Skill 名称")
    if err or not skill:
        return _emit({"status": "ERROR", "error": err}, 2, args.json)

    host: str | None = None
    if getattr(args, "host", ""):
        host, h_err = _valid_name(args.host, "宿主名称")
        if h_err:
            return _emit({"status": "ERROR", "error": h_err}, 2, args.json)

    data = _load(path)
    if args.action == "get":
        sec = data.get(skill, {"shared": "", "hosts": {}})
        return _emit(
            {
                "status": "OK",
                "action": "get",
                "path": str(path),
                "skill": skill,
                "host": host or "",
                "shared": sec.get("shared", ""),
                "host_text": sec.get("hosts", {}).get(host, "") if host else "",
            },
            0,
            args.json,
        )

    if args.action == "set":
        text = args.text.strip()
        if not text:
            return _emit({"status": "ERROR", "error": "`--text` 不能为空；如需删除请用 `unset`。"}, 2, args.json)
        sec = data.setdefault(skill, {"shared": "", "hosts": {}})
        if args.all_hosts:
            sec["shared"] = text
        else:
            assert host is not None
            sec["hosts"][host] = text
        _save(path, data)
        return _emit({"status": "OK", "action": "set", "path": str(path), "skill": skill, "host": host or ""}, 0, args.json)

    if args.action == "unset":
        sec = data.get(skill)
        if sec:
            if args.all_hosts:
                sec["shared"] = ""
            elif host:
                sec["hosts"].pop(host, None)
            if not sec.get("shared") and not sec.get("hosts"):
                data.pop(skill, None)
            _save(path, data)
        return _emit({"status": "OK", "action": "unset", "path": str(path), "skill": skill, "host": host or ""}, 0, args.json)

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
