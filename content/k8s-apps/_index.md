+++
title = "Kubernetes 应用程序系列"
date = 2026-12-03T13:00:00+08:00
draft = false
author = ""
keywords = ["kubernetes", "k8s", "应用", "kubeblocks", "harbor", "helm", "juju", "openldap", "cert-manager"]
summary = "Kubernetes 应用程序部署系列：KubeBlocks 数据库控制平面、Harbor 镜像仓库、应用编排与基础组件（Helm/Juju/MetalLB/OpenLDAP/cert-manager）。"
tags = ["kubernetes", "k8s", "应用", "kubeblocks", "harbor"]
+++

# Kubernetes 应用程序系列

本系列围绕在 Kubernetes 上部署各类应用程序，涵盖数据库控制平面、镜像仓库与应用编排基础组件。整体介绍与各模块入口见 [总览与主文档]({{< ref "/post/k8s-apps-guide" >}})。

各模块：

- [KubeBlocks 数据库控制平面]({{< ref "kubeblocks" >}}) —— 安装与部署 Redis/Valkey/PostgreSQL/Elasticsearch 等有状态应用。
- [Harbor 镜像仓库]({{< ref "harbor" >}}) —— 安装、使用、镜像同步与备份迁移。
- [应用编排与基础组件]({{< ref "app-basics" >}}) —— Helm/Juju/MetalLB、OpenLDAP/GLAuth、cert-manager、NFS 存储方案。
