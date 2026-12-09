+++
title = "Kubernetes 应用程序系列（总览）"
date = 2026-12-03T13:00:00+08:00
draft = false
author = ""
keywords = ["kubernetes", "k8s", "应用", "kubeblocks", "harbor", "helm", "juju", "cert-manager"]
summary = "Kubernetes 应用程序系列主文档：KubeBlocks 数据库控制平面、Harbor 镜像仓库、应用编排与基础组件的整体导览。"
tags = ["kubernetes", "k8s", "应用"]
+++

# Kubernetes 应用程序系列（总览）

本文是「Kubernetes 应用程序系列」的主文档。区别于 [Kubernetes 运维指南]({{< ref "/k8s" >}})（面向集群本身的运维），本系列聚焦**在 Kubernetes 上部署各类应用程序**，各模块为独立文档，本文以引用（`ref`）引导。

<!--more-->

---

## 第一章 概述

```text
应用编排（Helm / Juju / MetalLB）
        │
镜像仓库（Harbor）
        │
有状态应用（KubeBlocks：Redis/Valkey/PostgreSQL/ES 等）
        │
基础组件（OpenLDAP / cert-manager / NFS 存储）
```

- **应用编排**：Helm 是 K8s 事实标准的包管理器，Juju 是跨环境应用编排引擎；MetalLB 提供 LoadBalancer。
- **镜像仓库**：Harbor 提供私有镜像仓库、代理缓存与镜像同步。
- **有状态应用**：KubeBlocks 作为数据库控制平面，统一管理数据库/中间件。
- **基础组件**：OpenLDAP/GLAuth 提供目录服务，cert-manager 自动管理 TLS 证书，NFS/对象存储提供持久化。

---

## 第二章 模块引导

| 模块 | 说明 | 文档 |
| --- | --- | --- |
| KubeBlocks | 数据库控制平面，部署 Redis/Valkey/PostgreSQL/Elasticsearch | [KubeBlocks 数据库控制平面]({{< ref "/k8s-apps/kubeblocks" >}}) |
| Harbor | 私有镜像仓库的安装、使用、同步与备份 | [Harbor 镜像仓库]({{< ref "/k8s-apps/harbor" >}}) |
| 应用编排与基础组件 | Helm/Juju/MetalLB、OpenLDAP/GLAuth、cert-manager、NFS | [应用编排与基础组件]({{< ref "/k8s-apps/app-basics" >}}) |

---

## 附录：文档导航

本系列文档位于 `content/k8s-apps/` 目录下，主文档（本文）位于 `content/post/`：

| 文档 | 路径 | 内容 |
| --- | --- | --- |
| **总览（本文）** | [`post/k8s-apps-guide.md`]({{< ref "/post/k8s-apps-guide" >}}) | 整体导览 |
| 分区首页 | [`k8s-apps/_index.md`]({{< ref "/k8s-apps" >}}) | 系列总目录 |
| KubeBlocks | [`k8s-apps/kubeblocks.md`]({{< ref "/k8s-apps/kubeblocks" >}}) | 数据库控制平面 |
| Harbor | [`k8s-apps/harbor.md`]({{< ref "/k8s-apps/harbor" >}}) | 镜像仓库 |
| 应用编排与基础组件 | [`k8s-apps/app-basics.md`]({{< ref "/k8s-apps/app-basics" >}}) | 编排与基础组件 |

建议按「应用编排 → 镜像仓库 → 有状态应用 → 基础组件」的顺序阅读。
