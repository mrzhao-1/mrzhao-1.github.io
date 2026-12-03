#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 部署总结（Dify）。

流程：
  1. 读取 pages 作业产出的 build.log（通过 needs:artifacts 获取）；
  2. 结合本次构建信息，调用 Dify 部署总结工作流；
  3. 将可读的总结文本保存为 ai-summary.txt 产物。

仅依赖 Python 标准库。运行镜像：python:3-alpine。
"""

import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

MAX_LOG_CHARS = int(os.environ.get("MAX_LOG_CHARS", "1500"))
MAX_COMMITS_CHARS = int(os.environ.get("MAX_COMMITS_CHARS", "500"))
DIFY_OUTPUT_FIELD = os.environ.get("DIFY_OUTPUT_FIELD", "result")


def log(msg: str) -> None:
    print(f"[ai-deploy-summary] {msg}", flush=True)


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default) or default


def fail(msg: str) -> int:
    log(f"ERROR: {msg}")
    return 1


def ssl_context():
    """构造 SSL 上下文：默认校验 + 追加内部 CA。"""
    if env("GITLAB_INSECURE_SSL") == "true":
        return ssl._create_unverified_context()
    ctx = ssl.create_default_context()
    ca = env("GITLAB_CA_CERT_FILE") or env("SSL_CERT_FILE")
    if ca and os.path.isfile(ca):
        ctx.load_verify_locations(cafile=ca)
    return ctx


def http_json(method: str, url: str, headers=None, body=None, timeout=180):
    headers = dict(headers or {})
    data = None
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = body

    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl_context()) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} {url}: {detail[:500]}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"无法连接 {url}: {e.reason}") from e

    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def gitlab_headers() -> dict:
    token = env("GITLAB_API_TOKEN")
    if token:
        return {"PRIVATE-TOKEN": token}
    job_token = env("CI_JOB_TOKEN")
    if job_token:
        return {"JOB-TOKEN": job_token}
    raise RuntimeError("缺少 GitLab 令牌：请配置 GITLAB_API_TOKEN 或 CI_JOB_TOKEN")


def api_base() -> str:
    base = env("GITLAB_API_URL") or env("CI_API_V4_URL")
    if not base:
        raise RuntimeError("缺少 GitLab API 地址")
    return base.rstrip("/")


def get_recent_commits(n: int = 3) -> str:
    """获取最近 n 次提交，拼接为 'short_id title'。"""
    project = urllib.parse.quote(env("CI_PROJECT_ID"), safe="")
    url = f"{api_base()}/projects/{project}/repository/commits?per_page={n}"
    payload = http_json("GET", url, headers=gitlab_headers()) or []
    lines = []
    if isinstance(payload, list):
        for c in payload:
            lines.append(f"{c.get('short_id', '')} {c.get('title', '')}")
    return "\n".join(lines)


def read_build_log() -> str:
    try:
        with open("build.log", "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def build_succeeded(log_text: str) -> bool:
    low = log_text.lower()
    return "error" not in low and "fail" not in low


def run_dify(inputs: dict) -> str:
    base = env("DIFY_API_BASE").rstrip("/")
    key = env("DIFY_DEPLOY_SUMMARY_KEY")
    if not base or not key:
        raise RuntimeError("缺少 DIFY_API_BASE 或 DIFY_DEPLOY_SUMMARY_KEY 环境变量")

    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {
        "inputs": inputs,
        "response_mode": "blocking",
        "user": f"gitlab-ci-pipeline-{env('CI_PIPELINE_ID', 'unknown')}",
    }
    resp = http_json("POST", f"{base}/workflows/run", headers=headers, body=body, timeout=120)

    if not isinstance(resp, dict) or "data" not in resp:
        raise RuntimeError(f"Dify 响应异常: {str(resp)[:500]}")

    data = resp["data"]
    if data.get("status") != "succeeded":
        raise RuntimeError(f"Dify 工作流执行失败: {data.get('error') or data.get('status')}")

    outputs = data.get("outputs") or {}
    result = outputs.get(DIFY_OUTPUT_FIELD)
    if not result:
        for v in outputs.values():
            if isinstance(v, str) and v.strip():
                result = v
                break
    if not result:
        result = json.dumps(outputs, ensure_ascii=False, indent=2)
    return result


def main() -> int:
    try:
        build_log = read_build_log()
        if not build_log:
            log("未找到 build.log（pages 未产出或失败）")

        ok = bool(build_log) and build_succeeded(build_log)
        inputs = {
            "pipeline_id": env("CI_PIPELINE_ID"),
            "commit_sha": env("CI_COMMIT_SHORT_SHA"),
            "commit_message": get_recent_commits(3)[:MAX_COMMITS_CHARS].replace("\n", " "),
            "build_success": "true" if ok else "false",
            "build_log": build_log[-MAX_LOG_CHARS:],
            "deploy_url": env("CI_PAGES_URL"),
            "branch": env("CI_COMMIT_BRANCH"),
            "project_name": env("CI_PROJECT_NAME"),
            "deploy_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }

        log("调用 Dify 部署总结工作流 ...")
        result = run_dify(inputs)
        if not result.strip():
            return fail("Dify 返回空结果")

        with open("ai-summary.txt", "w", encoding="utf-8") as f:
            f.write(result)

        log("AI 部署总结已生成并保存到 ai-summary.txt")
        print("\n" + result + "\n")
        return 0
    except Exception as e:  # noqa: BLE001 —— 由 allow_failure 消化
        return fail(str(e))


if __name__ == "__main__":
    sys.exit(main())
