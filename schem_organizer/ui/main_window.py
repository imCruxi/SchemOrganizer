"""
Ventana principal.

  ┌ barra superior: logo · carpeta schematics · Reescanear · Historial · categories.yaml · ⚙
  ├ izquierda: zona para soltar schems + panel "Últimas colocadas" / "En <carpeta>"
  ├ derecha:   árbol de categorías (+ = carpeta nueva)
  └ barra de estado: cambios pendientes · nº de categorías · nº de schems · confianza mínima
"""
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QFontMetrics
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QPushButton, QScrollArea, QSlider, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from ..core import i18n
from ..core.categories import parent_of, valid_folder_name
from ..core.file_ops import SCHEM_EXTENSIONS, is_schematic
from ..core.i18n import tr
from . import theme
from .import_flow import create_category, nice, run_import
from .theme import C
from .widgets import (CategoryPicker, Dialog, ElidedLabel, Pill, Table, button, combo, hbox,
                      icon_label, label, line_edit, question, right, set_error, warn)


# ============================================================ piezas de la ventana
class DropZone(QFrame):
    """Recuadro punteado donde se sueltan las schems."""

    def __init__(self, on_files):
        super().__init__()
        self.on_files = on_files
        self.setAcceptDrops(True)
        self.setObjectName("dropzone")
        self.setMinimumHeight(240)
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(12)
        v.addStretch()
        ico = QFrame()
        ico.setObjectName("dropIcon")
        ico.setFixedSize(56, 56)
        il = QVBoxLayout(ico)
        il.setContentsMargins(0, 0, 0, 0)
        il.addWidget(icon_label("upload", C["accent_ink"], 26), 0, Qt.AlignCenter)
        v.addWidget(ico, 0, Qt.AlignHCenter)
        title = QLabel(tr("main.drop_title"))
        title.setFont(theme.ui_font(17, QFont.DemiBold))
        title.setAlignment(Qt.AlignCenter)
        v.addWidget(title)
        sub = label(tr("main.drop_sub"), "sub", wrap=True)
        sub.setAlignment(Qt.AlignCenter)
        v.addWidget(sub)
        v.addWidget(button(tr("main.pick_files"), icon_name="file", slot=self._pick), 0, Qt.AlignHCenter)
        v.addStretch()

    def _set_hover(self, on):
        self.setProperty("hover", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._set_hover(True)

    def dragLeaveEvent(self, _e):
        self._set_hover(False)

    def dropEvent(self, e):
        self._set_hover(False)
        files = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        e.acceptProposedAction()
        if files:
            QTimer.singleShot(0, lambda: self.on_files(files))  # no bloquear el arrastre

    def _pick(self):
        patterns = " ".join("*" + ext for ext in sorted(SCHEM_EXTENSIONS))
        files, _ = QFileDialog.getOpenFileNames(self, tr("main.pick_files"), "",
                                                f"Schematics ({patterns})")
        if files:
            self.on_files([Path(f) for f in files])


def chip(text: str, max_width: int = 0) -> QFrame:
    """Recuadro gris con un icono de carpeta y una ruta (texto mono)."""
    f = QFrame()
    f.setObjectName("chip")
    f.setFixedHeight(theme.CONTROL_H)
    h = hbox(icon_label("folder", C["muted"], 13), (ElidedLabel(text, "mono_muted"), 1), spacing=6)
    h.setContentsMargins(10, 0, 10, 0)
    f.setLayout(h)
    if max_width:
        f.setMaximumWidth(max_width)
        f.setMinimumWidth(min(max_width, 120,
                              QFontMetrics(theme.mono_font(12)).horizontalAdvance(text) + 46))
    return f


class Toast(QFrame):
    """Aviso pequeño abajo a la derecha que desaparece solo."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("toast")
        self.setFixedWidth(340)
        h = QHBoxLayout(self)
        h.setContentsMargins(14, 12, 10, 12)
        h.setSpacing(12)
        self.ico = QLabel()
        self.ico.setFixedSize(17, 17)
        h.addWidget(self.ico, 0, Qt.AlignTop)
        v = QVBoxLayout()
        v.setSpacing(3)
        self.title = QLabel()
        self.title.setFont(theme.ui_font(13, QFont.DemiBold))
        self.sub = label("", "help", wrap=True)
        v.addWidget(self.title)
        v.addWidget(self.sub)
        h.addLayout(v, 1)
        close = button(kind="bare", icon_name="x")
        close.clicked.connect(self.hide)
        h.addWidget(close, 0, Qt.AlignTop)
        self.timer = QTimer(self, singleShot=True, interval=4500, timeout=self.hide)
        self.hide()

    def show_message(self, title: str, sub: str = "", kind: str = "ok"):
        color = C["warn"] if kind == "warn" else C["accent_ink"]
        self.ico.setPixmap(theme.pixmap("check" if kind == "ok" else "alert", color, 17))
        self.title.setText(title)
        self.sub.setText(sub)
        self.sub.setVisible(bool(sub))
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()
        self.timer.start()

    def place(self):
        p = self.parentWidget()
        self.move(p.width() - self.width() - 16, p.height() - self.height() - 44)


# ============================================================ ajustes
class SettingsDialog(Dialog):
    def __init__(self, parent, settings, current_path: Path):
        super().__init__(parent, tr("settings.title"), "settings", width=500)
        self.new_path = None

        self.section(tr("settings.language"))
        self.lang = combo(list(i18n.available().items()), settings["language"])
        self.body.addWidget(self.lang)

        head = QLabel(tr("settings.threshold"))
        head.setProperty("role", "label")
        tip = icon_label("info", C["muted"], 14)
        tip.setToolTip(tr("settings.threshold_tip"))
        self.value = label("", "mono")
        self.value.setStyleSheet(f"color: {C['accent_ink']};")
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(50, 100)
        self.slider.setValue(round(settings["threshold"] * 100))
        self.slider.setFixedHeight(20)
        self.slider.valueChanged.connect(lambda v: self.value.setText(f"{v} %"))
        self.value.setText(f"{self.slider.value()} %")
        box = QVBoxLayout()
        box.setSpacing(8)
        box.addLayout(hbox(head, tip, None, self.value, spacing=6))
        box.addWidget(self.slider)
        box.addWidget(label(tr("settings.threshold_help"), "help", wrap=True))
        self.body.addLayout(box)

        self.section(tr("settings.folder"))
        self.path_chip = chip(str(current_path))
        self.path_row = hbox((self.path_chip, 1), button(tr("settings.change"), slot=self._change))
        self.body.addLayout(self.path_row)
        self.body.addWidget(label(tr("settings.folder_help"), "help", wrap=True))

        self.add_button(tr("ui.cancel"), slot=self.reject)
        self.add_button(tr("settings.save"), "primary", slot=self.accept, default=True).setFocus()

    def _change(self):
        folder = QFileDialog.getExistingDirectory(self, tr("start.pick_title"))
        if folder:
            self.new_path = Path(folder)
            new = chip(folder)
            self.path_row.replaceWidget(self.path_chip, new)
            self.path_chip.hide()
            self.path_chip.deleteLater()
            self.path_chip = new


# ============================================================ historial
class HistoryDialog(Dialog):
    def __init__(self, parent, org, on_undo=None):
        super().__init__(parent, tr("history.title"), "history", width=720)
        self.org = org
        self.on_undo = on_undo
        self.table = Table([(tr("history.date"), 100), (tr("history.operation"), 0), ("", 120)],
                           max_height=440)
        self.body.addWidget(self.table, 1)
        self.body.addWidget(label(tr("history.help"), "help", wrap=True))
        self.add_button(tr("history.close"), slot=self.accept, default=True)
        self._fill()

    def _fill(self):
        self.table.clear()
        entries = self.org.kb.history()
        if not entries:
            self.table.add_message(tr("history.empty"))
        for e in entries:
            p = e.payload
            if e.kind == "sort":
                text = tr("history.sort", moved=p["moved"], unsorted=p["to_unsorted"],
                          folder=p.get("unsorted", ""))
            elif e.kind == "cleanup":
                dirs = p["dirs"]
                names = ", ".join(tr("history.quoted", name=d) for d in dirs[:6]) + (" …" if len(dirs) > 6 else "")
                text = tr("history.cleanup", n=len(dirs), dirs=names)
            elif e.kind == "defaults":
                text = tr("history.defaults", n=len(p["added_dirs"]), k=p["added_keywords"],
                          s=p["added_synonyms"])
            else:
                dst = nice(parent_of(p["dst"]) if e.kind == "import" else p["dst"]) or tr("fic.root")
                if e.kind == "import":
                    text = tr("history.import_" + p["action"], name=p["name"], dst=dst)
                else:
                    text = tr("history.confirm", name=p["name"], dst=dst)
            op = label(text, "undone" if e.undone else None, wrap=True)
            if e.undone:
                action = Pill(tr("history.undone"), "neu")
            elif e.kind == "cleanup":
                action = Pill(tr("history.notice"), "neu")
                action.setToolTip(tr("history.cleanup_tip"))
            elif e.kind == "defaults":
                action = Pill(tr("history.notice"), "neu")
                action.setToolTip(tr("history.defaults_tip"))
            else:
                action = button(tr("history.undo_btn"), icon_name="undo", small=True)
                action.clicked.connect(lambda _=False, i=e.id: self._undo(i))
            date = label(datetime.fromtimestamp(e.ts).strftime("%d/%m %H:%M"), "mono_muted")
            self.table.add_row([date, op, right(action)])

    def _undo(self, entry_id):
        e = self.org.kb.get_history(entry_id)
        if e and e.kind == "sort" and not question(
                self, tr("history.sort_confirm", n=len(e.payload["moves"]))):
            return
        try:
            ok, key = self.org.undo(entry_id)
        except OSError as e:
            ok, key = False, ""
            warn(self, str(e))
        if key and not ok:
            warn(self, tr(key))
        if ok and self.on_undo:
            self.on_undo()
        self._fill()


# ============================================================ carpeta nueva
class NewFolderDialog(Dialog):
    def __init__(self, parent, org, inside: str):
        super().__init__(parent, tr("main.new_folder"), "plus", width=440)
        self.org = org
        self.section(tr("choose.inside"))
        self.parent_pick = CategoryPicker(org.tree.paths(), tr("choose.root"))
        self.parent_pick.set_path(inside)
        self.body.addWidget(self.parent_pick)
        self.section(tr("newfolder.name"))
        self.name = line_edit(placeholder=tr("choose.new_name"))
        self.body.addWidget(self.name)
        self.error = label("", "error", wrap=True)
        self.error.hide()
        self.body.addWidget(self.error)
        self.path = None
        self.add_button(tr("ui.cancel"), slot=self.reject)
        self.add_button(tr("newfolder.create"), "primary", "plus", slot=self._create, default=True)
        self.name.setFocus()

    def _create(self):
        name = self.name.text().strip()
        parent = self.parent_pick.path()
        path = f"{parent}/{name}" if parent else name
        if not valid_folder_name(name) or self.org.tree.has(path):
            set_error(self.name, True)
            self.error.setText(tr("folder.invalid"))
            self.error.show()
            return
        if create_category(self, self.org, path):
            self.path = path
            self.accept()


# ============================================================ ventana principal
class MainWindow(QMainWindow):
    RECENT = 6  # cuántas "últimas colocadas" se muestran

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWindowTitle("Schem Organizer")
        self.setMinimumSize(960, 620)
        self.resize(1200, 760)
        self.selected = ""        # carpeta elegida en el árbol
        self.tab = "recent"       # "recent" o "folder"
        self.expanded = None      # carpetas abiertas en el árbol (None = las de primer nivel)

        central = QWidget()
        central.setObjectName("central")
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._toolbar())
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self._left(), 1)
        body.addWidget(self._side())
        root.addLayout(body, 1)
        root.addWidget(self._statusbar())
        self.setCentralWidget(central)
        self.toast = Toast(central)
        self.refresh()

    @property
    def org(self):
        return self.app.org

    # ---------------------------------------------------------------- construcción
    def _toolbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("toolbar")
        h = QHBoxLayout(bar)
        h.setContentsMargins(16, 12, 16, 12)
        h.setSpacing(10)
        logo = QFrame()
        logo.setObjectName("logo")
        logo.setFixedSize(28, 28)
        ll = QVBoxLayout(logo)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(icon_label("folder", "#ffffff", 16), 0, Qt.AlignCenter)
        h.addWidget(logo)
        name = QLabel("Schem Organizer")
        name.setFont(theme.ui_font(15, QFont.Bold))
        h.addWidget(name)
        h.addSpacing(12)
        self.path_box = QHBoxLayout()
        self.path_box.setContentsMargins(0, 0, 0, 0)
        h.addLayout(self.path_box)
        self.path_chip = None
        h.addStretch()
        h.addWidget(button(tr("main.sort"), icon_name="sparkle", tip=tr("main.sort_tip"),
                           slot=self.sort_existing))
        h.addWidget(button(tr("main.rescan"), icon_name="refresh", slot=self.rescan))
        h.addWidget(button(tr("main.history"), icon_name="history", slot=self.history))
        h.addWidget(button("categories.yaml", icon_name="edit", slot=self.open_yaml))
        h.addWidget(button(kind="icon", icon_name="settings", tip=tr("main.settings"),
                           slot=self.settings))
        return bar

    def _left(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(16)
        v.addWidget(DropZone(self.import_files))

        panel = QFrame()
        panel.setObjectName("panel")
        pv = QVBoxLayout(panel)
        pv.setContentsMargins(0, 0, 0, 0)
        pv.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(8, 8, 8, 8)
        seg = QFrame()
        seg.setObjectName("seg")
        seg.setFixedHeight(32)
        sh = QHBoxLayout(seg)
        sh.setContentsMargins(2, 2, 2, 2)
        sh.setSpacing(2)
        self.tab_recent = QPushButton(tr("main.recent"))
        self.tab_folder = QPushButton(tr("main.folder_tab"))
        for b, name in ((self.tab_recent, "recent"), (self.tab_folder, "folder")):
            b.setCheckable(True)
            b.setFixedHeight(26)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, n=name: self._set_tab(n))
            sh.addWidget(b)
        head.addWidget(seg)
        head.addStretch()
        self.see_history = button(tr("summary.see_history"), "ghost", small=True, slot=self.history)
        head.addWidget(self.see_history)
        pv.addLayout(head)

        inner = QWidget()
        self.list = QVBoxLayout(inner)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(0)
        self.list.addStretch()
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        area.setWidget(inner)
        pv.addWidget(area, 1)
        v.addWidget(panel, 1)
        return w

    def _side(self) -> QFrame:
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(320)
        v = QVBoxLayout(side)
        v.setContentsMargins(12, 14, 12, 12)
        v.setSpacing(6)
        caps = label(tr("main.categories").upper(), "caps")
        v.addLayout(hbox(caps, None, button(kind="bare", icon_name="plus", tip=tr("main.new_folder_tip"),
                                            slot=self.new_folder)))
        v.itemAt(0).layout().setContentsMargins(8, 0, 0, 0)
        self.tree = QTreeWidget()
        self.tree.setObjectName("catTree")
        self.tree.setColumnCount(2)
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setIconSize(QSize(14, 14))
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, self.tree.header().ResizeMode.Stretch)
        self.tree.header().resizeSection(1, 30)
        self.tree.setCursor(Qt.PointingHandCursor)
        self.tree.itemClicked.connect(self._tree_clicked)
        v.addWidget(self.tree, 1)
        return side

    def _statusbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("statusbar")
        bar.setFixedHeight(30)
        h = QHBoxLayout(bar)
        h.setContentsMargins(16, 0, 16, 0)
        h.setSpacing(16)
        self.dot = QLabel()
        self.dot.setFixedSize(7, 7)
        self.state = QLabel()
        self.state_link = button(tr("main.rescan"), "link", slot=self.rescan)
        self.state_link.setFont(theme.ui_font(12))
        state = hbox(self.dot, self.state, self.state_link, spacing=6)
        h.addLayout(state)
        self.loose = QLabel()
        self.loose_link = button(tr("main.loose_link"), "link", slot=self.sort_existing)
        self.loose_link.setFont(theme.ui_font(12))
        h.addLayout(hbox(self.loose, self.loose_link, spacing=6))
        self.n_cats = QLabel()
        self.n_files = QLabel()
        self.threshold = QLabel()
        h.addWidget(self.n_cats)
        h.addWidget(self.n_files)
        h.addStretch()
        h.addWidget(self.threshold)
        return bar

    # ---------------------------------------------------------------- refresco
    def refresh(self):
        """Vuelve a leer todo (árbol, lista, barra de estado)."""
        new_chip = chip(str(self.org.root), 360)
        if self.path_chip:
            self.path_box.replaceWidget(self.path_chip, new_chip)
            self.path_chip.hide()
            self.path_chip.deleteLater()
        else:
            self.path_box.addWidget(new_chip)
        self.path_chip = new_chip
        self._fill_tree()
        self._fill_list()
        self._fill_status()

    def _disk_counts(self) -> dict[str, int]:
        """Cuántas schems hay directamente dentro de cada carpeta (en el disco)."""
        from ..core.scanner import list_disk
        _dirs, files = list_disk(self.org.root)
        counts = {}
        for rel_path in files:
            folder = parent_of(rel_path)
            counts[folder] = counts.get(folder, 0) + 1
        return counts

    def _fill_tree(self):
        if self.expanded is None:  # primera vez: se abren las de primer nivel
            self.expanded = {p for p in self.org.tree.paths() if "/" not in p}
        elif self.tree.topLevelItemCount():
            self.expanded = {it.data(0, Qt.UserRole) for it in self._all_items() if it.isExpanded()}
        counts = self._disk_counts()
        self.tree.clear()
        folder = theme.icon("folder", C["muted"], 14)
        mono = theme.mono_font(11)
        items = {}
        for p in self.org.tree.paths():
            parent, _, name = p.rpartition("/")
            item = QTreeWidgetItem([name, str(counts.get(p, "")) if counts.get(p) else ""])
            item.setData(0, Qt.UserRole, p)
            item.setIcon(0, folder)
            item.setFont(1, mono)
            item.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            item.setForeground(1, QColor(C["faint"]))
            if parent in items:
                items[parent].addChild(item)
            else:
                self.tree.addTopLevelItem(item)
            items[p] = item
        for p, item in items.items():
            item.setExpanded(p in self.expanded)
        if self.selected not in items:
            self.selected = ""
            if self.tab == "folder":
                self.tab = "recent"
        if self.selected:
            self.tree.setCurrentItem(items[self.selected])

    def _all_items(self):
        out, stack = [], [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            it = stack.pop()
            out.append(it)
            stack.extend(it.child(i) for i in range(it.childCount()))
        return out

    def _row(self, name: str, sub: str | None, pill: QWidget | None) -> QFrame:
        row = QFrame()
        row.setObjectName("panelRow")
        h = QHBoxLayout(row)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(10)
        h.addWidget(icon_label("file", C["muted"], 15))
        meta = QVBoxLayout()
        meta.setSpacing(3)
        meta.addWidget(ElidedLabel(name, "mono"))
        if sub:
            s = ElidedLabel(sub, "help")
            meta.addWidget(s)
        h.addLayout(meta, 1)
        if pill:
            h.addWidget(pill)
        return row

    def _fill_list(self):
        while self.list.count() > 1:
            w = self.list.takeAt(0).widget()
            w.setParent(None)
            w.deleteLater()
        self.tab_recent.setChecked(self.tab == "recent")
        self.tab_folder.setChecked(self.tab == "folder")
        self.tab_folder.setEnabled(bool(self.selected))
        self.tab_folder.setText(tr("main.in_folder", name=self.selected.rsplit("/", 1)[-1])
                                if self.selected else tr("main.folder_tab"))
        self.tab_folder.setToolTip("" if self.selected else tr("main.select_folder"))
        self.see_history.setVisible(self.tab == "recent")

        rows = []
        if self.tab == "recent":
            recent = [e for e in self.org.kb.history() if e.kind == "import" and not e.undone]
            for e in recent[:self.RECENT]:
                p = e.payload
                conf = p.get("confidence")
                pill = (Pill(f"{tr('summary.auto')} · {round(conf * 100)} %", "hi") if conf is not None
                        else Pill(tr("summary.manual"), "acc"))
                rows.append(self._row(p["name"], "→ " + nice(parent_of(p["dst"]) or tr("fic.root")), pill))
            empty = tr("main.no_recent")
        else:
            known = self.org.kb.all_files()
            folder = self.org.root / self.selected
            names = sorted(f.name for f in folder.iterdir() if f.is_file() and is_schematic(f)) \
                if folder.is_dir() else []
            for n in names:
                rel_path = f"{self.selected}/{n}"
                rows.append(self._row(n, None, None if rel_path in known
                                      else Pill(tr("main.unregistered"), "mid")))
            empty = tr("main.empty_folder")
        if not rows:
            msg = label(empty, "help")
            msg.setObjectName("panelRow")
            msg.setContentsMargins(12, 14, 12, 14)
            rows.append(msg)
        for r in rows:
            self.list.insertWidget(self.list.count() - 1, r)

    def _fill_status(self):
        pending = self.org.pending_count()
        color = C["warn"] if pending else C["accent_ink"]
        self.dot.setStyleSheet(f"background: {color}; border-radius: 3px;")
        self.state.setText(tr("main.pending", n=pending) + " ·" if pending else tr("main.all_ok"))
        self.state_link.setVisible(bool(pending))
        loose = self.org.loose_count()
        self.loose.setText(tr("main.loose", n=loose) + " ·")
        self.loose.setVisible(bool(loose))
        self.loose_link.setVisible(bool(loose))
        self.n_cats.setText(tr("main.n_cats", n=len(self.org.tree.paths())))
        self.n_files.setText(tr("main.n_files", n=len(self.org.kb.all_files())))
        self.threshold.setText(tr("main.threshold", n=round(self.app.settings["threshold"] * 100)))

    # ---------------------------------------------------------------- eventos
    def changeEvent(self, e):
        # al volver a la ventana (ej: después de mover algo en el explorador)
        # se actualiza el aviso de cambios pendientes
        if e.type() == QEvent.ActivationChange and self.isActiveWindow() and hasattr(self, "dot"):
            QTimer.singleShot(0, self._on_activate)
        super().changeEvent(e)

    def _on_activate(self):
        if self.app.org is not None and not self.app.qt.activeModalWidget():
            self._fill_status()
            if self.tab == "folder":
                self._fill_list()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "toast") and self.toast.isVisible():
            self.toast.place()

    def _tree_clicked(self, item, _col):
        self.selected = item.data(0, Qt.UserRole)
        self.tab = "folder"
        self._fill_list()

    def _set_tab(self, name):
        self.tab = name
        self._fill_list()

    # ---------------------------------------------------------------- acciones
    def import_files(self, files):
        wants_history = run_import(self, self.org, self.app.settings["threshold"], files)
        self.tab = "recent"
        self.refresh()
        if wants_history:
            self.history()

    def rescan(self):
        from .startup import synchronize
        to_classify = synchronize(self, self.org)
        self.refresh()
        if to_classify:
            self.import_files(to_classify)
        else:
            self.toast.show_message(tr("main.rescan_done"))

    def sort_existing(self):
        from .sort_flow import run_sort
        result = run_sort(self, self.org, self.app.settings)
        self.refresh()
        if result == "history":
            self.history()
        elif result == "applied":
            self.toast.show_message(tr("sort.toast"))

    def history(self):
        HistoryDialog(self, self.org, on_undo=lambda: self.toast.show_message(tr("undo.ok"))).exec()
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
            self.app.window.toast.show_message(tr("toast.lang"))
            return
        if dlg.new_path and dlg.new_path.resolve() != self.org.root:
            self.app.change_folder(dlg.new_path)
            return
        self._fill_status()

    def open_yaml(self):
        from .widgets import info
        info(self, tr("main.yaml_note"))
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.org.profile.categories_file)))

    def new_folder(self):
        dlg = NewFolderDialog(self, self.org, self.selected)
        if dlg.exec() == QDialog.Accepted and dlg.path:
            parent = parent_of(dlg.path)
            if self.expanded is not None and parent:
                self.expanded.add(parent)
            self.selected = dlg.path
            self.tab = "folder"
            self.refresh()
            self.toast.show_message(tr("toast.folder_created", name=dlg.path.rsplit("/", 1)[-1]))
