---
name: mz-delegate
description: "极简协议层的跨 CLI 异构模型委托 Skill：内置支持 Claude Code（claude/cc）、Codex（codex）、Gemini CLI（gemini）及宿主原生子 Agent（host），并支持通过 ~/.mz-dev/delegate.json 声明式模板零代码接入任意其他外部 CLI（如 opencode、dsh、grok、kimi、aider）；支持静默扫描、按角色路由（review / critique / diagnose 双槽 / implement）、只读安全门禁与会话续接。当用户显式调用 mz-delegate、配置异构审查角色、或把边界清楚的任务委托给外部 Agent CLI 时使用；本机无外部 CLI 时按角色调用自动静默回退 USE_HOST，零打扰。"
---

# mz-delegate

`SKILL_DIR` 指当前 Skill 的绝对目录；`<python>` 指 Python 3.10+（macOS/Linux 通常为 `python3`，Windows 通常为 `py -3`）；`DELEGATE` 是 `<python> "$SKILL_DIR"/scripts/delegate.py` 的简写。

## 核心规则

- **用户只说自然语言**：由当前 Agent 调用 `DELEGATE`，不要求用户另开终端手敲参数。
- **单次任务边界清楚、不自动偷换 Runner**：用户显式点名的 `--runner` 优先；按 `--role` 委托时走该角色保存的偏好；绝不静默替换未启用的 Runner。
- **不传不存密钥**：沿用各 CLI 自身的登录与环境变量，绝不把 API Key / Token 写进提示词或 `delegate.json`。
- **绝不伪装只读**：读类角色（`review` / `critique` / `diagnose`）自动锁定只读权限；`supports_read: false` 的自定义 CLI 严禁分配给读类角色或 `--mode read`。
- **调用方负责最终验收**：外部 CLI 自报「已完成/测试通过」不能替代工作区 diff 检查与真实快测。

## 先选模式

| 模式 | 适用场景 | 执行路径 | 默认停止点 |
| --- | --- | --- | --- |
| **首次扫描 / Onboarding** | 首次默认委托返回 `NEEDS_ONBOARDING` 或用户要求配置外部 CLI | `onboard --scan` → 展示已安装 Runner 与权限差异 → 确认后 `onboard --enable ...` | 已有任务则继续执行；仅重配时停止 |
| **按角色委托** | `mz-plan` / `mz-review` / `mz-debug` 按用途调度异构模型 | `run --role <role>` → 按退出码处理（`USE_HOST` 静默切宿主原生子 Agent） | 汇报结论与验证证据 |
| **新任务委托** | 把边界清楚的分析、评审或实现交给指定外部 CLI | 组装委托契约 → `run` → 读 `output_path` 并验收 | 汇报结论、改动与 session ID |
| **续接原会话** | 对同一 Runner 的上一轮结果追问或返工 | `run --runner <原 runner> --session <id> --prompt "<新信息>"` | 汇报本轮变化 |
| **自定义 Runner 与诊断** | 接入新 CLI 模板、查看配置或 `--dry-run` 离线预览 | `config` / `config --set-custom-runner` / `run --dry-run` | 给出明确配置结果或下一步 |

## 工作流

### 1. 扫描、配置与自定义 Runner

配置统一存放在 `~/.mz-dev/delegate.json`（环境变量 `MZ_DEV_HOME` 可覆盖，不写入项目仓库）。内置 Runner 与自定义模板规范见 [Runner 适配与自定义模板指南](references/runners.md)。

```text
# 静默扫描已安装 CLI（不写配置、不读凭据、不调模型）
DELEGATE onboard --scan

# 启用池与默认 Runner
DELEGATE onboard --enable claude,codex --default-runner ask

# 按角色配置异构模型（diagnose 支持双槽逗号分隔；设 ask 清除）
DELEGATE config --set-role review=codex
DELEGATE config --set-role critique=codex
DELEGATE config --set-role diagnose=codex,claude
DELEGATE config --set-role implement=host

# 接入自定义外部 CLI 模板
DELEGATE config --set-custom-runner opencode --spec '{"bin":"opencode","supports_read":true,"read_args":["run","{prompt}"],"write_args":["run","{prompt}"]}'
```

- `review` 或 `critique` 与 `implement` 配成同一个非 `host` Runner 时，输出会带 `warnings`，转告用户换用异构模型更能保证独立视角。

### 2. 按角色委托（与 `mz-plan` / `mz-review` / `mz-debug` 联动）

| 角色 | 用途 | 权限 | 说明 |
| --- | --- | --- | --- |
| `review` | 独立代码审查 | 自动只读 | `mz-review` 独立深审调用 |
| `critique` | 动手前方案挑刺 | 自动只读 | `mz-plan` L2/L3 挑刺调用 |
| `diagnose` | 疑难缺陷双路会诊 | 自动只读 | `mz-debug` 止损时以 `--role-slot 1` 与 `--role-slot 2` 分别调用 |
| `implement` | 按已确认方案实现 | 写入 | `mz-plan` 实现阶段按需调用 |

**零打扰智能退出码处理**：
- **`USE_HOST`（退出码 13）**：角色设为 `host`，或本机未配置且未检测到其他可用外部 CLI。**静默改用当前宿主原生全新子 Agent**，不打扰用户。
- **`NEEDS_ROLE_CHOICE`（退出码 12）**：检测到本机装有可用外部 CLI 且该角色尚未配置。把 `candidates`（含 `host`）展示给用户问一次；若同意记住，运行 `DELEGATE config --set-role <role>=<选择>` 保存（或 `--set-role <role>=host` 以后静默走宿主）。

### 3. 派发新任务与续接会话

委托契约写清 5 要素：目标与边界、完成标准、入口线索（`--file` 传 1–4 个真实文件）、真实验证命令、精简报告格式。

```text
# 派发新任务（可加 --dry-run 离线预览实际命令）
DELEGATE run --runner codex --workspace "<项目绝对路径>" --mode read \
  --file "src/auth.ts" --prompt "<边界清楚的任务契约>"

# 续接同一 Runner 的上一轮会话（只发本轮新信息，跨 Runner 不可复用 session）
DELEGATE run --runner codex --workspace "<原工作区>" --mode read \
  --session "<session_id>" --prompt "<本轮追问或返工要点>"
```

### 4. 验收与失败处理

1. 读取 `output_path` 摘要；排查错误码或协议问题再读 `result_path` / `events_path`。
2. 写任务完成后，亲自核查工作区 diff 越界与测试断言，再跑真实局部快测；需返工时续接原 `session_id`。
3. 非零退出、缺 CLI 或未登录时不盲目重试，直接给出明确报错与官方登录入口，不私自安装或登录。

## 资源导航

- [references/runners.md](references/runners.md)：内置 3 个 CLI 的权限/续接细节，以及 `custom_runners` 自定义模板完整示例。
- [scripts/delegate.py](scripts/delegate.py)：零第三方依赖的扫描、配置、调用与结构化产物落盘脚本（支持 `--json`，`contract_version: 1`）。
- [tests/test_delegate.py](tests/test_delegate.py)：内置 Runner、自定义模板、只读门禁与零打扰角色路由的完整回归测试。
