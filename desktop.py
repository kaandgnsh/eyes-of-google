#!/usr/bin/env python3
"""eyes-of-google için yerel Qt arayüzü."""

import json
import sys
from dataclasses import asdict, replace
from html import escape
from pathlib import Path

from PySide6.QtCore import (
    QEvent,
    QIODevice,
    QLockFile,
    QSaveFile,
    QSettings,
    QSignalBlocker,
    QSize,
    Qt,
    QUrl,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QFontDatabase,
    QIcon,
    QKeySequence,
    QPalette,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from branding import APP_NAME, PROJECT_EXTENSION
from library import (
    Favorite,
    backup_json,
    decode_entries,
    encode_entries,
    merge_entries,
    normalize_tags,
    read_backup,
    search_key,
)
from notebook import NotebookDialog
from reading_list import ReadingList
from search import (
    FIELDS,
    RESULT_LANGUAGES,
    SEARCH_MODES,
    GoogleDorkSearch,
    format_output,
)
from sources import notebook_markdown
from workspace import (
    Draft,
    merge_project,
    project_json,
    project_markdown,
    read_project,
    restore_workspace,
    serialize_workspace,
)
from workspace_finder import WorkspaceFinder

PRESETS = {
    "Görsel arama": {"all_words": "minimal çalışma odası", "mode": "images"},
    "Video anlatımı": {"all_words": "bisiklet lastiği değiştirme", "mode": "videos"},
    "Güncel haberler": {"all_words": "uzay görevleri", "mode": "news"},
    "Forum tartışmaları": {"all_words": "mekanik klavye önerileri", "mode": "forums"},
    "Ürün arama": {"all_words": "kablosuz kulaklık", "mode": "shopping"},
    "Teknik yardım": {
        "all_words": "Python tutorial",
        "site": "docs.python.org",
        "mode": "web",
    },
    "Resmî raporlar": {
        "query": "climate report",
        "site": "nasa.gov",
        "filetype": "pdf",
    },
    "Açık dersler": {
        "all_words": "linear algebra",
        "any_words": "lecture notes, syllabus",
        "site": "ocw.mit.edu",
    },
    "Enerji raporları": {
        "all_words": "renewable energy outlook",
        "site": "iea.org, irena.org",
        "filetype": "pdf",
    },
}

EXPORT_FILTERS = {
    "Metin (*.txt)": ("-", ".txt"),
    "Bağlantı (*.txt)": ("url", ".txt"),
    "JSON Lines (*.jsonl)": ("jsonl", ".jsonl"),
    "CSV (*.csv)": ("csv", ".csv"),
    "Markdown (*.md)": ("markdown", ".md"),
}
PROJECT_FILTERS = f"Araştırma projesi (*{PROJECT_EXTENSION});;JSON (*.json)"

GROUPS = {
    "Sorgu": ("all_words", "query", "site", "filetype"),
    "Diğer filtreler": (
        "any_words",
        "exclude",
        "exclude_sites",
        "title",
        "inurl",
        "intext",
        "date_after",
        "date_before",
        "number_range",
    ),
}

TERM_FIELDS = {"all_words", "query", "any_words", "exclude"}

SEARCH_OPTIONS = {
    "mode": {
        ("" if key == "all" else key): label for key, (label, _) in SEARCH_MODES.items()
    },
    "language": {"": "Fark etmez", **RESULT_LANGUAGES},
}

PLACEHOLDERS = {
    "all_words": "Ör. kablosuz kulaklık inceleme",
    "query": "Ör. pil ömrü",
    "any_words": "Virgülle ayır",
    "exclude": "Virgülle ayır",
    "site": "Ör. youtube.com, wikipedia.org",
    "exclude_sites": "Virgülle ayır",
    "filetype": "Ör. pdf, csv, xlsx",
    "date_after": "YYYY-AA-GG",
    "date_before": "YYYY-AA-GG",
    "number_range": "Ör. 1990..2010",
}


class Favorites:
    def __init__(self, settings):
        self.settings = settings
        self.entries = {}
        self.load_error = ""
        self.write_error = ""
        self.baseline = settings.value("favorites", "{}", type=str)
        try:
            self.entries = decode_entries(json.loads(self.baseline), legacy=True)
        except (TypeError, ValueError):
            self.entries.clear()
            self.load_error = "Favori kayıtları okunamadı."
        if settings.status() != QSettings.Status.NoError:
            self.load_error = "Favori kayıtları okunamadı."

    def replace(self, entries):
        self.write_error = "Favori değişikliği kaydedilemedi."
        if self.load_error:
            return False
        path = Path(self.settings.fileName())
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            return False
        lock = QLockFile(str(path) + ".favorites.lock")
        if not lock.tryLock(0):
            self.write_error = (
                "Favoriler başka bir pencerede güncelleniyor. Tekrar dene."
            )
            return False
        try:
            self.settings.sync()
            if self.settings.status() != QSettings.Status.NoError:
                return False
            if self.settings.value("favorites", "{}", type=str) != self.baseline:
                self.write_error = "Favoriler başka bir pencerede değişti. Güncel liste için uygulamayı yeniden aç."
                return False
            serialized = json.dumps(encode_entries(entries), ensure_ascii=False)
            self.settings.setValue("favorites", serialized)
            self.settings.sync()
            if self.settings.status() != QSettings.Status.NoError:
                self.settings.setValue("favorites", self.baseline)
                return False
            self.baseline = serialized
            self.entries = entries
            self.write_error = ""
            return True
        finally:
            lock.unlock()


def section(text):
    label = QLabel(text)
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    return label


def luminance(color):
    channels = (color.redF(), color.greenF(), color.blueF())
    linear = [
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    return sum(
        value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722))
    )


def contrast(foreground, background):
    low, high = sorted((luminance(foreground), luminance(background)))
    return (high + 0.05) / (low + 0.05)


class SearchWindow(QMainWindow):
    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.favorites = Favorites(settings)
        self.search = None
        self.result = None
        self.fields = {}
        self.search_options = {}
        self.active_draft = None
        self.closed_tabs = []
        self.setWindowTitle(f"Sorgu oluştur — {APP_NAME}")
        self.setWindowIcon(QIcon.fromTheme("edit-find"))
        self.resize(1024, 780)
        self._apply_selection_contrast()
        self._make_toolbar()

        self.splitter = QSplitter()
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self._make_sidebar())
        self.splitter.addWidget(self._make_editor())
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([200, 824])
        self.setCentralWidget(self.splitter)
        self.statusBar().setSizeGripEnabled(False)

        geometry = settings.value("geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)
        split_state = settings.value("splitter")
        if split_state is not None:
            self.splitter.restoreState(split_state)

        self._fill_favorites()
        self._restore_tabs()
        self._focus_keywords()

    def _apply_selection_contrast(self):
        palette = QApplication.palette()
        roles = QPalette.ColorRole
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
            highlight = palette.color(group, roles.Highlight)
            text = palette.color(group, roles.HighlightedText)
            if contrast(text, highlight) >= 4.5:
                continue
            text = max(
                (QColor(Qt.GlobalColor.black), QColor(Qt.GlobalColor.white)),
                key=lambda color: contrast(color, highlight),
            )
            palette.setColor(group, roles.HighlightedText, text)
        self.setPalette(palette)

    def event(self, event):
        handled = super().event(event)
        if event.type() == QEvent.Type.ApplicationPaletteChange:
            self._apply_selection_contrast()
        return handled

    def _action(self, text, icon, slot, shortcut=None):
        action = QAction(QIcon.fromTheme(icon), text, self)
        action.triggered.connect(slot)
        if shortcut:
            action.setShortcut(shortcut)
        self.addAction(action)
        return action

    def _make_toolbar(self):
        toolbar = QToolBar("Arama araçları")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(toolbar)

        location = QLineEdit(f"{APP_NAME}  ›  Sorgu oluştur")
        location.setReadOnly(True)
        location.setCursorPosition(0)
        location.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        location.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        location.addAction(
            QIcon.fromTheme("edit-find"), QLineEdit.ActionPosition.LeadingPosition
        )
        toolbar.addWidget(location)
        self.find_workspace_action = self._action(
            "Sekme veya kaynak bul", "system-search", self._find_workspace, "Ctrl+K"
        )
        self._action(
            "Arama terimlerine git", "edit-find", self._focus_keywords, "Ctrl+L"
        )
        finder_button = QToolButton()
        finder_button.setDefaultAction(self.find_workspace_action)
        finder_button.setAccessibleName("Sekme veya kaynak bul")
        toolbar.addWidget(finder_button)
        toolbar.addSeparator()

        self.new_action = self._action("Yeni sekme", "tab-new", self._new)
        self.new_action.setShortcuts([QKeySequence("Ctrl+T"), QKeySequence("Ctrl+N")])
        self.save_action = self._action(
            "Favoriye kaydet", "bookmark-new", self._save, "Ctrl+S"
        )
        self.open_action = self._action(
            "Google’da ara", "internet-web-browser", self._open, "Ctrl+Return"
        )
        self.open_action.setShortcuts(
            [QKeySequence("Ctrl+Return"), QKeySequence("Ctrl+Enter")]
        )
        self.copy_query_action = self._action(
            "Sorguyu kopyala", "edit-copy", self._copy_query, "Ctrl+Shift+C"
        )
        self.copy_link_action = self._action(
            "Bağlantıyı kopyala", "edit-copy", self._copy_link, "Ctrl+Shift+L"
        )
        self.export_action = self._action("Dışa aktar", "document-export", self._export)
        for action in (self.new_action, self.save_action, self.open_action):
            toolbar.addAction(action)

        self.copy_command_action = self._action(
            "Terminal komutunu kopyala", "utilities-terminal", self._copy_command
        )
        self.compare_action = self._action(
            "Favoriyle karşılaştır", "document-compare", self._compare
        )
        self.edit_favorite_action = self._action(
            "Favoriyi düzenle", "document-edit", self._edit_favorite
        )
        self.import_action = self._action(
            "Favori yedeğini içe aktar", "document-import", self._import_library
        )
        self.backup_action = self._action(
            "Favorileri yedekle", "document-save-as", self._export_library
        )
        self.duplicate_tab_action = self._action(
            "Sekmeyi çoğalt", "edit-copy", self._duplicate_tab, "Ctrl+Shift+D"
        )
        self.rename_tab_action = self._action(
            "Sekmeyi yeniden adlandır", "document-edit", self._rename_tab
        )
        self.close_tab_action = self._action(
            "Sekmeyi kapat", "tab-close", self._close_current_tab, "Ctrl+W"
        )
        self.reopen_tab_action = self._action(
            "Kapatılan sekmeyi aç", "edit-undo", self._reopen_tab, "Ctrl+Shift+T"
        )
        self._action(
            "Önceki sekme", "go-previous", lambda: self._step_tab(-1), "Ctrl+PgUp"
        )
        self._action(
            "Sonraki sekme", "go-next", lambda: self._step_tab(1), "Ctrl+PgDown"
        )
        self.compare_tabs_action = self._action(
            "Sekmeleri karşılaştır", "document-compare", self._compare_tabs
        )
        self.apply_filters_action = self._action(
            "Favori filtreleriyle sekme aç", "view-filter", self._apply_favorite_filters
        )
        self.sources_action = self._action("Kaynaklar", "bookmarks", self._show_sources)
        self.sources_action.setToolTip("Bu sekmenin kaynaklarını yönet")
        self.open_project_action = self._action(
            "Proje aç", "document-open", self._open_project, "Ctrl+O"
        )
        self.save_project_action = self._action(
            "Projeyi kaydet", "document-save-as", self._save_project, "Ctrl+Shift+S"
        )
        self.reading_list_action = self._action(
            "Okuma listesi",
            "view-list-details",
            self._show_reading_list,
            "Ctrl+Shift+R",
        )
        self.report_action = self._action(
            "Projeyi Markdown’a aktar", "document-export", self._export_project_report
        )
        menu_button = QToolButton()
        menu_button.setIcon(QIcon.fromTheme("application-menu"))
        menu_button.setAccessibleName("Diğer işlemler")
        menu_button.setToolTip("Diğer işlemler")
        menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(menu_button)
        menu.addActions(
            [
                self.find_workspace_action,
                self.open_project_action,
                self.save_project_action,
                self.reading_list_action,
                self.report_action,
            ]
        )
        menu.addSeparator()
        menu.addActions(
            [
                self.duplicate_tab_action,
                self.rename_tab_action,
                self.compare_tabs_action,
                self.close_tab_action,
                self.reopen_tab_action,
            ]
        )
        menu.addSeparator()
        menu.addActions([self.copy_command_action, self.compare_action])
        menu.addSeparator()
        menu.addActions(
            [
                self.apply_filters_action,
                self.edit_favorite_action,
                self.import_action,
                self.backup_action,
            ]
        )
        menu_button.setMenu(menu)
        toolbar.addWidget(menu_button)

    def _make_sidebar(self):
        sidebar = QWidget()
        sidebar.setMinimumWidth(175)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 16, 8, 8)

        layout.addWidget(section("Şablonlar"))
        self.presets = QListWidget()
        self.presets.setFrameShape(QFrame.Shape.NoFrame)
        self.presets.setIconSize(QSize(18, 18))
        self.presets.setSpacing(2)
        self.presets.setAccessibleName("Şablonlar")
        for name in PRESETS:
            self.presets.addItem(
                QListWidgetItem(QIcon.fromTheme("document-open"), name)
            )
        self.presets.itemClicked.connect(self._load_preset)
        self.presets.itemActivated.connect(self._load_preset)
        self.presets.setFixedHeight(
            sum(
                self.presets.sizeHintForRow(i)
                for i in range(min(6, self.presets.count()))
            )
            + 2 * self.presets.spacing() * min(6, self.presets.count())
        )
        layout.addWidget(self.presets)

        layout.addWidget(section("Favoriler"))
        self.favorite_filter = QLineEdit()
        self.favorite_filter.setPlaceholderText("Favorilerde ara")
        self.favorite_filter.setAccessibleName("Favorilerde ara")
        self.favorite_filter.setClearButtonEnabled(True)
        self.favorite_filter.textChanged.connect(self._filter_favorites)
        layout.addWidget(self.favorite_filter)
        self.favorite_list = QListWidget()
        self.favorite_list.setFrameShape(QFrame.Shape.NoFrame)
        self.favorite_list.setIconSize(QSize(18, 18))
        self.favorite_list.setSpacing(2)
        self.favorite_list.setAccessibleName("Favoriler")
        self.favorite_list.itemClicked.connect(self._load_favorite)
        self.favorite_list.itemActivated.connect(self._load_favorite)
        self.favorite_list.currentItemChanged.connect(self._favorite_selection_changed)
        layout.addWidget(self.favorite_list, 1)
        self.empty_favorites = QLabel("Favori yok.")
        layout.addWidget(self.empty_favorites)
        self.remove_button = QPushButton(QIcon.fromTheme("edit-delete"), "Favoriyi sil")
        self.remove_button.clicked.connect(self._remove)
        layout.addWidget(self.remove_button)
        return sidebar

    def _make_editor(self):
        editor = QWidget()
        layout = QVBoxLayout(editor)
        layout.setContentsMargins(18, 10, 20, 12)
        layout.setSpacing(12)

        self.tabs = QTabBar()
        self.tabs.setAccessibleName("Sorgu sekmeleri")
        self.tabs.setDocumentMode(True)
        self.tabs.setExpanding(False)
        self.tabs.setElideMode(Qt.TextElideMode.ElideRight)
        self.tabs.setMovable(True)
        self.tabs.setTabsClosable(True)
        self.tabs.currentChanged.connect(self._activate_tab)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        layout.addWidget(self.tabs)

        options_row = QHBoxLayout()
        for name, options in SEARCH_OPTIONS.items():
            combo = QComboBox()
            combo.setAccessibleName(FIELDS[name][0])
            for value, text in options.items():
                combo.addItem(text, value)
            combo.currentIndexChanged.connect(self._refresh)
            if name == "language":
                combo.setToolTip(
                    "Google dil filtresini ağırlıklı olarak web sonuçlarına uygular."
                )
            label = QLabel(FIELDS[name][0])
            label.setBuddy(combo)
            options_row.addWidget(label)
            options_row.addWidget(combo, 1)
            self.search_options[name] = combo
        layout.addLayout(options_row)

        form_widget = QWidget()
        form = QFormLayout(form_widget)
        form.setContentsMargins(0, 0, 0, 0)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(5)
        for heading, fields in GROUPS.items():
            form.addRow(section(heading))
            for name in fields:
                field = QLineEdit()
                field.setPlaceholderText(PLACEHOLDERS.get(name, ""))
                field.textChanged.connect(self._refresh)
                self.fields[name] = field
                label = QLabel(FIELDS[name][0])
                label.setBuddy(field)
                form.addRow(label, field)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(form_widget)
        scroll.setMinimumHeight(155)
        layout.addWidget(scroll, 4)

        preview_heading = QHBoxLayout()
        preview_heading.addWidget(section("Önizleme"))
        preview_heading.addStretch()
        notebook_button = QToolButton()
        notebook_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        notebook_button.setDefaultAction(self.sources_action)
        preview_heading.addWidget(notebook_button)
        layout.addLayout(preview_heading)
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setAccessibleName("Sorgu önizlemesi")
        self.preview.setFont(mono)
        self.preview.setMinimumHeight(64)
        self.preview.setMaximumHeight(108)
        layout.addWidget(self.preview, 1)

        self.link = QLineEdit()
        self.link.setReadOnly(True)
        self.link.setFont(mono)
        self.link.setAccessibleName("Google arama bağlantısı")
        self.link.setPlaceholderText("Google arama bağlantısı")
        layout.addWidget(self.link)

        footer = QHBoxLayout()
        for action in (
            self.copy_query_action,
            self.copy_link_action,
            self.export_action,
        ):
            button = QPushButton(action.icon(), action.text())
            button.clicked.connect(action.trigger)
            action.changed.connect(
                lambda a=action, b=button: b.setEnabled(a.isEnabled())
            )
            footer.addWidget(button)
        footer.addStretch()
        layout.addLayout(footer)

        return editor

    def _refresh(self):
        data = {name: field.text() for name, field in self.fields.items()}
        data.update(
            {name: combo.currentData() for name, combo in self.search_options.items()}
        )
        if self.active_draft is not None:
            self.active_draft.fields = {
                name: value for name, value in data.items() if value
            }
            self._update_tab_title(self.tabs.currentIndex())
        self.search, self.result = None, None
        hint = "Başlamak için kelime yaz veya filtre seç."
        if any(value.strip() for value in data.values()):
            try:
                self.search = GoogleDorkSearch(**data).validated()
                self.result = self.search.result()
                hint = "Sorgu hazır"
            except ValueError as error:
                hint = str(error)
        dork, url = self.result or ("", "")
        self.preview.setPlainText(dork)
        self.link.setText(url)
        self.link.setCursorPosition(0)
        for action in (
            self.open_action,
            self.copy_query_action,
            self.copy_link_action,
            self.copy_command_action,
            self.export_action,
        ):
            action.setEnabled(self.result is not None)
        self.save_action.setEnabled(
            self.result is not None and not self.favorites.load_error
        )
        self.compare_action.setEnabled(
            self.search is not None and bool(self.favorites.entries)
        )
        self._update_tab_actions()
        if self.favorites.load_error:
            hint = f"{hint} · {self.favorites.load_error}"
        self.statusBar().showMessage(hint)

    def _fill_fields(self, data):
        for name, field in self.fields.items():
            field.blockSignals(True)
            field.setText(data.get(name, ""))
            field.blockSignals(False)
        for name, combo in self.search_options.items():
            with QSignalBlocker(combo):
                combo.setCurrentIndex(max(0, combo.findData(data.get(name, ""))))
        self._refresh()

    def _focus_keywords(self):
        field = self.fields["all_words"]
        field.setFocus()
        field.selectAll()

    def _restore_tabs(self):
        drafts, active = restore_workspace(
            self.settings.value("workspace", "", type=str)
        )
        self._set_tabs(drafts, active)

    def _drafts(self):
        return [self.tabs.tabData(index) for index in range(self.tabs.count())]

    def _set_tabs(self, drafts, active):
        with QSignalBlocker(self.tabs):
            while self.tabs.count():
                self.tabs.removeTab(0)
            for draft in drafts:
                self._insert_tab(self.tabs.count(), draft)
            self.tabs.setCurrentIndex(active)
        self._activate_tab(active)

    def _insert_tab(self, index, draft):
        index = self.tabs.insertTab(index, "")
        self.tabs.setTabData(index, draft)
        self._update_tab_title(index)
        return index

    def _update_tab_title(self, index):
        draft = self.tabs.tabData(index)
        if draft is None:
            return
        title = draft.label()
        short = title if len(title) <= 34 else f"{title[:33]}…"
        self.tabs.setTabText(index, short.replace("&", "&&"))
        self.tabs.setTabToolTip(index, f"<qt>{escape(title)}</qt>")

    def _activate_tab(self, index):
        draft = self.tabs.tabData(index)
        if not isinstance(draft, Draft):
            return
        self.active_draft = draft
        self.presets.setCurrentRow(-1)
        self.favorite_list.setCurrentRow(-1)
        if draft.favorite in self.favorites.entries:
            matches = self.favorite_list.findItems(
                draft.favorite, Qt.MatchFlag.MatchExactly
            )
            if matches and not matches[0].isHidden():
                self.favorite_list.setCurrentItem(matches[0])
        self._fill_fields(draft.fields)

    def _open_draft(self, draft, *, reuse_empty=False):
        if reuse_empty and draft == self.active_draft:
            return
        with QSignalBlocker(self.tabs):
            if (
                reuse_empty
                and self.active_draft
                and not self.active_draft.has_content()
            ):
                index = self.tabs.currentIndex()
                self.tabs.setTabData(index, draft)
            else:
                index = self._insert_tab(self.tabs.currentIndex() + 1, draft)
            self.tabs.setCurrentIndex(index)
        self._activate_tab(index)

    def _update_tab_actions(self):
        has_content = self.active_draft is not None and self.active_draft.has_content()
        self.duplicate_tab_action.setEnabled(has_content)
        can_close = has_content or self.tabs.count() > 1
        self.close_tab_action.setEnabled(can_close)
        if self.tabs.tabsClosable() != can_close:
            self.tabs.setTabsClosable(can_close)
        self.reopen_tab_action.setEnabled(bool(self.closed_tabs))
        self.apply_filters_action.setEnabled(bool(self.favorites.entries))
        self.compare_tabs_action.setEnabled(
            bool(self.active_draft and self.active_draft.fields)
            and any(
                self.tabs.tabData(index).fields
                for index in range(self.tabs.count())
                if index != self.tabs.currentIndex()
            )
        )
        count = len(self.active_draft.sources) if self.active_draft else 0
        self.sources_action.setText(f"Kaynaklar ({count})" if count else "Kaynaklar")
        self.report_action.setEnabled(
            any(draft.has_content() for draft in self._drafts())
        )

    def _step_tab(self, step):
        index = (self.tabs.currentIndex() + step) % self.tabs.count()
        self.tabs.setCurrentIndex(index)

    def _duplicate_tab(self):
        if self.active_draft is None:
            return
        draft = self.active_draft.copy()
        draft.favorite = ""
        if draft.title:
            draft.title = f"{draft.title} (kopya)"
        self._open_draft(draft)

    def _rename_tab(self):
        draft = self.active_draft
        name, accepted = QInputDialog.getText(
            self,
            "Sekmeyi yeniden adlandır",
            "Sekme adı (boş bırakılırsa otomatik)",
            text=draft.title,
        )
        if accepted:
            draft.title = name.strip()
            self._update_tab_title(self.tabs.currentIndex())
            self._update_tab_actions()

    def _close_current_tab(self):
        self._close_tab(self.tabs.currentIndex())

    def _close_tab(self, index):
        draft = self.tabs.tabData(index)
        if draft is None or (self.tabs.count() == 1 and not draft.has_content()):
            return
        if draft.has_content():
            self.closed_tabs.append((index, draft))
        with QSignalBlocker(self.tabs):
            self.tabs.removeTab(index)
        if self.tabs.count() == 0:
            self._new()
        else:
            current = self.tabs.currentIndex()
            if self.tabs.tabData(current) is not self.active_draft:
                self._activate_tab(current)
            else:
                self._update_tab_actions()
        if draft.has_content():
            self.statusBar().showMessage(
                "Sekme kapatıldı. Ctrl+Shift+T ile geri açabilirsin.", 5000
            )

    def _reopen_tab(self):
        if not self.closed_tabs:
            return
        index, draft = self.closed_tabs.pop()
        with QSignalBlocker(self.tabs):
            if self.tabs.count() == 1 and not self.active_draft.has_content():
                index = 0
                self.tabs.setTabData(index, draft)
            else:
                index = self._insert_tab(min(index, self.tabs.count()), draft)
            self.tabs.setCurrentIndex(index)
        self._activate_tab(index)

    def _new(self):
        self._open_draft(Draft())
        self._focus_keywords()

    def _load_preset(self, item):
        name = item.text()
        self._open_draft(Draft(PRESETS[name].copy(), title=name), reuse_empty=True)
        self.presets.setCurrentItem(item)

    def _load_favorite(self, item):
        name = item.text()
        favorite = self.favorites.entries[name]
        data = {key: value for key, value in asdict(favorite.search).items() if value}
        self._open_draft(Draft(data, favorite=name), reuse_empty=True)

    def _apply_favorite_filters(self):
        names = sorted(self.favorites.entries, key=str.casefold)
        if not names:
            return
        current = self.favorite_list.currentItem()
        selected = names.index(current.text()) if current else 0
        name, accepted = QInputDialog.getItem(
            self,
            "Favori filtreleriyle sekme aç",
            "Filtreleri alınacak favori",
            names,
            selected,
            False,
        )
        if not accepted:
            return
        saved = asdict(self.favorites.entries[name].search)
        data = {
            key: value
            for key, value in self.active_draft.fields.items()
            if key in TERM_FIELDS
        }
        data.update(
            {
                key: value
                for key, value in saved.items()
                if value and key not in TERM_FIELDS
            }
        )
        self._open_draft(Draft(data, title=name), reuse_empty=True)
        self._focus_keywords()

    def _favorite_selection_changed(self):
        can_edit = (
            self.favorite_list.currentItem() is not None
            and not self.favorites.load_error
        )
        self.remove_button.setEnabled(can_edit)
        self.edit_favorite_action.setEnabled(can_edit)

    def _fill_favorites(self, current=None):
        self.favorite_list.clear()
        for name in sorted(self.favorites.entries, key=str.casefold):
            favorite = self.favorites.entries[name]
            item = QListWidgetItem(QIcon.fromTheme("bookmark"), name)
            details = "\n".join(filter(None, (", ".join(favorite.tags), favorite.note)))
            if details:
                tooltip = "<br>".join(escape(line) for line in details.splitlines())
                item.setToolTip(f"<qt>{tooltip}</qt>")
            self.favorite_list.addItem(item)
            if name == current:
                self.favorite_list.setCurrentItem(item)
        self.import_action.setEnabled(not self.favorites.load_error)
        self.backup_action.setEnabled(
            bool(self.favorites.entries) and not self.favorites.load_error
        )
        self.compare_action.setEnabled(
            self.search is not None and bool(self.favorites.entries)
        )
        self.apply_filters_action.setEnabled(bool(self.favorites.entries))
        self._filter_favorites()
        self._favorite_selection_changed()

    def _filter_favorites(self):
        tokens = search_key(self.favorite_filter.text()).split()
        visible = 0
        for index in range(self.favorite_list.count()):
            item = self.favorite_list.item(index)
            matches = self.favorites.entries[item.text()].matches(tokens, item.text())
            item.setHidden(not matches)
            visible += matches
        current = self.favorite_list.currentItem()
        if current and current.isHidden():
            self.favorite_list.setCurrentRow(-1)
        self.empty_favorites.setVisible(visible == 0)
        empty_text = "Eşleşen favori yok." if tokens else "Favori yok."
        self.empty_favorites.setText(self.favorites.load_error or empty_text)

    def _save(self):
        if self.search is None:
            return
        favorite_name = self.active_draft.favorite
        suggested = (
            favorite_name
            if favorite_name in self.favorites.entries
            else self.search.query or self.search.all_words or self.search.any_words
        )
        name, accepted = QInputDialog.getText(
            self, "Favoriye kaydet", "Favorinin adı", text=suggested
        )
        if not accepted:
            return
        name = name.strip()
        if not name or not name.isprintable():
            self.statusBar().showMessage("Geçerli bir favori adı gir.", 5000)
            return
        entries = dict(self.favorites.entries)
        existing = entries.get(name)
        value = (
            replace(existing, search=self.search) if existing else Favorite(self.search)
        )
        if name in entries and entries[name] != value:
            answer = QMessageBox.question(
                self, "Favoriyi güncelle", "Bu isimdeki favori güncellensin mi?"
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        entries[name] = value
        if self.favorites.replace(entries):
            self.active_draft.favorite = name
            self.presets.setCurrentRow(-1)
            self.favorite_filter.clear()
            self._fill_favorites(name)
            self.statusBar().showMessage("Favori kaydedildi.", 4000)
        else:
            self.statusBar().showMessage(self.favorites.write_error, 7000)

    def _remove(self):
        current = self.favorite_list.currentItem()
        if current is None:
            return
        answer = QMessageBox.question(
            self, "Favoriyi sil", "Seçili favori silinsin mi?"
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        entries = dict(self.favorites.entries)
        del entries[current.text()]
        if self.favorites.replace(entries):
            self._fill_favorites()
            self.statusBar().showMessage("Favori silindi.", 4000)
        else:
            self.statusBar().showMessage(self.favorites.write_error, 7000)

    def _edit_favorite(self):
        item = self.favorite_list.currentItem()
        if item is None:
            return
        old_name = item.text()
        favorite = self.favorites.entries[old_name]
        dialog = QDialog(self)
        dialog.setWindowTitle("Favoriyi düzenle")
        dialog.resize(480, 300)
        form = QFormLayout(dialog)
        name = QLineEdit(old_name)
        tags = QLineEdit(", ".join(favorite.tags))
        tags.setPlaceholderText("Virgülle ayır")
        note = QPlainTextEdit(favorite.note)
        form.addRow("Ad", name)
        form.addRow("Etiketler", tags)
        form.addRow("Not", note)
        hint = QLabel()
        form.addRow(hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Kaydet")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)

        def validate():
            candidate = name.text().strip()
            message = ""
            if not candidate or not candidate.isprintable():
                message = "Geçerli bir favori adı gir."
            elif candidate != old_name and candidate in self.favorites.entries:
                message = "Bu ad zaten kullanılıyor."
            else:
                try:
                    normalize_tags(tags.text().split(","))
                except ValueError as error:
                    message = str(error)
            hint.setText(message)
            buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(not message)

        name.textChanged.connect(validate)
        tags.textChanged.connect(validate)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        if not accepted:
            return
        new_name = name.text().strip()
        entries = dict(self.favorites.entries)
        del entries[old_name]
        entries[new_name] = replace(
            favorite,
            tags=normalize_tags(tags.text().split(",")),
            note=note.toPlainText().strip(),
        )
        if self.favorites.replace(entries):
            for index in range(self.tabs.count()):
                draft = self.tabs.tabData(index)
                if draft.favorite == old_name:
                    draft.favorite = new_name
            self.favorite_filter.clear()
            self._fill_favorites(new_name)
            self.statusBar().showMessage("Favori güncellendi.", 4000)
        else:
            self.statusBar().showMessage(self.favorites.write_error, 7000)

    def _compare(self):
        if self.search is None or not self.favorites.entries:
            return
        current = self.favorite_list.currentItem()
        self._compare_dialog(
            self.search,
            {
                name: self.favorites.entries[name].search
                for name in sorted(self.favorites.entries, key=str.casefold)
            },
            "Favoriyle karşılaştır",
            "Favori",
            current.text() if current else None,
        )

    def _compare_tabs(self):
        choices = {}
        for index in range(self.tabs.count()):
            draft = self.tabs.tabData(index)
            if index != self.tabs.currentIndex() and draft.fields:
                choices[f"{index + 1} · {draft.label()}"] = GoogleDorkSearch(
                    **draft.fields
                )
        if choices:
            self._compare_dialog(
                GoogleDorkSearch(**self.active_draft.fields),
                choices,
                "Sekmeleri karşılaştır",
                "Sekme",
            )

    def _compare_dialog(self, search, choices, title, label, selected=None):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(760, 390)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        choice = QComboBox()
        choice.addItems(choices)
        if selected:
            choice.setCurrentText(selected)
        form.addRow(label, choice)
        layout.addLayout(form)
        summary = QLabel()
        layout.addWidget(summary)
        table = QTableWidget(0, 3)
        table.setAccessibleName("Sorgu farkları")
        table.setHorizontalHeaderLabels(("Filtre", "Açık sorgu", label))
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().hide()
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for column in (1, 2):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(table)

        def show_differences(name):
            saved = choices[name]
            rows = []
            for field, (field_label, _) in FIELDS.items():
                current, other = getattr(search, field), getattr(saved, field)
                if current != other:
                    options = SEARCH_OPTIONS.get(field, {})
                    rows.append(
                        (
                            field_label,
                            options.get(current, current),
                            options.get(other, other),
                        )
                    )
            table.setRowCount(len(rows))
            summary.setText(f"{len(rows)} farklı alan" if rows else "İki sorgu aynı.")
            for row, values in enumerate(rows):
                for col, value in enumerate(values):
                    table.setItem(row, col, QTableWidgetItem(value or "—"))
            table.resizeRowsToContents()

        choice.currentTextChanged.connect(show_differences)
        show_differences(choice.currentText())
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Kapat")
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()
        dialog.deleteLater()

    def _open(self):
        if self.result:
            opened = QDesktopServices.openUrl(QUrl(self.result[1]))
            message = (
                "Arama tarayıcıya gönderildi."
                if opened
                else "Tarayıcı açılamadı. Bağlantıyı kopyala."
            )
            self.statusBar().showMessage(message, 5000)

    def _copy_query(self):
        if self.result:
            QApplication.clipboard().setText(self.result[0])
            self.statusBar().showMessage("Sorgu kopyalandı.", 4000)

    def _copy_link(self):
        if self.result:
            QApplication.clipboard().setText(self.result[1])
            self.statusBar().showMessage("Bağlantı kopyalandı.", 4000)

    def _copy_command(self):
        if self.search:
            QApplication.clipboard().setText(self.search.shell_command())
            self.statusBar().showMessage("Terminal komutu kopyalandı.", 4000)

    def _import_library(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Favori yedeğini içe aktar", "", "Favori yedeği (*.json)"
        )
        if not path:
            return
        try:
            incoming = read_backup(Path(path).read_text(encoding="utf-8-sig"))
        except (OSError, TypeError, ValueError) as error:
            self.statusBar().showMessage(f"Yedek okunamadı · {error}", 7000)
            return
        merged = merge_entries(self.favorites.entries, incoming)
        added = len(merged) - len(self.favorites.entries)
        if not added:
            self.statusBar().showMessage("Eklenecek yeni favori yok.", 5000)
        elif self.favorites.replace(merged):
            current = self.favorite_list.currentItem()
            self.favorite_filter.clear()
            self._fill_favorites(current.text() if current else None)
            self.statusBar().showMessage(f"{added} favori eklendi.", 5000)
        else:
            self.statusBar().showMessage(self.favorites.write_error, 7000)

    def _export_library(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Favorileri yedekle", "favoriler.json", "Favori yedeği (*.json)"
        )
        if path:
            self._save_file(
                path,
                ".json",
                backup_json(self.favorites.entries),
                "Favoriler yedeklendi.",
            )

    def _export(self):
        if not self.result:
            return
        path, selected = QFileDialog.getSaveFileName(
            self, "Sorguyu dışa aktar", "sorgu", ";;".join(EXPORT_FILTERS)
        )
        if not path:
            return
        output, suffix = EXPORT_FILTERS[selected]
        self._save_file(
            path, suffix, format_output(*self.result, output), "Sorgu dışa aktarıldı."
        )

    def _show_sources(self):
        self._open_notebook()

    def _open_notebook(self, selected=None):
        if self.active_draft is None:
            return
        notebook = NotebookDialog(
            self, self.active_draft, self._export_notebook, selected=selected
        )
        notebook.exec()
        notebook.deleteLater()
        self._update_tab_title(self.tabs.currentIndex())
        self._update_tab_actions()

    def _find_workspace(self):
        finder = WorkspaceFinder(self, self._drafts())
        accepted = finder.exec() == QDialog.DialogCode.Accepted
        hit = finder.result_hit
        finder.deleteLater()
        if accepted and hit is not None:
            self.tabs.setCurrentIndex(hit.tab)
            if hit.source is None:
                self._focus_keywords()
            else:
                self._open_notebook(hit.source)

    def _show_reading_list(self):
        dialog = ReadingList(self, self._drafts(), self._export_reading_list)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        entry = dialog.result_entry
        dialog.deleteLater()
        if accepted and entry is not None:
            self.tabs.setCurrentIndex(entry.tab)
            self._open_notebook(entry.position)

    def _export_reading_list(self, dialog):
        path, _ = QFileDialog.getSaveFileName(
            dialog,
            "Görünen kaynakları dışa aktar",
            "okuma-listesi.md",
            "Markdown (*.md)",
        )
        if path:
            self._save_file(
                path,
                ".md",
                project_markdown(dialog.drafts, dialog.entries),
                "Okuma listesi dışa aktarıldı.",
                parent=dialog,
                notify=dialog.summary.setText,
            )

    def _open_project(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Araştırma projesini aç",
            "",
            PROJECT_FILTERS,
        )
        if not path:
            return
        try:
            incoming, active = read_project(Path(path).read_text(encoding="utf-8-sig"))
        except (OSError, TypeError, ValueError) as error:
            self.statusBar().showMessage(f"Proje açılamadı · {error}", 8000)
            return
        drafts, selected, added = merge_project(self._drafts(), incoming, active)
        self._set_tabs(drafts, selected)
        message = (
            f"Proje açıldı. {added} sekme eklendi."
            if added
            else "Proje sekmeleri zaten açık."
        )
        self.statusBar().showMessage(message, 5000)

    def _save_project(self):
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Araştırma projesini kaydet",
            f"arastirma{PROJECT_EXTENSION}",
            PROJECT_FILTERS,
        )
        if path:
            self._save_file(
                path,
                PROJECT_EXTENSION,
                project_json(self._drafts(), self.tabs.currentIndex()),
                "Araştırma projesi kaydedildi.",
            )

    def _export_project_report(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Araştırma raporunu dışa aktar", "arastirma.md", "Markdown (*.md)"
        )
        if path:
            self._save_file(
                path,
                ".md",
                project_markdown(self._drafts()),
                "Araştırma raporu dışa aktarıldı.",
            )

    def _export_notebook(self, notebook):
        draft = self.active_draft
        path, _ = QFileDialog.getSaveFileName(
            notebook, "Kaynak defterini dışa aktar", "kaynaklar.md", "Markdown (*.md)"
        )
        if path:
            self._save_file(
                path,
                ".md",
                notebook_markdown(draft.label(), draft.sources, self.result),
                "Kaynak defteri dışa aktarıldı.",
                parent=notebook,
                notify=notebook.info.setText,
            )

    def _save_file(
        self, path, suffix, text, success_message, *, parent=None, notify=None
    ):
        if notify is None:

            def notify(message):
                self.statusBar().showMessage(message, 6000)

        if not Path(path).suffix:
            # Dosya uzantısı eklendikten sonra çakışma da kontrol edilmeli.
            path += suffix
            if Path(path).exists():
                answer = QMessageBox.question(
                    parent or self,
                    "Dosyanın üzerine yaz",
                    "Var olan dosya değiştirilsin mi?",
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
        content = text.encode("utf-8")
        file = QSaveFile(path)
        if (
            file.open(QIODevice.OpenModeFlag.WriteOnly)
            and file.write(content) == len(content)
            and file.commit()
        ):
            notify(success_message)
        else:
            notify(f"Dosya yazılamadı · {file.errorString()}")

    def closeEvent(self, event):
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("splitter", self.splitter.saveState())
        self.settings.setValue(
            "workspace", serialize_workspace(self._drafts(), self.tabs.currentIndex())
        )
        self.settings.sync()
        super().closeEvent(event)


def app_settings():
    settings = QSettings(APP_NAME, APP_NAME)
    if settings.value("legacySettingsImported", False, type=bool):
        return settings
    previous = QSettings("GoogleDorkTool", "Google Dork Aracı")
    keys = ("favorites", "geometry", "splitter", "workspace")
    previous_keys = [key for key in keys if previous.contains(key)]
    if previous_keys:
        for key in previous_keys:
            if not settings.contains(key):
                settings.setValue(key, previous.value(key))
        settings.setValue("legacySettingsImported", True)
        settings.sync()
    return settings


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    window = SearchWindow(app_settings())
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
