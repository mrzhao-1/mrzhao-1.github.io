+++
title = "本地大模型推理部署"
date = 2026-12-03T12:00:00+08:00
draft = false
author = ""
keywords = ["llm", "vllm", "llama.cpp", "gpu", "nvidia", "gpu operator", "qwen", "量化"]
summary = "本地大模型推理：GPU 硬件与模型选型、vLLM 与 llama.cpp 对比、NVIDIA GPU Operator 部署、llama.cpp 在 K8s 上部署与调优。"
tags = ["llm", "vllm", "llama.cpp", "gpu", "kubernetes"]
+++

# 本地大模型推理部署

本文整理在 24GB 显存单卡（如 RTX PRO 4000）上本地部署大模型的完整方案：硬件与模型选型、推理引擎、GPU Operator 环境准备、llama.cpp 部署与调优。

<!--more-->

---

## 一、硬件与显存

以 NVIDIA RTX PRO 4000 Blackwell（24GB GDDR7）为例：

| 版本 | AI 性能(FP4) | 显存 | 带宽 | 功耗 |
| --- | --- | --- | --- | --- |
| 标准版 | 1290 TOPS | 24GB | 672 GB/s | 较高 |
| SFF 半高版 | 770 TOPS | 24GB | 432 GB/s | 70W |

> 上一代 RTX 4000 Ada Generation 是 20GB GDDR6。选购时注意区分。

**24GB 显存能跑多大模型**：

| 规模 | 代表 | 显存占用 | 说明 |
| --- | --- | --- | --- |
| 7B | Llama 3 8B、Mistral-7B | 4-bit 约 3.5–4.5GB | 轻松，50–100 tok/s |
| 13–14B | Qwen2.5-14B | 4/8-bit 约 6.5–13GB | 精打细算 |
| 27–35B | Qwen3.6-27B、35B MoE | Q4 约 16–21GB | 24GB 卡的甜点区 |
| 32B | Qwen2.5-32B | 靠 TurboAgent/TriAttention 压 KV | 需压缩技术 |

**关键结论**：24GB 单卡数学/编程首选 **Qwen3.6-27B（稠密模型）**，Q4_K_M 量化后约 16GB；追求极致速度可选 Qwen3.6-35B-A3B（MoE，激活 ~3B，120 tok/s 但编程略弱）。

**MoE vs Dense 的权衡**：35B MoE 总参数虽大但每次只激活 ~3B，本质是「3B 活跃参数的模型」，复杂推理（编程）不如 27B 稠密；稠密模型每次激活全部 270 亿参数，深度思考更强。

---

## 二、推理引擎

### 2.1 vLLM

高性能、吞吐量高，是生产环境首选，但存在一些已知问题：

- **稳定性/兼容性**：Blackwell 新卡有段错误/死锁案例；VLM 支持有限；历史上有 DoS 漏洞。
- **并发扩展性**：某些场景（V100）并发请求串行化，吞吐不随并发提升。
- **显存统计 bug**：v0.26.0 的 CUDA graph 内存统计错误可能多占 18%–24% 显存。
- **部署复杂**：CUDA 版本、Python 包冲突、多卡通信瓶颈。

建议：优先社区验证的稳定版本（如 0.23.x），单卡起步，先 curl 验证再投入。

### 2.2 llama.cpp

GGUF 量化首选，CPU 也能跑，对单卡场景调优空间大。24GB 单卡跑 27B 长上下文，llama.cpp 比 vLLM 更成熟。

---

## 三、NVIDIA GPU Operator 环境准备

> 前提：GPU 是直通给 K8s 节点这台虚拟机本身（虚拟机内 NVIDIA 驱动直接管理），而不是宿主机通过 KubeVirt 直通。此时 GPU Operator 按「物理机标准 GPU 环境配置器」处理，不需要 vfioManager/sandboxDevicePlugin。

### 3.1 集群与节点准备

```bash
uname -a && cat /etc/os-release          # 确认系统/内核
lspci | grep -i nvidia                    # GPU 物理可见
systemctl status containerd               # 容器运行时
```

**PLX 桥接卡坑**：RTX PRO 4000 Blackwell 通过 PLX PEX8747 桥接芯片连接时驱动初始化会失败（Device has no BAR0）。确认显卡插在直连 CPU 的 PCIe 插槽。

**CNI 配置路径统一**：

```bash
grep -n 'cni_conf_dir\|conf_dir' /opt/containerd/etc/containerd-config.toml
sed -i 's#cni_conf_dir = "/opt/cni/etc"#cni_conf_dir = "/opt/containerd/etc/cni/net.d"#g' \
  /opt/containerd/etc/containerd-config.toml
systemctl restart containerd
```

**为 GPU 节点打标签**：

```bash
kubectl label node <GPU节点名> gpu=on
kubectl label nodes <GPU节点名> nvidia.com/gpu.present=true --overwrite
kubectl get nodes --show-labels | grep gpu=on
```

### 3.2 驱动方案

Blackwell 一代必须用 **open kernel modules** 驱动，且 Debian 12 自带的 525 太老（不认识 GB203GL 核心），要走 NVIDIA CUDA 仓库装 **595 分支**。

```bash
uname -r && mokutil --sb-state      # SecureBoot 需 enroll MOK
apt update
apt install -y pve-headers-$(uname -r) build-essential dkms pkg-config

# 黑名单 nouveau
cat > /etc/modprobe.d/blacklist-nvidia-nouveau.conf <<'EOF'
blacklist nouveau
options nouveau modeset=0
EOF
update-initramfs -u

# 配置 NVIDIA CUDA 仓库（Debian 12）
wget https://developer.download.nvidia.com/compute/cuda/repos/debian12/x86_64/cuda-keyring_1.1-1_all.deb
dpkg -i cuda-keyring_1.1-1_all.deb && apt update

# 装 595 分支 open kernel modules
apt install -y nvidia-open      # 或 nvidia-driver nvidia-kernel-open-dkms
dkms status                     # 应显示 nvidia/595.x, <kernel>: installed
reboot
nvidia-smi                      # 预期 Driver Version 595.xx
```

> 关键点：Debian 不在 GPU Operator 预编译驱动支持列表（chart 会拼出 `595.91.07-debian12` 这种不存在的 tag），所以走「宿主机手动装驱动 + chart 里 `driver.enabled: false`」。

### 3.3 GPU Operator 自定义配置

核心：`driver.enabled: false`（手动预装驱动），禁用无关组件，保留 toolkit + devicePlugin + DCGM。

```yaml
driver:
  enabled: false            # 手动预装驱动
  version: "595.91.07"
  kernelModuleType: "auto"  # Blackwell 用 open kernel modules

toolkit:
  enabled: true
  env:
    - name: CONTAINERD_CONFIG
      value: /opt/containerd/etc/containerd-config.toml
    - name: CONTAINERD_SOCKET
      value: /run/containerd/containerd.sock

devicePlugin:
  enabled: true

# 禁用 MIG / vGPU / VFIO / 沙箱等无关组件
mig: { strategy: single }
migManager: { enabled: false }
vgpuManager: { enabled: false }
vgpuDeviceManager: { enabled: false }
vfioManager: { enabled: false }
kataManager: { enabled: false }
sandboxDevicePlugin: { enabled: false }
sandboxWorkloads: { enabled: false }
ccManager: { enabled: false }

# DCGM 指标（Pod 标签需 GPU Operator ≥ v26.3.2）
dcgmExporter:
  enabled: true
  enablePodLabels: true

nfd:
  enabled: true
```

> NFD worker 必须跑在所有节点上（不能加 nodeSelector 限制），否则探测不到 GPU、`nvidia.com/gpu.present` 标签无法恢复。

### 3.4 安装与验证

```bash
helm upgrade --install gpu-operator ./gpu-operator -n gpu-operator --create-namespace \
  -f my-gpu-operator.yaml

kubectl get nodes -o=custom-columns=NAME:.metadata.name,GPUS:.status.allocatable.'nvidia\.com/gpu'
# GPU 节点应显示 1
kubectl get pods -n gpu-operator
kubectl get nodes -l nvidia.com/gpu.present=true
```

CUDA 冒烟测试：

```yaml
apiVersion: v1
kind: Pod
metadata: { name: gpu-test }
spec:
  restartPolicy: Never
  containers:
    - name: cuda
      image: nvcr.io/nvidia/cuda:12.8.0-base-ubuntu22.04
      command: ["nvidia-smi"]
      resources: { limits: { nvidia.com/gpu: 1 } }
```

---

## 四、llama.cpp 部署 Qwen3.6-27B

### 4.1 获取模型文件

直接下载单文件 GGUF（`-m` 只认单个 `.gguf` 文件，不认 layers 目录结构）：

```bash
cd /opt/models
HF_ENDPOINT=https://hf-mirror.com huggingface-cli download \
  unsloth/Qwen3.6-27B-MTP-GGUF Qwen3.6-27B-UD-Q4_K_XL.gguf --local-dir /opt/models
# 或 wget -O Qwen3.6-27B-UD-Q4_K_XL.gguf <HF URL>
ls -lh /opt/models/Qwen3.6-27B-UD-Q4_K_XL.gguf   # 应约 17GB
```

> 官方 Qwen3.6-27B 是 Apache-2.0 开源，无需 Hugging Face 令牌；第三方量化变体可能是 Gated Model，注意区分。

### 4.2 Deployment + Service

```yaml
apiVersion: apps/v1
kind: Deployment
metadata: { name: qwen-llamacpp, namespace: default }
spec:
  replicas: 1
  selector: { matchLabels: { app: qwen-llamacpp } }
  template:
    metadata: { labels: { app: qwen-llamacpp } }
    spec:
      tolerations:
        - key: nvidia.com/gpu
          operator: Exists
          effect: NoSchedule
      nodeSelector:
        kubernetes.io/hostname: <GPU节点名>
      containers:
        - name: llama-server
          image: ghcr.io/ggml-org/llama.cpp:server-cuda
          args:
            - -m
            - /models/Qwen3.6-27B-UD-Q4_K_XL.gguf
            - --alias
            - qwen3.6-27b
            - --host
            - "0.0.0.0"
            - --port
            - "8080"
            - --chat-template
            - qwen3
            - -ngl
            - "99"          # 所有层进 GPU
            - -c
            - "8192"        # 上下文，24G 先保守
            - -fa
            - "on"          # Flash Attention
            - -np
            - "1"           # 单槽（混合架构必须）
            - -fit
            - "off"         # 混合布局必须关自动 fit
            - --cache-type-k
            - q8_0
            - --cache-type-v
            - q8_0
            - --jinja       # 启用 Qwen3.6 chat 模板
          ports:
            - { containerPort: 8080, name: http }
          volumeMounts:
            - { name: models, mountPath: /models, readOnly: true }
          resources:
            limits: { nvidia.com/gpu: 1 }
          readinessProbe:
            httpGet: { path: /health, port: 8080 }
            initialDelaySeconds: 30
      volumes:
        - name: models
          hostPath: { path: /opt/models, type: Directory }
---
apiVersion: v1
kind: Service
metadata: { name: qwen-llamacpp, namespace: default }
spec:
  type: NodePort
  selector: { app: qwen-llamacpp }
  ports:
    - { port: 8080, targetPort: 8080, nodePort: 30080 }
```

> 注意：YAML 里 `on/off` 要加引号，否则会被 YAML 1.1 解析成布尔值导致 flag 传错。GPU 节点有 `nvidia.com/gpu=present` 污点，Pod 必须加对应 toleration。

### 4.3 验证

```bash
kubectl logs -f deploy/qwen-llamacpp   # 看到 offloaded 64/64 layers to GPU
curl http://<节点IP>:30080/health
curl http://<节点IP>:30080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"qwen3.6-27b","messages":[{"role":"user","content":"你好"}],"max_tokens":512}'
```

---

## 五、调优

### 5.1 测基线

```bash
nvidia-smi    # 模型 ~17GB，看剩余显存
curl -s http://<节点IP>:30080/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"写一篇300字的短文介绍人工智能"}],"max_tokens":256,"temperature":0}' \
  | python3 -c "import sys,json; r=json.load(sys.stdin); print('生成速度 tok/s:', r['timings']['predicted_per_second'])"
```

RTX PRO 4000 + 27B Q4 合理区间约 47–60 tok/s（带宽 672GB/s ÷ 17GB ≈ 39 上限，MTP 投机解码可突破到 50+）。

### 5.2 调优杠杆（按收益排序）

1. **加大上下文 `-c`**：混合架构（16 个 attention 层 + 48 个 SSM/GDN 层）KV cache 极省，8192→32768/65536 显存代价小。实测：`-c 131072`（128K）总显存约 22.9GB（剩 ~1.5GB），能用但长 prefill 有 OOM 风险，建议回 65536。
2. **MTP 投机解码**：模型内置 MTP draft 头时，追加 `--spec-draft-n-max 2`（n=2 通常最优），可再提 10%–20%。
3. **关闭 reasoning 保留**：`--no-reasoning-preserve`，普通问答省 token、缩短响应（不影响原始 tok/s，只减少生成 token 总数）。
4. **KV cache 降精度换上下文**：显存紧张时 `--cache-type-k q4_0 --cache-type-v q4_0`。

### 5.3 可能踩的坑

- `-fit off` 报 unknown argument：某些构建 flag 名不同，删掉即可。
- `blk.64.ssm_conv1d.weight` 缺失：llama.cpp 太老（< b9200），换最新 server-cuda。
- Pod 调度到别的节点：确认 `nodeSelector` 的 hostname label 正确。
- 服务无鉴权暴露：日志 `no API key is set and CORS allows all origins` 说明任何人可调；对非可信网络加 `--api-key`。

---

## 六、使用与 RAG

本地离线模型的硬约束：**知识有截止时间且不联网**。适合讲解稳定概念、写 YAML/排错、代码生成；不适合「最新版本特性/弃用项」这类需要实时资料的问题（会凭记忆编造，且很自信）。

正确姿势：把「查最新资料」和「用脑子分析」拆开——用 RAG 把 release notes / changelog 塞进上下文，让模型检索着回答。具体做法见 [私有知识库与 RAG]({{< ref "knowledge-base" >}})。

---

回到 [LLM 应用开发]({{< ref "/llm" >}}) 查看完整导航。
