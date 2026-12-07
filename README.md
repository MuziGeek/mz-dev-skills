# mz-dev-skills

一套独立、低摩擦、阶段完整的 **AI 辅助研发全周期 Agent Skill 套件**（适用于 Antigravity、Claude Code、Codex、Gemini CLI 及所有支持 `.agents/skills/` 规范的编程 Agent）。

覆盖从「模糊口述需求澄清」→「只读代码探索」→「分级方案与原型实验裁决」→「100x 深度重构与隐性不变量求证」→「缺陷根因根治与双路止损」→「独立五维代码审查」→「项目克制治理与错两次沉淀」的完整工程闭环，并附带可选的 **跨 CLI 异构模型委托层（`mz-delegate`）** 与 **本机个人偏好系统（`~/.mz-dev/preferences.md`）**；全部确定性辅助脚本基于 Python 3.10+ 标准库零第三方依赖实现，附全套回归测试。

---

## 全生命周期总览

```mermaid
flowchart LR
    A["模糊想法 / 语音口述"] --> C["mz-clarify\n复述 · 行话 · 三问变深"]
    C -->|非研发任务| OUT["清晰规格 + 客观验收标准"]
    C -->|研发任务| E["mz-explore\n只读摸底 + 基建盘点"]
    E --> P["mz-plan\nL1/L2/L3方案 + 分歧原型实验"]
    P --> R["mz-review\n独立五维深审 + 拦假测试"]
    R -->|PASS| M["mz-plan 收尾合并\n跑一次合并门禁"]
    E --> RF["mz-refactor\n100x优化 · 删冗余 · 挖不变量"]
    RF --> R
    BUG["报错 / 崩溃 / 异常"] --> D["mz-debug\n去猜测复现 · 源头修 · 同类测试"]
    D -->|高风险或大改动| R
    R -->|同类错 >= 2 次| G["mz-govern\n改结构 / 静态检查 / 业务+检测Skill"]
    D -->|普遍问题防再犯| G
    DEL["mz-delegate（可选委托层）\nclaude / codex / gemini / 自定义CLI + host"] -.->|critique / implement| P
    DEL -.->|review| R
    DEL -.->|diagnose 双槽盲审| D
```

---

## 8 个 Skill 速查表

| 阶段 / 层级 | Skill | 核心定位与特色 | 内置确定性脚本 |
| --- | --- | --- | --- |
| **① 需求对齐与深化（通用）** | [`mz-clarify`](skills/mz-clarify/SKILL.md) | 复述对齐（剥离未经证实的猜测）· 8–12 个行话专业词重写 · 三问变深（顶尖做法 / 原始材料 / 外部客观证明者）；代码、产品、文档、调研全通用 | — |
| **② 代码库只读探索** | [`mz-explore`](skills/mz-explore/SKILL.md) | `quick / medium / thorough` 分级严格只读探索，按模块边界派只读子 Agent 并行查调用链、可复用基建与真实快测入口 | [`repo_map.py`](skills/mz-explore/scripts/repo_map.py)、[`preferences.py`](skills/mz-explore/scripts/preferences.py) |
| **③ 方案与实验裁决** | [`mz-plan`](skills/mz-plan/SKILL.md) | `L1 / L2 / L3` 低摩擦分级方案（对人说人话）· 高风险独立挑刺 · **分歧原型实验（Bakeoff）用真实压测数据拍板** · 严格实施契约与收尾合并 | [`preferences.py`](skills/mz-plan/scripts/preferences.py)，联动 `review_helper.py` / `mz-delegate` |
| **④ 极端优化与深度重构** | [`mz-refactor`](skills/mz-refactor/SKILL.md) | 拉高目标（「快 100 倍 / 删一半代码 / 不破任何功能」）逼出结构级解法 · **先证明隐性不变量成立或构造反例证伪** · 防 AI 钻空子同口径硬复核 | — |
| **⑤ 缺陷定位与根治** | [`mz-debug`](skills/mz-debug/SKILL.md) | 去猜测稳定复现 → 因果链找源头根因 → 判个例/普遍全仓排查 → 源头最小修复 → **Bug 升维为测「一类情况」的回归测试** → 两轮止损双路盲审 | 联动 `mz-delegate` |
| **⑥ 独立代码审查** | [`mz-review`](skills/mz-review/SKILL.md) | 轻量/独立深审分级 · 自动核对方案越界、高风险/禁改目录及**项目内业务/检测 Skill** · 五维深审（含打包闭环、AI 安全/Eval 与防假测试拦截） | [`review_helper.py`](skills/mz-review/scripts/review_helper.py)，联动 `mz-delegate` |
| **⑦ 治理与克制沉淀** | [`mz-govern`](skills/mz-govern/SKILL.md) | 全仓体检 · `AGENTS.md` 路由化单源瘦身（4–8 KB）· 测试快慢分层 · 分支看板/Worktree 卫生 · **先裸跑 / 错两次沉淀器（改结构 > 静态脚本 > 业务+检测 Skill）** | [`audit_repo.py`](skills/mz-govern/scripts/audit_repo.py) |
| **⑧ 跨 CLI 异构委托层（可选）** | [`mz-delegate`](skills/mz-delegate/SKILL.md) | 极简协议层：内置 `claude` / `codex` / `gemini` + `host`，支持 `~/.mz-dev/delegate.json` 自定义模板零代码接入任意 CLI；本机无外部 CLI 时按角色调用静默回退 `USE_HOST` | [`delegate.py`](skills/mz-delegate/scripts/delegate.py) |

---

## 快速安装

### 方式一：使用 `skills` CLI 一键安装（推荐）

```bash
npx skills add MuziGeek/mz-dev-skills
```

### 方式二：Git Clone + 软链到全局 `~/.agents/skills/`

```bash
git clone https://github.com/MuziGeek/mz-dev-skills.git ~/mz-dev-skills
mkdir -p ~/.agents/skills
for s in mz-clarify mz-explore mz-plan mz-refactor mz-debug mz-review mz-govern mz-delegate; do
  ln -sfn "$HOME/mz-dev-skills/skills/$s" "$HOME/.agents/skills/$s"
done
```

> 若使用 Antigravity / Claude Code / Codex / Gemini CLI，将对应宿主全局 `skills` 目录指向 `~/.agents/skills` 即可一套共享。

---

## 本机个人配置（`~/.mz-dev/`，可选且零默认打扰）

本机个人习惯与跨 CLI 路由统一保存在 `~/.mz-dev/`（环境变量 `MZ_DEV_HOME` 可覆盖），绝不写入项目仓库：

1. **跨 CLI 异构审查（`~/.mz-dev/delegate.json`）**：
   - 单宿主用户零配置直接静默回退宿主原生子 Agent；
   - 多 CLI 用户可按角色分配异构模型（例如 `review=codex`、`critique=codex`、`diagnose=codex,claude`、`implement=host`），还可在 `custom_runners` 里用声明式 JSON 模板接入 `opencode` / `dsh` / `kimi` / `aider` 等任意 CLI（详见 [`skills/mz-delegate/references/runners.md`](skills/mz-delegate/references/runners.md)）。
2. **个人偏好（`~/.mz-dev/preferences.md`）**：
   - 按 `## mz-explore` / `## mz-plan` 分节，支持 `### <host>` 按宿主覆盖（例如约定探索子 Agent 数量上限或某宿主默认开启子 Agent 编排模式）。未配置时零开销、绝不主动弹窗询问。

---

## 为项目接入 `mz-dev` 开发约定

在任意目标仓库的根目录 `AGENTS.md`（或 `CLAUDE.md` / `GEMINI.md`）中加入 10 行以内的 `## 开发约定（mz-dev）` 小节，`mz-explore`、`mz-plan`、`mz-refactor`、`mz-debug`、`mz-review`、`mz-govern` 会自动解析生效，不再每次盲猜命令与高风险目录：

```markdown
## 开发约定（mz-dev）

- **快测**：`pytest tests/{target} -q`
- **重测**：`pytest -m slow`
- **合并门禁**：`make ci`
- **高风险目录**：`src/storage/**`、`src/auth/**`、`migrations/`
- **禁改目录**：`vendor/`、`src/generated/**`
```

也可以直接在新项目里对 Agent 说：「用 `mz-govern` 帮这个仓库生成 `mz-dev` 开发约定」，自动扫描真实脚本与 CI 并实测快测耗时后起草。

---

## 典型组合用法

1. **模糊想法 → 落地交付**：`mz-clarify`（复述 + 专业词重写 + 三问变深）→ `mz-explore` → `mz-plan`（L2/L3 方案确认与实现）→ `mz-review`（独立深审）→ `mz-plan`（收尾合并）。
2. **技术选型僵持**：触发 `mz-plan` 的分歧原型实验（Bakeoff），在临时分支写出最小原型同口径压测，用客观数据定案。
3. **老模块提速瘦身**：`mz-explore` → `mz-refactor`（立硬基准 → 结构级改法 → 隐性不变量证明/反例 → 防钻空子复核）→ `mz-review`。
4. **棘手 Bug 根治**：`mz-debug`（剥离猜测 → 复现 → 源头修 → 类别级测试；两轮卡住自动双路盲审）→ 普遍问题进 `mz-govern` 落地结构防线或静态检查。
5. **项目体检与沉淀**：`mz-govern` 全仓体检 / 分支看板 / 错两次沉淀器（优先改结构与写项目内静态检查，专属业务规矩抽为项目内业务规范 Skill + 检测 Skill，自动被 `mz-review` 发现联动）。

---

## 本地自检

要求 Python 3.10+（无任何第三方依赖）：

```bash
python3 scripts/verify_skills.py
```

将自动运行全部 5 套脚本回归单元测试（29 个用例）以及 frontmatter、Markdown 链接/锚点、脚本同步一致性和隐私路径静态校验。

## License

[MIT](LICENSE)
