+++
title = "AI 增强 CI/CD：Dify 驱动的 MR 审查与部署总结"
date = 2026-12-03T10:00:00+08:00
draft = false
author = ""
keywords = ["gitlab", "dify", "ai", "代码审查", "merge request", "ci/cd", "工作流", "部署总结"]
summary = "把 Dify 工作流接入 GitLab CI/CD：MR 事件自动拉取 diff 并调用 AI 审查回帖评论，部署完成后自动生成 AI 总结，实现端到端的 AI 增强流水线。"
tags = ["gitlab", "dify", "ai", "ci/cd", "code-review"]
+++

# AI 增强 CI/CD：Dify 驱动的 MR 审查与部署总结

本文记录如何把 Dify 工作流接入 GitLab CI/CD，实现两条 AI 增强链路：

1. **MR 审查**：MR 创建或更新时，流水线自动拉取 MR 信息与变更 diff，调用 Dify「GitLab-MR-AI-审查」工作流，再把审查结果回帖为 MR 评论；
2. **部署总结**：默认分支构建部署完成后，结合 `build.log` 与提交信息，调用 Dify 生成一份可读的部署总结。

整个过程只依赖 Python 标准库，无需在作业里装 `git`/`curl`/`jq`。

<!--more-->

---

## 一、方案总览

### 1.1 流水线阶段

```text
ai-review  →  quality  →  deploy  →  export  →  ai-summary
(AI 审查)    (Sonar)     (Pages)    (Word)      (AI 总结)
```

- `ai-review` 只在 `merge_request_event` 流水线触发；
- `quality / deploy / export / ai-summary` 只在默认分支（`main`）触发。

### 1.2 MR 审查链路

```text
开发者 push 源分支 / 创建或更新 MR
        │
        ▼
merge_request_event 触发流水线（ai-review 阶段）
        │
        ├─▶ 1. GitLab API 拉取 MR 标题/描述/diff/最近提交
        ├─▶ 2. 调用 Dify「GitLab-MR-AI-审查」工作流
        └─▶ 3. 保存产物 ai-reviews/ 并回帖为 MR 评论
```

### 1.3 部署总结链路

```text
默认分支合并 / push
        │
        ▼
pages 构建部署（产出 build.log 产物）
        │  needs: artifacts
        ▼
ai-summary 阶段：读 build.log → 调用 Dify 部署总结工作流 → 输出 ai-summary.txt
```

---

## 二、前置条件

1. **Dify 侧**：已创建两个工作流，并分别拿到 API Key：
   - 「GitLab-MR-AI-审查」→ `DIFY_MR_REVIEW_KEY`
   - 部署总结工作流 → `DIFY_DEPLOY_SUMMARY_KEY`
2. **GitLab 侧**：
   - 项目已注册 Runner，且 Runner 能访问 GitLab API 与 Dify 服务（`http://dify.resc.top`）；
   - 准备一个 Project/Personal Access Token（`api` 权限、角色 ≥ Reporter）用于回帖评论。

---

## 三、Dify 工作流准备

### 3.1 MR 审查工作流输入

Start 节点接收以下输入变量（对应 `scripts/ai_mr_review.py`）：

| 输入变量 | 含义 | 数据来源 |
| --- | --- | --- |
| `mr_title` | MR 标题 | `CI_MERGE_REQUEST_TITLE` / API |
| `mr_description` | MR 描述 | GitLab API |
| `source_branch` | 源分支 | `CI_MERGE_REQUEST_SOURCE_BRANCH_NAME` |
| `target_branch` | 目标分支 | `CI_MERGE_REQUEST_TARGET_BRANCH_NAME` |
| `changed_files_count` | 变更文件数 | 由 `/changes` 计算 |
| `changed_files` | 变更文件列表 | `/changes` 的 `new_path` |
| `diff_content` | 变更 diff 文本 | `/changes` 拼接 |
| `recent_commits` | 最近提交 | MR commits 接口 |
| `project_name` | 项目名 | `CI_PROJECT_NAME` |
| `pipeline_id` | 流水线 ID | `CI_PIPELINE_ID` |

### 3.2 部署总结工作流输入

| 输入变量 | 含义 |
| --- | --- |
| `pipeline_id` | 流水线 ID |
| `commit_sha` | 提交短 SHA |
| `commit_message` | 最近提交信息 |
| `build_success` | 构建是否成功（`true`/`false`） |
| `build_log` | 构建日志尾部 |
| `deploy_url` | 部署地址（`CI_PAGES_URL`） |
| `branch` | 分支 |
| `project_name` | 项目名 |
| `deploy_time` | 部署时间（UTC） |

两个工作流的最终输出建议统一为文本字段 `result`（即响应里的 `data.outputs.result`）；如需改名，可用环境变量 `DIFY_OUTPUT_FIELD` 覆盖。

调用方式即 Dify 标准的工作流执行接口：

```bash
curl -s -X POST "${DIFY_API_BASE}/workflows/run" \
  -H "Authorization: Bearer <API_KEY>" \
  -H "Content-Type: application/json" \
  -d '{
        "inputs": { "...": "..." },
        "response_mode": "blocking",
        "user": "gitlab-ci-pipeline-<id>"
      }'
```

---

## 四、GitLab CI/CD 变量配置

在项目「设置 → CI/CD → Variables」中添加：

| 变量名 | 说明 |
| --- | --- |
| `DIFY_MR_REVIEW_KEY` | 「GitLab-MR-AI-审查」工作流 API Key |
| `DIFY_DEPLOY_SUMMARY_KEY` | 部署总结工作流 API Key |
| `GITLAB_API_TOKEN` | 具备 `api` 权限的访问令牌（回帖评论用） |

> 安全提示：**不要把 API Key / Token 写进 `.gitlab-ci.yml` 或提交到仓库**，统一通过 CI/CD 变量注入；两个工作流务必使用**不同**的 Key。

---

## 五、脚本说明

### 5.1 `scripts/ai_mr_review.py`

主要步骤：

```text
get_mr()          GET  /projects/:id/merge_requests/:iid           → 标题、描述
get_changes()     GET  /projects/:id/merge_requests/:iid/changes   → diff + 文件列表
get_mr_commits()  GET  /projects/:id/merge_requests/:iid/commits   → 最近提交
run_dify()        POST ${DIFY_API_BASE}/workflows/run              → 审查结果
post_note()       POST /projects/:id/merge_requests/:iid/notes     → 回帖评论
```

脚本顶部集中了可调参数：

```python
MAX_DIFF_CHARS = int(os.environ.get("MAX_DIFF_CHARS", "30000"))  # diff 截断上限
MAX_DESC_CHARS = int(os.environ.get("MAX_DESC_CHARS", "2000"))    # 描述截断上限
RECENT_COMMITS_N = int(os.environ.get("RECENT_COMMITS_N", "5"))   # 最近提交条数
DIFY_OUTPUT_FIELD = os.environ.get("DIFY_OUTPUT_FIELD", "result")  # 工作流输出字段名
```

### 5.2 `scripts/ai_deploy_summary.py`

读取 `pages` 作业产出的 `build.log`（通过 `needs: artifacts` 获取），判断构建是否成功，再结合最近提交调用 Dify，把可读的总结写入 `ai-summary.txt`。

---

## 六、.gitlab-ci.yml 配置

```yaml
stages:
  - ai-review
  - quality
  - deploy
  - export
  - ai-summary

ai-mr-review:
  stage: ai-review
  image: python:3-alpine
  variables:
    DIFY_MR_REVIEW_KEY: "${DIFY_MR_REVIEW_KEY}"
    GITLAB_API_TOKEN: "${GITLAB_API_TOKEN}"
  timeout: 5 minutes
  script:
    - python3 scripts/ai_mr_review.py
  artifacts:
    paths: [ai-reviews/]
    expire_in: 30 days
  allow_failure: true
  rules:
    - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'

ai-deploy-summary:
  stage: ai-summary
  image: python:3-alpine
  variables:
    DIFY_DEPLOY_SUMMARY_KEY: "${DIFY_DEPLOY_SUMMARY_KEY}"
    GITLAB_API_TOKEN: "${GITLAB_API_TOKEN}"
  timeout: 3 minutes
  script:
    - python3 scripts/ai_deploy_summary.py
  artifacts:
    paths: [ai-summary.txt]
    expire_in: 30 days
  allow_failure: true
  needs:
    - job: pages
      artifacts: true
  rules:
    - if: $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH
```

要点：

- `allow_failure: true`：AI 环节失败不阻断合并/部署，只作为辅助。
- `needs: [pages]`：总结作业不等待 `export` 阶段，`pages` 一完成即可并行启动。

---

## 七、设计要点与避坑

实现过程中踩过并修掉的几个坑，值得记录：

1. **镜像要选对**：早期用 `curlimages/curl`，但里面没有 `git` 和 `python3`，导致 diff 采集、JSON 构造、结果解析全部静默失败。最终改用 `python:3-alpine` + 纯标准库，diff 直接走 GitLab API，彻底摆脱 `git` 依赖。
2. **diff 别用 `git diff HEAD~1`**：它只能拿到源分支最后一个 commit 的差异，不是 MR 相对目标分支的完整变更，浅克隆下还会直接失败。应使用 `/merge_requests/:iid/changes` 接口。
3. **JSON 别在 shell 里拼**：把 MR 标题/描述/提交直接插进 `python3 -c "'''...'''"` 或裸拼 JSON，遇到引号、换行、反斜杠就炸。正确做法是让脚本通过 `os.environ` 读变量、用 `json.dumps` 构造。
4. **回帖 JSON 要程序化转义**：评论内容含多行与特殊字符，手写 `--data "{\"body\": ...}"` 会得到非法 JSON（API 返回 400）。改用脚本 `json.dumps` 生成 body。
5. **两个工作流别共用 Key**：审查和总结是两个不同的 Dify 应用，Key 必须分开，否则会拿审查工作流去跑总结输入。
6. **`tee` 会掩盖构建失败**：`hugo ... | tee build.log` 返回的是 `tee` 的退出码（恒 0），Hugo 编译失败仍会显示成功并部署。需加 `set -eo pipefail`。
7. **触发条件用 `merge_request_event`**：`if: $CI_MERGE_REQUEST_IID` 太宽，开着 MR 的分支流水线也会触发，可能重复审查。

---

## 八、运行效果与排错

提交 MR 后，`ai-review` 阶段会拉取 diff、调用 Dify，成功后审查结果出现在 MR 讨论区；默认分支部署后，`ai-summary.txt` 产物可在流水线页面「浏览产物」中下载。

常见问题：

| 现象 | 可能原因 | 处理 |
| --- | --- | --- |
| 作业报「缺少 DIFY_... 环境变量」 | CI 变量未配置 | 到「设置 → CI/CD → Variables」补齐 |
| 回帖失败但产物正常 | `GITLAB_API_TOKEN` 无效或权限不足 | 检查 Token 的 `api` 权限与角色（≥ Reporter） |
| Dify 返回 `status != succeeded` | 输入变量名不匹配 / 工作流内部报错 | 核对 Start 节点变量名与脚本，查看 Dify 运行日志 |
| 结果字段为空 | 输出字段名不匹配 | 调整 `DIFY_OUTPUT_FIELD`，或统一输出字段名为 `result` |
| 部署总结内容不对 | 复用了审查的 Key | 换成部署总结工作流自己的 Key |

---

## 九、优化与安全建议

1. **缩小审查范围**：`MAX_DIFF_CHARS` 控制 diff 长度，超大 MR 可只审查关键文件或分片。
2. **令牌最小权限**：回帖令牌建议使用 Project Access Token，角色 Reporter、仅 `api` 权限，定期轮换。
3. **网络隔离**：Dify 走内网域名 `dify.resc.top`，确保 Runner 与 Dify、GitLab API 网络连通。
4. **提示词优化**：审查质量主要取决于 Dify 工作流内的提示词，可约束输出格式（如「按严重程度分类、给出修改建议」）。

---

回到 [总览]({{< ref "/post/gitlab-guide" >}}) 查看完整文档导航，或继续阅读 [Merge Request 全流程]({{< ref "merge-request" >}})。
