"""Masaüstü kaynak defteri ve kayıt düzenleyicisi."""

from PySide6.QtCore import QSignalBlocker, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from library import search_key
from sources import STATUSES, Source


class SourceEditor(QDialog):
    def __init__(self, parent, source, existing):
        super().__init__(parent)
        self.setPalette(parent.palette())
        self.existing = existing
        self.source = None
        self.setWindowTitle("Kaynağı düzenle" if source else "Kaynak ekle")
        self.resize(510, 315)

        self.title = QLineEdit(source.title if source else "")
        self.title.setPlaceholderText("Boş bırakılırsa alan adı kullanılır")
        self.url = QLineEdit(source.url if source else "")
        self.url.setPlaceholderText("https://")
        self.status = QComboBox()
        for key, label in STATUSES.items():
            self.status.addItem(label, key)
        if source:
            self.status.setCurrentIndex(self.status.findData(source.status))
        self.note = QPlainTextEdit(source.note if source else "")

        form = QFormLayout(self)
        form.addRow("Bağlantı", self.url)
        form.addRow("Başlık", self.title)
        form.addRow("Durum", self.status)
        form.addRow("Not", self.note)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        form.addRow(self.hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_button.setText("Kaydet")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Vazgeç")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self.title.textChanged.connect(self._validate)
        self.url.textChanged.connect(self._validate)
        self.status.currentIndexChanged.connect(self._validate)
        self.note.textChanged.connect(self._validate)
        self._validate()
        self.url.setFocus()

    def _validate(self):
        self.source = None
        hint = ""
        if self.url.text().strip():
            candidate = Source(
                self.title.text(),
                self.url.text(),
                self.status.currentData(),
                self.note.toPlainText(),
            )
            try:
                candidate = candidate.validated()
                if candidate.key() in self.existing:
                    hint = "Bu bağlantı bu sekmede zaten kayıtlı."
                else:
                    self.source = candidate
            except ValueError as error:
                hint = str(error)
        self.save_button.setEnabled(self.source is not None)
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))


class NotebookDialog(QDialog):
    def __init__(self, parent, draft, export, selected=None):
        super().__init__(parent)
        self.setPalette(parent.palette())
        self.sources = draft.sources
        self.setWindowTitle("Kaynak defteri")
        self.resize(820, 565)

        layout = QVBoxLayout(self)
        tools = QHBoxLayout()
        add = QPushButton(QIcon.fromTheme("list-add"), "Kaynak ekle")
        add.clicked.connect(lambda: self._edit())
        tools.addWidget(add)
        self.find = QLineEdit()
        self.find.setAccessibleName("Kaynaklarda ara")
        self.find.setPlaceholderText("Kaynaklarda ara")
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self._filter)
        tools.addWidget(self.find, 1)
        self.export = QPushButton(
            QIcon.fromTheme("document-export"), "Markdown’a aktar"
        )
        self.export.clicked.connect(lambda: export(self))
        tools.addWidget(self.export)
        layout.addLayout(tools)

        self.table = QTableWidget(0, 3)
        self.table.setAccessibleName("Kaydedilen kaynaklar")
        self.table.setHorizontalHeaderLabels(("Başlık", "Site", "Durum"))
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(1, 170)
        self.table.currentCellChanged.connect(self._update_selection)
        self.table.itemDoubleClicked.connect(self._edit_selection)
        layout.addWidget(self.table, 3)

        self.link = QLineEdit()
        self.link.setAccessibleName("Seçili kaynağın bağlantısı")
        self.link.setReadOnly(True)
        self.link.setPlaceholderText("Kaynak bağlantısı")
        layout.addWidget(self.link)

        self.note = QPlainTextEdit()
        self.note.setAccessibleName("Seçili kaynağın notu")
        self.note.setReadOnly(True)
        self.note.setPlaceholderText("Kaynak notu")
        self.note.setMaximumHeight(105)
        layout.addWidget(self.note, 1)

        footer = QHBoxLayout()
        self.open_button = QPushButton(
            QIcon.fromTheme("internet-web-browser"), "Tarayıcıda aç"
        )
        self.copy_button = QPushButton(
            QIcon.fromTheme("edit-copy"), "Bağlantıyı kopyala"
        )
        self.edit_button = QPushButton(QIcon.fromTheme("document-edit"), "Düzenle")
        self.remove_button = QPushButton(QIcon.fromTheme("edit-delete"), "Sil")
        for button, slot in (
            (self.open_button, self._open),
            (self.copy_button, self._copy),
            (self.edit_button, self._edit_selection),
            (self.remove_button, self._remove),
        ):
            button.clicked.connect(slot)
            footer.addWidget(button)
        footer.addStretch()
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.button(QDialogButtonBox.StandardButton.Close).setText("Kapat")
        close.rejected.connect(self.reject)
        footer.addWidget(close)
        layout.addLayout(footer)

        self.info = QLabel()
        layout.addWidget(self.info)
        self._fill_table(selected)
        add.setFocus()

    def _selection(self):
        item = self.table.item(self.table.currentRow(), 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _fill_table(self, select=None):
        tokens = search_key(self.find.text()).split()
        visible = [
            (index, source)
            for index, source in enumerate(self.sources)
            if source.matches(tokens)
        ]

        with QSignalBlocker(self.table):
            self.table.clearContents()
            self.table.setRowCount(len(visible))
            selected = 0
            for row, (index, source) in enumerate(visible):
                for column, text in enumerate(
                    (source.title, source.host(), STATUSES[source.status])
                ):
                    item = QTableWidgetItem(text)
                    item.setData(Qt.ItemDataRole.UserRole, index)
                    self.table.setItem(row, column, item)
                if select == index:
                    selected = row
            if visible:
                self.table.setCurrentCell(selected, 0)
        self._update_selection()
        if not self.sources:
            message = "Bu sekmede henüz kaynak yok."
        elif not visible:
            message = "Eşleşen kaynak yok."
        elif tokens:
            message = f"{len(visible)} / {len(self.sources)} kaynak"
        else:
            message = f"{len(self.sources)} kaynak"
        self.info.setText(message)

    def _filter(self):
        self._fill_table(self._selection())

    def _update_selection(self):
        index = self._selection()
        source = self.sources[index] if index is not None else None
        self.link.setText(source.url if source else "")
        self.link.setCursorPosition(0)
        self.note.setPlainText(source.note if source else "")
        for button in (
            self.open_button,
            self.copy_button,
            self.edit_button,
            self.remove_button,
        ):
            button.setEnabled(source is not None)
        self.export.setEnabled(bool(self.sources))

    def _edit_selection(self):
        index = self._selection()
        if index is not None:
            self._edit(index)

    def _edit(self, index=None):
        current = self.sources[index] if index is not None else None
        existing = {
            source.key()
            for position, source in enumerate(self.sources)
            if position != index
        }
        editor = SourceEditor(self, current, existing)
        accepted = editor.exec() == QDialog.DialogCode.Accepted
        source = editor.source
        editor.deleteLater()
        if not accepted or source is None:
            return
        if index is None:
            index = len(self.sources)
            self.sources.append(source)
        else:
            self.sources[index] = source
        self.find.clear()
        self._fill_table(index)

    def _remove(self):
        index = self._selection()
        if index is None:
            return
        answer = QMessageBox.question(
            self, "Kaynağı sil", "Seçili kaynak bu sekmeden silinsin mi?"
        )
        if answer == QMessageBox.StandardButton.Yes:
            del self.sources[index]
            self._fill_table(index)

    def _copy(self):
        index = self._selection()
        if index is not None:
            QApplication.clipboard().setText(self.sources[index].url)
            self.info.setText("Bağlantı kopyalandı.")

    def _open(self):
        index = self._selection()
        if index is not None:
            if QDesktopServices.openUrl(QUrl(self.sources[index].url)):
                self.info.setText("Kaynak tarayıcıya gönderildi.")
            else:
                self.info.setText("Tarayıcı açılamadı. Bağlantıyı kopyala.")
