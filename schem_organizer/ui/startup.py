"""
Arranque: idioma, carpeta schematics, primer uso y sincronización.
"""
from pathlib import Path

from PySide6.QtCore import QLocale, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QDialog, QFileDialog

from ..core import i18n
from ..core.categories import CategoryFileError, ExternalEditError, parent_of
from ..core.i18n import tr
from ..core.organizer import Organizer
from ..core.scanner import list_disk
from .changes_dialogs import FileChangesDialog, FolderChangesDialog
from .theme import C
from .widgets import (CheckCard, Dialog, Progress, ask_conflict, combo, info, label, question,
                      warn, warn_box)


def choose_language(settings, force=False):
    langs = i18n.available()
    if settings["language"] in langs and not force:
        i18n.load(settings["language"])
        return
    system = QLocale.system().name().split("_")[0]  # idioma del sistema, ej: "es"
    dlg = Dialog(None, "Schem Organizer", "folder", width=380)
    dlg.section("Idioma / Language")
    c = combo(list(langs.items()), system if system in langs else i18n.FALLBACK)
    dlg.body.addWidget(c)
    dlg.add_button("OK", "primary", slot=dlg.accept, default=True)
    dlg.exec()
    settings["language"] = c.currentData() or i18n.FALLBACK
    i18n.load(settings["language"])


def ask_folder(parent=None) -> Path | None:
    dlg = Dialog(parent, tr("start.pick_title"), "folder", width=460)
    dlg.body.addWidget(label(tr("start.pick_folder"), wrap=True))
    dlg.add_button(tr("ui.cancel"), slot=dlg.reject)
    dlg.add_button(tr("pick.choose_btn"), "primary", "folder", slot=dlg.accept, default=True)
    if dlg.exec() != QDialog.Accepted:
        return None
    folder = QFileDialog.getExistingDirectory(parent, tr("start.pick_title"))
    if not folder:
        return None
    path = Path(folder)
    if path.name.lower() != "schematics" and not question(parent, tr("start.not_schematics", name=path.name)):
        return ask_folder(parent)
    return path


def _first_run(parent, path: Path):
    """Primera vez con esta carpeta. Devuelve Organizer, "other" o None (salir).
    Si la carpeta ya tenía schems, org.first_action dice qué eligió el usuario:
    "sort" (analizar y ordenar) o "keep" (dejarlas como están)."""
    dirs, files = list_disk(path)
    dlg = Dialog(parent, tr("first.title"), "folder", width=660)
    if files:
        dlg.body.addWidget(warn_box(tr("first.found", files=len(files), dirs=len(dirs))))
        dlg.body.addWidget(label(tr("first.sort_explain"), wrap=True))
        dlg.body.addWidget(label(tr("first.nothing_moves"), "help", wrap=True))
    else:
        dlg.body.addWidget(label(tr("first.empty"), "sub", wrap=True))
    tree = CheckCard(tr("first.tree"), tr("first.tree_sub"), checked=True)
    dlg.body.addWidget(tree)
    choice = ["quit"]

    def pick(value):
        choice[0] = value
        dlg.accept()

    dlg.add_button(tr("first.quit"), "ghost", slot=dlg.reject, left=True)
    dlg.add_button(tr("first.other"), slot=lambda: pick("other"), left=True)
    if files:
        dlg.add_button(tr("first.keep"), slot=lambda: pick("keep"))
        dlg.add_button(tr("first.sort"), "primary", "sparkle", slot=lambda: pick("sort"), default=True)
    else:
        dlg.add_button(tr("first.continue2"), "primary", slot=lambda: pick("go"), default=True)
    dlg.exec()
    if choice[0] == "other":
        return "other"
    if choice[0] not in ("go", "sort", "keep"):
        return None
    org = Organizer.create(path, tree.isChecked())
    org.first_action = choice[0] if choice[0] != "go" else None
    return org


def first_steps(parent, org: Organizer, settings) -> str | None:
    """Después del primer uso: ordenar las schems que ya había (o dejarlas).
    Devuelve lo que devolvió run_sort, o None."""
    action = getattr(org, "first_action", None)
    org.first_action = None
    if action is None:
        return None
    if action == "sort":
        if not org.tree.paths():
            # sin árbol recomendado: tus carpetas pasan a ser las categorías
            sync_folders(parent, org)
        from .sort_flow import run_sort
        result = run_sort(parent, org, settings, first_run=True)
        if result != "cancelled":
            return result
    # "dejarlas como están" (o se canceló la ordenación)
    dirs, _files = list_disk(org.root)
    if org.tree.paths():
        org.add_foreign_dirs(dirs)  # no se pregunta por cada carpeta vieja
    info(parent, tr("first.kept_info"))
    return None


def update_defaults(parent, org: Organizer):
    """Pasa a tu categories.yaml lo nuevo del árbol recomendado (y avisa)."""
    try:
        report = org.update_defaults()
    except ExternalEditError:
        return  # lo editaste con el programa abierto: se intentará la próxima vez
    except (OSError, CategoryFileError) as e:
        warn(parent, tr("sync.error", error=str(e)))
        return
    if report:
        info(parent, tr("defaults.updated", details=defaults_details(report.as_dict())))


def defaults_details(p: dict) -> str:
    lines = []
    tops = [d for d in p["added_dirs"] if parent_of(d) not in p["added_dirs"]]
    if tops:
        lines.append(tr("defaults.dirs", dirs=", ".join(tr("history.quoted", name=d) for d in tops)))
    for key, n in (("keywords", p["added_keywords"]), ("removed", p["removed_keywords"]),
                   ("synonyms", p["added_synonyms"])):
        if n:
            lines.append(tr("defaults." + key, n=n))
    return "\n".join(lines)


def sync_folders(parent, org: Organizer):
    """Revisa los cambios de carpetas hechos fuera del programa."""
    resolver = lambda dst: ask_conflict(parent, dst)  # noqa: E731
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
            dlg = Dialog(parent, "categories.yaml", "alert", width=500, icon_color=C["danger"])
            dlg.body.addWidget(label(tr("yaml.broken", error=str(e)), wrap=True))
            dlg.add_button(tr("first.quit"), slot=dlg.reject)
            dlg.add_button(tr("yaml.open"), "primary", "edit", slot=dlg.accept, default=True)
            if dlg.exec() == QDialog.Accepted:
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
    update_defaults(parent, org)
    sync_folders(parent, org)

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
