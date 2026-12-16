"""
Diálogos que aparecen al iniciar (o al reescanear) cuando el programa
detecta cambios que no hizo él. Cada fila tiene una lista de acciones.
"""
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QHeaderView, QLabel,
                               QTableWidget, QTableWidgetItem, QVBoxLayout)

from ..core.categories import parent_of
from ..core.i18n import tr


class _ChangesDialog(QDialog):
    def __init__(self, parent, title, intro, headers):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1000, 520)
        layout = QVBoxLayout(self)
        lbl = QLabel(intro)
        lbl.setWordWrap(True)
        layout.addWidget(lbl)
        self.table = QTableWidget(0, len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(len(headers) - 2, QHeaderView.Stretch)
        layout.addWidget(self.table)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr("changes.apply"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("changes.later_all"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.combos = []

    def add_row(self, cells: list[str], actions: list[tuple[str, str]], default: str):
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, text in enumerate(cells):
            item = QTableWidgetItem(text)
            item.setToolTip(text)
            self.table.setItem(r, c, item)
        combo = QComboBox()
        for value, label in actions:
            combo.addItem(label, value)
        combo.setCurrentIndex(max(combo.findData(default), 0))
        self.table.setCellWidget(r, len(cells), combo)
        self.combos.append(combo)

    def finish(self):
        self.table.resizeColumnsToContents()
        self.table.horizontalHeader().setSectionResizeMode(
            self.table.columnCount() - 2, QHeaderView.Stretch)


class FolderChangesDialog(_ChangesDialog):
    def __init__(self, parent, changes):
        super().__init__(parent, tr("fc.title"), tr("fc.intro"),
                         [tr("fc.change"), tr("fc.action")])
        self.changes = changes
        disk_new = [c.path for c in changes if c.kind == "disk_added"]
        yaml_new = [c.path for c in changes if c.kind == "yaml_added"]
        for ch in changes:
            text = tr("fc." + ch.kind, path=ch.path, old=ch.path, new=ch.new_path)
            if ch.kind in ("disk_renamed", "disk_moved"):
                actions = [("accept", tr("fc.disk_rename_ok")), ("reject", tr("fc.disk_rename_undo"))]
            elif ch.kind in ("yaml_renamed", "yaml_moved"):
                actions = [("accept", tr("fc.yaml_rename_ok")), ("reject", tr("fc.yaml_rename_undo"))]
            elif ch.kind == "disk_deleted":
                actions = [("accept", tr("fc.disk_deleted_ok")), ("reject", tr("fc.disk_deleted_undo"))]
                actions += [("rename:" + p, tr("fc.was_renamed", new=p)) for p in disk_new]
            elif ch.kind == "yaml_deleted":
                actions = [("accept", tr("fc.yaml_deleted_ok", parent=parent_of(ch.path) or "schematics")),
                           ("reject", tr("fc.yaml_deleted_undo"))]
                actions += [("rename:" + p, tr("fc.was_renamed", new=p)) for p in yaml_new]
            elif ch.kind == "disk_added":
                actions = [("accept", tr("fc.disk_added_ok")), ("later", tr("fc.later"))]
            else:  # yaml_added
                actions = [("accept", tr("fc.yaml_added_ok")), ("reject", tr("fc.yaml_added_undo"))]
            self.add_row([text], actions, "accept")
        self.finish()

    def decisions(self):
        return [(ch, combo.currentData()) for ch, combo in zip(self.changes, self.combos)]


class FileChangesDialog(_ChangesDialog):
    def __init__(self, parent, changes, org):
        super().__init__(parent, tr("fic.title"), tr("fic.intro"),
                         [tr("fic.file"), tr("fic.change"), tr("fc.action")])
        self.changes = changes
        for ch in changes:
            name = ch.rel_path.rsplit("/", 1)[-1]
            folder = parent_of(ch.rel_path) or tr("fic.root")
            if ch.kind == "new":
                text = tr("fic.new", folder=folder)
                actions = [("accept", tr("fic.accept")), ("classify", tr("fic.classify")),
                           ("later", tr("fc.later"))]
                default = "accept" if org.category_of(ch.rel_path) else "classify"
            else:
                text = tr("fic.moved", old=parent_of(ch.old_rel) or tr("fic.root"), new=folder)
                actions = [("accept", tr("fic.accept")), ("revert", tr("fic.revert")),
                           ("later", tr("fc.later"))]
                default = "accept"
            self.add_row([name, text], actions, default)
        self.finish()

    def decisions(self):
        return [(ch, combo.currentData()) for ch, combo in zip(self.changes, self.combos)]
