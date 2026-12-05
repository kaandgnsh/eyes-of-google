"""Terminal favorileri için yerel ve taşınabilir JSON arşivi."""

from library import backup_json, merge_entries, read_backup
from terminal_storage import data_directory, locked_file, write_text


def load_backup(path):
    return read_backup(path.read_text(encoding="utf-8-sig"))


def save_backup(path, entries, *, overwrite=False):
    write_text(path, backup_json(entries), overwrite=overwrite)


class TerminalFavorites:
    def __init__(self, path=None):
        self.path = (
            path if path is not None else data_directory() / "terminal-favorites.json"
        )
        self.legacy_path = (
            data_directory(legacy=True) / self.path.name if path is None else None
        )

    def load(self):
        for path in (self.path, self.legacy_path):
            if path is not None:
                try:
                    return load_backup(path)
                except FileNotFoundError:
                    continue
        return {}

    def update(self, change):
        with locked_file(self.path):
            current = self.load()
            changed = change(current)
            if changed != current:
                save_backup(self.path, changed, overwrite=True)
            return changed

    def save(self, name, favorite, previous):
        def change(current):
            if current.get(name) != previous:
                raise ValueError("Favori başka bir oturumda değişti. Yeniden seç.")
            return {**current, name: favorite}

        self.update(change)

    def remove(self, name, previous):
        def change(current):
            if current.get(name) != previous:
                raise ValueError("Favori başka bir oturumda değişti. Yeniden seç.")
            return {key: value for key, value in current.items() if key != name}

        self.update(change)

    def import_backup(self, path):
        incoming = load_backup(path)
        added = 0

        def change(current):
            nonlocal added
            merged = merge_entries(current, incoming)
            added = len(merged) - len(current)
            return merged

        self.update(change)
        return added
