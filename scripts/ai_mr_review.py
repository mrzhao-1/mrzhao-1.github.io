#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""GitLab MR AI 审查（Dify 增强）。

流程：
  1. 通过 GitLab API 拉取 MR 标题、描述、diff 与最近提交；
  2. 调用 Dify「GitLab-MR-AI-审查」工作流；
  3. 把审查结果保存为产物，并回帖为 MR 评论。

仅依赖 Python 标准库（urllib / json），无需 git / curl / jq。
运行镜像：python:3-alpine。
"""

import json
import os
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request

# ---------------------------------------------------------------------------
# 可调参数（均可用同名环境变量覆盖）
# ---------------------------------------------------------------------------
MAX_DIFF_CHARS = int(os.environ.get("MAX_DIFF_CHARS", "30000"))  # diff 截断上限
MAX_DESC_CHARS = int(os.environ.get("MAX_DESC_CHARS", "2000"))    # 描述截断上限
RECENT_COMMITS_N = int(os.environ.get("RECENT_COMMITS_N", "5"))   # 最近提交条数
DIFY_OUTPUT_FIELD = os.environ.get("DIFY_OUTPUT_FIELD", "result")  # 工作流输出字段名


def log(msg: str) -> None:
    print(f"[ai-mr-review] {msg}", flush=True)


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default) or default


def fail(msg: str) -> int:
    log(f"ERROR: {msg}")
    return 1


def ssl_context():
    """构造 SSL 上下文：默认校验 + 追加内部 CA。

    - GITLAB_CA_CERT_FILE / SSL_CERT_FILE：追加的 CA 证书（PEM）路径；
    - GITLAB_INSECURE_SSL=true：跳过校验（仅用于排查，勿在生产使用）。
    """
    if env("GITLAB_INSECURE_SSL") == "true":
        return ssl._create_unverified_context()
    ctx = ssl.create_default_context()
    ca = env("GITLAB_CA_CERT_FILE") or env("SSL_CERT_FILE")
    if ca and os.path.isfile(ca):
        ctx.load_verify_locations(cafile=ca)
    return ctx


def http_json(method: str, url: str, headers=None, body=None, form=None, timeout=180):
    """发起 HTTP 请求并解析 JSON；非 2xx 时抛出带响应体的异常。"""
    headers = dict(headers or {})
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode("utf-8")
        headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif body is not None:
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
    """优先 GITLAB_API_TOKEN（PRIVATE-TOKEN），否则回退 CI_JOB_TOKEN。"""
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
        raise RuntimeError("缺少 GitLab API 地址：请设置 CI_API_V4_URL 或 GITLAB_API_URL")
    return base.rstrip("/")


def _quote(s: str) -> str:
    return urllib.parse.quote(str(s), safe="")


def get_mr() -> dict:
    """获取 MR 元数据（标题、描述、分支等）。"""
    url = f"{api_base()}/projects/{_quote(env('CI_PROJECT_ID'))}/merge_requests/{_quote(env('CI_MERGE_REQUEST_IID'))}"
    return http_json("GET", url, headers=gitlab_headers()) or {}


def get_changes() -> dict:
    """获取 MR 变更集，返回 {'files': [..], 'diff': '..'}。"""
    url = f"{api_base()}/projects/{_quote(env('CI_PROJECT_ID'))}/merge_requests/{_quote(env('CI_MERGE_REQUEST_IID'))}/changes"
    payload = http_json("GET", url, headers=gitlab_headers()) or {}

    changes = payload.get("changes", []) if isinstance(payload, dict) else []
    files, parts = [], []
    for ch in changes:
        new_path = ch.get("new_path") or ch.get("old_path") or ""
        files.append(new_path)
        diff = ch.get("diff", "")
        if diff:
            parts.append(f"diff --git a/{ch.get('old_path', '')} b/{new_path}\n{diff}")

    text = "\n".join(parts)
    if len(text) > MAX_DIFF_CHARS:
        text = text[:MAX_DIFF_CHARS]
        log(f"diff 过长，已截断到 {MAX_DIFF_CHARS} 字符")
    return {"files": files, "diff": text}


def get_mr_commits() -> str:
    """获取 MR 最近提交，拼接为 'short_id title' 列表。"""
    url = f"{api_base()}/projects/{_quote(env('CI_PROJECT_ID'))}/merge_requests/{_quote(env('CI_MERGE_REQUEST_IID'))}/commits"
    url += f"?per_page={RECENT_COMMITS_N}"
    payload = http_json("GET", url, headers=gitlab_headers()) or []
    lines = []
    if isinstance(payload, list):
        for c in payload:
            lines.append(f"{c.get('short_id', '')} {c.get('title', '')}")
    return "\n".join(lines)


def run_dify(inputs: dict) -> str:
    """调用 Dify 工作流，返回审查结果文本。"""
    base = env("DIFY_API_BASE").rstrip("/")
    key = env("DIFY_MR_REVIEW_KEY")
    if not base or not key:
        raise RuntimeError("缺少 DIFY_API_BASE 或 DIFY_MR_REVIEW_KEY 环境变量")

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
        # 兜底：取 outputs 里第一个非空字符串
        for v in outputs.values():
            if isinstance(v, str) and v.strip():
                result = v
                break
    if not result:
        result = json.dumps(outputs, ensure_ascii=False, indent=2)
    return result


def post_note(body: str) -> dict:
    """将审查结果作为 MR 评论回帖（JSON body，程序化转义）。"""
    url = f"{api_base()}/projects/{_quote(env('CI_PROJECT_ID'))}/merge_requests/{_quote(env('CI_MERGE_REQUEST_IID'))}/notes"
    return http_json("POST", url, headers=gitlab_headers(), body={"body": body})


def main() -> int:
    iid = env("CI_MERGE_REQUEST_IID")
    if not iid:
        return fail("CI_MERGE_REQUEST_IID 未设置（请确认由 merge_request_event 流水线触发）")

    if not env("GITLAB_API_TOKEN"):
        log("未检测到 GITLAB_API_TOKEN：读取将回退 CI_JOB_TOKEN，回帖评论会被跳过")

    try:
        log(f"拉取 MR 信息（project={env('CI_PROJECT_ID')}, iid={iid}）...")
        mr = get_mr()

        log("拉取 MR 变更集与最近提交 ...")
        changes = get_changes()
        try:
            recent_commits = get_mr_commits()
        except Exception as e:  # noqa: BLE001 —— 提交列表非关键，失败降级为空
            log(f"拉取最近提交失败（忽略）: {e}")
            recent_commits = ""

        inputs = {
            "mr_title": env("CI_MERGE_REQUEST_TITLE") or mr.get("title") or "",
            "mr_description": (mr.get("description") or "")[:MAX_DESC_CHARS],
            "source_branch": env("CI_MERGE_REQUEST_SOURCE_BRANCH_NAME"),
            "target_branch": env("CI_MERGE_REQUEST_TARGET_BRANCH_NAME"),
            "changed_files_count": str(len(changes["files"])),
            "changed_files": ", ".join(changes["files"]),
            "diff_content": changes["diff"],
            "recent_commits": recent_commits,
            "project_name": env("CI_PROJECT_NAME"),
            "pipeline_id": env("CI_PIPELINE_ID"),
        }
        log(f"变更文件 {len(changes['files'])} 个，diff {len(changes['diff'])} 字符")
        log("调用 Dify 工作流「GitLab-MR-AI-审查」...")
        result = run_dify(inputs)
        if not result.strip():
            return fail("Dify 返回空结果")

        # 保存为产物
        os.makedirs("ai-reviews", exist_ok=True)
        with open(f"ai-reviews/mr-{iid}.txt", "w", encoding="utf-8") as f:
            f.write(result)
        log(f"审查结果已保存到 ai-reviews/mr-{iid}.txt")

        # 回帖为 MR 评论（需要 GITLAB_API_TOKEN，失败不阻断）
        if env("GITLAB_API_TOKEN"):
            note = f"## 🤖 Dify AI 审查报告\n\n> Pipeline: #{env('CI_PIPELINE_ID')} · MR !{iid}\n\n{result}"
            try:
                post_note(note)
                log("已把审查结果回帖为 MR 评论")
            except Exception as e:  # noqa: BLE001
                log(f"回帖评论失败（不影响产物）: {e}")
        else:
            log("未配置 GITLAB_API_TOKEN，跳过回帖（结果已保存到产物）")

        log("AI 审查完成")
        return 0
    except Exception as e:  # noqa: BLE001 —— 统一兜底，由 allow_failure 消化
        return fail(str(e))


if __name__ == "__main__":
    sys.exit(main())
