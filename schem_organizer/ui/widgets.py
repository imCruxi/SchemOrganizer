"""Piezas de interfaz reutilizables."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QInputDialog, QMessageBox,
                               QProgressDialog, QStyle, QStyleOptionComboBox, QStylePainter,
                               QWidget)

from ..core.categories import valid_folder_name
from ..core.file_ops import Resolution
from ..core.i18n import tr


class CategoryCombo(QComboBox):
    """Lista desplegable con el árbol completo de categorías (con sangría)."""

    def __init__(self, paths: list[str], empty_text: str | None = None,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setMaxVisibleItems(25)
        if empty_text is not None:
            self.addItem(empty_text, "")
        for p in paths:
            depth = p.count("/")
            self.addItem("    " * depth + p.rsplit("/", 1)[-1], p)
            self.setItemData(self.count() - 1, p, Qt.ToolTipRole)

    def path(self) -> str:
        return self.currentData() or ""

    def paintEvent(self, _event):
        """Cerrada muestra la ruta completa (abierta, el árbol con sangría)."""
        painter = QStylePainter(self)
        opt = QStyleOptionComboBox()
        self.initStyleOption(opt)
        opt.currentText = self.path() or self.currentText().strip()
        painter.drawComplexControl(QStyle.CC_ComboBox, opt)
        painter.drawControl(QStyle.CE_ComboBoxLabel, opt)

    def set_path(self, path: str):
        i = self.findData(path)
        if i >= 0:
            self.setCurrentIndex(i)


def ask_conflict(parent: QWidget | None, dst: Path) -> Resolution:
    """El archivo ya existe en el destino: sobrescribir, renombrar u omitir."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Warning)
    box.setWindowTitle(tr("conflict.title"))
    box.setText(tr("conflict.text", name=dst.name, folder=str(dst.parent)))
    b_over = box.addButton(tr("conflict.overwrite"), QMessageBox.DestructiveRole)
    b_ren = box.addButton(tr("conflict.rename"), QMessageBox.AcceptRole)
    box.addButton(tr("conflict.skip"), QMessageBox.RejectRole)
    box.exec()
    clicked = box.clickedButton()
    if clicked is b_over:
        return Resolution("overwrite")
    if clicked is b_ren:
        stem, suffix = dst.stem, dst.suffix
        n = 2
        while (dst.parent / f"{stem} ({n}){suffix}").exists():
            n += 1
        suggestion = f"{stem} ({n}){suffix}"
        while True:
            name, ok = QInputDialog.getText(parent, tr("conflict.rename"),
                                            tr("conflict.new_name"), text=suggestion)
            if not ok:
                return Resolution("skip")
            name = name.strip()
            if not Path(name).suffix:
                name += suffix
            if valid_folder_name(name) and not (dst.parent / name).exists():
                return Resolution("rename", name)
            QMessageBox.warning(parent, tr("conflict.rename"), tr("conflict.invalid"))
            suggestion = name
    return Resolution("skip")


class Progress:
    """Barra de progreso para tareas largas (ej: calcular huellas)."""

    def __init__(self, parent, text):
        self.dlg = QProgressDialog(text, "", 0, 100, parent)
        self.dlg.setWindowTitle("Schem Organizer")
        self.dlg.setCancelButton(None)
        self.dlg.setWindowModality(Qt.WindowModal)
        self.dlg.setMinimumDuration(400)

    def __call__(self, i, total):
        self.dlg.setMaximum(max(total, 1))
        self.dlg.setValue(i)
        QApplication.processEvents()

    def close(self):
        self.dlg.close()


def info(parent, text):
    QMessageBox.information(parent, "Schem Organizer", text)


def warn(parent, text):
    QMessageBox.warning(parent, "Schem Organizer", text)
