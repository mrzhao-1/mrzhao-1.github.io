+++
title = "LLM（大语言模型）应用开发指南"
date = 2026-12-03T12:30:00+08:00
draft = false
author = ""
keywords = ["llm", "大模型", "ai", "dify", "claude", "vllm", "rag", "知识库"]
summary = "LLM 应用开发系列的主文档：从 Dify 工作流、Claude/Claude Code 编码助手，到本地大模型推理部署与私有知识库 RAG 的整体导览。"
tags = ["llm", "ai", "dify", "claude", "vllm", "rag"]
+++

# LLM（大语言模型）应用开发指南

本文是「LLM 应用开发」系列文档的**主文档**，给出整体导览：Dify 工作流、Claude / Claude Code 编码助手、本地大模型推理部署、私有知识库与 RAG。各模块为独立文档，本文以引用（`ref`）的方式引导到对应分文档。

<!--more-->

---

## 第一章 概述

大语言模型的应用开发是一条从「编排工作流」到「本地推理」再到「知识增强」的完整链路：

```text
应用编排（Dify 工作流）
        │
编码助手（Claude Code + DeepSeek / Claude 使用）
        │
本地推理（vLLM / llama.cpp / GPU Operator）
        │
知识增强（私有知识库 RAG + Embedding + 联网搜索）
```

- **应用编排**：用 Dify 把 LLM 组织成可调用的工作流（如 MR 审查、部署总结）。
- **编码助手**：Claude Code 走 DeepSeek 后端，配合 CLAUDE.md / Skills 提升日常开发效率。
- **本地推理**：在 24GB 单卡上本地部署开源模型，数据不出域。
- **知识增强**：用 RAG 把私有文档喂给模型，弥补「知识截止 + 不联网」的短板。

---

## 第二章 模块引导

| 模块 | 说明 | 文档 |
| --- | --- | --- |
| Dify 工作流 | 「GitLab-MR-AI-审查」与「部署总结」两个工作流的搭建步骤 | [Dify 工作流配置详解]({{< ref "/llm/dify-workflow-config" >}}) |
| Claude 使用 | Claude Agent、Prompt、CLAUDE.md、Skills 与记忆机制 | [Claude 使用指南]({{< ref "/llm/claude-guide" >}}) |
| Claude Code + DeepSeek | CCS / cc-switch 让 Claude Code 走 DeepSeek 后端 | [Claude Code 与 DeepSeek 集成]({{< ref "/llm/claude-deepseek" >}}) |
| 本地推理部署 | 模型/硬件选型、vLLM、GPU Operator、llama.cpp 部署与调优 | [本地大模型推理部署]({{< ref "/llm/llm-inference" >}}) |
| 私有知识库 / RAG | 平台选型、Dify 部署、Embedding、SearXNG 与使用详解 | [私有知识库与 RAG]({{< ref "/llm/knowledge-base" >}}) |

---

## 附录：文档导航

本系列文档均位于 `content/llm/` 目录下，主文档（本文）位于 `content/post/`：

| 文档 | 路径 | 内容 |
| --- | --- | --- |
| **总览（本文）** | [`post/llm-guide.md`]({{< ref "/post/llm-guide" >}}) | 整体导览 |
| 分区首页 | [`llm/_index.md`]({{< ref "/llm" >}}) | 系列总目录 |
| Dify 工作流配置详解 | [`llm/dify-workflow-config.md`]({{< ref "/llm/dify-workflow-config" >}}) | 两个 Dify 工作流搭建 |
| Claude 使用指南 | [`llm/claude-guide.md`]({{< ref "/llm/claude-guide" >}}) | Claude 概念与使用 |
| Claude Code 与 DeepSeek 集成 | [`llm/claude-deepseek.md`]({{< ref "/llm/claude-deepseek" >}}) | CCS / cc-switch 集成 |
| 本地大模型推理部署 | [`llm/llm-inference.md`]({{< ref "/llm/llm-inference" >}}) | vLLM / llama.cpp 部署 |
| 私有知识库与 RAG | [`llm/knowledge-base.md`]({{< ref "/llm/knowledge-base" >}}) | Dify 部署 + RAG |

建议按「Dify 工作流 → Claude → 本地推理 → 知识库 RAG」的顺序阅读。
