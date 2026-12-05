"""Terminalin yerel arşiv ve çıktı dosyalarını güvenli biçimde yaz."""

import fcntl
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from branding import APP_NAME


def data_directory(*, legacy=False):
    directory = Path(
        os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    )
    if not directory.is_absolute():
        directory = Path.home() / ".local" / "share"
    return directory / ("google-dork-tool" if legacy else APP_NAME)


@contextmanager
def locked_file(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock_path = path.with_suffix(".lock")
    with lock_path.open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def write_text(path, content, *, overwrite=False):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as file:
            temporary = Path(file.name)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        if overwrite:
            temporary.replace(path)
        else:
            os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
