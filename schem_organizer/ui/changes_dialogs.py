"""
Diálogos que aparecen al iniciar (o al reescanear) cuando el programa
detecta cambios que no hizo él. Cada fila tiene una lista de acciones.
"""
from ..core.categories import parent_of
from ..core.i18n import tr
from .widgets import Dialog, ElidedLabel, Table, combo, label


class _ChangesDialog(Dialog):
    def __init__(self, parent, title, icon_name, intro, columns, width):
        super().__init__(parent, title, icon_name, sub=intro, width=width)
        self.table = Table(columns, max_height=420)
        self.body.addWidget(self.table, 1)
        self.combos = []
        self.add_button(tr("changes.later_all"), "ghost", slot=self.reject)
        self.add_button(tr("changes.apply2"), "primary", "check", slot=self.accept, default=True)

    def add_row(self, cells, actions: list[tuple[str, str]], default: str):
        c = combo(actions, default)
        self.table.add_row(cells + [c])
        self.combos.append(c)


class FolderChangesDialog(_ChangesDialog):
    def __init__(self, parent, changes):
        super().__init__(parent, tr("fc.title"), "refresh", tr("fc.sub"),
                         [(tr("fc.change"), 0), (tr("fc.action"), 260)], 720)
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
            self.add_row([label(text, wrap=True)], actions, "accept")

    def decisions(self):
        return [(ch, c.currentData()) for ch, c in zip(self.changes, self.combos)]


class FileChangesDialog(_ChangesDialog):
    def __init__(self, parent, changes, org):
        super().__init__(parent, tr("fic.title"), "file", tr("fic.intro"),
                         [(tr("fic.file"), 200), (tr("fic.change"), 0), (tr("fc.action"), 240)], 800)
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
            self.add_row([ElidedLabel(name, "mono"), label(text, wrap=True)], actions, default)

    def decisions(self):
        return [(ch, c.currentData()) for ch, c in zip(self.changes, self.combos)]
