import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from .models import (
    DEFAULT_MODEL, codex_config, compatible_catalog_args, provider_args, reported_reasoning_levels, route_status,
)
from .store import DEFAULT_REASONING_EFFORT, MODEL_EFFORTS, read_json


ASSETS = Path(__file__).resolve().parent.parent / "resources"
SCHEMA = ASSETS / "report.schema.json"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
REVIEW_TIMEOUT = 240


def review_error_hint(detail, provider="", effort=None):
    """Explain a saved CLI diagnostic without changing the archived evidence."""
    if not isinstance(detail, str):
        return ""
    message = detail.lower()
    levels = reported_reasoning_levels(message)
    if levels:
        if isinstance(effort, str) and effort in MODEL_EFFORTS and effort not in levels and any(
                marker in message for marker in ("model_catalog_json", "error loading config.toml", "model_reasoning_effort")):
            highest = next((label for level, label in reversed(MODEL_EFFORTS.items()) if level in levels), "High")
            return (f"这台电脑的 Codex CLI 不支持 {MODEL_EFFORTS[effort]}。请在「Codex 设置」选择该模型支持的强度"
                    f"（当前 CLI 最高支持 {highest}），或更新 Codex CLI 后点击「重新分析」。")
        if "failed to parse model_catalog_json" in message:
            return ("这台电脑的 Codex CLI 无法读取模型目录中的推理强度。请先点击「重新分析」。"
                    "如果再次出现此错误，请更新 Codex CLI，或请网关维护方提供兼容目录。")
    status = re.search(r"\b(?:http(?:/[\d.]+)?(?:\s+error)?|status(?:\s+code)?)\s*[:=]?\s*([45]\d\d)\b"
                       r"|\b([45]\d\d)\s+(?:unauthorized|forbidden|too many requests|bad gateway|service unavailable|gateway timeout)\b", message)
    code = (status[1] or status[2]) if status else None
    if code == "401" or "invalid_api_key" in message or "token_expired" in message:
        if provider:
            return "所选网关拒绝了本次身份验证。请检查本机 Codex 中该提供方的凭据，然后点击「重新分析」。"
        return "Codex 服务拒绝了本次身份验证。请重新登录 Codex CLI，然后点击「重新分析」。"
    if code == "403":
        return "Codex 服务拒绝访问。请检查当前账号的模型访问权限，然后点击「重新分析」。"
    if "insufficient_quota" in message or "usage_limit_reached" in message:
        return "Codex 服务报告可用额度已用尽。请检查账号额度，恢复后点击「重新分析」。"
    if code == "429" or "rate_limit_exceeded" in message:
        return "Codex 服务限制了本次请求。请查看原始信息中的限额或等待时间，稍后点击「重新分析」。"
    if code and code.startswith("5"):
        return f"Codex 分析请求收到了 HTTP {code}。请稍后点击「重新分析」，如果持续出现，请检查代理或服务状态。"
    if any(term in message for term in ("failed to lookup address", "getaddrinfo", "dns error", "name resolution", "enotfound", "eai_again")):
        return "Codex CLI 无法解析服务地址。请检查这台电脑的 DNS 或代理设置，恢复后点击「重新分析」。"
    if re.search(r"failed to fetc(?:h)?\b|fetch failed|networkerror|network error|error sending request|"
                 r"connection (?:refused|reset)|econnreset|econnrefused|etimedout|stream disconnected|timed? out", message):
        return "Codex CLI 请求远端服务时未收到完整响应。截图已归档，请检查这台电脑的网络和代理，然后点击「重新分析」。"
    if not message.strip() or re.fullmatch(r"codex 退出码 -?\d+。?", message.strip()):
        return "Codex CLI 没有返回具体失败原因。截图已归档，可以点击「重新分析」重试。"
    return ""


def review_failure_detail(stderr):
    # CLI stderr can also echo the user's prompt. Keep only an actual diagnostic line.
    diagnostic = re.compile(r"^(?:\d{4}-\d\d-\d\d\S*\s+)?(?:\[?(?:error|fatal)\b|"
                            r"(?:\w*error|caused by):|failed to fetc(?:h)?\b|fetch failed\b|"
                            r"unexpected status\b|http(?:/[\d.]+)?\s+[45]\d\d\b)", re.I)
    lines = re.sub(r"\x1b\[[0-9;]*m", "", stderr.decode("utf-8", "replace")).splitlines()
    return next((line.strip()[:260] for line in reversed(lines) if diagnostic.match(line.strip())), "")


def codex_executable():
    folder = Path(os.environ.get("LOCALAPPDATA", "")) / "OpenAI" / "Codex" / "bin"
    choices = sorted(folder.glob("*/codex.exe"), key=lambda p: p.stat().st_mtime, reverse=True)
    if choices:
        return str(choices[0])
    on_path = shutil.which("codex.exe") or shutil.which("codex")
    if on_path:
        return on_path
    # A running workbench still has the PATH from before the user installed the CLI.
    local = os.environ.get("LOCALAPPDATA")
    installed = Path(local) / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe" if local else None
    return str(installed) if installed and installed.is_file() else None


def check_login(exe, provider=""):
    if not exe:
        return "missing"
    status = route_status(provider)
    if status:
        return status
    try:
        args = [exe, "login", "status", *provider_args(provider)]
        options = dict(capture_output=True, timeout=12, creationflags=HIDDEN)
        result = subprocess.run(args, **options)
        incompatible = False
        if result.returncode:
            stderr = result.stderr.decode("utf-8", "replace")
            incompatible = ("model_catalog_json" in stderr or "model_reasoning_effort" in stderr) and bool(
                reported_reasoning_levels(stderr))
            if incompatible:
                with tempfile.TemporaryDirectory(prefix="lqa-codex-status-") as work:
                    override = compatible_catalog_args(stderr, Path(work))
                    if override:
                        result = subprocess.run(args + override, **options)
        message = (result.stdout + result.stderr).decode("utf-8", "replace").lower()
        if result.returncode == 0 and "logged in" in message and "not logged in" not in message:
            return "ready"
        if incompatible:
            return "catalog_incompatible"
        return "signed_out" if "not logged in" in message else "unavailable"
    except (OSError, subprocess.TimeoutExpired):
        return "unavailable"


def validate_report(report):
    schema = read_json(SCHEMA)["properties"]["issues"]["items"]["properties"]
    if not isinstance(report, dict) or not isinstance(report.get("summary"), str) or not isinstance(report.get("issues"), list):
        raise ValueError("Codex 返回的问题集格式无效。")
    for issue in report["issues"]:
        if not isinstance(issue, dict) or any(not isinstance(issue.get(k), str)
                                              for k, field in schema.items() if field["type"] == "string"):
            raise ValueError("Codex 返回了不完整的问题字段。")
        keys = issue.get("referenceKeys", [])
        if not isinstance(keys, list) or any(not isinstance(k, str) or not k.strip() for k in keys):
            raise ValueError("Codex 返回的词条 Key 列表格式无效。")
        if any(issue[k] not in schema[k]["enum"] for k in ("category", "severity")) or not issue["description"].strip():
            raise ValueError("Codex 返回了无效的问题类别、严重度或描述。")
    return report


def run_review_cli(args, *, input, cwd, current):
    if not current():
        return None
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                          cwd=cwd, creationflags=HIDDEN) as process:
        deadline = time.monotonic() + REVIEW_TIMEOUT
        try:
            while current():
                try:
                    _, stderr = process.communicate(input, timeout=0.5)
                    return subprocess.CompletedProcess(args, process.returncode, stderr=stderr)
                except subprocess.TimeoutExpired:
                    input = None  # communicate resumes reading the same pipes on the next call.
                    if time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(args, REVIEW_TIMEOUT)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate()
    return None


def analyze(exe, shot, project, folder, current=lambda: True):
    with tempfile.TemporaryDirectory(prefix="lqa-review-") as temp:
        work = Path(temp)
        crop = shot.get("crop")
        if crop:
            images = [(shot["marked"], "cropped.png")]
        else:
            images = [(shot["original"], "original" + Path(shot["original"]).suffix)]
            if shot["marked"]:
                images.append((shot["marked"], "annotated.png"))
        effort = shot.get("reasoningEffort", DEFAULT_REASONING_EFFORT)
        model = shot.get("analysisModel", DEFAULT_MODEL)
        args = [exe, "exec"]
        if model:
            args.extend(["--model", model])
        args += [
            "--config", f'model_reasoning_effort="{effort}"', *provider_args(shot.get("modelProvider", "")),
            "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
            "--output-schema", str(SCHEMA), "--output-last-message", str(work / "result.json"),
        ]
        for source, name in images:
            attachment = work / name
            shutil.copyfile(folder / source, attachment)
            args.extend(["--image", str(attachment)])
        context = dict(project=project["name"], description=project["description"],
                       reviewInstructions=project["prompt"], tags=shot["tags"], note=shot["note"],
                       marks=shot["marks"], crop=crop, originalSize=shot["size"], reference=None)
        if project["reference"]:
            ref = project["reference"]
            text_file = ref.get("textFile", ref["file"])
            local = work / ("reference" + Path(text_file).suffix)
            shutil.copyfile(Path(project["folder"]) / "references" / text_file, local)
            context["reference"] = {"name": ref["name"], "path": local.name}
            if local.stat().st_size <= 24000:
                context["reference"]["text"] = local.read_text(encoding="utf-8")
        prompt = (ASSETS / "review.txt").read_text(encoding="utf-8") + "\n" + json.dumps(context, ensure_ascii=False)
        options = dict(input=prompt.encode("utf-8"), cwd=work, current=current)
        try:
            result = run_review_cli(args + ["-"], **options)
            if result is not None and result.returncode and current():
                override = compatible_catalog_args(result.stderr.decode("utf-8", "replace"), work, effort)
                if override:
                    result = run_review_cli(args + override + ["-"], **options)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Codex 在 {REVIEW_TIMEOUT // 60} 分钟内没有完成分析。截图已归档，可以点击「重新分析」。") from exc
        if result is None:
            return None
        if result.returncode:
            raise RuntimeError(f"Codex 退出码 {result.returncode}。" + review_failure_detail(result.stderr))
        return validate_report(read_json(work / "result.json"))


class Agent:
    def __init__(self, store):
        self.store = store
        self.exe = codex_executable()
        self.status = "checking"
        self.login_process = None
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.next_check = 0
        self.lock = threading.Lock()

    def select_model(self, provider, model, effort):
        _, config = codex_config()
        if not isinstance(provider, str) or (provider and provider not in config.get("model_providers", {})):
            raise ValueError("所选提供方已不在本机 Codex 配置中，请重新打开设置。")
        if not isinstance(model, str) or model.startswith("-") or any(c.isspace() or not c.isprintable() for c in model):
            raise ValueError("请选择有效的模型 ID。")
        if not isinstance(effort, str) or effort not in MODEL_EFFORTS:
            raise ValueError("请选择有效的推理强度。")
        with self.lock:
            self.store.save_config(modelProvider=provider, analysisModel=model, reasoningEffort=effort)
            self.next_check = 0
            self.wake.set()

    def connect(self):
        with self.lock:
            self.exe = codex_executable()
            if not self.exe:
                self.status = "missing"
                raise ValueError("没有找到 Codex CLI。安装 Codex 后重新连接。")
            self.store.save_config(agent=True)
            provider = self.store.config["modelProvider"]
            self.status = check_login(self.exe, provider)
            if self.status in ("signed_out", "unavailable") and (not self.login_process or self.login_process.poll() is not None):
                self.login_process = subprocess.Popen([self.exe, "login", *provider_args(provider)],
                    creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
            self.next_check = 0
            self.wake.set()

    def next_job(self):
        with self.lock:
            if not self.store.config["agent"]:
                self.status = "disconnected"
                return None
            if time.monotonic() >= self.next_check or self.status == "disconnected":
                self.exe = codex_executable()
                self.status = check_login(self.exe, self.store.config["modelProvider"])
                self.next_check = time.monotonic() + (25 if self.status in ("ready", "gateway") else 4)
            if self.status in ("ready", "gateway"):
                return self.store.claim()
            return None

    def run(self):
        while not self.stop.is_set():
            try:
                job = self.next_job()
                if job:
                    shot, project = job
                    try:
                        report = analyze(self.exe, shot, project, self.store.folder(shot),
                                         lambda: self.store.is_running(shot["id"], shot["revision"]))
                        if report is not None:
                            self.store.complete(shot["id"], shot["revision"], report)
                    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
                        self.store.complete(shot["id"], shot["revision"], error=str(exc)[:450])
                        self.next_check = 0
                    continue
            except Exception:
                logging.exception("后台分析暂时中断")
            self.wake.wait(1)
            self.wake.clear()
