+++
title = "Dify 工作流配置详解：MR 审查 + 部署总结"
date = 2026-12-03T11:00:00+08:00
draft = false
author = ""
keywords = ["dify", "工作流", "ai", "mr", "代码审查", "部署总结", "gitlab", "ci/cd"]
summary = "Dify「GitLab-MR-AI-审查」与「部署总结」两个工作流的搭建步骤：Start 节点输入变量、节点链、LLM 提示词、代码节点、End 输出与 API Key 获取。"
tags = ["dify", "ai", "workflow", "ci/cd"]
+++

# Dify 工作流配置详解：MR 审查 + 部署总结

本文给出配套 [AI 增强 CI/CD]({{< ref "/gitlab/ai-mr-review" >}}) 的两个 Dify 工作流的**搭建步骤**，覆盖 Start 节点输入变量、节点链、LLM 提示词、代码节点与 End 输出。两个工作流的共同约定：

- 都使用 Dify 的「**工作流（Workflow）**」类型应用；
- 最终输出字段统一命名为 `result`（脚本默认读取 `data.outputs.result`）；
- 通过 `POST /v1/workflows/run` 以 `blocking` 模式调用。

> 提示：本文提示词示例里的 `<变量名>` 是占位符，实际配置时请用 Dify 编辑器右上角的 `{{ }}` 按钮选择对应变量插入。

<!--more-->

---

## 一、「GitLab-MR-AI-审查」工作流

### 1.1 创建应用

登录 Dify → 右上角「创建应用」→ 选择「工作流」→ 命名为 `GitLab-MR-AI-审查`。

### 1.2 Start 节点：输入变量

点「开始」节点，添加以下 10 个输入变量（**变量名必须与脚本一致**，其中 `diff_content` 为必填）：

| 变量名 | 类型 | 必填 |
| --- | --- | --- |
| `mr_title` | 文本 | 否 |
| `mr_description` | 段落 | 否 |
| `source_branch` | 文本 | 否 |
| `target_branch` | 文本 | 否 |
| `changed_files_count` | 文本 | 否 |
| `changed_files` | 文本 | 否 |
| `diff_content` | 段落 | 是 |
| `recent_commits` | 段落 | 否 |
| `project_name` | 文本 | 否 |
| `pipeline_id` | 文本 | 否 |

### 1.3 节点链

```text
start(diff_content) → 清洗Diff(代码) → LLM → 解析JSON(代码) → end(result)
```

### 1.4 清洗 Diff（代码节点）

输入变量 `diff`（值选 Start 的 `diff_content`），输出变量 `context`：

```python
import re

def main(diff: str) -> dict:
    cleaned = []
    current_file = None
    for line in diff.split('\n'):
        if line.startswith('diff --git '):
            match = re.search(r'b/(.+)$', line)
            if match:
                current_file = match.group(1)
                ext = current_file.split('.')[-1].lower()
                lang = {'go': 'Go', 'py': 'Python', 'sh': 'Bash',
                        'c': 'C', 'h': 'C', 'cpp': 'C++'}.get(ext, 'Other')
                cleaned.append(f'### File: {current_file} (Lang: {lang})\n')
        elif current_file:
            cleaned.append(line)
    return {'context': '\n'.join(cleaned)}
```

### 1.5 LLM 节点

选择模型（本地 `/models/Qwen3.6-27B-UD-Q4_K_XL.gguf` 或你们接入的任意模型），系统提示词：

```text
你是资深代码审查专家。

## MR 信息
标题：<mr_title>
描述：<mr_description>
源分支 → 目标分支：<source_branch> → <target_branch>
变更文件数：<changed_files_count>
变更文件：<changed_files>
最近提交：<recent_commits>
项目：<project_name> · 流水线：<pipeline_id>

## 变更 Diff
<清洗Diff 节点的 context 输出>

要求：
1. 识别语言并应用对应规范（Go/Python/Bash/C）。
2. 检查 Bug、安全、性能、规范。
3. 输出 JSON 数组：[{"file": "文件名", "line": 行号, "severity": "high|medium|low", "comment": "建议"}]
4. 仅返回 JSON，无 Markdown。
5. 若无问题返回 []。
```

### 1.6 解析 JSON（代码节点）

输入变量 `ai_review`（值选 LLM 的 `text`），输出变量 `review_comments`。此代码用来剥掉 LLM 可能包裹的 Markdown 代码块围栏并确保输出是合法 JSON：

````python
import json
import re

def main(ai_review: str) -> dict:
    text = ai_review.replace('```json', '').replace('```', '').strip()
    try:
        data = json.loads(text)
    except Exception:
        match = re.search(r'\[.*\]', text, re.DOTALL)
        data = json.loads(match.group(0)) if match else []
    return {'review_comments': json.dumps(data, ensure_ascii=False)}
````

### 1.7 End 节点

添加输出变量，**名字必须是 `result`**，值选择「解析 JSON」节点的 `review_comments`。

---

## 二、「部署总结」工作流

### 2.1 创建应用

创建「工作流」应用，命名为 `GitLab-部署总结`。

### 2.2 Start 节点：输入变量

| 变量名 | 类型 | 说明 |
| --- | --- | --- |
| `pipeline_id` | 文本 | 流水线 ID |
| `commit_sha` | 文本 | 提交短 SHA |
| `commit_message` | 段落 | 最近提交信息 |
| `build_success` | 文本 | `true` / `false` |
| `build_log` | 段落 | 构建日志尾部 |
| `deploy_url` | 文本 | 部署地址 |
| `branch` | 文本 | 分支 |
| `project_name` | 文本 | 项目名 |
| `deploy_time` | 文本 | 部署时间（UTC） |

### 2.3 LLM 节点

系统提示词：

```text
你是一名 DevOps 工程师，负责把一次部署过程整理成简洁、专业的部署总结。

要求：
1. 用中文输出，使用 Markdown 格式；
2. 包含：部署概况（项目/分支/提交/时间/流水线 ID）、构建结果、部署地址；
3. 若 build_success 为 false，或日志中出现 error / fail / warn，单独列「⚠️ 需要关注」；
4. 条理清晰、结论先行，控制在 300 字以内。
```

用户消息：

```text
项目：<project_name>
分支：<branch>
提交 SHA：<commit_sha>
提交信息：<commit_message>
流水线 ID：<pipeline_id>
部署时间：<deploy_time>
构建是否成功：<build_success>
部署地址：<deploy_url>

构建日志（尾部）：
<build_log>
```

### 2.4 End 节点

输出变量名 `result`，值选择 LLM 节点的 `text`。

---

## 三、测试、发布与获取 API Key

1. 右上角「运行」，填入示例输入，确认输出符合预期。
2. 点「发布」。
3. 进入「API 访问」页，复制 API Key（`app-...`）。

## 四、与 GitLab 变量的对应

| 工作流 | Dify API Key 对应的 GitLab 变量 |
| --- | --- |
| GitLab-MR-AI-审查 | `DIFY_MR_REVIEW_KEY` |
| GitLab-部署总结 | `DIFY_DEPLOY_SUMMARY_KEY` |

把对应 Key 填到 GitLab「设置 → CI/CD → Variables」即可。

---

## 五、常见问题

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| `xxx is required in input form` | Start 节点缺某输入变量，或名字与脚本不一致 | 按上文表格补齐 / 改名 |
| 结果字段为空 | End 输出变量没叫 `result` | 把输出 Key 改成 `result` |
| LLM 输出不是 JSON | 提示词没约束「仅返回 JSON」 | 补上第 4 条约束，或靠「解析 JSON」节点兜底 |
| 401 | Key 复制错应用 | 确认是当前应用的 Key |

---

回到 [AI 增强 CI/CD]({{< ref "/gitlab/ai-mr-review" >}}) 查看整体方案，或回到 [LLM 应用开发]({{< ref "/llm" >}}) 总览。
