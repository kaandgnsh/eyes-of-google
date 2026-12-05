"""Linux masaüstü panosuna açık kullanıcı isteğiyle veri yaz."""

import os
import shutil
import subprocess


def clipboard_commands():
    if os.environ.get("WAYLAND_DISPLAY"):
        executable = shutil.which("wl-copy")
        if executable:
            yield (executable, "--type", "text/plain;charset=utf-8")
    if os.environ.get("DISPLAY"):
        executable = shutil.which("xclip")
        if executable:
            yield (executable, "-selection", "clipboard")
        executable = shutil.which("xsel")
        if executable:
            yield (executable, "--clipboard", "--input")


def copy_text(text):
    for command in clipboard_commands():
        try:
            result = subprocess.run(
                command,
                input=text.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            return True
    return False
