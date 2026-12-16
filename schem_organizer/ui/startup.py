"""
Arranque: idioma, carpeta schematics, primer uso y sincronización.
"""
from pathlib import Path

from PySide6.QtCore import QLocale, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QLabel,
                               QMessageBox, QVBoxLayout)

from ..core import i18n
from ..core.categories import CategoryFileError, ExternalEditError
from ..core.i18n import tr
from ..core.organizer import Organizer
from ..core.scanner import list_disk
from .changes_dialogs import FileChangesDialog, FolderChangesDialog
from .widgets import Progress, ask_conflict, warn


def choose_language(settings, force=False):
    langs = i18n.available()
    if settings["language"] in langs and not force:
        i18n.load(settings["language"])
        return
    dlg = QDialog()
    dlg.setWindowTitle("Schem Organizer")
    v = QVBoxLayout(dlg)
    v.addWidget(QLabel("Idioma / Language"))
    combo = QComboBox()
    for code, name in langs.items():
        combo.addItem(name, code)
    system = QLocale.system().name().split("_")[0]  # idioma del sistema, ej: "es"
    combo.setCurrentIndex(max(combo.findData(system), 0))
    v.addWidget(combo)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok)
    buttons.accepted.connect(dlg.accept)
    v.addWidget(buttons)
    dlg.exec()
    settings["language"] = combo.currentData() or i18n.FALLBACK
    i18n.load(settings["language"])


def ask_folder(parent=None) -> Path | None:
    QMessageBox.information(parent, "Schem Organizer", tr("start.pick_folder"))
    folder = QFileDialog.getExistingDirectory(parent, tr("start.pick_title"))
    if not folder:
        return None
    path = Path(folder)
    if path.name.lower() != "schematics":
        answer = QMessageBox.question(parent, "Schem Organizer",
                                      tr("start.not_schematics", name=path.name))
        if answer != QMessageBox.Yes:
            return ask_folder(parent)
    return path


def _first_run(parent, path: Path):
    """Primera vez con esta carpeta. Devuelve Organizer, "other" o None (salir)."""
    dirs, files = list_disk(path)
    if dirs or files:
        box = QMessageBox(parent)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle("Schem Organizer")
        box.setText(tr("first.not_empty", files=len(files), dirs=len(dirs)))
        b_go = box.addButton(tr("first.continue"), QMessageBox.AcceptRole)
        b_other = box.addButton(tr("first.other"), QMessageBox.ActionRole)
        box.addButton(tr("first.quit"), QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is b_other:
            return "other"
        if box.clickedButton() is not b_go:
            return None
    answer = QMessageBox.question(parent, "Schem Organizer", tr("first.default_tree"))
    return Organizer.create(path, answer == QMessageBox.Yes)


def open_organizer(settings, parent=None) -> Organizer | None:
    """Abre la carpeta configurada (o pide una). None = el usuario canceló."""
    while True:
        raw = settings["schematics_path"]
        path = Path(raw) if raw else None
        if path is None or not path.is_dir():
            if path is not None:
                warn(parent, tr("start.missing", path=str(path)))
            path = ask_folder(parent)
            if path is None:
                return None
            settings["schematics_path"] = str(path)
        try:
            org = Organizer.open(path)
        except CategoryFileError as e:
            from ..core.profiles import Profile
            box = QMessageBox(parent)
            box.setIcon(QMessageBox.Critical)
            box.setWindowTitle("Schem Organizer")
            box.setText(tr("yaml.broken", error=str(e)))
            b_open = box.addButton(tr("yaml.open"), QMessageBox.AcceptRole)
            box.addButton(tr("first.quit"), QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is b_open:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(Profile(path).categories_file)))
            return None
        if org is None:
            org = _first_run(parent, path)
            if org == "other":
                settings["schematics_path"] = None
                continue
        return org


def synchronize(parent, org: Organizer) -> list[Path]:
    """Revisa carpetas y archivos. Devuelve las schems que el usuario quiere
    clasificar ahora."""
    resolver = lambda dst: ask_conflict(parent, dst)  # noqa: E731
    org.purge_history()
    try:
        org.fix_case()
        later = set()
        for _round in range(5):  # tras aplicar cambios puede aparecer alguno más
            changes = [c for c in org.folder_changes() if (c.kind, c.path) not in later]
            if not changes:
                break
            dlg = FolderChangesDialog(parent, changes)
            if dlg.exec() != QDialog.Accepted:
                break
            decisions = dlg.decisions()
            later |= {(c.kind, c.path) for c, d in decisions if d == "later"}
            org.apply_folder_changes(decisions, resolver)
    except ExternalEditError:
        warn(parent, tr("yaml.external_edit"))
    except OSError as e:
        warn(parent, tr("sync.error", error=str(e)))

    progress = Progress(parent, tr("sync.scanning"))
    try:
        if org.needs_baseline():
            org.baseline_index(progress)
            return []
        changes = org.file_changes(progress)
    finally:
        progress.close()
    if not changes:
        return []
    dlg = FileChangesDialog(parent, changes, org)
    if dlg.exec() != QDialog.Accepted:
        return []
    to_classify = []
    for change, decision in dlg.decisions():
        if decision == "classify":
            to_classify.append(org.root / change.rel_path)
        else:
            try:
                org.apply_file_decision(change, decision, resolver)
            except OSError as e:
                warn(parent, tr("sync.error", error=str(e)))
    return to_classify
