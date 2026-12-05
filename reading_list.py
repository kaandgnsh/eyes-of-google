"""Açık sekmelerin yerel okuma listesi."""

from collections import Counter
from dataclasses import replace
from html import escape

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from sources import STATUSES
from workspace import reading_entries


class ReadingList(QDialog):
    def __init__(self, parent, drafts, export):
        super().__init__(parent)
        self.drafts = drafts
        self.entries = []
        self.result_entry = None
        self.setPalette(parent.palette())
        self.setWindowTitle("Okuma listesi")
        self.resize(815, 490)

        layout = QVBoxLayout(self)
        filters = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setPlaceholderText("Kaynak, sekme, site veya not ara")
        self.query.setAccessibleName("Okuma listesinde ara")
        self.query.setClearButtonEnabled(True)
        filters.addWidget(self.query, 1)
        self.status_filter = QComboBox()
        self.status_filter.setAccessibleName("Okuma durumuna göre süz")
        self.status_filter.addItem("Tüm durumlar", "")
        for status, label in STATUSES.items():
            self.status_filter.addItem(label, status)
        filters.addWidget(self.status_filter)
        self.export_button = QPushButton(
            QIcon.fromTheme("document-export"), "Görünenleri aktar"
        )
        self.export_button.setAutoDefault(False)
        self.export_button.clicked.connect(lambda: export(self))
        filters.addWidget(self.export_button)
        layout.addLayout(filters)

        self.summary = QLabel()
        layout.addWidget(self.summary)

        self.listing = QTreeWidget()
        self.listing.setAccessibleName("Okuma listesi kaynakları")
        self.listing.setColumnCount(3)
        self.listing.setHeaderLabels(("Kaynak", "Sekme", "Durum"))
        self.listing.setRootIsDecorated(False)
        self.listing.setUniformRowHeights(True)
        header = self.listing.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.listing.setColumnWidth(1, 205)
        layout.addWidget(self.listing, 3)

        self.note = QPlainTextEdit()
        self.note.setAccessibleName("Seçili kaynağın notu")
        self.note.setPlaceholderText("Kaynak notu")
        self.note.setReadOnly(True)
        self.note.setMaximumHeight(86)
        layout.addWidget(self.note, 1)

        footer = QHBoxLayout()
        self.mark = QComboBox()
        self.mark.setAccessibleName("Seçili kaynağın yeni durumu")
        for status, label in STATUSES.items():
            self.mark.addItem(label, status)
        footer.addWidget(self.mark)
        self.update_button = QPushButton(
            QIcon.fromTheme("document-save"), "Durumu güncelle"
        )
        self.update_button.setAutoDefault(False)
        footer.addWidget(self.update_button)
        footer.addStretch()
        self.show_button = QPushButton(
            QIcon.fromTheme("document-open"), "Defterde göster"
        )
        self.show_button.setAutoDefault(False)
        footer.addWidget(self.show_button)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.button(QDialogButtonBox.StandardButton.Close).setText("Kapat")
        close.rejected.connect(self.reject)
        footer.addWidget(close)
        layout.addLayout(footer)

        self.query.textChanged.connect(self._filter)
        self.status_filter.currentIndexChanged.connect(self._filter)
        self.listing.currentItemChanged.connect(self._update_selection)
        self.listing.itemActivated.connect(self._show_entry)
        self.mark.currentIndexChanged.connect(self._sync_update_button)
        self.update_button.clicked.connect(self._update_status)
        self.show_button.clicked.connect(self._show_entry)
        self._fill()
        self.query.setFocus()

    def _selected(self):
        item = self.listing.currentItem()
        if item is None:
            return None
        return self.entries[item.data(0, Qt.ItemDataRole.UserRole)]

    def _filter(self):
        entry = self._selected()
        self._fill((entry.tab, entry.position) if entry else None)

    def _fill(self, selection=None):
        status = self.status_filter.currentData()
        query = self.query.text()
        self.entries = reading_entries(self.drafts, query, status)
        self.export_button.setEnabled(bool(self.entries))
        with QSignalBlocker(self.listing):
            self.listing.clear()
            selected = None
            for row, entry in enumerate(self.entries):
                columns = (
                    entry.source.title,
                    entry.title,
                    STATUSES[entry.source.status],
                )
                item = QTreeWidgetItem(columns)
                item.setData(0, Qt.ItemDataRole.UserRole, row)
                item.setIcon(0, QIcon.fromTheme("document-open"))
                for column, text in enumerate((entry.source.url, entry.title)):
                    item.setToolTip(column, f"<qt>{escape(text)}</qt>")
                self.listing.addTopLevelItem(item)
                if (entry.tab, entry.position) == selection:
                    selected = item
            if self.entries:
                self.listing.setCurrentItem(selected or self.listing.topLevelItem(0))
        self._update_selection()

        total = Counter(entry.source.status for entry in reading_entries(self.drafts))
        if not total:
            summary = "Açık sekmelerde henüz kaynak yok."
        elif not self.entries:
            summary = "Bu filtreye uygun kaynak yok."
        else:
            counts = " · ".join(
                f"{total[key]} {label.lower()}" for key, label in STATUSES.items()
            )
            shown = (
                f"{len(self.entries)} / {sum(total.values())}"
                if query.strip() or status
                else str(len(self.entries))
            )
            summary = f"{shown} kaynak · {counts}"
        self.summary.setText(summary)

    def _update_selection(self):
        entry = self._selected()
        self.note.setPlainText(entry.source.note if entry else "")
        self.mark.setEnabled(entry is not None)
        self.show_button.setEnabled(entry is not None)
        with QSignalBlocker(self.mark):
            self.mark.setCurrentIndex(
                self.mark.findData(entry.source.status) if entry else -1
            )
        self._sync_update_button()

    def _sync_update_button(self):
        entry = self._selected()
        self.update_button.setEnabled(
            entry is not None and self.mark.currentData() != entry.source.status
        )

    def _update_status(self):
        entry = self._selected()
        status = self.mark.currentData()
        if entry is None or status not in STATUSES or status == entry.source.status:
            return
        self.drafts[entry.tab].sources[entry.position] = replace(
            entry.source, status=status
        )
        self._fill((entry.tab, entry.position))

    def _show_entry(self):
        entry = self._selected()
        if entry is not None:
            self.result_entry = entry
            self.accept()
