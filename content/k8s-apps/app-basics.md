+++
title = "应用编排与基础组件"
date = 2026-12-03T13:00:00+08:00
draft = false
author = ""
keywords = ["helm", "juju", "metallb", "openldap", "glauth", "cert-manager", "nfs", "对象存储"]
summary = "Kubernetes 应用编排与基础组件：Helm/Juju 对比与安装、MetalLB、OpenLDAP/GLAuth、cert-manager、NFS 与对象存储对比。"
tags = ["helm", "juju", "metallb", "openldap", "cert-manager", "kubernetes"]
+++

# 应用编排与基础组件

本文覆盖 Kubernetes 应用部署所需的编排引擎与基础组件：Helm/Juju、MetalLB、OpenLDAP/GLAuth、cert-manager，以及存储方案选择。所有 IP、密码、地址均为占位符。

<!--more-->

---

## 一、应用编排引擎

### 1.1 Helm 与 Juju 对比

| 维度 | Helm | Juju |
| --- | --- | --- |
| 定位 | K8s 包管理器，聚焦集群内应用 | 通用应用编排引擎，跨 K8s/虚拟机/裸机/多云 |
| 抽象 | Release（应用安装包） | Model + Charm + 关系（跨应用集成） |
| Day-2 运维 | 薄弱（升级/故障恢复） | 强（升级、故障自愈、服务自动连接） |

**Helm** 是 K8s 事实标准包管理器（CNCF 毕业项目，采用率 75%–81%）；**Juju** 背靠 Canonical，解决 Day-2 运维难题。

### 1.2 安装 Helm

```bash
wget https://mirrors.huaweicloud.com/helm/v3.17.2/helm-v3.17.2-linux-amd64.tar.gz
tar -zxf helm-v3.17.2-linux-amd64.tar.gz -C /opt/kubernetes/bin
chmod +x /opt/kubernetes/bin/helm
helm --version
```

**Helm 常用命令**：

```bash
helm list -A                     # 查看所有 release
helm status <name> -n <ns>       # 状态与 NOTES
helm get values <name> -n <ns>   # 查看 values
helm get manifest <name> -n <ns> # 查看渲染出的资源
helm history <name> -n <ns>      # 历史版本
helm search repo <repo>/<chart> --versions
```

> Helm 没有 `stop` 子命令。临时停用：`kubectl scale deployment/statefulset -n <ns> --all --replicas=0`（保留 Release 和 PVC）；彻底删除：`helm uninstall`。

### 1.3 安装 Juju

```bash
wget https://launchpad.net/juju/+download/juju-4.0-beta5-linux-amd64.tar.xz
tar -zxf juju-4.0-beta5-linux-amd64.tar.xz -C /opt/kubernetes/bin
chmod +x /opt/kubernetes/bin/juju*

juju clouds                 # 查看可用云环境
juju add-k8s myk8s --client # 为现有 K8s 集群添加云

# Bootstrap 控制器到 K8s 集群
juju bootstrap myk8s juju \
  --agent-version=4.0.14 \
  --config workload-storage=<StorageClass> \
  --config bootstrap-timeout=3600 --keep-broken --debug --show-log
```

> Debian 12 无法用 PPA 安装（Juju PPA 是 Ubuntu 专属，bookworm 报 404），用二进制包安装。Bootstrap 卡住常见原因是镜像下载超时（jujud-operator）或 SMB/CIFS 存储不支持 Unix socket（需换支持完整 POSIX 语义的存储，如 local-path/hostpath/NFS 适当配置）。

**用户模型（User Model）**：类似 K8s 命名空间，每个模型可配置独立存储类、资源约束、网络空间。跨模型集成用 **CMR（Cross-Model Relation）**：

```bash
# 提供方模型
juju switch mymodel
juju offer postgresql:db
juju grant admin consume <offer-url>
# 消费方模型
juju switch myapp-model
juju consume <offer-url>
juju integrate wordpress postgresql
```

---

## 二、安装 MetalLB

为 LoadBalancer 类型 Service 提供外部 IP（裸机环境无云 LB）：

```bash
wget https://raw.githubusercontent.com/metallb/metallb/v0.13.12/config/manifests/metallb-native.yaml
kubectl apply -f metallb-native.yaml
```

配置 IP 地址池：

```yaml
apiVersion: metallb.io/v1beta1
kind: IPAddressPool
metadata: { name: global-pool, namespace: metallb-system }
spec:
  addresses:
    - <地址池网段>
---
apiVersion: metallb.io/v1beta1
kind: L2Advertisement
metadata: { name: global-l2, namespace: metallb-system }
spec:
  ipAddressPools: [global-pool]
```

验证：`kubectl get all -n metallb-system`（controller/speaker Running 即成功）。

---

## 三、安装和使用 OpenLDAP / GLAuth

### 3.1 方案选择

| 方案 | 状态 | 说明 |
| --- | --- | --- |
| openldap-platform | 可用 | 支持 GitOps 声明式管理，但依赖的 self-service-password 镜像已失效 |
| openldap-stack-ha | 不处理 | 同样依赖失效镜像 |
| GLAuth（glauth/glauth-plugins） | 推荐 | 轻量 LDAP，SQLite 后端，helm 安装简单 |
| Juju Operator（glauth-k8s） | 不兼容 | 依赖的 postgresql-k8s 与 Juju 4.0 不兼容 |

### 3.2 安装 GLAuth

```bash
helm repo add glauth https://nnstd.github.io/helm-glauth
helm pull glauth/glauth --version 0.3.17
# 镜像改 glauth/glauth-plugins:v2.5.4（默认 ghcr.io/nnstd/glauth:2.5 可能拉不到）
helm install my-glauth ./glauth -f my-glauth.yaml -n ldap --create-namespace
```

GLAuth 默认端口：3893（LDAP）、3894（LDAPS）、5555（监控/API）。测试：

```bash
ldapsearch -x -H ldap://<glauth地址>:3893 \
  -D "cn=serviceuser,ou=svcaccts,dc=glauth,dc=com" -w "<密码>" \
  -b "dc=glauth,dc=com"
```

> 坑：`backend.type: database` 时 `config.users` 列表被忽略（数据库为空），需用 SQLite 管理用户或改用 `backend.type: config`。GLAuth 无图形 Web UI，5555 端口是监控/API。

### 3.3 openldap-platform（GitOps 声明式 LDAP）

核心是「声明式 vs 命令式」：在 Git 仓库维护 users.yaml，合并 PR 后由 openldap-cli（或 ArgoCD/Flux）自动 Reconcile，使 LDAP 实际状态与 Git 一致，实现审计、回滚、环境一致。

---

## 四、安装 cert-manager

### 4.1 是什么

cert-manager 自动为应用签发、续期、管理 TLS 证书，支持 Let's Encrypt（ACME）、私有 CA（Vault/自建 PKI），并为 Admission Webhook 提供 TLS。

### 4.2 安装（生产推荐单独管理 CRD）

```bash
# 1. 先手动装 CRD（避免 helm uninstall 误删 CRD 导致证书资源级联删除）
kubectl apply -f https://github.com/cert-manager/cert-manager/releases/download/v1.21.2/cert-manager.crds.yaml

# 2. 添加仓库并安装
helm repo add jetstack https://charts.jetstack.io
helm repo update
helm install cert-manager jetstack/cert-manager --version v1.21.2 \
  --namespace cert-manager --create-namespace \
  -f cert-manager-production-values.yaml
```

生产 values 关键项：`replicaCount: 2`（核心组件 HA + PDB）、资源 requests/limits、`crds.enabled: false`（手动管 CRD）、securityContext 加固。

### 4.3 创建自签名 Issuer 并验证

```yaml
apiVersion: cert-manager.io/v1
kind: ClusterIssuer
metadata: { name: selfsigned-cluster-issuer }
spec: { selfSigned: {} }
---
apiVersion: cert-manager.io/v1
kind: Certificate
metadata: { name: test-cert, namespace: default }
spec:
  secretName: test-cert-tls
  issuerRef: { name: selfsigned-cluster-issuer, kind: ClusterIssuer }
  commonName: test.example.com
  dnsNames: [test.example.com]
```

```bash
kubectl get certificate test-cert -n default   # READY True
kubectl get secret test-cert-tls -n default    # 类型 kubernetes.io/tls
```

### 4.4 在 Ingress 使用

```yaml
metadata:
  annotations:
    cert-manager.io/cluster-issuer: selfsigned-cluster-issuer
```

证书域名必须与 Ingress `host` 完全一致。自签名证书浏览器不信任，需手动信任 CA 或用内部 PKI。

---

## 五、NFS 与对象存储对比

| 维度 | NFS（文件存储） | 对象存储（如 Ceph RGW） |
| --- | --- | --- |
| 协议 | 有状态 RPC，需挂载 | 无状态 HTTP RESTful API |
| 元数据 | 树状层级，操作繁多 | 扁平命名空间，单步查找 |
| 扩展模型 | 纵向 Scale-Up，单点瓶颈 | 横向 Scale-Out，近线性扩展 |
| 适用 | 需要 POSIX 语义的传统应用 | 海量非结构化数据、高并发 |

NFS 为「文件语义」付出性能代价（同步写、元数据瓶颈）；对象存储放弃目录层级换高并发与扩展性。对于制品、LFS 等海量高并发数据，对象存储更合适。

**GitLab 用 NFS 替代对象存储的方案**（中小规模，不依赖 Ceph RGW/OBC）：

```yaml
global:
  minio: { enabled: false }
  appConfig:
    object_store: { enabled: false }
gitlab:
  webservice:
    extraVolumes: |
      - name: gitlab-shared-nfs
        persistentVolumeClaim: { claimName: gitlab-shared-nfs-pvc }
    extraVolumeMounts: |
      - name: gitlab-shared-nfs
        mountPath: /var/opt/gitlab/gitlab-rails/shared/lfs-objects
        subPath: lfs-objects
      # ... artifacts / uploads / packages 同理
  sidekiq:
    # ... 与 webservice 挂载完全相同的路径
registry:
  storage: filesystem
  filesystem: { rootdirectory: /var/opt/gitlab/registry }
  persistence:
    enabled: true
    storageClass: "<NFS StorageClass>"
    accessMode: ReadWriteMany
    size: 50Gi
```

> 要点：Rails 与 Sidekiq 必须挂载相同 NFS subPath（否则上传与后台处理分裂）；NFS 需支持 advisory file locking（NFSv4）；性能上 NFS 在高并发 Artifacts 场景明显弱于 S3，建议仅中小规模。

---

回到 [Kubernetes 应用程序系列]({{< ref "/k8s-apps" >}}) 查看完整导航。
