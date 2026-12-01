"""Read model choices from the same user configuration as the local Codex CLI."""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # System Python 3.10
    from vendor import tomli as tomllib


DEFAULT_MODEL = "gpt-6.2-sol"
EXTENDED_EFFORTS = ("max", "ultra")
EFFORT_VARIANTS_ERROR = re.compile(
    r"unknown variant `(?:max|ultra)`, expected one of ((?:`[a-z]+`, )*`[a-z]+`)"
)
CATALOG_PARSE_ERROR = re.compile(
    r"^(?:WARNING: [^\r\n]*\r?\n)*Error(?: loading configuration)?:"
    r" failed to parse model_catalog_json path `([^`\r\n]+)` as JSON:",
)


def codex_config():
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    path = home / "config.toml"
    if not path.is_file():
        return home, {}
    try:
        with path.open("rb") as source:
            config = tomllib.load(source)
        profile = config.get("profile")
        if isinstance(profile, str) and Path(profile).name == profile:
            override = config.get("profiles", {}).get(profile, {})
            profile_file = home / (profile + ".config.toml")
            if profile_file.is_file():
                with profile_file.open("rb") as source:
                    override = tomllib.load(source)
            providers = {**config.get("model_providers", {}), **override.get("model_providers", {})}
            config.update(override, model_providers=providers)
        return home, config
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError("无法读取本机 Codex 配置，请检查 config.toml 后重新打开设置。") from exc


def provider_args(provider):
    return ["--config", "model_provider=" + json.dumps(provider, ensure_ascii=False)] if provider else []


def reported_reasoning_levels(detail):
    match = EFFORT_VARIANTS_ERROR.search(detail)
    if not match:
        return ()
    levels = tuple(re.findall(r"`([a-z]+)`", match[1]))
    return levels if {"low", "medium", "high"}.issubset(levels) else ()


def compatible_catalog_args(error, work, effort=None):
    """Override a rejected catalog for this invocation using the CLI's reported enum values."""
    error = error.lstrip()
    failure = CATALOG_PARSE_ERROR.match(error)
    if not failure:
        return []
    levels = reported_reasoning_levels(error[failure.end():].partition("\n")[0])
    if not levels or (effort is not None and effort not in levels):
        return []
    incompatible = tuple(level for level in EXTENDED_EFFORTS if level not in levels)
    try:
        home, config = codex_config()
        catalog = config.get("model_catalog_json")
        if not isinstance(catalog, str):
            return []
        path = home / Path(catalog).expanduser()
        if path.resolve() != Path(failure[1]).resolve():
            return []
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not isinstance(data.get("models"), list):
            return []
        changed = False
        for model in data["models"]:
            if not isinstance(model, dict):
                continue
            options = model.get("supported_reasoning_levels", [])
            if not isinstance(options, list):
                continue
            allowed = [
                option for option in options
                if not isinstance(option, dict) or option.get("effort") not in incompatible
            ]
            if allowed != options:
                model["supported_reasoning_levels"] = allowed
                changed = True
            if model.get("default_reasoning_level") in incompatible:
                advertised = [option.get("effort") for option in allowed if isinstance(option, dict)]
                model["default_reasoning_level"] = next((level for level in reversed(levels) if level in advertised), None)
                changed = True
        if not changed:
            return []
        override_path = work / "lqa-compatible-models.json"
        override_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError, RuntimeError):
        return []
    return ["--config", "model_catalog_json=" + json.dumps(str(override_path), ensure_ascii=False)]


def model_options(exe, provider=""):
    home, config = codex_config()
    providers = config.get("model_providers", {})
    choices = [{"id": key, "name": item.get("name") or key} for key, item in providers.items()]
    active = config.get("model_provider") or "openai"
    models = {}
    message = ""
    try:
        catalog = config.get("model_catalog_json")
        if catalog:
            with (home / Path(catalog).expanduser()).open(encoding="utf-8-sig") as source:
                data = json.load(source)
        elif exe:
            # Run outside any project, matching the screenshot worker's configuration scope.
            with tempfile.TemporaryDirectory(prefix="lqa-models-") as work:
                result = subprocess.run([exe, "debug", "models", *provider_args(provider)], cwd=work,
                                        capture_output=True, timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if result.returncode:
                raise ValueError
            data = json.loads(result.stdout)
        else:
            data = {}
            message = "安装 Codex CLI 后，重新打开设置即可读取模型目录。"
        for row in data.get("models", []):
            if not isinstance(row, dict):
                continue
            key = row.get("slug")
            if not isinstance(key, str) or not key or row.get("visibility") in ("hide", "hidden"):
                continue
            if row.get("input_modalities") and "image" not in row["input_modalities"]:
                continue
            levels = [level.get("effort") for level in row.get("supported_reasoning_levels", [])
                      if isinstance(level, dict) and isinstance(level.get("effort"), str)]
            models[key] = dict(id=key, name=row.get("display_name") or key, levels=levels,
                               defaultEffort=row.get("default_reasoning_level"))
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        message = "暂时读不到 Codex 模型目录。可以跟随 Codex 默认模型，或检查目录配置后重新打开设置。"
    return dict(providers=choices, defaultProvider=active, defaultModel=config.get("model") or "",
                models=list(models.values()), notice=message)


def route_status(provider):
    """Custom gateway credentials are resolved by Codex at request time."""
    try:
        _, config = codex_config()
    except ValueError:
        return "route_unavailable"
    entry = config.get("model_providers", {}).get(provider or config.get("model_provider"))
    if entry is None:
        return "route_missing" if provider else None
    if entry.get("requires_openai_auth"):
        return None
    if entry.get("env_key") and not os.environ.get(entry["env_key"]):
        return "route_key_missing"
    return "gateway"
