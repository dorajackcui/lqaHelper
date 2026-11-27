"""Hand an explicit ShareX thumbnail click to one workbench tab."""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from urllib.parse import urlsplit


class PreviewRequests:
    def __init__(self):
        self.changed = threading.Condition()
        self.sequence = 0
        self.pending = None
        self.claimed = 0
        self.expires = self.opening_until = 0

    def open(self, shot, timeout=1.5):
        with self.changed:
            self.sequence += 1
            sequence = self.sequence
            self.pending = {"sequence": sequence, "shot": shot}
            self.expires = time.monotonic() + 30
            self.changed.notify_all()
            self.changed.wait_for(lambda: self.claimed == sequence or self.sequence != sequence, timeout)
            if self.sequence != sequence:
                return "queued"
            if self.claimed == sequence:
                return "focus"
            if time.monotonic() < self.opening_until:
                return "queued"
            # Later clicks can switch the first tab while the browser is starting.
            self.opening_until = time.monotonic() + 12
            return "launch"

    def next(self, timeout=20):
        with self.changed:
            ready = self.changed.wait_for(lambda: self.pending and time.monotonic() < self.expires, timeout)
            return self.pending if ready else None

    def claim(self, sequence):
        with self.changed:
            if not self.pending or sequence != self.sequence or time.monotonic() >= self.expires:
                return False
            self.claimed = sequence
            self.pending = None
            self.opening_until = 0
            self.changed.notify_all()
            return True

    def unclaimed(self, timeout):
        with self.changed:
            self.changed.wait_for(lambda: self.pending is None, timeout)
            if self.pending and time.monotonic() < self.expires:
                return self.pending["shot"]


WINDOW_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "preview-window.ps1"


def window_command(*args):
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return [str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
            "-File", str(WINDOW_SCRIPT), *map(str, args)]


def install_preview_link(path, base):
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    interpreter = pythonw if pythonw.is_file() else sys.executable
    command = window_command("-Shortcut", path, "-Interpreter", interpreter, "-Relay", Path(__file__).resolve(), "-Base", base)
    try:
        subprocess.run(command, check=True, timeout=10, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        raise OSError("无法准备缩略图点击操作，请重新启动工作台。") from exc


def focus_window(title, *options):
    try:
        result = subprocess.run(window_command("-Title", title, *options), timeout=5,
                                creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def open_preview(base, url):
    if not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", base):
        return
    link = urlsplit(url)
    if link.scheme not in ("http", "https") or not link.netloc:
        return
    if (link.scheme, link.netloc) != ("http", urlsplit(base).netloc):
        webbrowser.open(url)  # Other links in the ShareX tray, such as its help page.
        return
    shot = re.fullmatch(r"shot=([a-f0-9]{32})", link.fragment)
    if link.path != "/" or link.query or not shot:
        return
    shot = shot[1]
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def post(path, fields):
        req = urllib.request.Request(base + "/api/preview/" + path, data=json.dumps(fields).encode(),
                                     headers={"X-LQA-UI": "1", "Content-Type": "application/json"})
        with client.open(req, timeout=6) as response:
            return json.load(response)

    action = post("open", {"id": shot})["action"]
    if action == "launch":
        # A suspended browser tab may only resume its listener once it is selected.
        port = urlsplit(base).port
        title = "LQA Helper" if port == 47628 else f"LQA Helper ({port})"
        woke = focus_window(title, "-Existing")
        latest = post("launch", {"wokeTab": woke})["shot"]
        if latest:
            webbrowser.open(base + "/#shot=" + latest)
    elif action == "focus":
        focus_window("LQA Helper - " + shot[:8])


if __name__ == "__main__" and len(sys.argv) == 3:
    open_preview(*sys.argv[1:])
