import ctypes
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from ctypes import wintypes
from pathlib import Path

from .codex_runtime import installed_codex, prepare_codex
from .gateway import MANAGED_PROVIDER, gateway_credentials, gateway_environment, protect_key, valid_model_id
from .models import (
    DEFAULT_MODEL, codex_config, compatible_catalog_args, provider_args, reported_reasoning_levels, route_status,
)
from .sharex_process import JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, JobLimits
from .store import Conflict, DEFAULT_REASONING_EFFORT, MODEL_EFFORTS, read_json


ASSETS = Path(__file__).resolve().parent.parent / "resources"
SCHEMA = ASSETS / "report.schema.json"
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
GATEWAY_TEST_TIMEOUT = 240


def review_error_hint(detail, provider="", effort=None, *, setup=False):
    """Explain a saved CLI diagnostic without changing the archived evidence."""
    if not isinstance(detail, str):
        return ""
    message = detail.lower()
    retry = "测试并启用" if setup else "重新分析"
    archived = "" if setup else "截图已归档，"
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
            credentials = "Base URL 和 API Key" if provider == MANAGED_PROVIDER else "本机 Codex 中该提供方的凭据"
            return f"所选网关拒绝了本次身份验证。请检查{credentials}，然后点击「{retry}」。"
        return "Codex 服务拒绝了本次身份验证。请重新登录 Codex CLI，然后点击「重新分析」。"
    if code == "403":
        return f"Codex 服务拒绝访问。请检查当前账号的模型访问权限，然后点击「{retry}」。"
    if code == "404" and provider == MANAGED_PROVIDER:
        return "网关找不到所选模型或 /responses 接口。请在「Codex 设置」检查 Base URL 和模型。"
    if "insufficient_quota" in message or "usage_limit_reached" in message:
        return f"Codex 服务报告可用额度已用尽。请检查账号额度，恢复后点击「{retry}」。"
    if code == "429" or "rate_limit_exceeded" in message:
        return f"Codex 服务限制了本次请求。请查看原始信息中的限额或等待时间，稍后点击「{retry}」。"
    if code and code.startswith("5"):
        return f"Codex 请求收到了 HTTP {code}。请稍后点击「{retry}」，如果持续出现，请检查代理或服务状态。"
    if any(term in message for term in ("failed to lookup address", "getaddrinfo", "dns error", "name resolution", "enotfound", "eai_again")):
        return f"Codex CLI 无法解析服务地址。请检查这台电脑的 DNS 或代理设置，恢复后点击「{retry}」。"
    if re.search(r"failed to fetc(?:h)?\b|fetch failed|networkerror|network error|error sending request|"
                 r"connection (?:refused|reset)|econnreset|econnrefused|etimedout|stream disconnected|timed? out", message):
        return f"Codex CLI 请求远端服务时未收到完整响应。{archived}请检查这台电脑的网络和代理，然后点击「{retry}」。"
    if not message.strip() or re.fullmatch(r"codex 退出码 -?\d+。?", message.strip()):
        return f"Codex CLI 没有返回具体失败原因。{archived}可以点击「{retry}」重试。"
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


def gateway_executable(root):
    exe = codex_executable()
    if exe:
        return exe, "local"
    cached = installed_codex(root)
    return (str(cached), "cached") if cached else (None, "download")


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


def own_review_process(process):
    if os.name != "nt":
        return None
    kernel = ctypes.windll.kernel32
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        return None
    handle = wintypes.HANDLE(job)
    limits = JobLimits()
    limits.basic.flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (kernel.SetInformationJobObject(handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                      ctypes.byref(limits), ctypes.sizeof(limits))
            and kernel.AssignProcessToJobObject(handle, wintypes.HANDLE(int(process._handle)))):
        return handle
    kernel.CloseHandle(handle)
    return None


def read_review_events(events):
    stage, diagnostic = None, ""
    for _ in range(128):
        line = events.readline()
        if not line:
            break
        if not line.endswith(b"\n"):
            events.seek(-len(line), 1)
            break
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        if kind == "turn.started":
            stage = "waiting"
        elif kind == "turn.completed":
            stage = "finishing"
        elif kind in ("error", "turn.failed"):
            detail = event.get("error") if kind == "turn.failed" else event
            if isinstance(detail, dict) and isinstance(detail.get("message"), str):
                diagnostic = detail["message"]
        elif kind in ("item.started", "item.updated", "item.completed"):
            item = event.get("item")
            if not isinstance(item, dict):
                continue
            if item.get("type") in ("command_execution", "mcp_tool_call", "web_search", "dynamic_tool_call"):
                stage = "waiting" if kind == "item.completed" else "tool"
            elif item.get("type") in ("reasoning", "agent_message"):
                stage = "response"
    return stage, diagnostic


def run_review_cli(args, *, input, cwd, current, env=None, progress=None, timeout=None):
    if not current():
        return None
    events_path = cwd / "events.jsonl"
    # File-backed streams keep cancellation responsive when stdin goes unread or a helper inherits stderr.
    with (tempfile.TemporaryFile(dir=cwd) as prompt, tempfile.TemporaryFile(dir=cwd) as errors,
          events_path.open("wb") as output, events_path.open("rb") as events):
        prompt.write(input)
        prompt.seek(0)
        with subprocess.Popen(args, stdin=prompt, stdout=output, stderr=errors,
                              cwd=cwd, env=env, creationflags=HIDDEN) as process:
            job = own_review_process(process)
            deadline = time.monotonic() + timeout if timeout is not None else None
            diagnostic = ""
            try:
                if progress:
                    progress("starting")
                while current():
                    stage, reported = read_review_events(events)
                    diagnostic = reported or diagnostic
                    if progress and stage:
                        progress(stage)
                    wait = 0.5
                    if deadline is not None:
                        left = deadline - time.monotonic()
                        if left <= 0:
                            raise subprocess.TimeoutExpired(args, timeout)
                        wait = min(wait, left)
                    try:
                        process.wait(timeout=wait)
                    except subprocess.TimeoutExpired:
                        continue
                    size = errors.seek(0, os.SEEK_END)
                    end = min(size, 256 * 1024)
                    errors.seek(size - end)
                    stderr = errors.read(end)
                    if process.returncode:
                        _, reported = read_review_events(events)
                        diagnostic = reported or diagnostic
                        if diagnostic:
                            stderr += ("\nError: " + " ".join(diagnostic.splitlines())).encode("utf-8")
                    return subprocess.CompletedProcess(args, process.returncode, stderr=stderr)
            finally:
                if job:
                    ctypes.windll.kernel32.CloseHandle(job)
                if process.poll() is None:
                    process.kill()
    return None


def review(exe, work, images, prompt, model, effort, *, provider="", gateway=None,
           current=lambda: True, progress=None, timeout=None):
    result_file = work / "result.json"
    args = [str(exe), "exec"]
    if model:
        args.extend(["--model", model])
    if effort:
        args.extend(["--config", f'model_reasoning_effort="{effort}"'])
    args += [
        *provider_args(provider), "--json", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
        "--output-schema", str(SCHEMA), "--output-last-message", str(result_file),
    ]
    for image in images:
        args.extend(["--image", str(image)])
    options = dict(input=prompt.encode("utf-8"), cwd=work, current=current)
    if progress:
        options["progress"] = progress
    if gateway:
        options["env"] = gateway_environment(work, Path(exe), *gateway)
    if timeout is not None:
        options["timeout"] = timeout
    result = run_review_cli(args + ["-"], **options)
    if not gateway and result is not None and result.returncode and current():
        override = compatible_catalog_args(result.stderr.decode("utf-8", "replace"), work, effort)
        if override:
            result = run_review_cli(args + override + ["-"], **options)
    if result is None:
        return None
    if result.returncode:
        stderr = result.stderr.replace(gateway[1].encode("ascii"), b"[API Key]") if gateway else result.stderr
        raise RuntimeError(f"Codex 退出码 {result.returncode}。" + review_failure_detail(stderr))
    return validate_report(read_json(result_file))


def analyze(exe, shot, project, folder, current=lambda: True, *, gateway=None, progress=None):
    with tempfile.TemporaryDirectory(prefix="lqa-review-") as temp:
        work = Path(temp)
        crop = shot.get("crop")
        if crop:
            images = [(shot["marked"], "cropped.png")]
        else:
            images = [(shot["original"], "original" + Path(shot["original"]).suffix)]
            if shot["marked"]:
                images.append((shot["marked"], "annotated.png"))
        attachments = []
        for source, name in images:
            attachment = work / name
            shutil.copyfile(folder / source, attachment)
            attachments.append(attachment)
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
        return review(exe, work, attachments, prompt, shot.get("analysisModel", DEFAULT_MODEL),
                      shot.get("reasoningEffort", DEFAULT_REASONING_EFFORT), provider=shot.get("modelProvider", ""),
                      gateway=gateway, current=current, progress=progress)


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
        self.gateway_setup = threading.Lock()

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

    def connect_gateway(self, form):
        initial = self.store.config
        base_url, key = gateway_credentials(form, initial.get("customGateway", {}))
        model, effort = form.get("analysisModel"), form.get("reasoningEffort")
        if not valid_model_id(model):
            raise ValueError("请先拉取模型并选择分析模型。")
        if not isinstance(effort, str) or (effort and effort not in MODEL_EFFORTS):
            raise ValueError("请选择有效的推理强度。")
        if not self.gateway_setup.acquire(blocking=False):
            raise Conflict("另一个窗口正在准备 Codex 或测试网关，请稍候。")
        try:
            exe, source = gateway_executable(self.store.root)
            if not exe:
                exe = prepare_codex(self.store.root)
            with tempfile.TemporaryDirectory(prefix="lqa-gateway-test-") as temp:
                try:
                    result = review(exe, Path(temp), [ASSETS / "gateway-test.png"],
                                    "这是一张合成测试图。请在 summary 中简述图中的图形，issues 返回空数组。",
                                    model, effort, provider=MANAGED_PROVIDER, gateway=(base_url, key),
                                    current=lambda: not self.stop.is_set(), timeout=GATEWAY_TEST_TIMEOUT)
                except subprocess.TimeoutExpired:
                    raise ValueError(f"网关测试在 {GATEWAY_TEST_TIMEOUT // 60} 分钟内没有返回结果，请稍后重试。") from None
                except (OSError, ValueError, RuntimeError) as exc:
                    reason = str(exc).replace(key, "[API Key]")
                    hint = review_error_hint(reason, MANAGED_PROVIDER, effort, setup=True)
                    if not hint:
                        hint = "请检查网关的流式 /responses、图片输入和所选模型强度。"
                    if source == "local" and "unexpected argument" in reason.lower():
                        hint = "本机 Codex CLI 可能版本过旧，请更新后再试。"
                    raise ValueError("合成截图测试失败。" + hint + "\n" + reason) from None
            if result is None or self.stop.is_set():
                raise ValueError("工作台正在退出，请重新启动后测试。")
            saved = {"baseUrl": base_url, "key": protect_key(key), "model": model, "effort": effort}
            with self.lock:
                fields = ("agent", "modelProvider", "analysisModel", "reasoningEffort", "customGateway")
                if any(self.store.config.get(field) != initial.get(field) for field in fields):
                    raise Conflict("测试期间 Codex 设置已在另一窗口更新，请确认后重新测试。")
                self.store.save_config(agent=True, modelProvider=MANAGED_PROVIDER, analysisModel=model,
                                       reasoningEffort=effort, customGateway=saved)
                self.status = "gateway"
                self.next_check = 0
                self.wake.set()
        finally:
            self.gateway_setup.release()

    def connect(self):
        if self.store.config["modelProvider"] == MANAGED_PROVIDER:
            saved = self.store.config.get("customGateway", {})
            return self.connect_gateway({"baseUrl": saved.get("baseUrl"), "analysisModel": saved.get("model"),
                                         "reasoningEffort": saved.get("effort", "")})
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

    def disconnect(self):
        with self.lock:
            self.store.save_config(agent=False)
            self.status = "disconnected"
            self.wake.set()

    def next_job(self):
        with self.lock:
            config = self.store.config
            if not config["agent"]:
                self.status = "disconnected"
                return None
            gateway = config.get("customGateway", {}) if config["modelProvider"] == MANAGED_PROVIDER else None
            if time.monotonic() >= self.next_check or self.status == "disconnected":
                if gateway is not None:
                    self.exe, _ = gateway_executable(self.store.root)
                    self.status = "gateway" if self.exe else "runtime_missing"
                else:
                    self.exe = codex_executable()
                    self.status = check_login(self.exe, config["modelProvider"])
                self.next_check = time.monotonic() + (25 if self.status in ("ready", "gateway") else 4)
            if self.status in ("ready", "gateway"):
                job = self.store.claim()
                if job:
                    return (*job, self.exe, gateway)
            return None

    def run(self):
        while not self.stop.is_set():
            try:
                job = self.next_job()
                if job:
                    shot, project, exe, saved_gateway = job
                    try:
                        gateway = gateway_credentials(saved_gateway, saved_gateway) if saved_gateway is not None else None
                        ident, revision = shot["id"], shot["revision"]
                        report = analyze(exe, shot, project, self.store.folder(shot),
                                         lambda: not self.stop.is_set() and self.store.is_running(ident, revision),
                                         gateway=gateway, progress=lambda stage: self.store.review_stage(ident, revision, stage))
                        if report is not None:
                            self.store.complete(ident, revision, report)
                    except Exception as exc:
                        if not isinstance(exc, (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired)):
                            logging.exception("处理截图分析结果失败")
                        self.store.complete(shot["id"], shot["revision"], error=(str(exc) or "处理截图分析结果失败。")[:450])
                        self.next_check = 0
                    continue
            except Exception:
                logging.exception("后台分析暂时中断")
            self.wake.wait(1)
            self.wake.clear()
