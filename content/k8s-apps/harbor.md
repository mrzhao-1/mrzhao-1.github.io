+++
title = "Harbor 镜像仓库"
date = 2026-12-03T13:00:00+08:00
draft = false
author = ""
keywords = ["harbor", "镜像仓库", "registry", "containerd", "k8s-image-swapper", "备份"]
summary = "Harbor 私有镜像仓库：Helm 安装、docker/containerd 使用、自动仓库创建与镜像重写、外部中间件配置、备份迁移与高可用。"
tags = ["harbor", "registry", "镜像仓库", "kubernetes"]
+++

# Harbor 镜像仓库

Harbor 是开源的容器镜像仓库，本文介绍其在 Kubernetes 上的安装、客户端使用、自动镜像重写、外部中间件与备份迁移。所有密码、地址均为占位符。

<!--more-->

---

## 一、安装 Harbor

### 1.1 准备

```bash
helm repo add harbor https://helm.goharbor.io
helm repo update
helm pull harbor/harbor --version 1.19.2
```

离线环境需提前把 Harbor 各组件镜像（harbor-core、registry、portal、database、redis、trivy 等）导出/导入到节点并推送到私有仓库。

### 1.2 关键配置项

```yaml
# 暴露方式
expose:
  type: nodePort            # ingress / nodePort / loadBalancer / clusterIP
  nodePort:
    ports:
      http: { nodePort: 31110 }
  tls:
    enabled: false          # 生产建议启用，certSource: auto / secret
externalURL: http://<节点IP>:31110

# 持久化（推荐全局指定 storageClass）
persistence:
  enabled: true
  storageClass: "<StorageClass>"
  resourcePolicy: "keep"    # 卸载时不删 PVC
```

各组件推荐容量：Registry 80GB（最大）、Trivy 8GB、Database 8GB、Redis 5GB、Jobservice 8GB。

> 管理员默认账号 `admin`，安装时必须把默认密码改成强密码。

### 1.3 安装与验证

```bash
kubectl create namespace harbor
helm install my-harbor ./harbor -f my-harbor.yaml -n harbor --create-namespace
helm status my-harbor -n harbor
kubectl get pods -n harbor
```

### 1.4 常见问题

- **数据库目录权限**：`data directory has wrong ownership` → 容器内 postgres UID 通常 999，需把 PVC 数据目录 `chown -R 999:999`。
- **registry 写入权限**：`permission denied` 创建目录 → 存储后端权限问题（NFS root_squash、RBD owner、hostPath 需 chown 10000）。
- **Redis 连接失败**：`lookup my-harbor-redis ... connection refused` → 检查 CoreDNS，必要时重启 coredns。

---

## 二、使用 Harbor 仓库

### 2.1 Docker 客户端

```bash
# 配置 insecure-registries（HTTP 或自签名）
sudo tee /etc/docker/daemon.json <<'EOF'
{ "insecure-registries": ["<registry-host>"] }
EOF
sudo systemctl restart docker

docker login <registry-host>
docker tag my-app:1.0 <registry-host>/my-project/my-app:1.0
docker push <registry-host>/my-project/my-app:1.0
docker pull <registry-host>/my-project/my-app:1.0
```

> Harbor 的项目（Project）是权限与隔离基本单元，镜像必须归属已存在项目，推送时不会自动建项目。

### 2.2 containerd 客户端（新版 certs.d 目录）

新版 containerd（已配置 `config_path = '/opt/containerd/certs.d'`）推荐按仓库建独立 `hosts.toml`：

```bash
sudo mkdir -p /opt/containerd/certs.d/<registry-host>
sudo tee /opt/containerd/certs.d/<registry-host>/hosts.toml <<'EOF'
server = "http://<registry-host>"

[host."http://<registry-host>"]
  capabilities = ["pull", "resolve", "push"]
  skip_verify = true
  [host."http://<registry-host>".auth]
    username = "<用户名>"
    password = "<密码>"
EOF
sudo systemctl restart containerd
sudo crictl pull --creds <用户名>:<密码> <registry-host>/mirror/<镜像>
```

> 目录名必须与仓库地址完全一致（含端口）。启用 HTTPS 后改 `server = "https://..."` 并配置 CA（`ca = [...]`）。

### 2.3 ctr 推送镜像

```bash
# ctr 需指定 k8s.io 命名空间
sudo ctr -n k8s.io images tag <源镜像> <registry-host>/<项目>/<镜像>:<tag>
sudo ctr -n k8s.io images push --plain-http --user <用户名>:<密码> <registry-host>/<项目>/<镜像>:<tag>
```

**多架构镜像推送失败**（`content digest ... not found`）：`ctr pull` 默认只拉当前架构，推送多架构索引会缺其他架构内容。解决：拉取时加 `--all-platforms`，或按单平台 `--platform linux/amd64` 拉取推送。

---

## 三、自动仓库创建与镜像重写

### 3.1 方案对比

| 工具 | 地址重写 | 镜像缓存/同步 | 说明 |
| --- | --- | --- | --- |
| mutating-registry-webhook | ✅ | ❌ | 轻量纯重写，需配 Harbor 代理缓存 |
| k8s-image-swapper | ✅ | ✅（限 ECR/GCR） | 目标仓库 generic 类型不受支持 |
| harbor-container-webhook | ✅ | ✅（配 Harbor 代理缓存） | 专用 |

> 坑：k8s-image-swapper 官方仅支持 AWS ECR / GCP Artifact Registry，`type: generic` 会报 `unknown target registry string: 'generic'`，无法直接对接 Harbor。改用 mutating-registry-webhook 或 Harbor 代理缓存。

### 3.2 mutating-registry-webhook

部署依赖 cert-manager（自动签发 Webhook TLS）。核心是 `RegistryRewriteRule` CRD 定义正则重写规则：

```yaml
apiVersion: dev.flemzord.fr/v1alpha1
kind: RegistryRewriteRule
metadata: { name: rewrite-to-harbor }
spec:
  rules:
    - match: '^<registry-host>/.*'
      replace: '$0'                      # 已是 Harbor 地址，原样返回
    - match: '^([^/]+):(.+)$'
      replace: '<registry-host>/mirror/$1:$2'          # nginx:alpine
    - match: '^([^/]+)/([^/]+):(.+)$'
      replace: '<registry-host>/mirror/$1/$2:$3'       # library/nginx:alpine
    - match: '^([^/]+)/([^/]+)/([^/]+):(.+)$'
      replace: '<registry-host>/mirror/$1/$2/$3:$4'    # docker.io/library/nginx:alpine
```

验证：

```bash
kubectl run test-rewrite --image=nginx:alpine --restart=Never
kubectl get pod test-rewrite -o=jsonpath='{.spec.containers[0].image}'   # 应为 Harbor 地址
kubectl run test-dryrun --image=nginx:alpine --restart=Never --dry-run=server -o yaml | grep image:
```

> 规则顺序：第一条匹配即生效，更具体的规则放前面；match 自动加 `^` `$` 锚点。Webhook 只改地址不缓存镜像，镜像需通过 Harbor 代理缓存提前存在。

---

## 四、配置外部中间件

### 4.1 外部 PostgreSQL

Harbor 内置数据库可迁移到外部 PostgreSQL（如 Zalando Operator / KubeBlocks 集群）：

```bash
# 1. 备份内置数据库
kubectl exec -n harbor my-harbor-database-0 -- pg_dump -U postgres -d registry --format=plain --file=/tmp/harbor_backup.sql
kubectl cp harbor/my-harbor-database-0:/tmp/harbor_backup.sql ./harbor_backup.sql

# 2. 外部库创建用户与数据库
CREATE USER harbor WITH PASSWORD '<密码>';
CREATE DATABASE registry OWNER harbor;
GRANT ALL ON SCHEMA public TO harbor;
ALTER SCHEMA public OWNER TO harbor;

# 3. 创建 Secret
kubectl create secret generic harbor-db-secret --from-literal=password='<密码>' -n harbor
```

```yaml
database:
  type: external
  external:
    host: "<外部pg地址>"
    port: "6432"
    username: "harbor"
    existingSecret: "harbor-db-secret"
    coreDatabase: "registry"
    sslmode: "disable"
```

### 4.2 外部 Redis（Sentinel）

Harbor 从 v2.15.2 原生支持 Valkey/Redis Sentinel。参考 [KubeBlocks]({{< ref "kubeblocks" >}}) 部署的 Sentinel 集群：

```yaml
redis:
  type: external
  external:
    addr: "<sentinel-0>:26379,<sentinel-1>:26379,<sentinel-2>:26379"
    sentinelMasterSet: "<主节点组名>"
    password: "<密码>"
    coreDatabaseIndex: "0"
    jobserviceDatabaseIndex: "1"
    registryDatabaseIndex: "2"
    trivyAdapterIndex: "5"
```

> Redis 6.0 之前无 ACL 用户名机制，Harbor 默认只用 default 用户 + 密码；若用了自定义 ACL 账号，需额外配置 username。

---

## 五、备份、迁移与高可用

### 5.1 备份三大核心组件

1. **镜像数据（Registry）**：`tar -czf` 打包 `/data/registry`，或用 `skopeo sync` 按仓库选择性导出为 OCI 布局。
2. **元数据库（PostgreSQL）**：`pg_dump -U postgres -d registry > harbor.sql`（逻辑导出，跨版本恢复）。
3. **配置与证书**：打包 `harbor.yml` 与 `/data/cert/`。

> Redis 仅作缓存，无需备份。备份前把 Harbor 设为只读（管理 → 配置 → 系统设置 → 仓库只读）保证一致性。

### 5.2 使用 Velero

```bash
# 排除 Redis 数据
kubectl -n harbor label pod/harbor-redis-0 velero.io/exclude-from-backup=true
kubectl -n harbor label pvc/data-harbor-redis-0 velero.io/exclude-from-backup=true

# 备份与恢复
velero backup create harbor-backup --include-namespaces harbor --snapshot-volumes --wait
velero restore create --from-backup harbor-backup
```

> Velero 是崩溃一致性备份（非应用一致性），生产仍建议单独对 PostgreSQL 做 pg_dump 逻辑备份。

### 5.3 高可用与对象存储

- **高可用**：无状态组件（portal/core/jobservice/registry）多副本，外置高可用 PostgreSQL 和 Redis，镜像存 RWX 共享存储或对象存储。
- **S3 后端**：`persistence.imageChartStorage.type: s3`，用 existingSecret 引用凭证。注意 Harbor 依赖的 distribution 2.x 不完全支持 S3 Virtual Hosted Style。

### 5.4 空间压缩

Harbor 节省空间三步：层去重（共享基础层，实测可省 75%）、保留策略（自动清理旧 tag）、垃圾回收 GC（删除 tag 后必须跑 GC 才释放物理空间，每周可回收约 40%）。

---

回到 [Kubernetes 应用程序系列]({{< ref "/k8s-apps" >}}) 查看完整导航。
