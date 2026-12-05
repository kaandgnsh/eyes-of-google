"""Yerel terminal taslakları ve taşınabilir çalışma alanı."""

from dataclasses import asdict

from branding import PROJECT_EXTENSION
from search import FIELDS, RESULT_LANGUAGES, SEARCH_MODES, GoogleDorkSearch
from terminal_storage import data_directory, locked_file, write_text
from workspace import Draft, merge_project, project_json, read_project


def read_text(path):
    try:
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None


def compare_drafts(first, second):
    labels = {
        "mode": {
            "": "Tümü",
            **{key: label for key, (label, _) in SEARCH_MODES.items()},
        },
        "language": {"": "Fark etmez", **RESULT_LANGUAGES},
    }
    differences = []
    for key, (label, _) in FIELDS.items():
        left, right = first.fields.get(key, ""), second.fields.get(key, "")
        if left != right:
            options = labels.get(key, {})
            differences.append(
                (
                    label,
                    options.get(left, left or "—"),
                    options.get(right, right or "—"),
                )
            )
    return differences


class TerminalWorkspace:
    def __init__(self, path=None):
        self.path = (
            path
            if path is not None
            else data_directory() / f"terminal-workspace{PROJECT_EXTENSION}"
        )
        self.load_error = ""
        self.drafts, self.active = [Draft()], 0
        self.closed = []
        self.original = None
        try:
            self.original = read_text(self.path)
            raw = self.original
            if raw is None and path is None:
                raw = read_text(
                    data_directory(legacy=True) / "terminal-workspace.gdt.json"
                )
            if raw is not None:
                self.drafts, self.active = read_project(raw)
        except (OSError, TypeError, ValueError) as error:
            self.load_error = f"Çalışma alanı okunamadı · {error}"
        self.baseline = project_json(self.drafts, self.active)

    @property
    def current(self):
        return self.drafts[self.active]

    def seed(self, initial):
        fields = {name: value for name, value in asdict(initial).items() if value}
        message = ""
        for key in ("mode", "language"):
            if key in fields:
                label, validator = FIELDS[key]
                try:
                    value = validator(fields.pop(key).strip())
                except ValueError as error:
                    message = f"{label} · {error}"
                    continue
                if value:
                    fields[key] = value
        if fields and self.current.fields != fields:
            draft = Draft(fields)
            if len(self.drafts) == 1 and not self.current.has_content():
                self.drafts[0] = draft
            else:
                self.add(draft)
        return message

    def search(self):
        return GoogleDorkSearch(**self.current.fields)

    def apply_search(self, search):
        self.current.fields = {
            name: value for name, value in asdict(search).items() if value
        }

    def add(self, draft):
        self.active += 1
        self.drafts.insert(self.active, draft)

    def close_current(self):
        removed = self.drafts.pop(self.active)
        if removed.has_content():
            self.closed.append((self.active, removed))
        if not self.drafts:
            self.drafts.append(Draft())
        self.active = min(self.active, len(self.drafts) - 1)

    def reopen(self):
        if not self.closed:
            return False
        index, draft = self.closed.pop()
        if len(self.drafts) == 1 and not self.drafts[0].has_content():
            self.drafts[:] = [draft]
            self.active = 0
        else:
            self.active = min(index, len(self.drafts))
            self.drafts.insert(self.active, draft)
        return True

    def import_project(self, path):
        incoming, active = read_project(path.read_text(encoding="utf-8-sig"))
        self.drafts, self.active, added = merge_project(self.drafts, incoming, active)
        return added

    def export(self):
        return project_json(self.drafts, self.active)

    def save(self):
        current = self.export()
        if current == self.baseline:
            return
        if self.load_error:
            raise ValueError(self.load_error)
        with locked_file(self.path):
            drafts, active = self.drafts, self.active
            latest = read_text(self.path)
            if latest is not None and latest != self.original:
                incoming, _ = read_project(latest)
                drafts, active, _ = merge_project(incoming, drafts, active)
                current = project_json(drafts, active)
            write_text(self.path, current, overwrite=True)
            self.drafts, self.active = drafts, active
            self.original = self.baseline = current
