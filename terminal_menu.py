"""eyes-of-google için klavyeyle kullanılan terminal menüsü."""

import curses
import sys
import unicodedata
import webbrowser
from dataclasses import asdict, replace
from pathlib import Path

from branding import APP_NAME, PROJECT_EXTENSION
from library import Favorite, backup_json, search_key
from search import (
    FIELDS,
    RESULT_LANGUAGES,
    SEARCH_MODES,
    GoogleDorkSearch,
    format_output,
)
from terminal_clipboard import copy_text
from terminal_commands import CLIPBOARD_ITEMS, FORMATS, find_commands
from terminal_favorites import TerminalFavorites
from terminal_storage import write_text
from terminal_workspace import TerminalWorkspace, compare_drafts
from workspace import Draft

OUTPUT_FILES = {
    "-": "sorgu.txt",
    "url": "baglanti.txt",
    "jsonl": "sorgu.jsonl",
    "csv": "sorgu.csv",
    "markdown": "sorgu.md",
}
FILE_TYPES = (
    "pdf",
    "docx",
    "xlsx",
    "csv",
    "pptx",
    "txt",
    "json",
    "xml",
    "svg",
    "jpg",
    "png",
)
FILTER_FIELDS = (
    "all_words",
    "query",
    "any_words",
    "exclude",
    "site",
    "exclude_sites",
    "title",
    "inurl",
    "intext",
    "date_after",
    "date_before",
    "number_range",
)
TERM_FIELDS = {"query", "all_words", "any_words", "exclude"}

TEMPLATES = {
    "Görsel örnekler": {"all_words": "minimal çalışma odası", "mode": "images"},
    "Video anlatımı": {"all_words": "bisiklet lastiği değiştirme", "mode": "videos"},
    "Güncel haberler": {"all_words": "uzay görevleri", "mode": "news"},
    "Forum tartışmaları": {"all_words": "mekanik klavye önerileri", "mode": "forums"},
    "Ürün arama": {"all_words": "kablosuz kulaklık", "mode": "shopping"},
    "Teknik yardım": {
        "all_words": "Python tutorial",
        "site": "docs.python.org",
        "mode": "web",
    },
    "Açık veri dosyaları": {"site": "data.gov", "filetype": "csv, xlsx"},
}


def cell_width(char):
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def fit(value, width):
    result = []
    remaining = width
    for char in value:
        if not char.isprintable():
            char = " "
        size = cell_width(char)
        if size > remaining:
            break
        result.append(char)
        remaining -= size
    return "".join(result)


def wrap_display(text, width):
    lines = []
    remaining = text
    while remaining:
        part = fit(remaining, width)
        end = max(1, len(part))
        if end < len(remaining):
            gap = part.rfind(" ")
            if gap > 2:
                end = gap
                part = part[:gap]
        lines.append(part)
        remaining = remaining[end:].lstrip()
    return lines or [""]


def move_selection(key, selection, total, page):
    steps = {
        curses.KEY_UP: -1,
        curses.KEY_DOWN: 1,
        curses.KEY_PPAGE: -page,
        curses.KEY_NPAGE: page,
    }
    if key in steps:
        return max(0, min(total - 1, selection + steps[key]))
    if key == curses.KEY_HOME:
        return 0
    if key == curses.KEY_END:
        return total - 1
    return selection


def is_enter(key):
    return key in ("\n", "\r", curses.KEY_ENTER)


class TerminalMenu:
    def __init__(self, screen, search, output, workspace=None):
        self.screen = screen
        self.workspace = workspace if workspace is not None else TerminalWorkspace()
        seed_notice = self.workspace.seed(search)
        self.search = self.workspace.search()
        self.output = output
        self.notice = self.workspace.load_error or seed_notice
        self.favorites = TerminalFavorites()
        self.screen.keypad(True)
        self.cursor(False)

    def cursor(self, visible):
        try:
            curses.curs_set(int(visible))
        except curses.error:
            pass

    def write(self, row, column, text, style=0):
        height, width = self.screen.getmaxyx()
        if 0 <= row < height and 0 <= column < width - 1:
            self.screen.addstr(row, column, fit(text, width - column - 1), style)

    def draw(self, title, hint, detail=()):
        height, width = self.screen.getmaxyx()
        self.screen.erase()
        self.write(0, 2, APP_NAME, curses.A_BOLD)
        self.write(1, 2, title, curses.A_BOLD)
        self.write(2, 2, "─" * max(0, width - 4), curses.A_DIM)
        for row, line in enumerate(detail, height - len(detail) - 2):
            self.write(row, 2, line)
        self.write(height - 1, 2, hint, curses.A_DIM)
        return height, width

    def result(self):
        try:
            return self.search.validated().result()
        except ValueError as error:
            self.notice = str(error)
            return None

    def preview(self):
        try:
            dork, _ = self.search.validated().result()
        except ValueError:
            dork = "Bir arama terimi veya dahil etme filtresi seç."
        return self.notice or f"Sorgu · {dork}"

    def draw_rows(self, options, selected, page, width, first_row=4):
        start = max(0, min(len(options) - page, selected - page + 1))
        label_width = min(31, max(17, width // 2 - 5))
        for index, (label, value) in enumerate(options[start : start + page], start):
            style = curses.A_REVERSE if index == selected else curses.A_NORMAL
            lead = "› " if index == selected else "  "
            text = f"{lead}{label}"
            if value:
                text = f"{lead}{fit(label, label_width):<{label_width}}  {value}"
            self.write(first_row + index - start, 2, text, style)
        if len(options) > page:
            count = f"{selected + 1}/{len(options)}"
            self.write(1, width - len(count) - 3, count, curses.A_DIM)

    def choose(
        self,
        title,
        rows,
        selected=0,
        detail=None,
        space=False,
        *,
        shortcuts=(),
        hint=None,
    ):
        if hint is None:
            hint = (
                "↑↓ Gezin   Boşluk İşaretle   Enter Seç   Esc Geri"
                if space
                else "↑↓ Gezin   Enter Seç   Esc Geri"
            )
        while True:
            options = rows() if callable(rows) else rows
            selected = min(selected, len(options) - 1)
            footer = (detail(),) if detail else ()
            height, width = self.draw(title, hint, footer)
            if height < 10 or width < 34:
                self.write(4, 2, "Terminal penceresini büyüt.")
                self.screen.refresh()
                if self.screen.get_wch() in ("\x1b", "q"):
                    return None, selected
                continue
            page = max(1, height - 6 - len(footer))
            self.draw_rows(options, selected, page, width)
            self.screen.refresh()

            key = self.screen.get_wch()
            if isinstance(key, str):
                key = key.lower()
            if key in ("\x1b", "q"):
                return None, selected
            if key in shortcuts:
                return key, selected
            if is_enter(key) or (space and key == " "):
                return ("space" if key == " " else "enter"), selected
            selected = move_selection(key, selected, len(options), page)

    def edit(self, title, value):
        chars = list(value)
        caret = len(chars)
        self.cursor(True)
        try:
            while True:
                height, width = self.draw(
                    title, "Enter Kaydet   Esc Vazgeç   Ctrl+U Temizle"
                )
                if height < 10 or width < 34:
                    self.write(4, 2, "Terminal penceresini büyüt.")
                    self.screen.refresh()
                    if self.screen.get_wch() == "\x1b":
                        return None
                    continue
                available = width - 6
                before = sum(cell_width(char) for char in chars[:caret])
                start = 0
                while before >= available and start < caret:
                    before -= cell_width(chars[start])
                    start += 1
                self.write(4, 2, "› " + fit("".join(chars[start:]), available))
                self.screen.move(4, 4 + before)
                self.screen.refresh()
                key = self.screen.get_wch()
                if key == "\x1b":
                    return None
                if is_enter(key):
                    return "".join(chars)
                if key in (curses.KEY_BACKSPACE, "\b", "\x7f") and caret:
                    caret -= 1
                    del chars[caret]
                elif key == curses.KEY_DC and caret < len(chars):
                    del chars[caret]
                elif key == curses.KEY_LEFT:
                    caret = max(0, caret - 1)
                elif key == curses.KEY_RIGHT:
                    caret = min(len(chars), caret + 1)
                elif key == curses.KEY_HOME:
                    caret = 0
                elif key == curses.KEY_END:
                    caret = len(chars)
                elif key == "\x15":
                    chars.clear()
                    caret = 0
                elif isinstance(key, str) and key.isprintable():
                    chars.insert(caret, key)
                    caret += 1
        finally:
            self.cursor(False)

    def set_field(self, field, value):
        if value is None:
            return
        label, validate = FIELDS[field]
        try:
            cleaned = validate(value.strip()) if value.strip() else ""
        except ValueError as error:
            self.notice = f"{label} · {error}"
        else:
            self.search = replace(self.search, **{field: cleaned})

    def edit_field(self, field):
        self.set_field(field, self.edit(FIELDS[field][0], getattr(self.search, field)))

    def filter_menu(self):
        selected = 0
        while True:
            rows = [
                (FIELDS[key][0], getattr(self.search, key)) for key in FILTER_FIELDS
            ]
            action, selected = self.choose(
                "Sorgu ve filtreler", rows, selected, self.preview
            )
            if action is None:
                return
            self.notice = ""
            self.edit_field(FILTER_FIELDS[selected])

    def select_option(self, title, options, current):
        values = list(options)
        selected = values.index(current) if current in options else 0
        rows = [
            (f"{'●' if key == current else '○'} {options[key]}", "") for key in values
        ]
        action, index = self.choose(title, rows, selected)
        return values[index] if action else None

    def command_menu(self):
        query = ""
        selected = 0
        self.cursor(True)
        try:
            while True:
                hits = find_commands(query)
                height, width = self.draw(
                    "Komut ara", "Yaz Filtrele   ↑↓ Gezin   Enter Seç   Esc Geri"
                )
                if height < 11 or width < 36:
                    self.write(4, 2, "Terminal penceresini büyüt.")
                    self.screen.refresh()
                    if self.screen.get_wch() == "\x1b":
                        return None
                    continue
                available = width - 7
                visible = fit(query[::-1], available)[::-1]
                self.write(
                    4, 2, f"› {visible}" if query else "› Ör. video, site, dil, pano"
                )
                page = max(1, height - 8)
                self.draw_rows(
                    [(label, hint) for _, label, hint in hits],
                    selected,
                    page,
                    width,
                    first_row=6,
                )
                if not hits:
                    self.write(6, 2, "Eşleşen komut yok.")
                self.screen.move(4, 4 + sum(cell_width(char) for char in visible))
                self.screen.refresh()

                key = self.screen.get_wch()
                if key == "\x1b":
                    return None
                if is_enter(key) and hits:
                    return hits[selected][0]
                if key in (curses.KEY_BACKSPACE, "\b", "\x7f"):
                    query = query[:-1]
                    selected = 0
                elif key == "\x15":
                    query = ""
                    selected = 0
                elif isinstance(key, str) and key.isprintable():
                    query += key
                    selected = 0
                else:
                    selected = move_selection(key, selected, max(1, len(hits)), page)
        finally:
            self.cursor(False)

    def clipboard_menu(self):
        action, selected = self.choose(
            "Panoya kopyala", [(label, "") for label in CLIPBOARD_ITEMS.values()]
        )
        if action:
            self.copy_result(list(CLIPBOARD_ITEMS)[selected])

    def copy_result(self, kind):
        try:
            search = self.search.validated()
        except ValueError as error:
            self.notice = str(error)
            return
        dork, url = search.result()
        values = {
            "query": (dork, "Sorgu panoya kopyalandı."),
            "link": (url, "Bağlantı panoya kopyalandı."),
            "command": (search.shell_command(), "Terminal komutu panoya kopyalandı."),
        }
        value, success = values[kind]
        if copy_text(value):
            self.notice = success
        else:
            self.notice = "Panoya erişilemedi. Bağlantıyı veya sorguyu çıktı olarak al."

    def confirm(self, title, accept):
        action, selected = self.choose(title, (("Vazgeç", ""), (accept, "")))
        return action is not None and selected == 1

    def template_menu(self):
        templates = [
            (name, GoogleDorkSearch(**fields)) for name, fields in TEMPLATES.items()
        ]
        rows = [(name, search.build_dork()) for name, search in templates]
        action, selected = self.choose("Şablonlar", rows)
        if action is not None:
            name, self.search = templates[selected]
            self.notice = f"Şablon yüklendi · {name}"

    def save_favorite(self, entries):
        try:
            search = self.search.validated()
        except ValueError as error:
            self.notice = str(error)
            return
        suggested = (
            search.query
            or search.all_words
            or search.any_words
            or search.site
            or search.build_dork()
        )
        name = self.edit("Favori adı", suggested)
        if name is None:
            return
        name = name.strip()
        if not name or not name.isprintable():
            self.notice = "Geçerli bir favori adı gir."
            return
        previous = entries.get(name)
        if previous is not None:
            if previous.search == search:
                self.notice = f"Favori zaten kayıtlı · {name}"
                return
            if not self.confirm("Aynı adlı favori var", "Favoriyi güncelle"):
                return
        favorite = replace(previous, search=search) if previous else Favorite(search)
        try:
            self.favorites.save(name, favorite, previous)
        except (OSError, TypeError, ValueError) as error:
            self.notice = f"Favori kaydedilemedi · {error}"
        else:
            self.notice = f"Favori kaydedildi · {name}"

    def favorite_detail(self, name, favorite):
        filters = {
            field: value
            for field, value in asdict(favorite.search).items()
            if field not in TERM_FIELDS
        }
        rows = [("Sorguyu aç", favorite.search.build_dork())]
        if any(filters.values()):
            rows.append(("Sadece filtreleri uygula", "Mevcut arama terimlerini koru"))
        rows.append(("Favoriyi sil", ""))
        details = " · ".join((*favorite.tags, " ".join(favorite.note.split())))
        action, selected = self.choose(name, rows, detail=lambda: details.strip(" ·"))
        if action is None:
            return False
        if selected == 0:
            self.search = replace(favorite.search)
            self.notice = f"Favori açıldı · {name}"
            return True
        if rows[selected][0] == "Sadece filtreleri uygula":
            self.search = replace(self.search, **filters)
            self.notice = f"Favorinin filtreleri uygulandı · {name}"
            return True
        if self.confirm("Seçili favori silinsin mi?", "Favoriyi sil"):
            try:
                self.favorites.remove(name, favorite)
            except (OSError, TypeError, ValueError) as error:
                self.notice = f"Favori silinemedi · {error}"
            else:
                self.notice = f"Favori silindi · {name}"
        return False

    def import_favorites(self):
        value = self.edit("İçe aktarılacak JSON dosyasının yolu", "")
        if not value or not value.strip():
            return
        try:
            count = self.favorites.import_backup(Path(value.strip()).expanduser())
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.notice = f"Yedek içe aktarılamadı · {error}"
        else:
            self.notice = (
                f"{count} favori eklendi." if count else "Eklenecek yeni favori yok."
            )

    def export_favorites(self, entries):
        if not entries:
            self.notice = "Dışa aktarılacak favori yok."
            return
        self.export_text(
            "Yedek dosyasının yolu",
            "favoriler.json",
            backup_json(entries),
            "Yedek yazıldı",
        )

    def export_text(self, prompt, default, content, success):
        value = self.edit(prompt, default)
        if not value or not value.strip():
            return
        try:
            path = Path(value.strip()).expanduser()
            local_paths = (self.favorites.path.resolve(), self.workspace.path.resolve())
            if path.resolve() in local_paths:
                self.notice = (
                    "Bu yol terminalin yerel arşivine ait. Başka bir dosya adı seç."
                )
                return
            overwrite = path.exists()
            if overwrite and not self.confirm(
                "Dosya zaten var", "Dosyanın üzerine yaz"
            ):
                return
            write_text(path, content, overwrite=overwrite)
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.notice = f"Dosya yazılamadı · {error}"
        else:
            self.notice = f"{success} · {path}"

    def favorites_menu(self):
        selected = 0
        text = ""
        controls = (
            "Sorguyu favoriye kaydet",
            "Favorilerde ara",
            "JSON yedeği içe aktar",
            "JSON yedeği dışa aktar",
        )
        while True:
            try:
                entries = self.favorites.load()
            except (OSError, TypeError, ValueError) as error:
                self.notice = f"Favoriler okunamadı · {error}"
                entries = {}
            tokens = search_key(text).split()
            names = [
                name
                for name in sorted(entries, key=search_key)
                if entries[name].matches(tokens, name)
            ]
            rows = [
                (label, text if index == 1 else "")
                for index, label in enumerate(controls)
            ]
            rows.extend((name, entries[name].search.build_dork()) for name in names)
            count = (
                f"{len(names)} / {len(entries)} favori"
                if tokens
                else f"{len(entries)} favori"
            )
            action, selected = self.choose(
                "Favoriler",
                rows,
                selected,
                lambda count=count: self.notice or count,
            )
            if action is None:
                return
            self.notice = ""
            if selected == 0:
                self.save_favorite(entries)
            elif selected == 1:
                query = self.edit("Favorilerde ara", text)
                if query is not None:
                    text = query.strip()
                    selected = len(controls)
            elif selected == 2:
                self.import_favorites()
            elif selected == 3:
                self.export_favorites(entries)
            else:
                name = names[selected - len(controls)]
                if self.favorite_detail(name, entries[name]):
                    return

    def file_menu(self):
        files = [
            item.strip() for item in self.search.filetype.split(",") if item.strip()
        ]
        options = list(dict.fromkeys((*FILE_TYPES, *files)))
        marked = set(files)
        selected = 0

        def rows():
            return [
                ("Seçimi uygula", ", ".join(key for key in options if key in marked)),
                ("Elle uzantı gir", ""),
                *[(f"[{'×' if key in marked else ' '}] {key}", "") for key in options],
            ]

        while True:
            action, selected = self.choose("Dosya türleri", rows, selected, space=True)
            if action is None:
                return
            if selected == 0 and action == "enter":
                self.set_field(
                    "filetype", ", ".join(key for key in options if key in marked)
                )
                return
            if selected == 1 and action == "enter":
                value = self.edit(
                    "Dosya türleri · Virgülle ayır",
                    ", ".join(key for key in options if key in marked),
                )
                if value is not None:
                    self.set_field("filetype", value)
                    return
            if selected >= 2:
                key = options[selected - 2]
                if key in marked:
                    marked.remove(key)
                else:
                    marked.add(key)

    def draft_title(self, prompt, value=""):
        title = self.edit(prompt, value)
        if title is None:
            return None
        title = title.strip()
        if title and not title.isprintable():
            self.notice = "Geçerli bir taslak adı gir."
            return None
        return title

    def import_workspace(self):
        path = self.edit("Açılacak proje dosyasının yolu", "")
        if not path or not path.strip():
            return False
        try:
            added = self.workspace.import_project(Path(path.strip()).expanduser())
        except (OSError, RuntimeError, TypeError, ValueError) as error:
            self.notice = f"Proje açılamadı · {error}"
            return False
        self.notice = (
            f"Proje açıldı · {added} taslak eklendi."
            if added
            else "Proje taslakları zaten açık."
        )
        return True

    def workspace_menu(self):
        self.workspace.apply_search(self.search)
        selected = 0
        try:
            while True:
                workspace = self.workspace
                controls = [
                    ("new", "Yeni taslak"),
                    ("copy", "Açık taslağı çoğalt"),
                    ("rename", "Açık taslağı adlandır"),
                    ("close", "Açık taslağı kapat"),
                    ("import", "Proje dosyası aç"),
                    ("export", "Çalışma alanını dışa aktar"),
                ]
                if workspace.closed:
                    controls.append(("reopen", "Kapatılan taslağı geri aç"))
                if len(workspace.drafts) > 1:
                    controls.append(("compare", "Taslakları karşılaştır"))
                rows = [(label, "") for _, label in controls]
                for index, draft in enumerate(workspace.drafts):
                    label = draft.label()
                    query = GoogleDorkSearch(**draft.fields).build_dork()
                    marker = "●" if index == workspace.active else "○"
                    rows.append((f"{marker} {label}", query if query != label else ""))
                action, selected = self.choose(
                    "Çalışma alanı",
                    rows,
                    selected,
                    lambda: self.notice or f"{len(self.workspace.drafts)} taslak",
                )
                if action is None:
                    return
                self.notice = ""
                if selected >= len(controls):
                    workspace.active = selected - len(controls)
                    self.notice = f"Taslak açıldı · {workspace.current.label()}"
                    return
                choice = controls[selected][0]
                if choice == "new":
                    title = self.draft_title("Yeni taslağın adı")
                    if title is not None:
                        workspace.add(Draft(title=title))
                        return
                elif choice == "copy":
                    draft = workspace.current.copy()
                    draft.title = f"{draft.label()} (kopya)"
                    workspace.add(draft)
                    self.notice = f"Taslak çoğaltıldı · {draft.title}"
                    return
                elif choice == "rename":
                    title = self.draft_title(
                        "Açık taslağın adı", workspace.current.title
                    )
                    if title is not None:
                        workspace.current.title = title
                elif choice == "close":
                    if not workspace.current.has_content() or self.confirm(
                        "Açık taslak kapatılsın mı?", "Taslağı kapat"
                    ):
                        workspace.close_current()
                        self.notice = "Taslak kapatıldı."
                elif choice == "reopen":
                    workspace.reopen()
                    self.notice = f"Taslak geri açıldı · {workspace.current.label()}"
                    return
                elif choice == "import":
                    if self.import_workspace():
                        return
                elif choice == "compare":
                    self.compare_workspace()
                else:
                    self.export_text(
                        "Proje dosyasının yolu",
                        f"arastirma{PROJECT_EXTENSION}",
                        workspace.export(),
                        "Çalışma alanı dışa aktarıldı",
                    )
        finally:
            self.search = self.workspace.search()

    def step_workspace(self, direction):
        workspace = self.workspace
        workspace.apply_search(self.search)
        workspace.active = (workspace.active + direction) % len(workspace.drafts)
        self.search = workspace.search()
        self.notice = f"Taslak açıldı · {workspace.current.label()}"

    def compare_workspace(self):
        workspace = self.workspace
        others = [
            (number, draft)
            for number, draft in enumerate(workspace.drafts, 1)
            if number != workspace.active + 1
        ]
        if not others:
            self.notice = "Karşılaştırmak için ikinci bir taslak aç."
            return
        options = [(f"{number}. {draft.label()}", "") for number, draft in others]
        action, selected = self.choose("Karşılaştırılacak taslak", options)
        if action is None:
            return
        first, second = workspace.current, others[selected][1]
        differences = compare_drafts(first, second)
        lines = [f"A · {first.label()}", f"B · {second.label()}", ""]
        if not differences:
            lines.append("Sorgu alanları aynı.")
        else:
            lines.extend((f"{len(differences)} farklı alan", ""))
            for label, left, right in differences:
                lines.extend((label, f"  A · {left}", f"  B · {right}", ""))
        self.show_text("Taslak karşılaştırması", lines)

    def clear_search(self):
        action, selected = self.choose(
            "Sorguyu temizle",
            (
                ("Vazgeç", ""),
                ("Yalnız filtreleri temizle", "Arama terimlerini koru"),
                ("Tüm alanları temizle", ""),
            ),
        )
        if not action or selected == 0:
            return
        if selected == 1:
            values = {name: getattr(self.search, name) for name in TERM_FIELDS}
            self.search = GoogleDorkSearch(**values)
            self.notice = "Filtreler temizlendi."
        else:
            self.search = GoogleDorkSearch()

    def show_text(self, title, content):
        offset = 0
        while True:
            height, width = self.draw(title, "↑↓ Kaydır   Enter veya Esc Geri")
            lines = []
            for line in content:
                lines.extend(wrap_display(line, max(1, width - 5)))
            page = max(1, height - 6)
            offset = min(offset, max(0, len(lines) - page))
            for row, line in enumerate(lines[offset : offset + page], 4):
                self.write(row, 2, line)
            self.screen.refresh()
            key = self.screen.get_wch()
            if key in ("\x1b", "q") or is_enter(key):
                return
            offset = move_selection(key, offset, max(1, len(lines) - page + 1), page)

    def run(self):
        selected = 0
        modes = {
            ("" if key == "all" else key): label
            for key, (label, _) in SEARCH_MODES.items()
        }
        languages = {"": "Fark etmez", **RESULT_LANGUAGES}
        actions = (
            "words",
            "filters",
            "mode",
            "language",
            "files",
            "format",
            "preview",
            "open",
            "print",
            "clear",
            "templates",
            "favorites",
            "workspace",
            "file",
            "commands",
            "clipboard",
            "exit",
        )
        shortcuts = {
            "/": "filters",
            "f": "favorites",
            "t": "templates",
            "w": "workspace",
            "p": "preview",
            "s": "file",
            "c": "clipboard",
            "\x0b": "commands",
        }
        while True:
            self.workspace.apply_search(self.search)
            rows = (
                ("Tüm kelimeler", self.search.all_words),
                ("Sorgu ve filtreler", "Site, tam ifade, tarih ve diğer alanlar"),
                ("Sonuç türü", modes.get(self.search.mode, self.search.mode)),
                (
                    "Sonuç dili",
                    languages.get(self.search.language, self.search.language),
                ),
                ("Dosya türleri", self.search.filetype),
                ("Çıktı biçimi", FORMATS[self.output]),
                ("Sorguyu önizle", ""),
                ("Google’da aç", ""),
                ("Çıktıyı yazdır ve çık", ""),
                ("Sorguyu temizle", ""),
                ("Şablonlar", ""),
                ("Favoriler", ""),
                ("Çalışma alanı", self.workspace.current.label()),
                ("Çıktıyı dosyaya yaz", FORMATS[self.output]),
                ("Komut ara", "Ctrl+K"),
                ("Panoya kopyala", "C"),
                ("Çık", ""),
            )
            action, selected = self.choose(
                "Arama menüsü",
                rows,
                selected,
                self.preview,
                shortcuts=(*shortcuts, "\t", curses.KEY_BTAB),
                hint="↑↓ Gezin   Enter Seç   Esc Çık   Tab Taslak   Ctrl+K Komut ara   C Pano",
            )
            if action is None:
                return None
            self.notice = ""
            if action in ("\t", curses.KEY_BTAB):
                self.step_workspace(1 if action == "\t" else -1)
                continue
            choice = shortcuts.get(action, actions[selected])
            if choice == "commands":
                choice = self.command_menu()
                if choice is None:
                    continue
            if choice == "exit":
                return None
            command, _, value = choice.partition(":")
            if command == "field":
                self.edit_field(value)
            elif command in ("mode", "language") and ":" in choice:
                self.set_field(command, value)
                options = modes if command == "mode" else languages
                self.notice = f"{FIELDS[command][0]} · {options.get(value, 'Tümü')}"
            elif command == "output":
                self.output = value
                self.notice = f"Çıktı biçimi · {FORMATS[value]}"
            elif command == "copy":
                self.copy_result(value)
            elif choice == "clipboard":
                self.clipboard_menu()
            elif choice == "words":
                self.edit_field("all_words")
            elif choice == "filters":
                self.filter_menu()
            elif choice == "mode":
                self.set_field(
                    "mode", self.select_option("Sonuç türü", modes, self.search.mode)
                )
            elif choice == "language":
                self.set_field(
                    "language",
                    self.select_option("Sonuç dili", languages, self.search.language),
                )
            elif choice == "files":
                self.file_menu()
            elif choice == "format":
                value = self.select_option("Çıktı biçimi", FORMATS, self.output)
                if value is not None:
                    self.output = value
            elif choice == "clear":
                self.clear_search()
            elif choice == "templates":
                self.template_menu()
            elif choice == "favorites":
                self.favorites_menu()
            elif choice == "workspace":
                self.workspace_menu()
            elif choice == "compare":
                self.compare_workspace()
            else:
                result = self.result()
                if result is None:
                    continue
                dork, url = result
                if choice == "preview":
                    self.show_text("Sorgu önizlemesi", (f"Sorgu · {dork}", "", url))
                elif choice == "print":
                    return format_output(dork, url, self.output)
                elif choice == "file":
                    self.export_text(
                        "Çıktı dosyasının yolu",
                        OUTPUT_FILES[self.output],
                        format_output(dork, url, self.output),
                        "Çıktı yazıldı",
                    )
                else:
                    try:
                        opened = webbrowser.open(url, new=2)
                    except (OSError, webbrowser.Error):
                        opened = False
                    self.notice = (
                        "Arama tarayıcıya gönderildi."
                        if opened
                        else "Tarayıcı açılamadı. Bağlantıyı çıktı olarak al."
                    )


def run_menu(search, output):
    curses.set_escdelay(150)
    workspace = TerminalWorkspace()

    def run(screen):
        menu = TerminalMenu(screen, search, output, workspace)
        try:
            return menu.run()
        finally:
            workspace.apply_search(menu.search)

    try:
        return curses.wrapper(run)
    finally:
        try:
            workspace.save()
        except (OSError, TypeError, ValueError) as error:
            print(f"Çalışma alanı kaydedilemedi · {error}", file=sys.stderr)
