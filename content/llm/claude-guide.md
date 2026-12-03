+++
title = "Claude 使用指南"
date = 2026-12-03T12:00:00+08:00
draft = false
author = ""
keywords = ["claude", "claude code", "agent", "prompt", "claude.md", "skills", "记忆"]
summary = "Claude 使用指南：Agent 形态、Prompt 三要素与 CRISP 原则、CLAUDE.md 模板与加载机制、Skills、记忆与上下文、会话管理。"
tags = ["claude", "claude-code", "prompt", "skills"]
+++

# Claude 使用指南

本文整理 Claude 的核心概念与使用方式：Agent 形态、Prompt 结构、CLAUDE.md 配置机制、Skills、以及记忆与上下文管理。

<!--more-->

---

## 一、Claude Agent 是什么

「Claude Agent」泛指能自主行动的 AI 应用，它不再只是被动回答的聊天机器人，而是能理解目标、规划步骤、使用工具独立完成任务的「数字员工」。主要有几种形态：

| 形态 | 说明 |
| --- | --- |
| **Claude Code** | 终端里的编程助手，能理解整个代码库、自主规划并执行开发任务；Subagents（子代理）是委派给特定任务的「小弟」，拥有独立上下文和工具集 |
| **Agent SDK** | 供开发者在自己的应用中构建智能体，引入「思考-行动-观察」循环 |
| **Managed Agents** | Anthropic 官方的企业级托管服务，在云端沙箱安全执行代码、浏览网页等，适合长时运行、异步或协作任务 |

生态中的其它应用：Claude Cowork（非编程工作流）、Claude Tag（Slack 团队助手）。

---

## 二、Prompt 是什么

Prompt 是你给 AI 的「指令」，AI 眼里分三部分：

1. **系统提示词（System Prompt）**——「老板定的规矩」，定义身份、角色、底层原则。在 Claude Code 里，`CLAUDE.md` 的内容本质上就被注入到系统提示词里。
2. **用户提示词（User Prompt）**——「这次的具体任务」，具备时效性，只在当前对话生效。
3. **上下文/历史消息（Context/History）**——之前上传的文件、聊天记录、AI 回复等。

**为什么 Prompt 决定花费**：所有 Prompt 都是 Token（系统提示词、用户指令、代码文件、历史对话全部计入），模糊的 Prompt 会让 AI 来回追问、消耗更多 Token。

**写 Prompt 的 CRISP 原则**：

- **C**ontext（背景）：告诉 AI 它在什么项目里。
- **R**ole（角色）：让它扮演专家（如「K8s 运维专家」）。
- **I**nput（输入数据）：给出具体代码或报错日志。
- **S**teps（步骤）：要求分步思考（Chain of Thought）。
- **P**urpose（目标）：明确最终输出格式（如「仅输出 YAML」）。

---

## 三、知名的 CLAUDE.md 模板

CLAUDE.md 是写给 AI 编程助手的项目「入职手册」，让 AI 理解项目规范、减少重复解释。

- **Andrej Karpathy「军规」**：目前讨论度最高的模板，核心是约束 AI 行为。社区版 4 条规则（先读再写、先想再敲、极简主义、精准手术），内部实战版 10 条军规（更严格，解决 AI「看起来合理」但不「真的对」的问题）。
- **社区高质量模板**：claude-md-templates（Starter Kit + 三级结构）、BorisChernyClaudeMarkdown（ACE 方法）、r/claude.md（有观点的全局配置）、Claude Directory（100+ 配置模板目录）等。

**写模板的核心原则**：

- 保持精简：只放 AI 无法从代码中自己推断出的信息。
- 使用强调词：`IMPORTANT`、`YOU MUST`、`NEVER`。
- 三级结构：全局 `~/.claude/CLAUDE.md`、项目 `./CLAUDE.md`、本地 `./CLAUDE.local.md`。
- 规则 vs 钩子：CLAUDE.md 是「建议」，Hooks 是强制执行的「铁律」（格式化、安全检查等必须用 Hooks）。

---

## 四、Claude Code 配置加载机制

Claude Code 采用分层叠加机制，启动时从当前目录向上遍历到根目录，收集沿途所有 CLAUDE.md 并按优先级拼接。

**加载优先级（从低到高，后加载覆盖先加载）**：

```text
1. Managed   /etc/claude-code/CLAUDE.md      组织级（最低）
2. User      ~/.claude/CLAUDE.md             用户级
3. Ancestor  各级父目录（从 / 到项目根目录）
4. Project   项目根目录 CLAUDE.md / .claude/CLAUDE.md
5. Local     项目根目录 CLAUDE.local.md
6. CWD       当前工作目录 ./CLAUDE.md（最高）
7. CWD Local ./CLAUDE.local.md
```

要点：

- 机制是「拼接」不是「逐条覆盖」：所有文件拼成一个长文档，后读到的在上下文中位置更靠后、权重更高。
- 子目录的 CLAUDE.md 默认**不**在启动时加载，而是「按需加载」（编辑/读取该子目录文件时才加载）。
- 兄弟目录（Sibling）的 CLAUDE.md 永不自动加载；v2.1.20 起可用 `claude --add-dir ../backend` 手动加载。
- 同一目录下 `CLAUDE.local.md` 总追加在 `CLAUDE.md` 之后，确保个人设置覆盖项目设置。
- 会话中用 `/memory` 可查看当前加载了哪些文件。

---

## 五、Skills

Skills 与 CLAUDE.md 不同，核心是「就近发现」和「按需加载」。

**加载来源与优先级**（重名时从高到低）：

```text
Additional Directories（--add-dir，最高）> Plugin Skills（插件，命名空间隔离）
> Project Skills（.claude/skills/）> User Skills（~/.claude/skills/）> Managed Skills
> Bundled Skills（内置，如 /doctor、/code-review）
```

**发现与加载机制**：

- 目录结构必须用 `skill-name/SKILL.md` 格式，直接放 .md 文件无效。
- 嵌套发现（Monorepo）：编辑子目录文件时自动发现该路径下的 `.claude/skills/`。
- 按需加载：启动时只加载元数据（名称+描述），完整 SKILL.md 指令在 Skill 被触发时才进上下文。
- 支持符号链接；`--add-dir` 只加载该目录下的 `.claude/skills/`，不加载 subagents。

**CLAUDE.md 与 Skills 的核心区别**：CLAUDE.md 是始终在线的「背景规则」，Skills 是随叫随到的「专家工具包」。

Skills 获取：GitHub 上可找模板（stvhay/claude-gh-project-template）、元 Skill（lexler/skill-factory）、官方仓库 anthropics/skills、集合（secondsky/claude-skills、artubss/SKILLS-CLAUDE-CODE）。

---

## 六、记忆与上下文

Claude Code 的记忆体系 = CLAUDE.md（宪法）+ 自动记忆（工作日志）+ 会话管理（存档/读档）。

1. **CLAUDE.md**：手动编写的持久指令，每次会话自动加载。
2. **自动记忆（Auto Memory）**：Claude 自动记录的 Bug 修复、构建命令、偏好等，默认开启，`/memory` 查看编辑。单文件上限：**前 200 行或 25KB**，超出部分静默截断。
3. **会话管理**：`claude --continue`（恢复最近）、`claude --resume`（选择恢复）、`/compact`（压缩历史）；单会话 100 万 Token 上下文，保留最近 100 个检查点（checkpoint），会话数据 30 天后清理。

**保存本地记录 ≠ 让 AI 记住**：本地保存不耗 Token，但让 AI「读」这些记录必须重新编码进上下文、重建 KV Cache，这消耗 Token。`claude --continue` 恢复长历史在首次加载时比新开会话贵得多。

**会话导出**：`/export` 导出纯文本/Markdown；官方会话存 `~/.claude/projects/<项目路径>/<会话ID>.jsonl`；社区工具 claude-session-saver 等可自动转 Markdown。

---

## 七、Claude 长期运行方案

要让 Claude Agent 长期持续运行，两条路线：

- **官方托管（Managed Agents）**：最省心，云端 7×24 运行，有状态长时会话、后台自主运行。
- **自托管 / 社区**：Agent SDK（持久容器 + SessionStore 跨主机持久化）；社区工具如 claude-tmux-dog（cdog，事件驱动自动 continue）、Nonstop Agent、KAIROS 等。

---

回到 [LLM 应用开发]({{< ref "/llm" >}}) 查看完整导航。
