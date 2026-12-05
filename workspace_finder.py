"""Yerel sekme ve kaynaklara klavyeyle erişim."""

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QLineEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from workspace import find_workspace


class WorkspaceFinder(QDialog):
    def __init__(self, parent, drafts):
        super().__init__(parent)
        self.drafts = drafts
        self.hits = []
        self.result_hit = None
        self.setPalette(parent.palette())
        self.setWindowTitle("Sekme veya kaynak bul")
        self.resize(680, 380)

        layout = QVBoxLayout(self)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Sekme, site, kaynak, not veya okuma durumu ara")
        self.query.setAccessibleName("Sekme veya kaynak ara")
        self.query.setClearButtonEnabled(True)
        layout.addWidget(self.query)

        self.listing = QTreeWidget()
        self.listing.setAccessibleName("Arama sonuçları")
        self.listing.setColumnCount(2)
        self.listing.setHeaderLabels(("Sonuç", "Konum"))
        self.listing.setRootIsDecorated(False)
        self.listing.setUniformRowHeights(True)
        header = self.listing.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        self.listing.setColumnWidth(1, 240)
        layout.addWidget(self.listing, 1)
        self.info = QLabel()
        layout.addWidget(self.info)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Open
            | QDialogButtonBox.StandardButton.Cancel
        )
        self.open_button = buttons.button(QDialogButtonBox.StandardButton.Open)
        self.open_button.setText("Aç")
        self.open_button.setAutoDefault(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
        buttons.accepted.connect(self._accept_hit)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.query.textChanged.connect(self._refresh)
        self.query.returnPressed.connect(self._accept_hit)
        self.listing.itemActivated.connect(self._accept_hit)
        for key, step in (("Up", -1), ("Down", 1)):
            shortcut = QShortcut(QKeySequence(key), self.query)
            shortcut.setContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.activated.connect(lambda direction=step: self._step(direction))
        self._refresh()
        self.query.setFocus()

    def _refresh(self):
        self.hits = find_workspace(self.drafts, self.query.text())
        self.listing.clear()
        for i, hit in enumerate(self.hits):
            item = QTreeWidgetItem((hit.title, hit.location))
            icon = "document-open" if hit.source is not None else "tab-new"
            item.setIcon(0, QIcon.fromTheme(icon))
            item.setData(0, Qt.ItemDataRole.UserRole, i)
            for column, text in enumerate((hit.title, hit.location)):
                item.setToolTip(column, f"<qt>{escape(text)}</qt>")
            self.listing.addTopLevelItem(item)
        if self.hits:
            self.listing.setCurrentItem(self.listing.topLevelItem(0))
        self.open_button.setEnabled(bool(self.hits))
        self.info.setText(
            f"{len(self.hits)} sonuç" if self.hits else "Eşleşen sekme veya kaynak yok."
        )

    def _step(self, direction):
        if self.hits:
            index = self.listing.indexOfTopLevelItem(self.listing.currentItem())
            index = (index + direction) % len(self.hits)
            self.listing.setCurrentItem(self.listing.topLevelItem(index))

    def _accept_hit(self):
        item = self.listing.currentItem()
        if item is not None:
            self.result_hit = self.hits[item.data(0, Qt.ItemDataRole.UserRole)]
            self.accept()
