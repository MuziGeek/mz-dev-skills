# 分支看板

分支看板回答一个问题：**这个仓库现在每条线在哪、安不安全、我该做什么**。面向快速决策，先给结论，按「要用户做什么」分组，用后果说话，并对每条未进主干的分支给出明确建议。

## 1. 采集事实

```text
AUDIT_REPO --workspace "<项目路径>" --scope board --fetch --json
```

- `--fetch` 只更新本机记录的云端状态，不改任何分支和文件。断网时去掉它，并在看板顶部写明「云端状态可能不是最新的」。
- 判断「进没进主干」以云端主干（如 `origin/main`）为准；无云端时用本机主干。
- PR 信息靠 `gh` 只读获取；不可用时不写 PR，不猜测。

关键字段：`main`（本机相对云端领先/落后）、`main_worktree`（主目录状态）、`repo_flags`、`branches`、`remote_only_branches`、`changes`（未合入提交与文件统计）、`groups`（`needs_decision`、`in_progress`、`cleanable`）。

## 2. 看懂每条分支改了什么并给出建议

对 `needs_decision` 和 `in_progress` 里的每条分支：

1. 读 `changes.commits` 和 `changes.files`；不够清楚时读改动最多的一两个文件：`git diff <base>...<分支> -- <文件>`。
2. 用一句人话概括「改了什么」，不只复述 commit title。
3. 给出建议和理由：**开 PR 合进主干 / 继续做 / 先推到云端保存 / 放弃并删除 / 先确认是谁在做**。
4. 写明判断依据：主干是否已有等价改动、落后主干多少（`behind_base`）、多久没动（`days_idle`）、是否触及 `mz-dev` 高风险目录。
5. 建议合并前可用 `git merge-tree --write-tree --name-only <base> <分支>` 无副作用探测冲突；冲突多时建议基于当前主干重做。

`cleanable` 分支只列数量与示例，不逐条分析。**推送、合并、删分支和清理工作目录一律等用户确认后再做。**

## 3. 提醒用语映射

### 仓库级（`repo_flags`）
- `main_has_local_commits`：本机主干比云端多出未经过 PR 的提交 → 先别推，挪到新分支开 PR，再把本机主干对齐云端。
- `main_behind_remote`：云端主干有新合并，本机还没拉 → 拉取云端主干，新分支从最新主干开。
- `main_worktree_not_on_default`：主目录停在功能分支上，不在主干 → 提醒后续改动会进该分支。
- `main_worktree_dirty`：主目录有未提交改动 → 列主要文件，问是否挪到新分支。
- `remote_info_stale`：超过一天未与云端同步 → 联网后刷新。

### 分支级（`flags`）
- `local_only`：只在本机，云端没有，删掉就找不回来。
- `unpushed_commits`：有若干提交尚未推到云端。
- `remote_deleted_unmerged`：云端分支已删，但改动未进主干。
- `closed_pr_unmerged`：PR 已关，改动未进主干。
- `stale`：很久没动且无打开 PR。
- `tracks_other_branch`：跟踪的不是云端同名分支，推送易出错。
- `uncommitted_changes`：工作目录有未提交改动，正在修改中。
- `merged_but_dirty`：已进主干但工作目录仍有未提交改动，清理前先核查。

## 4. 呈现版式

按固定顺序呈现：① **顶部一句结论（主干是否安全）** → ② **需要你决定** → ③ **正在进行** → ④ **已进主干，可以清理**。

宿主支持内嵌卡片/Artifact 视图时优先呈现状态卡片（不另起服务或写临时文件）；纯文本对话按以下精简 Markdown 输出：

```markdown
**主干：本机和云端一致**（最新 #83）

### 需要你决定
**`feat/example-export`** · 没有工作目录 · 11 月 6 日后没动
- 状态：只在这台电脑上，云端没有；删掉就找不回来了。
- 改了什么：给导出模块补充取消与清理逻辑，12 个文件，+420 / -35。
- 建议：先推到云端保存（或基于当前主干同步后开 PR）。
- 回复「推上去」或「删掉」。

### 正在进行
（没有）

### 已进主干，可以清理
本机 5 个、云端 8 个，例如 `fix/auth-race`（#76）。回复「清理」先看完整清单。
```
