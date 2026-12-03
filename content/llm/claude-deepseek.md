+++
title = "Claude Code 与 DeepSeek 集成"
date = 2026-12-03T12:00:00+08:00
draft = false
author = ""
keywords = ["claude code", "deepseek", "ccs", "cc-switch", "路由", "sidecar"]
summary = "用 CCS（Claude Code Switch）或 cc-switch 让 Claude Code 走 DeepSeek 后端：供应商配置、路由规则、容器安装、Sidecar 部署与排错。"
tags = ["claude", "claude-code", "deepseek", "ccs", "cc-switch"]
+++

# Claude Code 与 DeepSeek 集成

本文介绍如何让 Claude Code 通过 DeepSeek 后端运行，主要两种方式：CCS（Claude Code Switch）代理，以及 cc-switch 直接配置。所有 IP、域名、令牌均为占位符。

<!--more-->

---

## 一、使用 CCS 配置提供商

### 1.1 初始化与登录

安装好 CCS 环境后：

```bash
docker exec -it myccs ccs config auth setup   # 初始化，创建 Dashboard 登录账户
```

- Dashboard 地址：`http://127.0.0.1:13000`（未登录只有只读权限）。

### 1.2 添加供应商

Dashboard → Profiles → API Profiles → NEW，从「FEATURED PROVIDERS」或「MORE PRESETS」选择供应商并填入信息。

```bash
docker exec -it myccs ccs api list      # 查看已创建的 profile
docker exec -it myccs ccs persist deepseek   # 激活指定的提供商配置
```

### 1.3 添加路由规则

没有路由规则，CCS 的 CLIProxy 不知道把 claude 容器的请求转发给哪个 API 配置。两种方式任选其一：

**方式一：用 ccs 命令添加**

```bash
ccs cliproxy route add --profile deepseek --alias haiku  --target deepseek-v4-flash
ccs cliproxy route add --profile deepseek --alias sonnet --target deepseek-v4-pro
ccs cliproxy route add --profile deepseek --alias opus   --target deepseek-v4-pro
# 若 route 不是 cliproxy 子命令，改试：ccs proxy route add ...
```

**方式二：直接编辑 `~/.ccs/config.yaml` 的 `proxy.routing` 部分**

```yaml
proxy:
  profile_ports: {}
  routing:
    longContextThreshold: 60000
    rules:
      - alias: haiku
        profile: deepseek
        model: deepseek-v4-flash
      - alias: sonnet
        profile: deepseek
        model: deepseek-v4-pro
      - alias: opus
        profile: deepseek
        model: deepseek-v4-pro
```

### 1.4 验证与重启

```bash
ccs doctor               # 验证配置语法
docker restart myccs     # 重启容器生效
ccs tokens list          # 查看 api_key 实际值
```

### 1.5 测试环境

```bash
# 容器内直接访问 DeepSeek 后端
curl -X POST http://localhost:8317/v1/messages \
  -H "Authorization: Bearer <你的 DeepSeek API Key>" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-pro","messages":[{"role":"user","content":"Hi"}]}'

# 容器内访问 CCS 服务（模型名用路由别名）
curl -X POST http://localhost:8317/v1/messages \
  -H "Authorization: Bearer <你的 DeepSeek API Key>" \
  -H "Content-Type: application/json" \
  -d '{"model":"sonnet","messages":[{"role":"user","content":"Hi"}]}'

# 宿主机测试（用 cliproxy.auth.api_key）
curl -X POST http://localhost:18317/v1/messages \
  -H "Authorization: Bearer <cliproxy.auth.api_key>" \
  -H "Content-Type: application/json" \
  -d '{"model":"sonnet","messages":[{"role":"user","content":"Hi"}]}'
```

返回 DeepSeek 响应说明路由成功。Claude 容器中的 `ANTHROPIC_AUTH_TOKEN` 需与 `cliproxy.auth.api_key` 一致。

---

## 二、CCS 与 Claude 的集成安装

```bash
curl -fsSL https://ccs.kaitran.ca/docker-compose.yaml -o docker-compose.yaml
# 修改添加 claude 容器，与 ccs 共用同一网络

sudo mkdir /var/lib/pve/local-btrfs/logs
sudo chmod 777 /var/lib/pve/local-btrfs/logs
mkdir -p <工作目录>

docker-compose -f claude-env.yaml up -d
docker exec -it myccs ccs config auth setup   # ccs 初始化
docker exec -it myclaude claude               # 启动 claude 命令行
```

### 问题处理

**（1）Claude 报 Unable to connect to API (ConnectionRefused)**

```bash
docker exec myccs wget -O- http://127.0.0.1:8317     # 从 ccs 容器内部访问
docker exec myclaude wget -O- http://ccs:8317        # 从上游容器访问
docker exec myclaude nslookup ccs                    # 测试 DNS
docker exec myccs netstat -tulpn | grep 8317         # 端口是否正常
```

**（2）8317 端口服务异常（cli-proxy-api ENOENT）**

常见原因：`spawn /root/.ccs/cliproxy/bin/original/cli-proxy-api ENOENT`，即执行文件静态链接库缺失（如 `libresolv.so.2`）。

```bash
cat /etc/supervisord.conf                    # 查看日志路径
docker exec myccs cat /etc/os-release        # 查看发行版
# 按发行版安装缺失的链接库：
#   Alpine:      docker exec myccs apk add libc6-compat
#   Debian/Ubuntu: docker exec myccs apt install -y libc6
#   CentOS/RHEL:  docker exec myccs yum install -y glibc
docker exec myccs supervisorctl reread
docker exec myccs supervisorctl update
docker exec myccs supervisorctl restart cliproxy
```

---

## 三、传统安装配置 Claude Code（cc-switch）

### 3.1 拉取镜像并首次配置

```bash
docker pull nezhar/claude-container:1.6.12

docker run -it \
  --name my-claude \
  -v <工作目录>:/workspace \
  -v ~/.claude:/root/.claude \
  --entrypoint /bin/sh \
  nezhar/claude-container:1.6.12 \
  -c "npm install -g farion1231/cc-switch && bash"
```

### 3.2 进入容器配置 cc-switch

```bash
echo '{}' > ~/.claude/settings.json
mkdir ~/.claude/profiles
# 执行 cc-switch：Create your first profile → name: deepseek → Full → 选择所有路径
mkdir ~/.claude/profiles/deepseek
vi ~/.claude/profiles/deepseek/settings.json
```

deepseek 配置（完整聊天功能）：

```json
{
  "env": {
    "ANTHROPIC_BASE_URL": "https://api.deepseek.com/anthropic",
    "ANTHROPIC_AUTH_TOKEN": "<你的 DeepSeek API Key>",
    "ANTHROPIC_MODEL": "deepseek-v4-pro[1m]",
    "ANTHROPIC_DEFAULT_OPUS_MODEL": "deepseek-v4-pro[1m]",
    "ANTHROPIC_DEFAULT_SONNET_MODEL": "deepseek-v4-pro[1m]",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL": "deepseek-v4-flash",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"
  }
}
```

只做基本聊天的简化版：把上述各模型统一改为 `deepseek-chat`。

### 3.3 启动测试

```bash
claude      # 能正常进入命令行即成功
```

### 3.4 重新安装镜像

```bash
docker rm my-claude
docker run -it --name my-claude \
  -v <工作目录>:/workspace -v ~/.claude:/root/.claude \
  --entrypoint /bin/sh nezhar/claude-container:1.6.12 \
  -c "npm install -g @aravhawk/cc-switch && claude"
docker start -ai my-claude
```

---

## 四、作为 Sidecar 部署到 K8s

把 Claude Code 作为边车容器与主应用跑在同一 Pod 里：

- **共享网络**：同一 Pod 内容器共享网络命名空间，通过 `localhost` 互访。
- **原生 Sidecar**：K8s v1.29 起可在 `initContainers` 里定义 Sidecar 并设 `restartPolicy: Always`。
- **API Key 管理**：务必用 Secret 注入 `ANTHROPIC_API_KEY`，不要写进 YAML。

```yaml
apiVersion: v1
kind: Pod
metadata:
  name: my-app-with-claude
spec:
  containers:
    - name: main-app
      image: your-app:latest
    - name: claude-code
      image: nezhar/claude-container:1.6.12
      env:
        - name: ANTHROPIC_API_KEY
          valueFrom:
            secretKeyRef:
              name: claude-api-key
              key: api-key
  # 原生 Sidecar（推荐）
  initContainers:
    - name: claude-code-sidecar
      image: nezhar/claude-container:1.6.12
      restartPolicy: Always
      env: []
```

> **认证提醒**：如果环境中同时存在 `ANTHROPIC_API_KEY` 和订阅登录状态，Claude Code 会优先使用 API Key 按量付费。想用订阅就不要设置该环境变量。

---

回到 [LLM 应用开发]({{< ref "/llm" >}}) 查看完整导航。
