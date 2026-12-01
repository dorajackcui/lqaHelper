"""Prepare the official Windows Codex runtime when the custom gateway is enabled."""
import hashlib
import os
import platform
import tempfile
import urllib.request
import zipfile
from pathlib import Path


VERSION = "0.172.0"
RUNTIME_URL = (
    "https://files.pythonhosted.org/packages/98/11/35b96366d6df0c80767acc00e1926c376a68a44fcf29ff3e125432e28e5a/"
    "openai_codex_cli_bin-0.172.0-py3-none-win_amd64.whl"
)
RUNTIME_SHA256 = "0fc2b9270aff7b8ec213903a38a36bfd2d6fbe4017ed33f52d285b9cde74f3c8"
RUNTIME_BYTES = 210_018_288
EXECUTABLE = "bin/codex.exe"
COMPONENTS = (
    EXECUTABLE, "bin/codex-exec-server.exe", "bin/codex-code-mode-host.exe",
    "codex-path/rg.exe", "codex-package.json",
    "codex-resources/codex-command-runner.exe", "codex-resources/codex-windows-sandbox-setup.exe",
)


def installation(root):
    return root / "cache" / "codex" / VERSION


def installed_codex(root):
    directory = installation(root)
    if all((directory / component).is_file() for component in COMPONENTS):
        return directory / EXECUTABLE
    return None


def prepare_codex(root):
    exe = installed_codex(root)
    if exe:
        return exe
    if os.name != "nt" or platform.machine().lower() not in ("amd64", "x86_64"):
        raise ValueError("自定义网关的 Codex 运行时需要 Windows x64。")
    directory = installation(root)
    try:
        directory.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="download-", dir=directory.parent) as staging:
            staging = Path(staging)
            wheel = staging / "runtime.whl"
            digest = hashlib.sha256()
            size = 0
            with urllib.request.urlopen(RUNTIME_URL, timeout=40) as response, wheel.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    size += len(chunk)
                    if size > RUNTIME_BYTES:
                        raise ValueError("Codex 下载文件大小异常，请重试。")
                    digest.update(chunk)
                    output.write(chunk)
            if size != RUNTIME_BYTES or digest.hexdigest() != RUNTIME_SHA256:
                raise ValueError("Codex 下载文件校验失败，请重试。")
            with zipfile.ZipFile(wheel) as archive:
                for component in COMPONENTS:
                    archive.extract("codex_cli_bin/" + component, staging)
            prepared = staging / "codex_cli_bin"
            if directory.exists() and not installed_codex(root):
                directory.rename(staging / "incomplete")
            try:
                prepared.rename(directory)
            except OSError:
                if not installed_codex(root):
                    raise
        return directory / EXECUTABLE
    except (OSError, zipfile.BadZipFile, KeyError) as exc:
        raise ValueError("未能准备 Codex 运行时。请检查剩余磁盘空间以及对 files.pythonhosted.org 的访问后重试。") from exc
