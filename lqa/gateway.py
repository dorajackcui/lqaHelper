"""Credentials, discovery and process isolation for a workbench-managed gateway."""
import base64
import ctypes
import http.client
import json
import os
import urllib.error
import urllib.request
from ctypes import wintypes
from urllib.parse import urlsplit


MANAGED_PROVIDER = "lqa-custom-gateway"
API_KEY_ENV = "LQA_GATEWAY_API_KEY"
RUNTIME_ENV = {
    "ALL_PROXY", "APPDATA", "COMSPEC", "CURL_CA_BUNDLE", "HTTP_PROXY", "HTTPS_PROXY", "LOCALAPPDATA",
    "NO_PROXY", "PATH", "PATHEXT", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "PSMODULEPATH",
    "REQUESTS_CA_BUNDLE", "SSL_CERT_DIR", "SSL_CERT_FILE", "SYSTEMDRIVE", "SYSTEMROOT", "TEMP", "TMP",
    "USERDOMAIN", "USERNAME", "USERPROFILE", "WINDIR",
}


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def crypt_key(raw, operation):
    if os.name != "nt":
        raise ValueError("自定义网关的 Key 需要用 Windows 加密保存。")
    source = ctypes.create_string_buffer(raw)
    value = Blob(len(raw), ctypes.addressof(source))
    result = Blob()
    crypt = getattr(ctypes.windll.crypt32, operation)
    if not crypt(ctypes.byref(value), None, None, None, None, 1, ctypes.byref(result)):
        raise ValueError("无法使用当前 Windows 账户读写这个 Key，请重新填写。")
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def protect_key(key):
    return base64.b64encode(crypt_key(key.encode("ascii"), "CryptProtectData")).decode("ascii")


def unlock_key(saved):
    return crypt_key(base64.b64decode(saved, validate=True), "CryptUnprotectData").decode("ascii")


def gateway_address(value):
    if not isinstance(value, str):
        raise ValueError("请输入网关的 Base URL。")
    url = value.strip().rstrip("/")
    try:
        parsed = urlsplit(url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None
                or "?" in url or "#" in url or not all(32 < ord(char) < 127 for char in url)
                or parsed.port == 0 or parsed.path.endswith(("/models", "/responses", "/chat/completions"))):
            raise ValueError
    except ValueError as exc:
        raise ValueError("请输入带 http:// 或 https:// 的 API Base URL，例如 https://gateway.example.com/v1。") from exc
    return url


def gateway_credentials(form, saved):
    base_url = gateway_address(form.get("baseUrl"))
    key = form.get("apiKey", "")
    if not isinstance(key, str):
        raise ValueError("请输入网关的 API Key。")
    key = key.strip()
    if not key and base_url == saved.get("baseUrl") and saved.get("key"):
        key = unlock_key(saved["key"])
    if not key or not all(32 < ord(char) < 127 for char in key):
        raise ValueError("请输入网关的 API Key。")
    return base_url, key


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def gateway_models(base_url, key):
    req = urllib.request.Request(base_url + "/models", headers={"Authorization": "Bearer " + key,
                                                                 "Accept": "application/json"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=15) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            message = "网关拒绝了读取模型列表，请检查 Key 和模型访问权限。"
        elif exc.code == 404 or 300 <= exc.code < 400:
            message = "该地址的 /models 无法访问，请确认公司提供的最终 Base URL。"
        else:
            message = f"网关的模型列表请求失败（HTTP {exc.code}），请稍后重试。"
        raise ValueError(message) from None
    except (OSError, http.client.HTTPException):
        raise ValueError("未能连接网关，请检查 Base URL、网络或代理后重试。") from None
    except (ValueError, UnicodeError):
        raise ValueError("网关的 /models 返回了无法读取的模型数据。") from None
    rows = (data.get("models") if "models" in data else data.get("data")) if isinstance(data, dict) else None
    models = {}
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict):
            continue
        model = row.get("slug") or row.get("id")
        if not valid_model_id(model):
            continue
        modalities = row.get("input_modalities")
        if row.get("visibility") in ("hide", "hidden") or (isinstance(modalities, list) and "image" not in modalities):
            continue
        levels = row.get("supported_reasoning_levels")
        if isinstance(levels, list):
            levels = [level.get("effort") if isinstance(level, dict) else level for level in levels]
            levels = list(dict.fromkeys(level for level in levels if isinstance(level, str)))
        else:
            levels = None
        models[model] = {"id": model, "levels": levels}
    if not models:
        raise ValueError("网关没有返回可用的截图分析模型，请检查 Key 的模型访问权限。")
    return list(models.values())


def valid_model_id(model):
    return (isinstance(model, str) and 0 < len(model) <= 256 and not model.startswith("-")
            and all(char.isprintable() and not char.isspace() for char in model))


def gateway_environment(work, exe, base_url, key):
    home = work / "codex-home"
    home.mkdir()
    config = (
        f'model_provider = "{MANAGED_PROVIDER}"\n'
        'approval_policy = "never"\nweb_search = "disabled"\n'
        f'[model_providers.{MANAGED_PROVIDER}]\nname = "LQA Helper Gateway"\n'
        f'base_url = {json.dumps(base_url)}\nenv_key = "{API_KEY_ENV}"\nwire_api = "responses"\n'
        '[shell_environment_policy]\nignore_default_excludes = false\n'
        f'exclude = ["{API_KEY_ENV}"]\n'
    )
    (home / "config.toml").write_text(config, encoding="utf-8")
    env = {name: value for name, value in os.environ.items() if name.upper() in RUNTIME_ENV}
    env.update(CODEX_HOME=str(home), LQA_GATEWAY_API_KEY=key)
    bundled_path = exe.parent.parent / "codex-path"
    if bundled_path.is_dir():
        env["PATH"] = str(bundled_path) + os.pathsep + env.get("PATH", "")
    return env
