+++
title = "KubeBlocks 数据库控制平面"
date = 2026-12-03T13:00:00+08:00
draft = false
author = ""
keywords = ["kubeblocks", "数据库", "redis", "valkey", "postgresql", "patroni", "elasticsearch", "operator"]
summary = "KubeBlocks 数据库控制平面：架构与支持矩阵、安装部署，以及用其部署 Redis Sentinel、Valkey、PostgreSQL/Patroni+PgBouncer、Elasticsearch、etcd。"
tags = ["kubeblocks", "数据库", "redis", "valkey", "postgresql", "kubernetes"]
+++

# KubeBlocks 数据库控制平面

KubeBlocks 是统一的数据基础设施控制平面，管理在 Kubernetes 上运行的各种**有状态工作负载**。本文介绍其架构、安装，以及用它部署 Redis/Valkey/PostgreSQL/Elasticsearch 等应用。

<!--more-->

---

## 一、概述

### 1.1 定位与支持范围

KubeBlocks 不只管理数据库，而是管理有状态工作负载的统一控制平面：

| 类别 | 支持的引擎 |
| --- | --- |
| 关系型数据库 | MySQL、PostgreSQL（及 MariaDB、ApeCloud MySQL、OrioleDB 等变体） |
| NoSQL | Redis、MongoDB、etcd、ZooKeeper |
| 消息队列 | Kafka、RabbitMQ、Pulsar、RocketMQ |
| 向量数据库 | Milvus、Qdrant、Weaviate |
| 搜索分析 | Elasticsearch、OpenSearch、ClickHouse、StarRocks |
| 对象存储 | MinIO |
| 时序/图/分布式 SQL | TDengine、Nebula、TiDB、OceanBase-CE、PolarDB-X |

核心定位是解决**有状态工作负载**（持久化数据、稳定网络标识、主从复制/共识拓扑）的管理难题；无状态应用用原生 Deployment 即可，不需 KubeBlocks。

### 1.2 多集群管理（控制面/数据面）

KubeBlocks 支持跨多 K8s 集群管理，通过控制面与数据面分离：

- **控制面**：一个独立 K8s 集群，运行 KubeBlocks Operator，存储所有核心对象。
- **数据面**：运行实际数据库工作负载（Pod/PVC/Service）的集群，不运行 Operator。

安装时用 `--set multiCluster.kubeConfig` / `--set multiCluster.contexts` 指定数据面 kubeconfig 与 contexts。

### 1.3 Redis 高可用方案对比

| 方案 | 类型 | 特点 |
| --- | --- | --- |
| Spotahome Redis Operator | Operator | 社区最成熟，Sentinel 高可用，生产验证充分 |
| buildio/redis-operator | Operator | 支持 Sentinel-Free，降低 Pod 开销 |
| KubeBlocks Redis Operator | Operator | 企业级，支持大规模集群（快手 10000+ 集群），RTO 10–30s |
| DandyDeveloper/redis-ha | Helm Chart | Sidecar 模式，部署简单 |
| Bitnami Redis Chart | Helm Chart | 功能全面，配置灵活 |

若建设内部 DBaaS 平台（多引擎、多租户、统一 API/CRD、备份恢复、监控、配额），选 KubeBlocks 这类平台级方案。

---

## 二、安装部署

### 2.1 安装 kbcli

```bash
curl -fsSL https://kubeblocks.io/installer/install_cli.sh | bash
kbcli version                 # 验证
```

> kbcli 版本需与集群中 KubeBlocks 版本一致。

### 2.2 安装 KubeBlocks

三种方式：手动下载 Release 清单、Helm、kbcli。以手动安装为例：

```bash
# 下载 CRD 与部署清单（v1.0.3-beta.17 为例，可走代理加速）
BASE_URL="https://ghproxy.net/https://github.com/apecloud/kubeblocks/releases/download/v1.0.3-beta.17"
curl -o ./kubeblocks/kubeblocks_crds.yaml $BASE_URL/kubeblocks_crds.yaml
curl -o ./kubeblocks/kubeblocks.yaml $BASE_URL/kubeblocks.yaml
curl -o ./kubeblocks/snapshot.storage.k8s.io.yaml $BASE_URL/snapshot.storage.k8s.io.yaml

# 1. 先装快照 CRD（备份依赖）
kubectl create -f ./kubeblocks/snapshot.storage.k8s.io.yaml
# 2. 装核心 CRD
kubectl apply -f ./kubeblocks/kubeblocks_crds.yaml
# 3. 部署控制面
kubectl create namespace kb-system
kubectl apply -f ./kubeblocks/kubeblocks.yaml

# 安装 Snapshot Controller（备份恢复依赖）
helm repo add piraeus-charts https://piraeus.io/helm-charts/
helm install snapshot-controller piraeus-charts/snapshot-controller -n kb-system --create-namespace
```

> CRD 是「资源字典」，没有它 K8s 不认识 `kind: Cluster` 等资源。注意 `kubectl apply` 某些 CRD 会报 `invalid object to validate`，改用 `kubectl create` 或 `--server-side=true`。

### 2.3 验证与镜像准备

```bash
kubectl -n kb-system get pods     # kubeblocks-*、kubeblocks-dataprotection-* 应为 Running
kbcli kubeblocks status
```

> 常见问题：控制面装好后，Addon 安装 Pod（`install-*-addon-*`）可能 `ImagePullBackOff`，原因是默认镜像在海外源。需提前把 Addon 镜像同步到私有仓库，或改镜像地址为国内源。KubeBlocks 与 Addon 大版本必须一致。

---

## 三、部署 Redis Sentinel 集群

### 3.1 部署要点

- redis 组件 2 副本（1 主 1 从），redis-sentinel 组件 3 副本（法定人数投票实现自动故障转移）。
- 生产建议：配置 podAntiAffinity 反亲和、PVC 持久化（回收策略 Retain）、`maxmemory` 设为内存 70%–80%、接 Prometheus、定期备份。

### 3.2 Cluster 资源

```yaml
apiVersion: apps.kubeblocks.io/v1
kind: Cluster
metadata:
  name: redis-cluster
  namespace: redis-shared
spec:
  terminationPolicy: DoNotTerminate   # 生产防误删
  clusterDef: redis
  topology: replication
  componentSpecs:
    - name: redis
      serviceVersion: "7.2.4"
      replicas: 2
      schedulingPolicy:
        affinity:
          podAntiAffinity:
            preferredDuringSchedulingIgnoredDuringExecution:
              - weight: 100
                podAffinityTerm:
                  labelSelector:
                    matchLabels:
                      apps.kubeblocks.io/component-name: "redis"
                  topologyKey: kubernetes.io/hostname
      resources:
        limits: { cpu: '1', memory: 1Gi }
        requests: { cpu: '0.5', memory: 512Mi }
      volumeClaimTemplates:
        - name: data
          spec:
            storageClassName: "<StorageClass>"
            accessModes: ["ReadWriteOnce"]
            resources: { requests: { storage: 10Gi } }
    - name: redis-sentinel
      serviceVersion: "7.2.4"
      replicas: 3
      resources:
        limits: { cpu: '0.5', memory: 256Mi }
        requests: { cpu: '0.25', memory: 128Mi }
```

### 3.3 终止策略

| 策略 | 删除负载 | 删除 PVC | 删除备份 | 适用 |
| --- | --- | --- | --- | --- |
| DoNotTerminate | ❌ | ❌ | ❌ | 生产防误删 |
| Delete | ✅ | ✅ | ❌ | 开发/测试 |
| WipeOut | ✅ | ✅ | ✅ | 非生产彻底销毁 |

### 3.4 验证与 ACL

```bash
kbcli cluster list -n redis-shared
# 获取 Sentinel 主节点名（KubeBlocks 自动生成带集群名的主节点名，避免多集群冲突）
REDIS_PWD=$(kubectl get secret redis-cluster-redis-sentinel-account-default -n redis-shared -o jsonpath='{.data.password}' | base64 -d)
kubectl exec -it -n redis-shared redis-cluster-redis-sentinel-0 -- redis-cli -p 26379 -a $REDIS_PWD --no-auth-warning SENTINEL MASTERS

# 为多应用共享创建独立 ACL 用户（隔离 key 前缀 + 禁用危险命令）
kubectl exec -it redis-cluster-redis-0 -n redis-shared -- redis-cli
ACL SETUSER gitlab-user on ><密码> ~gitlab:* +@all -@dangerous
ACL SETUSER harbor-user on ><密码> ~harbor:* +@all -@dangerous
```

---

## 四、部署 Valkey 集群

Valkey 是 Redis 的开源分支，完全兼容 Redis 7.2 协议，KubeBlocks 提供 Valkey Addon。

```bash
# 安装 Addon
kbcli addon install valkey --version 1.0.3
kubectl get addons.extensions.kubeblocks.io valkey    # STATUS 应为 Enabled

# 创建 1 主 2 从高可用集群
kbcli cluster create valkey my-valkey \
  --replicas 3 --cpu 1 --memory 2 --storage 8 \
  --storage-class-name <StorageClass> --namespace default --edit
```

> 坑：创建后需在 `--edit` 或 YAML 中修正组件版本——`valkey-sentinel` 组件删除 `serviceVersion`，`valkey` 组件 `serviceVersion` 改为 componentdefinitions 中实际版本（如 9.1.0）。

**单节点 Valkey**（供不完整支持 Valkey 集群的应用，如 Dify）：

```bash
kbcli cluster create valkey my-valkey-single \
  --mode standalone --replicas 1 --cpu 0.5 --memory 2 --storage 8 \
  --storage-class-name <StorageClass> --version 9.1.0 --namespace default
```

连接信息：

```bash
kubectl get secrets -n default my-valkey-valkey-account-default -o jsonpath='{.data.password}' | base64 -d
# Sentinel 主节点组名（GitLab global.redis.host 要填的）
kubectl exec -it my-valkey-valkey-sentinel-0 -n default -- \
  sh -c 'grep monitor /data/sentinel/redis-sentinel.conf'
```

---

## 五、部署 PostgreSQL/Patroni 集群

### 5.1 创建高可用集群

KubeBlocks PostgreSQL Addon 使用 Spilo 镜像（内置 Patroni）自动处理领导者选举、流复制和故障转移，并默认集成 PgBouncer 连接池。

```bash
# v1.0+ 用 componentversions 查版本（不再是 clusterversions）
kubectl get componentversions postgresql

kbcli cluster create postgresql pg-cluster \
  --replicas 3 --cpu 1 --memory 2 --storage 32 \
  --storage-class-name <StorageClass> --version 18.4.0 --namespace default
```

> v1.0 起 `componentDef` 与 `serviceVersion` 职责分离：`componentDef` 不带版本号，版本写在 `serviceVersion`。

### 5.2 PgBouncer 连接池

KubeBlocks 默认声明 PgBouncer 组件，但 Addon 可能未含 sidecar 定义，导致「组件已声明但未部署」（`replicas: 0`、Service 存在但无后端 Pod）。解决：将 pgbouncer 组件改为**独立部署**：

```bash
kubectl patch cluster pg-cluster -n default --type merge -p '
{"spec":{"componentSpecs":[{"name":"pgbouncer","replicas":1}]}}'
kubectl get pods -n default | grep pgbouncer
```

验证：`kbcli cluster describe pg-cluster` 的 Endpoints 同时出现 5432（直连主库）和 6432（PgBouncer）。连接后 `\c pgbouncer` + `show help;` 能输出控制台帮助即生效。

> `pool_mode` 必须是 `transaction`（Dify 等依赖预编译语句的组件适配 PgBouncer 事务池模式）。

### 5.3 用户、数据库与连接

```bash
# 获取连接凭据
kubectl get secrets -n default pg-cluster-conn-credential -o jsonpath='{.data.username}' | base64 -d
kubectl get secrets -n default pg-cluster-conn-credential -o jsonpath='{.data.password}' | base64 -d

# 创建应用用户并授权
kbcli cluster create-account pg-cluster --name app_user --password '<密码>'
kbcli cluster grant-role pg-cluster --name app_user --role ReadWrite

# 连接：直连 5432 / PgBouncer 6432
PGPASSWORD=<密码> psql -h127.0.0.1 -p 6432 -U postgres postgres
```

**暴露到集群外**：

```bash
kbcli cluster expose pg-cluster --components pgbouncer --enable=true --type=internet --sub-type=LoadBalancer
```

### 5.4 Patroni 故障转移验证

```bash
kubectl get pod -l app.kubernetes.io/instance=pg-cluster -L kubeblocks.io/role
# 模拟主节点故障后，观察一个 replica 提升为 primary
```

---

## 六、部署 Elasticsearch / etcd

### 6.1 Elasticsearch

```bash
kbcli addon install elasticsearch --version 1.0.5
```

多节点（角色分离：data/ingest/transform 与 master）：

```yaml
apiVersion: apps.kubeblocks.io/v1
kind: Cluster
metadata: { name: es-cluster, namespace: default }
spec:
  terminationPolicy: Delete
  componentSpecs:
    - name: dit
      componentDef: elasticsearch-8
      serviceVersion: "8.8.2"
      configs:
        - name: es-cm
          variables: { roles: data,ingest,transform }
      replicas: 3
      resources:
        limits: { cpu: "200m", memory: "2Gi" }
        requests: { cpu: "200m", memory: "2Gi" }
      volumeClaimTemplates:
        - name: elasticsearch-data
          spec:
            accessModes: ["ReadWriteOnce"]
            storageClassName: "<StorageClass>"
            resources: { requests: { storage: 20Gi } }
    - name: master
      componentDef: elasticsearch-8
      serviceVersion: "8.8.2"
      configs:
        - name: es-cm
          variables: { roles: master }
      replicas: 3
      resources:
        limits: { cpu: "200m", memory: "2Gi" }
        requests: { cpu: "200m", memory: "2Gi" }
      volumeClaimTemplates:
        - name: elasticsearch-data
          spec:
            accessModes: ["ReadWriteOnce"]
            storageClassName: "<StorageClass>"
            resources: { requests: { storage: 20Gi } }
```

集群内访问数据节点：`http://es-cluster-dit-http.default.svc.cluster.local:9200`（客户端请求发到 dit 数据节点，不要打 master）。

### 6.2 etcd

```bash
kbcli cluster create etcd etcd-cluster \
  --version 3.6.1 --replicas 3 --cpu 0.5 --memory 4 --storage 10 \
  --storage-class-name <StorageClass> --pod-anti-affinity Required \
  --tenancy SharedNode --termination-policy DoNotTerminate \
  --tls-enable false --disable-exporter=false --namespace default
```

> etcd 对磁盘 fsync 延迟极敏感，生产建议 SSD 的 local-pv（而非 RBD）；`--pod-anti-affinity Required` 强制 3 副本分散到不同节点是 HA 关键；生产建议 `--memory 4`。

---

回到 [Kubernetes 应用程序系列]({{< ref "/k8s-apps" >}}) 查看完整导航。
