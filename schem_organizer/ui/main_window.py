"""Ventana principal: zona para arrastrar schems + árbol de categorías."""
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QFrame,
                               QHBoxLayout, QHeaderView, QInputDialog, QLabel, QMainWindow,
                               QPushButton, QSlider, QSplitter, QTableWidget, QTableWidgetItem,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QComboBox)

from ..core import i18n
from ..core.categories import valid_folder_name
from ..core.file_ops import SCHEM_EXTENSIONS
from ..core.i18n import tr
from .import_flow import create_category, run_import
from .widgets import info, warn


# ============================================================ zona de arrastre
class DropZone(QFrame):
    def __init__(self, on_files):
        super().__init__()
        self.on_files = on_files
        self.setAcceptDrops(True)
        self.setObjectName("dropzone")
        self.setStyleSheet("#dropzone { border: 2px dashed #888; border-radius: 12px; }"
                           "#dropzone[hover=\"true\"] { border-color: #3a8; }")
        v = QVBoxLayout(self)
        v.addStretch()
        label = QLabel(tr("main.drop"))
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        label.setStyleSheet("font-size: 16px;")
        v.addWidget(label)
        btn = QPushButton(tr("main.pick_files"))
        btn.clicked.connect(self._pick)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(btn)
        row.addStretch()
        v.addLayout(row)
        v.addStretch()

    def _set_hover(self, on):
        self.setProperty("hover", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._set_hover(True)

    def dragLeaveEvent(self, e):
        self._set_hover(False)

    def dropEvent(self, e):
        self._set_hover(False)
        files = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        e.acceptProposedAction()
        if files:
            self.on_files(files)

    def _pick(self):
        patterns = " ".join("*" + ext for ext in sorted(SCHEM_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(self, tr("main.pick_files"), "",
                                                f"Schematics ({patterns})")
        if files:
            self.on_files([Path(f) for f in files])


# ============================================================ ajustes
class SettingsDialog(QDialog):
    def __init__(self, parent, settings, current_path: Path):
        super().__init__(parent)
        self.setWindowTitle(tr("settings.title"))
        self.new_path = None
        form = QFormLayout(self)

        self.lang = QComboBox()
        for code, name in i18n.available().items():
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(self.lang.findData(settings["language"]), 0))
        form.addRow(tr("settings.language"), self.lang)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(50, 100)
        self.slider.setValue(round(settings["threshold"] * 100))
        self.slider_label = QLabel()
        self.slider.valueChanged.connect(self._update_label)
        self._update_label()
        row = QHBoxLayout()
        row.addWidget(self.slider, 1)
        row.addWidget(self.slider_label)
        form.addRow(tr("settings.threshold"), row)
        hint = QLabel(tr("settings.threshold_help"))
        hint.setWordWrap(True)
        form.addRow("", hint)

        self.path_label = QLabel(str(current_path))
        self.path_label.setWordWrap(True)
        btn = QPushButton(tr("settings.change_folder"))
        btn.clicked.connect(self._change)
        form.addRow(tr("settings.folder"), self.path_label)
        form.addRow("", btn)
        note = QLabel(tr("settings.folder_help"))
        note.setWordWrap(True)
        form.addRow("", note)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _update_label(self):
        self.slider_label.setText(f"{self.slider.value()} %")

    def _change(self):
        folder = QFileDialog.getExistingDirectory(self, tr("start.pick_title"))
        if folder:
            self.new_path = Path(folder)
            self.path_label.setText(folder)


# ============================================================ historial
class HistoryDialog(QDialog):
    def __init__(self, parent, org):
        super().__init__(parent)
        self.org = org
        self.setWindowTitle(tr("history.title"))
        self.resize(950, 520)
        v = QVBoxLayout(self)
        lbl = QLabel(tr("history.help"))
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([tr("history.date"), tr("history.operation"),
                                              tr("history.state")])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        v.addWidget(self.table)
        row = QHBoxLayout()
        undo = QPushButton(tr("history.undo"))
        undo.clicked.connect(self._undo)
        close = QPushButton(tr("history.close"))
        close.clicked.connect(self.accept)
        row.addWidget(undo)
        row.addStretch()
        row.addWidget(close)
        v.addLayout(row)
        self._fill()

    def _fill(self):
        self.entries = self.org.kb.history()
        self.table.setRowCount(len(self.entries))
        for r, e in enumerate(self.entries):
            p = e.payload
            if e.kind == "import":
                text = tr("history.import_" + p["action"], name=p["name"], dst=p["dst"])
            else:
                text = tr("history.confirm", name=p["name"], dst=p["dst"])
            cells = [datetime.fromtimestamp(e.ts).strftime("%Y-%m-%d %H:%M"), text,
                     tr("history.undone") if e.undone else ""]
            for c, value in enumerate(cells):
                self.table.setItem(r, c, QTableWidgetItem(value))
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)

    def _undo(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        entry = self.entries[rows[0].row()]
        try:
            ok, key = self.org.undo(entry.id)
        except OSError as e:
            ok, key = False, ""
            warn(self, str(e))
        if key:
            (info if ok else warn)(self, tr(key))
        self._fill()


# ============================================================ ventana principal
class MainWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWindowTitle("Schem Organizer")
        self.resize(1100, 680)

        central = QWidget()
        root = QVBoxLayout(central)

        top = QHBoxLayout()
        self.path_label = QLabel()
        self.path_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        top.addWidget(self.path_label, 1)
        for text, slot in ((tr("main.rescan"), self.rescan), (tr("main.history"), self.history),
                           (tr("main.settings"), self.settings), (tr("main.open_yaml"), self.open_yaml)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            top.addWidget(b)
        root.addLayout(top)

        split = QSplitter()
        split.addWidget(DropZone(self.import_files))
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.addWidget(QLabel("<b>" + tr("main.categories") + "</b>"))
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        rv.addWidget(self.tree)
        new_btn = QPushButton(tr("main.new_folder"))
        new_btn.clicked.connect(self.new_folder)
        rv.addWidget(new_btn)
        split.addWidget(right)
        split.setSizes([620, 420])
        root.addWidget(split, 1)

        self.setCentralWidget(central)
        self.refresh()

    @property
    def org(self):
        return self.app.org

    def refresh(self):
        self.path_label.setText(tr("main.folder", path=str(self.org.root)))
        self.tree.clear()
        items = {}
        for p in self.org.tree.paths():
            parent, _, name = p.rpartition("/")
            item = QTreeWidgetItem([name])
            item.setData(0, Qt.UserRole, p)
            if parent:
                items[parent].addChild(item)
            else:
                self.tree.addTopLevelItem(item)
            items[p] = item
        n_files = len(self.org.kb.all_files())
        self.statusBar().showMessage(tr("main.status", cats=len(items), files=n_files))

    # ---------------------------------------------------------------- acciones
    def import_files(self, files):
        run_import(self, self.org, self.app.settings["threshold"], files)
        self.refresh()

    def rescan(self):
        from .startup import synchronize
        to_classify = synchronize(self, self.org)
        self.refresh()
        if to_classify:
            self.import_files(to_classify)
        else:
            self.statusBar().showMessage(tr("main.rescan_done"), 5000)

    def history(self):
        HistoryDialog(self, self.org).exec()
        self.refresh()

    def settings(self):
        dlg = SettingsDialog(self, self.app.settings, self.org.root)
        if dlg.exec() != QDialog.Accepted:
            return
        s = self.app.settings
        s["threshold"] = dlg.slider.value() / 100
        if dlg.lang.currentData() != s["language"]:
            s["language"] = dlg.lang.currentData()
            i18n.load(s["language"])
            self.app.rebuild_window()
            return
        if dlg.new_path and dlg.new_path.resolve() != self.org.root:
            self.app.change_folder(dlg.new_path)

    def open_yaml(self):
        info(self, tr("main.yaml_note"))
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.org.profile.categories_file)))

    def new_folder(self):
        selected = self.tree.currentItem()
        parent = selected.data(0, Qt.UserRole) if selected else ""
        name, ok = QInputDialog.getText(self, tr("main.new_folder"),
                                        tr("main.new_folder_in", parent=parent or "schematics"))
        if not ok or not name.strip():
            return
        if not valid_folder_name(name):
            warn(self, tr("folder.invalid"))
            return
        if create_category(self, self.org, f"{parent}/{name.strip()}" if parent else name.strip()):
            self.refresh()
