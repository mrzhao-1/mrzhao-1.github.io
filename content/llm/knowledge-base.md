+++
title = "私有知识库与 RAG"
date = 2026-12-03T12:00:00+08:00
draft = false
author = ""
keywords = ["rag", "知识库", "dify", "openwebui", "lobechat", "embedding", "elasticsearch", "searxng"]
summary = "私有知识库与 RAG：平台选型对比、Dify 在 K8s 上的部署（外部 PG/Redis/ES/S3）、Embedding 模型、SearXNG 联网搜索与 Dify 使用详解。"
tags = ["rag", "知识库", "dify", "embedding", "elasticsearch", "searxng"]
+++

# 私有知识库与 RAG

本文整理私有知识库 / RAG 的完整方案：前端与平台选型、Dify 在 Kubernetes 上的部署、Embedding 模型、联网搜索与使用详解。所有域名、密码、令牌均为占位符。

<!--more-->

---

## 一、前端与平台选型

### 1.1 开箱即用 Web UI

| 工具 | 类型 | 关键能力 |
| --- | --- | --- |
| **OpenWebUI** | Web UI | 私有化聊天平台，支持 Ollama 和 OpenAI 兼容 API，多用户、RAG、模型管理 |
| **LibreChat** | Web UI | 多模型聚合，支持云端与本地混合，多供应商/Agent/工作流，MIT |
| **LobeChat** | Web UI | 高颜值、插件市场、多后端 + 知识库 + 轻量部署 |
| **AnythingLLM** | 知识库/RAG | 文档问答，导入资料并基于查询回复 |
| **LM Studio** | 桌面客户端 | 图形化模型搜索/下载/加载 |

- 想要知识库问答 → 优先 **AnythingLLM** 或 **OpenWebUI**（内置最强 RAG）。
- 想要多模型聚合 + 私有化 → **LibreChat** / **LobeChat**。
- 后端接入层：**Ollama**（一键跑开源模型）、**LocalAI**（OpenAI 兼容）、**vLLM**（生产高吞吐）、**llama.cpp**（CPU/单卡）。

### 1.2 Dify vs RAGFlow

| 维度 | Dify | RAGFlow |
| --- | --- | --- |
| 定位 | 通用 LLM 应用平台（RAG/Agent/工作流/聊天机器人） | 专注 RAG/文档解析 |
| 多模型兼容 | 一等支持，图形化配置 | 配置更手工（llm_factories.json） |
| 基础设施对接 | PG 原生 + Redis Sentinel 原生 + ES 向量库原生 | 需 MySQL + MinIO + Redis + ES（重栈） |
| DeepDoc 复杂文档解析 | 基础 | 强（扫描件 OCR、跨页表格） |

**结论**：知识库是规范 Markdown 技术文档（k8s 文档/release notes）→ 选 **Dify**（轻、多模型管理顺、和 PG/Redis/ES 严丝合缝）；文档主体是扫描件/财报/复杂 PDF → 才考虑 RAGFlow。

---

## 二、Dify 在 Kubernetes 部署

以 dify-helm chart（borispolonsky/dify-helm，0.40.0 / Dify 1.18.0）为例，**复用已有外部中间件**（PG + Redis + ES + S3），关闭内置中间件。

### 2.1 获取 chart

```bash
helm repo add dify https://borispolonsky.github.io/dify-helm
helm repo update dify
helm pull dify/dify --version 0.40.0 -d ./knowledge-base
tar -zxf ./knowledge-base/dify-0.40.0.tgz -C ./knowledge-base
cp ./knowledge-base/dify/values.yaml ./knowledge-base/dify/my-dify.yaml
```

### 2.2 全局配置

```yaml
global:
  edition: "COMMUNITY"
  # 用 openssl rand -base64 42 生成，务必修改
  appSecretKey: "<随机密钥>"
  internalApiKey: "<内部API密钥>"
```

### 2.3 禁用内置中间件

```yaml
postgresql: { enabled: false }
redis: { enabled: false }
weaviate: { enabled: false }
```

### 2.4 外部 Redis（Single 模式）

```yaml
externalRedis:
  enabled: true
  host: "<redis-host>"
  port: 6379
  password: "<redis密码>"
  sentinel: { enabled: false }
```

> 坑：Dify 1.18.0 的 `agent-backend` 组件用 `redis-py` 的 `Redis.from_url()`，只认 `redis://`/`rediss://`/`unix://`，不认 `sentinel://`。Sentinel 模式下 chart 给 agent 拼的 `DIFY_AGENT_REDIS_URL=sentinel://...` 会导致 `ValueError`。解决：给 agent 单独配直连主节点的 `redis://`：

```yaml
agentBackend:
  extraEnv:
    - name: DIFY_AGENT_REDIS_URL
      value: "redis://:<密码>@<redis-host>:6379/5"
```

> 另外 `PUBSUB_REDIS_URL` 不能指向 Sentinel 地址（Sentinel 不支持 Pub/Sub），这是 1.18.0 的已知 bug。

### 2.5 外部 PostgreSQL

Dify 的 API 和 Plugin Daemon 需要独立空库 `dify` 和 `dify_plugin`（启动时自动迁移，但不替你建库）。配合 PgBouncer 必须用 **transaction 池模式**（`pool_mode=transaction`）。

```yaml
externalPostgres:
  enabled: true
  username: "dify"
  password: "<dify密码>"      # 建议改用 existingSecret
  address: "<pg-host>"
  port: 6432
  database:
    api: "dify"
    pluginDaemon: "dify_plugin"
```

### 2.6 外部 Elasticsearch（向量库）

```yaml
vectorDB:
  useExternal: true
  externalType: "elasticsearch"
externalElasticsearch:
  enabled: true
  host: "<es-host>"
  port: 9200
  username: "elastic"
  password: "<es密码>"        # 建议改用 existingSecret
```

> ES 需要 8.x+（dense_vector + kNN），Dify 推荐 8.14.x。首次建知识库时 Dify 自动建索引，提供的用户需有建索引权限。

### 2.7 外部 S3 对象存储

`externalS3` 和 `persistence` 互斥——一旦 `externalS3.enabled: true`，所有组件的 PVC 配置被忽略（文件走 S3，天然解决 RWX 多副本一致性问题）。

```yaml
externalS3:
  enabled: true
  endpoint: "http://<s3-endpoint>:<port>"
  pathStyle: true          # Ceph RGW/MinIO 自建 S3 必须 true
  accessKey: "<ACCESS_KEY>"
  secretKey: "<SECRET_KEY>"   # 建议改用 existingSecret
  useIAM: false
  region: "us-east-1"
  bucketName:
    api: "<桶名>"
    pluginDaemon: "<同一桶名>"
```

> 一个桶够用：api 和 pluginDaemon 在桶里用不同 key 前缀（子目录）互不覆盖。

### 2.8 安装与验证

```bash
helm upgrade --install my-dify ./knowledge-base/dify -n dify --create-namespace -f my-dify.yaml
kubectl -n dify get pods -w
kubectl -n dify logs -l app.kubernetes.io/component=api --tail=50
```

> 常见噪音：web 日志里的 `Invalid Authorization token` 是「未登录请求」的正常 401（登录页渲染时根布局先查当前用户），不是 bug，登录后正常使用不再新增即可。

---

## 三、Embedding 模型

RAG 必须配 **Text Embedding** 模型（不是 LLM）把文档转向量。选型：

| 模型 | 特点 |
| --- | --- |
| **BGE-M3**（本地，推荐） | 智源出品，中文/多语言基线，1024 维，Dify 内置支持，CPU 可跑 |
| Qwen3-Embedding (8B/4B/0.6B) | 阿里，MTEB 领先，需 GPU |
| OpenAI text-embedding-3 | 商业 API，最省事但数据出域 |

**自托管 BGE-M3（TEI）**：Hugging Face 无官方 Helm Chart，社区 HelmForge 的 `text-embeddings-inference` 最完善。关键配置：

```yaml
model:
  source: local                       # 本地模式（提前下好模型到 PVC）
  local:
    existingClaim: <模型PVC>
image:
  repository: ghcr.m.daocloud.io/huggingface/text-embeddings-inference
  tag: cpu-1.9.4
extraEnv:
  - name: HF_ENDPOINT
    value: "https://hf-mirror.com"
inference:
  maxBatchTokens: 8192     # 至少 >= BGE-M3 的 8192
  autoTruncate: false
resources:
  requests: { cpu: 1000m, memory: 8Gi }
  limits: { cpu: 1000m, memory: 16Gi }
auth:
  enabled: true            # 会生成 API key，配 Dify 要用
```

> 注意：BGE-M3 是 1024 维（bge-small-en 是 384 维），换模型后已建索引必须删掉重建，否则维度对不上检索错乱。TEI CPU 后端强制 `max_batch_requests=8`，是正常行为。

在 Dify 接 TEI：模型类型 Text Embedding，API Endpoint `http://<tei-service>.<ns>.svc:80/v1`，API Key 取 chart 生成的 Secret（`auth` 开启时）。

---

## 四、联网搜索（SearXNG）

为弥补离线模型「不联网」的短板，可部署 SearXNG 做联网检索，接入 Dify。

核心配置（与 Dify 集成）：

```yaml
# settings.yml 关键项
search:
  formats:
    - html
    - json          # 关键：为 Dify 启用 JSON，否则 403
server:
  limiter: false    # 关闭限流，否则程序化请求被 429 拦截
  secret_key: ""    # 用 SEARXNG_SECRET 环境变量固定
```

或用 Oreon IT Chart 的 **api 模式**（自动开 JSON、关限流、共享 Secret Key）。

三个必踩的坑：

1. `formats` 必须加 `json`（否则 Dify 收到 403）。
2. `limiter: false`（否则 429）。
3. `secret_key` 用 Secret 固定（否则多副本/重启后 Cookie 失效）。

**引擎超时（results 为空）**：默认 `outgoing.request_timeout: 3.0` 对跨境请求太短，所有引擎报 timeout 导致 `results: []`（静默失败）。调大到 12–20 秒，或启用国内引擎：

```yaml
settings:
  outgoing:
    request_timeout: 12.0
    max_request_timeout: 20.0
engines:
  extra:
    - baidu
    - sogou
    - 360search
    - bing
```

部署后在 Dify Marketplace 装 SearXNG 插件，Base URL 填 `http://<searxng-service>.<ns>.svc:8080`。

---

## 五、Dify 使用详解（1.18.0）

### 5.1 导航结构

`Home（工作台）/ Studio（工作室，应用）/ Agents（beta）/ Knowledge（知识库）/ Skills（技能）/ Integrations（集成）/ Marketplace（市场）/ Settings（设置）`。

### 5.2 模型接入

入口：Settings → 模型供应商。三类必配：

| 用途 | 配置 |
| --- | --- |
| 对话 LLM | DeepSeek（内置，填 key）/ 本地 qwen（OpenAI-API-compatible，`http://<qwen-svc>.<ns>.svc:8080/v1`） |
| Embedding | BGE-M3（经 Ollama 或 TEI，类型选 **Text Embedding**） |
| Rerank（可选） | BGE-reranker |

### 5.3 建知识库（三步）

1. **Knowledge** 创建 → 上传文档（release notes/changelog）→ 分段 500 token、重叠 50–100、按 `#`/`##` 切 → 索引选「高质量」+ BGE-M3。
2. **检索设置**：勾选「混合检索」+ Elasticsearch（BM25 关键词 + 向量语义双路，查 API 名/版本号最准），Top K 3–5，Score 阈值 0.5 起。
3. **Studio 建 Chatbot**：挂知识库 + 开「引用与归属」，提示词写「严格基于知识库回答，未覆盖明确说明，禁止编造」，Temperature 0–0.3。

### 5.4 应用方案

- **知识库问答**：Chatbot 挂知识库，最常用。
- **多版本对比**：Chatflow 用两个「知识检索」节点分别查两个库，再让 LLM 对比综合。
- **联网调研 Agent**：配 SearXNG 后建 Agent，让模型先搜网再综合。
- **省钱组合**：DeepSeek 主力 + 本地 qwen 兜底 + Copilot 白嫖代码。

---

回到 [LLM 应用开发]({{< ref "/llm" >}}) 查看完整导航。
