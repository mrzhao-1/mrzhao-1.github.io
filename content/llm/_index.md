+++
title = "LLM（大语言模型）应用开发"
date = 2026-12-03T12:00:00+08:00
draft = false
author = ""
keywords = ["llm", "大模型", "ai", "dify", "claude", "vllm", "rag", "知识库"]
summary = "大语言模型应用开发系列：Dify 工作流、Claude/Claude Code、本地模型推理部署（vLLM/llama.cpp/GPU Operator）、私有知识库与 RAG。"
tags = ["llm", "ai", "dify", "claude", "vllm", "rag"]
+++

# LLM（大语言模型）应用开发

本系列围绕大语言模型的应用开发，覆盖从工作流编排、编码助手，到本地模型推理与私有知识库的完整链路。整体介绍与各模块入口见 [总览与主文档]({{< ref "/post/llm-guide" >}})。

各模块：

- [Dify 工作流配置详解]({{< ref "dify-workflow-config" >}}) —— Dify 平台工作流搭建（MR 审查 + 部署总结）。
- [Claude 使用指南]({{< ref "claude-guide" >}}) —— Claude Agent、Prompt、CLAUDE.md、Skills 与记忆机制。
- [Claude Code 与 DeepSeek 集成]({{< ref "claude-deepseek" >}}) —— 用 CCS / cc-switch 让 Claude Code 走 DeepSeek 后端。
- [本地大模型推理部署]({{< ref "llm-inference" >}}) —— 模型/硬件选型、vLLM、GPU Operator、llama.cpp 部署与调优。
- [私有知识库与 RAG]({{< ref "knowledge-base" >}}) —— 平台选型、Dify 部署、Embedding、SearXNG 与使用详解。
