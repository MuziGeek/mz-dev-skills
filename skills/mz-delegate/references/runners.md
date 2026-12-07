# Runner 适配与自定义模板指南

本文配合 `mz-delegate` 使用，说明内置 Runner 的协议细节，以及如何通过 `~/.mz-dev/delegate.json` 零代码接入任意其他外部 Agent CLI。

## 1. 内置 Runner 与权限边界

| Runner | 别名 | 默认可执行文件 | 只读模式（`read`） | 写入模式（`write`） | 会话续接 |
| --- | --- | --- | --- | --- | --- |
| `host` | `native` | 当前宿主 | 宿主原生只读子 Agent | 宿主原生子 Agent | 宿主会话 |
| `claude` | `cc`, `claude-code` | `claude` | `-p ... --output-format json --permission-mode plan` | `-p ... --output-format json --permission-mode bypassPermissions` | `--resume <id>` |
| `codex` | `openai-codex` | `codex` | `exec --json --sandbox read-only ...` | `exec --json --full-auto ...` | `exec resume <id> ...` |
| `gemini` | `gemini-cli` | `gemini` | `-p ... --output-format json --approval-mode plan` | `-p ... --output-format json --approval-mode yolo` | `--resume <id>` |

> **安全提醒**：
> - 首次启用外部 CLI 前，务必确认任务文本与所附文件路径会发送给对应 CLI 背后的模型服务商，并遵循各 CLI 的计费与登录凭据。
> - 可用 `DELEGATE config --set-bin claude=/abs/path/to/claude` 指定非 `PATH` 路径的可执行文件。

---

## 2. 自定义 Runner 模板（`custom_runners`）

在 `~/.mz-dev/delegate.json` 中（或通过 `DELEGATE config --set-custom-runner <name> --spec '<json>'`），可按以下声明式结构接入任意外部 CLI：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `bin` | 是 | 可执行文件名或绝对路径 |
| `aliases` | 否 | 别名数组（小写不敏感） |
| `supports_read` | 否 | 默认 `false`；仅当该 CLI 明确支持只读/无写权限模式时才设为 `true` |
| `read_args` | `supports_read: true` 时必填 | 只读模式参数数组，支持 `{prompt}`、`{workspace}` 占位符 |
| `write_args` | 是 | 写入模式参数数组，支持 `{prompt}`、`{workspace}` 占位符 |
| `resume_read_args` | 否 | 只读续接参数数组，支持 `{session}`、`{prompt}`、`{workspace}` |
| `resume_write_args` | 否 | 写入续接参数数组（或简写 `resume_args` 通用） |
| `prompt_via` | 否 | `"arg"`（默认，把提示词放参数）或 `"stdin"`（通过标准输入传入） |
| `session_regex` | 否 | 从 stdout 提取 `session_id` 的正则（捕获组 1） |

### 常见开源 CLI 接入示例

```json
{
  "custom_runners": {
    "opencode": {
      "bin": "opencode",
      "aliases": ["oc"],
      "supports_read": true,
      "read_args": ["run", "--format", "json", "{prompt}"],
      "write_args": ["run", "--format", "json", "{prompt}"],
      "resume_args": ["run", "--session", "{session}", "--format", "json", "{prompt}"],
      "session_regex": "\"session_id\"\\s*:\\s*\"([^\"]+)\""
    },
    "kimi": {
      "bin": "kimi",
      "aliases": ["kimi-code"],
      "supports_read": false,
      "write_args": ["--print", "{prompt}"]
    },
    "dsh": {
      "bin": "dsh",
      "aliases": ["deepseek-harness"],
      "supports_read": true,
      "read_args": ["exec", "--mode", "read", "{prompt}"],
      "write_args": ["exec", "{prompt}"],
      "resume_args": ["exec", "--session", "{session}", "{prompt}"]
    }
  }
}
```

> **只读硬保护**：如上例 `kimi` 标记为 `"supports_read": false`，任何 `--mode read` 或 `review` / `critique` / `diagnose` 角色都会被脚本直接拒绝（退出码 2），绝不伪装只读执行。
