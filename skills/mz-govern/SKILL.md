---
name: mz-govern
description: "对长期迭代项目执行克制治理与沉淀：遵循「先裸跑、错两次才沉淀、改结构与硬规则脚本化优先」原则；提供全仓体检、AGENTS.md 路由化单源瘦身（含 mz-dev 开发约定校准与过时审查规则清理）、测试快慢分层与孤儿/慢/假测试清理、分支看板与并行 Worktree 卫生盘点，以及将重复踩坑沉淀为代码结构改造、项目内静态检查，或「专属业务规范 Skill + 检测 Skill/脚本扫代码」闭环。用户要求体检或整理文档与 AGENTS.md、清理过时 REVIEW.md 规则、给测试做快慢分层、清理冗余测试或闲置 Worktree、查看分支看板，或把重复出错的业务/工程规范沉淀为自动检查/项目 Skill 时使用；不用于单次功能方案（交给 mz-plan）、单次代码审查（交给 mz-review）、100x 性能重构（交给 mz-refactor）、单个缺陷排错（交给 mz-debug）或视觉设计体系 DESIGN.md 正文编制（交给视觉 UI 设计 Skill）。"
---

# mz-govern

`SKILL_DIR` 指当前 Skill 的绝对目录；`<python>` 指 Python 3.10+（macOS/Linux 通常为 `python3`，Windows 通常为 `py -3`）；`AUDIT_REPO` 是 `<python> "$SKILL_DIR"/scripts/audit_repo.py` 的简写。

## 核心规则

- **先裸跑，拒绝前期过度配置**：新项目或新任务不预先堆砌几百行 `AGENTS.md`、满屋插件和无用技能包；只在真实踩坑后按证据补防线。
- **错两次沉淀漏斗（改结构 > 硬脚本 > 业务/检测 Skill 与精炼规则）**：偶发一次错误只修代码和加回归测试；**同类错误第 2 次出现**时按优先级依次选择：① 改代码结构/类型系统让错误从根源上犯不了；② 写成**目标仓库自己的**轻量静态检查或测试脚本接入构建门禁；③ 针对需反复迭代的专属业务规矩，抽成项目内「业务规范 Skill + 配套检测 Skill/扫描脚本」（供 `mz-review` 与定期扫描自动拦截打回），实在零碎才补 1 行精炼规则，并定期清理已被脚本接管的旧叮嘱。
- **脚本采客观事实，语义判断交给模型**：动手修改前先运行只读脚本 `AUDIT_REPO` 获取文档死链/新鲜度、规范体积、双源漂移、提交温差、CI 命令、分支与 Worktree 状态，再定向读具体文件做判断。
- **`AGENTS.md` 只做路由入口（4–8 KB）、单源同步、严进常删**：超过 `10 KB` 必拆；只留「核心目录与按任务规范路由表 + 全局红线 + 高频入口命令 + `mz-dev` [开发约定](references/dev-profile.md)」四块；单一领域细则下沉到专题文档或项目内 Skill 按需加载，严禁多头重复抄写；其他宿主入口（`CLAUDE.md` / `GEMINI.md`）统一单行 `@AGENTS.md`。对 `DESIGN.md` 只做死链、温差与路由登记，不改写视觉设计令牌正文（交给视觉 UI 设计 Skill）。
- **测试快慢分层控频、无副作用隔离**：把秒级局部快测与高耗时重测（E2E、全量集成、客户端/生产打包冒烟）彻底拆开，拦截孤儿测试、假测试与副作用测试。

## 先选治理模式

| 模式 | 适用情况 | 路径 | 默认停止点 |
| --- | --- | --- | --- |
| **全仓体检** | 阶段性维护，盘点文档、测试与 Worktree 现状 | `AUDIT_REPO --scope all` → 定向抽查热点文件 → 分级整改清单 | 呈现客观问题清单请用户勾选 |
| **文档与 `AGENTS.md` 治理** | 入口规则膨胀、过期矛盾、死链、多头抄写、清理过时 `REVIEW.md` 或缺少 `mz-dev` 约定 | `AUDIT_REPO --scope docs` → 对照活跃源码瘦身、去重、清理旧规则、校准开发约定 | 常驻文档准确清爽、零死链 |
| **测试分层与瘦身** | AI 跑测试太慢太频繁、存在孤儿/假/慢测试或副作用 | `AUDIT_REPO --scope tests` → 拆分快慢入口 + 写控频规则 + 清理坏测试 | 跑通快测入口并确认重测分层 |
| **分支看板与 Worktree** | 看清各分支和 Worktree 在哪、推没推、进没进主干、改了什么 | `AUDIT_REPO --scope board --fetch --json` → 读未合入改动并给建议 → 呈现看板 | 交付看板，等用户选择下一步 |
| **错两次沉淀器（Distill）** | 同类错误第 2 次出现，或要把专属业务规范固化为防再犯机制 | 按「改结构 → 静态检查脚本 → 业务规范 Skill + 检测 Skill」漏斗落盘并清理旧文字 | 完成防线落地并验证可拦截 |

## 工作流

### 1. 采集客观治理快照

动手修改前先运行只读采集脚本（支持 `--scope all|docs|tests|worktrees|board` 与 `--json`）：

```text
AUDIT_REPO --workspace "<项目路径>" --scope all
```

### 2. 文档与 `AGENTS.md` 治理

结合快照与 [治理与沉淀实操指南](references/governance-guide.md) 第 1 节：

1. **单源同步与路由化瘦身**：确认其他入口（`CLAUDE.md` / `GEMINI.md`）单行 `@AGENTS.md`（消除 `[双源漂移风险]`）；将 `AGENTS.md` 瘦身至 4–8 KB 的四块路由结构，局部细则下沉专题文档并靠相对链接按需加载。
2. **消除多头重复抄写与修复死链**：核对 `AGENTS.md`、专题文档与项目内 `.agents/skills/` / `.gemini/skills/` 是否重复抄写同一批规则，统一收拢到唯一权威单源并修完死链。
3. **事实保鲜、过程快照归档与旧规则瘦身**：核对长期未更新的核心文档是否与源码矛盾（`DESIGN.md` 仅报死链与温差，视觉正文交由视觉 UI 设计 Skill）；将过时计划与一次性流水账移入 `docs/archive/` 或删除；清理 `REVIEW.md` 中已失效、频繁误报或已被脚本接管的过时条目。
4. **建立或校准 `mz-dev` 开发约定**：按 [开发约定格式与生成指南](references/dev-profile.md) 起草或校准（快测命令亲手跑一次确认秒级完成），确认后写入 `AGENTS.md`。

### 3. 测试分层、控频与质量治理

结合快照与 [治理与沉淀实操指南](references/governance-guide.md) 第 2 节：

1. 明确拆开**秒级局部快测**与**重测/打包门禁**，在 `AGENTS.md` 写死触发节奏（编码途中只跑编译/类型/lint，整轮改完跑关联局部快测，合并前统一跑一次重测）。
2. 对照 `ci_run_steps` 与仓库脚本排查无人执行的孤儿测试，以及混进快测层的慢用例。
3. 清理零断言/全 mock 自证/硬写长 `sleep` 的假测试，守住无头静默与环境隔离底线。

### 4. 分支看板与 Worktree 卫生

阅读 [分支看板指南](references/branch-board.md) 执行：

1. 运行 `AUDIT_REPO --workspace "<项目路径>" --scope board --fetch --json`（断网时去掉 `--fetch` 并注明）。
2. 读懂未合入分支的真实改动，用人话说明改了什么并给出「开 PR / 继续做 / 先推送保存 / 放弃删除」建议及理由。
3. 清理 Worktree 或删分支前必须列清单请用户确认；涉及未合入提交的分支，先派独立原生只读子 Agent 核查可找回性再请用户确认；绝不未经指令 `git push`。

### 5. 错两次沉淀器与业务/检测 Skill 闭环

遵循 [治理与沉淀实操指南](references/governance-guide.md) 第 4 节：

1. **核验是否真需沉淀**：仅出现过 1 次的偶发手误直接拒绝写入规则或 Skill；确认已重复出现 `>= 2` 次或属于需长期维护的专属业务规矩后继续。
2. **优先改结构 / 写仓库静态检查**：把分层禁引、设计令牌校验、多语言文案配对、禁改目录或打包资源规范写成目标仓库自己的轻量静态测试/检查脚本，接入构建门禁。
3. **业务规范 Skill + 检测 Skill 闭环**：对于需反复改动或做同类扩展的专属业务模块，在仓库 `.agents/skills/` 下沉淀精炼的「业务规范 Skill」（改之前先读）并配「检测 Skill / 扫描脚本」（由 `mz-review` 自动发现或定期扫代码打回）；落盘后同步删掉 `AGENTS.md` / `REVIEW.md` 里的重复长文。

## 后续衔接

| 下游意图 | 衔接动作 |
| --- | --- |
| 业务/检测 Skill 落盘后核查近期代码是否违规 | 进入 `mz-review`（`review_helper.py` 会自动列出项目内 Skill 纳入核查） |
| 发现单个顽固缺陷或需深度性能架构重构 | 分别交由 `mz-debug` / `mz-refactor` 处理 |
| 需要改写或新建 `DESIGN.md` 视觉设计令牌正文 | 交接对应的视觉 UI 设计 Skill |

## 资源导航

- [references/governance-guide.md](references/governance-guide.md)：文档单源瘦身、测试快慢分层、Worktree 卫生与「错两次沉淀器 / 业务+检测 Skill 闭环」决策树。
- [references/branch-board.md](references/branch-board.md)：分支看板字段说明、建议依据与呈现版式。
- [references/dev-profile.md](references/dev-profile.md)：`AGENTS.md` 中 `mz-dev` 开发约定格式与生成步骤。
- [scripts/audit_repo.py](scripts/audit_repo.py)：零第三方依赖的文档死链/新鲜度、双源漂移、提交温差、大文件、CI 命令、Worktree 合入状态与分支看板采集脚本。
- [tests/test_audit_repo.py](tests/test_audit_repo.py)：`audit_repo.py` 的回归测试，仅在修改脚本时运行。
