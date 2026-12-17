"""
«Ordenar existentes»: revisar y aplicar la ordenación de las schems que ya
están en la carpeta schematics (la lógica está en core/sorting.py).

  run_sort()     analiza → ventana de revisión → aplica → resumen
  SortDialog     tabla con todas las schems: marca, carpeta actual, destino,
                 confianza, estado y descripción. Filtros, buscador y la
                 confianza mínima propia de esta ordenación.
"""
from pathlib import Path

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFrame, QHBoxLayout, QHeaderView,
                               QLineEdit, QPushButton, QSlider, QStyle, QStyledItemDelegate,
                               QTableView)

from ..core import sorting as S
from ..core.categories import CategoryFileError, ExternalEditError, parent_of, valid_folder_name
from ..core.file_ops import is_schematic
from ..core.i18n import tr
from ..core.text import fold
from . import theme
from .import_flow import nice
from .theme import C, CONTROL_H, icon, pixmap, qcolor
from .widgets import (Dialog, Progress, Table, button, hbox, icon_label, info, label, line_edit,
                      open_category_popup, warn)

CHECK, NAME, NOW, DEST, CONF, STATE, DESC = range(7)
WIDTHS = {CHECK: 38, NAME: 250, NOW: 170, DEST: 240, CONF: 84, STATE: 128}
ROW_H = 36
FILTERS = ("all", "move", "doubt", "stay", "dup")


# ============================================================ estado de cada fila
def state_of(item: S.PlanItem, clash: bool, unsorted: str) -> str:
    """dup (repetido), move (se moverá), unsorted (→ Sin ordenar) o stay (se queda)."""
    if clash:
        return "dup"
    if not S.will_move(item, unsorted):
        return "stay"
    return "move" if item.checked and item.dest else "unsorted"


PILL = {"move": ("sort.st_move", C["accent_soft"], C["accent_ink"]),
        "stay": ("sort.st_stay", C["surface2"], C["muted"]),
        "unsorted": ("sort.st_unsorted", C["warn_soft"], C["warn"]),
        "dup": ("sort.st_dup", C["danger_soft"], C["danger"])}


# ============================================================ modelo de la tabla
class PlanModel(QAbstractTableModel):
    """Las filas visibles (self.rows) son índices dentro de self.items."""
    edited = Signal(int, int, str)  # (índice en items, columna, texto)

    def __init__(self, items: list[S.PlanItem], unsorted: str):
        super().__init__()
        self.items = items
        self.unsorted = unsorted
        self.rows = list(range(len(items)))
        self.clashes: dict[int, list[int]] = {}
        self.threshold = S.DEFAULT_THRESHOLD
        self.recompute()

    def recompute(self):
        self.clashes = S.conflicts(self.items, self.unsorted)

    def state(self, i: int) -> str:
        return state_of(self.items[i], i in self.clashes, self.unsorted)

    def item_at(self, row: int) -> S.PlanItem:
        return self.items[self.rows[row]]

    def set_rows(self, rows: list[int]):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def changed_all(self):
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, DESC))

    # --- Qt
    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else 7

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation != Qt.Horizontal:
            return None
        if role == Qt.DisplayRole:
            return ["", tr("sort.col_file"), tr("sort.col_now"), tr("sort.col_dest"),
                    tr("sort.col_conf"), tr("sort.col_state"), tr("sort.col_desc")][section]
        if role == Qt.TextAlignmentRole:
            return int(Qt.AlignLeft | Qt.AlignVCenter)
        return None

    def flags(self, index):
        f = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        if index.column() in (NAME, DESC):
            f |= Qt.ItemIsEditable
        return f

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        i = self.rows[index.row()]
        it = self.items[i]
        col = index.column()
        if role == Qt.EditRole:
            return it.final_name if col == NAME else it.description if col == DESC else None
        if role == Qt.ToolTipRole:
            if col == NAME:
                tip = it.rel
                if it.new_name:
                    tip += "\n" + tr("sort.renamed_tip", name=it.new_name)
                if i in self.clashes:
                    tip += "\n" + tr("sort.dup_tip", target=S.target_of(it, self.unsorted))
                    if any(self.items[j].sha1 == it.sha1 for j in self.clashes[i]):
                        tip += "\n" + tr("sort.dup_same")
                return tip
            if col == NOW:
                return nice(parent_of(it.rel)) or tr("fic.root")
            if col == DEST:
                return nice(it.dest) if it.dest else tr("sort.dest_pick")
            if col == STATE:
                return nice(S.target_of(it, self.unsorted))
            if col == DESC:
                return it.description or tr("sort.desc_tip")
        return None

    def setData(self, index, value, role=Qt.EditRole):
        if role != Qt.EditRole or index.column() not in (NAME, DESC):
            return False
        self.edited.emit(self.rows[index.row()], index.column(), str(value))
        return True


# ============================================================ dibujo de las celdas
class PlanDelegate(QStyledItemDelegate):
    def __init__(self, view: "PlanView"):
        super().__init__(view)
        self.view = view
        self.mono = theme.mono_font(12)
        self.ui = theme.ui_font(13)
        self.small = theme.ui_font(11, QFont.DemiBold)
        self.check = pixmap("check", "#ffffff", 12)
        self.folder = pixmap("folder", C["muted"], 14)
        self.folder_faint = pixmap("folder", C["faint"], 14)
        self.chev = pixmap("chev_down", C["faint"], 12)
        self.alert = pixmap("alert", C["danger"], 13)

    def sizeHint(self, option, index):
        return QSize(WIDTHS.get(index.column(), 200), ROW_H)

    def paint(self, p: QPainter, option, index):
        model: PlanModel = index.model()
        i = model.rows[index.row()]
        it = model.items[i]
        col = index.column()
        r = option.rect
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        # fondo (fila seleccionada / bajo el ratón) y separador
        if option.state & QStyle.State_Selected:
            p.fillRect(r, QColor(56, 139, 253, 30))
        elif self.view.hover_row == index.row():
            p.fillRect(r, QColor(C["surface"]))
        p.setPen(QPen(QColor(C["border"]), 1))
        p.drawLine(r.left(), r.bottom(), r.right(), r.bottom())
        text_rect = r.adjusted(10, 0, -10, 0)
        if col == CHECK:
            self._checkbox(p, r, it.checked and bool(it.dest))
        elif col == NAME:
            clash = i in model.clashes
            x = text_rect.left()
            if clash:
                p.drawPixmap(x, r.center().y() - 6, self.alert)
                x += 19
            p.setFont(self.mono)
            p.setPen(QColor(C["danger"] if clash else C["text"]))
            self._text(p, QRect(x, r.top(), text_rect.right() - x, r.height()), it.final_name,
                       Qt.ElideMiddle)
        elif col == NOW:
            folder = parent_of(it.rel)
            p.setFont(self.mono)
            p.setPen(QColor(C["muted"] if folder else C["faint"]))
            self._text(p, text_rect, nice(folder) if folder else tr("fic.root"),
                       Qt.ElideLeft if folder else Qt.ElideRight)
        elif col == DEST:
            self._dest(p, text_rect, it)
        elif col == CONF:
            if it.dest:
                ok = it.confidence >= model.threshold
                p.setFont(self.mono)
                p.setPen(QColor(C["accent_ink"] if ok else C["warn"]))
                self._text(p, text_rect, f"{round(it.confidence * 100)} %")
            else:
                p.setPen(QColor(C["faint"]))
                self._text(p, text_rect, "—")
        elif col == STATE:
            self._pill(p, text_rect, model.state(i))
        elif col == DESC:
            p.setFont(self.ui)
            if it.description:
                p.setPen(QColor(C["text"]))
                self._text(p, text_rect, it.description)
            else:
                p.setPen(QColor(C["faint"]))
                self._text(p, text_rect, tr("sort.desc_add"))
        p.restore()

    # --- piezas
    def _text(self, p, rect, text, mode=Qt.ElideRight):
        elided = QFontMetrics(p.font()).elidedText(text, mode, max(rect.width(), 10))
        p.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, elided)

    def _checkbox(self, p, r, on):
        box = QRect(r.left() + (r.width() - 16) // 2, r.center().y() - 8, 16, 16)
        path = QPainterPath()
        path.addRoundedRect(box.adjusted(0, 0, -1, -1), 4, 4)
        if on:
            p.fillPath(path, QColor(C["accent"]))
            p.setPen(QPen(QColor(C["accent_border"]), 1))
            p.drawPath(path)
            p.drawPixmap(box.left() + 2, box.top() + 2, self.check)
        else:
            p.fillPath(path, QColor(C["bg"]))
            p.setPen(QPen(QColor(C["border2"]), 1))
            p.drawPath(path)

    def _dest(self, p, rect, it):
        p.drawPixmap(rect.right() - 12, rect.center().y() - 6, self.chev)
        body = rect.adjusted(0, 0, -18, 0)
        p.setFont(self.ui)
        if it.checked and it.dest:
            p.drawPixmap(body.left(), body.center().y() - 7, self.folder)
            p.setPen(QColor(C["text"]))
            self._text(p, body.adjusted(20, 0, 0, 0), nice(it.dest), Qt.ElideLeft)
        elif it.dest and it.dest == parent_of(it.rel):  # ya está donde debe
            p.setPen(QColor(C["faint"]))
            self._text(p, body, tr("sort.in_place"))
        elif it.dest:  # sugerida, pero no se aplica
            p.drawPixmap(body.left(), body.center().y() - 7, self.folder_faint)
            f = QFont(self.ui)
            f.setItalic(True)
            p.setFont(f)
            p.setPen(QColor(C["faint"]))
            self._text(p, body.adjusted(20, 0, 0, 0), tr("sort.suggested", dest=nice(it.dest)))
        else:
            p.setPen(QColor(C["faint"]))
            self._text(p, body, tr("sort.dest_pick"))

    def _pill(self, p, rect, state):
        key, bg, fg = PILL[state]
        text = tr(key)
        p.setFont(self.small)
        w = QFontMetrics(self.small).horizontalAdvance(text) + 18
        box = QRect(rect.left(), rect.center().y() - 10, min(w, rect.width()), 20)
        path = QPainterPath()
        path.addRoundedRect(box, 10, 10)
        p.fillPath(path, qcolor(bg))
        p.setPen(QColor(fg))
        p.drawText(box, Qt.AlignCenter, text)

    # --- edición (nombre y descripción)
    def createEditor(self, parent, option, index):
        e = QLineEdit(parent)
        e.setObjectName("cellEdit")
        if index.column() == DESC:
            e.setPlaceholderText(tr("sort.desc_placeholder"))
        else:
            e.setFont(self.mono)
        return e

    def setEditorData(self, editor, index):
        editor.setText(index.data(Qt.EditRole) or "")
        if index.column() == NAME:  # se selecciona el nombre sin la extensión
            stem = editor.text().rpartition(".")[0]
            editor.setSelection(0, len(stem) or len(editor.text()))

    def setModelData(self, editor, model, index):
        model.setData(index, editor.text().strip(), Qt.EditRole)

    def updateEditorGeometry(self, editor, option, index):
        editor.setGeometry(option.rect.adjusted(2, 3, -2, -4))


class PlanView(QTableView):
    """Tabla: clic en ✓ marca/desmarca, clic en Destino abre el árbol,
    clic en Descripción la edita, doble clic en Archivo cambia el nombre.
    Espacio = marcar/desmarcar las filas seleccionadas."""
    toggle = Signal(list)        # filas
    pick_dest = Signal(int)      # fila

    def __init__(self):
        super().__init__()
        self.setObjectName("sortTable")
        self.hover_row = -1
        self.setMouseTracking(True)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(ROW_H)
        self.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        self.setItemDelegate(PlanDelegate(self))
        self.clicked.connect(self._clicked)

    def setup_columns(self):
        h = self.horizontalHeader()
        h.setHighlightSections(False)
        h.setFixedHeight(34)
        h.setMinimumSectionSize(30)
        for col, w in WIDTHS.items():
            h.setSectionResizeMode(col, QHeaderView.Fixed if col == CHECK else QHeaderView.Interactive)
            h.resizeSection(col, w)
        h.setSectionResizeMode(DESC, QHeaderView.Stretch)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_columns()

    def _fit_columns(self):
        """En ventanas estrechas, Archivo / Ahora en / Destino se encogen para
        que la Descripción siga a la vista."""
        h = self.horizontalHeader()
        flex = (NAME, NOW, DEST)
        fixed = sum(w for c, w in WIDTHS.items() if c not in flex)
        room = self.viewport().width() - fixed - 200
        k = min(1.0, max(0.5, room / sum(WIDTHS[c] for c in flex)))
        for c in flex:
            h.resizeSection(c, int(WIDTHS[c] * k))

    def _clicked(self, index):
        if index.column() == CHECK:
            self.toggle.emit([index.row()])
        elif index.column() == DEST:
            self.pick_dest.emit(index.row())
        elif index.column() == DESC:
            self.edit(index)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and self.state() != QAbstractItemView.EditingState:
            rows = sorted({i.row() for i in self.selectionModel().selectedRows()})
            if rows:
                self.toggle.emit(rows)
                return
        super().keyPressEvent(e)

    def mouseMoveEvent(self, e):
        row = self.rowAt(e.position().toPoint().y())
        col = self.columnAt(e.position().toPoint().x())
        if row != self.hover_row:
            old, self.hover_row = self.hover_row, row
            for r in (old, row):
                if r >= 0:
                    self.viewport().update(QRect(0, self.rowViewportPosition(r), self.viewport().width(), ROW_H))
        self.viewport().setCursor(Qt.PointingHandCursor if col in (CHECK, DEST, DESC) and row >= 0
                                  else Qt.ArrowCursor)
        super().mouseMoveEvent(e)

    def leaveEvent(self, e):
        self.hover_row = -1
        self.viewport().update()
        super().leaveEvent(e)


# ============================================================ ventana de revisión
class SortDialog(Dialog):
    def __init__(self, parent, org, settings, items: list[S.PlanItem], first_run: bool):
        n = len(items)
        super().__init__(parent, tr("sort.title"), "sparkle",
                         sub=tr("sort.sub", n=n), width=1180)
        self.org = org
        self.settings = settings
        self.items = items
        self.filter = "all"
        unsorted = org.unsorted_path() or tr("sort.unsorted_folder")
        self.unsorted = unsorted
        self.paths = [p for p in org.tree.paths() if p != org.unsorted_path()]
        self.model = PlanModel(items, unsorted)
        self.model.threshold = settings["sort_threshold"]
        self.model.edited.connect(self._edited)

        # --- filtros + buscador
        seg = QFrame()
        seg.setObjectName("seg")
        seg.setFixedHeight(CONTROL_H)
        sh = QHBoxLayout(seg)
        sh.setContentsMargins(2, 2, 2, 2)
        sh.setSpacing(2)
        self.seg_buttons = {}
        for f in FILTERS:
            b = QPushButton()
            b.setCheckable(True)
            b.setFixedHeight(CONTROL_H - 6)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, f=f: self._set_filter(f))
            sh.addWidget(b)
            self.seg_buttons[f] = b
        self.search = line_edit(placeholder=tr("sort.search"))
        self.search.setFixedWidth(240)
        self.search.addAction(icon("search", C["faint"], 14), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._apply_filter())
        self.body.addLayout(hbox(seg, None, self.search))

        # --- tabla
        self.view = PlanView()
        self.view.setModel(self.model)
        self.view.setup_columns()
        self.view.setMinimumHeight(180)
        self.view.toggle.connect(self._toggle_rows)
        self.view.pick_dest.connect(self._pick_dest)
        self.body.addWidget(self.view, 1)

        # --- acciones sobre la tabla
        self.body.addLayout(hbox(
            button(tr("sort.check_visible"), small=True, slot=lambda: self._check_visible(True)),
            button(tr("sort.uncheck_visible"), small=True, slot=lambda: self._check_visible(False)),
            button(tr("sort.move_selected"), small=True, icon_name="folder", slot=self._move_selected),
            None))
        # aviso de nombres repetidos (solo si los hay)
        self.dup_box = QFrame()
        self.dup_box.setObjectName("dangerBox")
        dh = QHBoxLayout(self.dup_box)
        dh.setContentsMargins(12, 6, 6, 6)
        dh.setSpacing(10)
        dh.addWidget(icon_label("alert", C["danger"], 15))
        self.dup_label = label("", wrap=True)
        dh.addWidget(self.dup_label, 1)
        dh.addWidget(button(tr("sort.number_dups"), small=True, slot=self._number_dups))
        self.body.addWidget(self.dup_box)

        # --- confianza mínima propia de esta ordenación
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(10, 90)
        self.slider.setSingleStep(5)
        self.slider.setPageStep(10)
        self.slider.setFixedWidth(200)
        self.slider.setValue(round(self.model.threshold * 100))
        self.slider_value = label("", "mono")
        self.slider_value.setFixedWidth(44)
        self.slider.valueChanged.connect(self._threshold_moved)
        self.slider.sliderReleased.connect(self._threshold_saved)
        help_text = label(tr("sort.help"), "help", wrap=True)
        row = hbox(label(tr("sort.threshold"), "label"), self.slider, self.slider_value,
                   (help_text, 1), spacing=12)
        self.body.addLayout(row)
        rules = label(tr("sort.footer_help", folder=unsorted), "help", wrap=True)
        rules.setToolTip(tr("sort.rules_tip"))
        self.body.addWidget(rules)

        # --- pie
        self.setMinimumWidth(900)
        self.add_button(tr("sort.cancel_first") if first_run else tr("ui.cancel"), slot=self.reject)
        self.go = self.add_button(tr("sort.apply", n=0), "primary", "sparkle", slot=self._accept,
                                  default=True)
        self._threshold_moved(self.slider.value())
        self._apply_filter()

    def showEvent(self, e):
        self._sized = True  # tamaño propio: casi toda la pantalla, sin pasarse
        super().showEvent(e)
        if not getattr(self, "_placed", False):
            self._placed = True
            screen = self.screen().availableGeometry() if self.screen() else QRect(0, 0, 1280, 900)
            self.resize(min(1180, int(screen.width() * 0.95)), min(780, int(screen.height() * 0.9)))
            self.move(screen.center() - self.rect().center())

    # --- filtros
    def _matches(self, i: int, f: str) -> bool:
        st = self.model.state(i)
        if f == "move":
            return st == "move"
        if f == "doubt":
            return st == "unsorted" or (st == "dup" and not self.items[i].checked
                                        and self.items[i].kind == S.LOOSE)
        if f == "stay":
            return st == "stay"
        if f == "dup":
            return st == "dup"
        return True

    def _apply_filter(self):
        q = fold(self.search.text().strip())
        rows = []
        for i, it in enumerate(self.items):
            if not self._matches(i, self.filter):
                continue
            if q and q not in fold(f"{it.rel} {it.new_name} {it.dest or ''} {it.description}"):
                continue
            rows.append(i)
        self.model.set_rows(rows)
        self._update_counts()

    def _set_filter(self, f):
        self.filter = f
        self._apply_filter()

    def _update_counts(self):
        counts = {f: 0 for f in FILTERS}
        moving = 0
        for i in range(len(self.items)):
            for f in FILTERS:
                if self._matches(i, f):
                    counts[f] += 1
            if S.will_move(self.items[i], self.unsorted):
                moving += 1
        for f, b in self.seg_buttons.items():
            b.setText(f"{tr('sort.f_' + f)}  {counts[f]}")
            b.setChecked(f == self.filter)
            b.setMinimumWidth(b.sizeHint().width())
        b = self.seg_buttons["dup"]
        b.setVisible(bool(counts["dup"]) or self.filter == "dup")
        dups = len(self.model.clashes)
        self.dup_label.setText(tr("sort.dups", n=dups) + " " + tr("sort.dups_how") if dups else "")
        self.dup_box.setVisible(bool(dups))
        self.go.setEnabled(not dups)
        self.go.setText(tr("sort.apply", n=moving) if moving else tr("sort.apply_none"))
        self.go.setToolTip(tr("sort.dups_block") if dups else "")

    def _changed(self, refilter=False):
        """Algo cambió: repetidos, contadores y redibujo."""
        self.model.recompute()
        if refilter:
            self._apply_filter()
        else:
            self._update_counts()
            self.model.changed_all()

    # --- marcar / destino / descripción / nombre
    def _toggle_rows(self, rows):
        items = [self.model.item_at(r) for r in rows]
        if len(items) == 1 and not items[0].dest:
            self._pick_dest(rows[0])  # sin destino: primero hay que elegir carpeta
            return
        on = not all(it.checked for it in items if it.dest)
        for it in items:
            if it.dest:
                it.checked, it.touched = on, True
        self._changed()

    def _check_visible(self, on):
        for i in self.model.rows:
            it = self.items[i]
            if it.dest and it.checked != on:
                it.checked, it.touched = on, True
        self._changed()

    def _empty_text(self, it):
        return tr("sort.no_move") if it.kind != S.LOOSE else tr("sort.to_unsorted", folder=self.unsorted)

    def _pick_dest(self, row):
        it = self.model.item_at(row)
        rect = self.view.visualRect(self.model.index(row, DEST))
        current = it.dest if it.checked and it.dest else ""

        def chosen(path):
            if path:
                it.dest, it.checked = path, True
                if not it.description:
                    it.confidence = 1.0
            else:
                it.checked = False
            it.touched = True
            self._changed()

        open_category_popup(self.view.viewport(), rect, self.paths, current,
                            self._empty_text(it), chosen)

    def _move_selected(self):
        rows = sorted({i.row() for i in self.view.selectionModel().selectedRows()})
        if not rows:
            warn(self, tr("sort.select_first"))
            return
        items = [self.model.item_at(r) for r in rows]
        anchor = self.sender()

        def chosen(path):
            for it in items:
                if path:
                    it.dest, it.checked = path, True
                    if not it.description:
                        it.confidence = 1.0
                else:
                    it.checked = False
                it.touched = True
            self._changed()

        open_category_popup(anchor, anchor.rect(), self.paths, "",
                            tr("sort.no_move_any", folder=self.unsorted), chosen)

    def _edited(self, i, col, text):
        it = self.items[i]
        if col == DESC:
            if text == it.description:
                return
            it.description = text
            if text:
                S.classify(self.org, it)
                # tu texto manda: si encontró carpeta, se marca (aunque ya estuviera ordenada)
                it.checked = bool(it.dest) and it.confidence >= self.model.threshold
                it.touched = it.checked
            else:
                S.classify(self.org, it)
                it.checked, it.touched = S.auto_checked(it, self.model.threshold), False
            self._changed()
        elif col == NAME:
            # nunca se cambia la extensión (.schem / .litematic)
            ext = Path(it.name).suffix
            name = text or it.name
            if is_schematic(name):
                name = name[:-len(Path(name).suffix)]
            else:
                name = name.removesuffix(".")
            if name.startswith(".") or not valid_folder_name(name):
                warn(self, tr("sort.bad_name"))
                return
            name = name.strip() + ext
            it.new_name = "" if name == it.name else name
            self._changed()

    def _number_dups(self):
        S.number_duplicates(self.items, self.unsorted)
        self._changed()

    # --- confianza mínima
    def _threshold_moved(self, value):
        th = value / 100
        self.slider_value.setText(f"{value} %")
        self.model.threshold = th
        for it in self.items:
            if not it.touched and not it.description:
                it.checked = S.auto_checked(it, th)
        self._changed(refilter=self.filter != "all")

    def _threshold_saved(self):
        self.settings["sort_threshold"] = self.slider.value() / 100

    def _accept(self):
        if self.model.clashes:
            return
        self.settings["sort_threshold"] = self.slider.value() / 100
        self.accept()


# ============================================================ resumen
class SortSummary(Dialog):
    def __init__(self, parent, res: S.ApplyResult, unsorted: str):
        super().__init__(parent, tr("sort.done_title"), "check", width=560)
        self.show_history = False
        t = Table([(tr("sort.done_what"), 0), ("", 90)])
        for key, n in (("sort.done_moved", res.moved), ("sort.done_unsorted", res.to_unsorted),
                       ("sort.done_kept", res.kept), ("sort.done_dirs", len(res.removed_dirs))):
            t.add_row([label(tr(key, folder=unsorted)), label(str(n), "mono")])
        self.body.addWidget(t)
        if res.errors:
            self.body.addWidget(label(tr("sort.done_errors", n=len(res.errors)), "error"))
            box = label("\n".join(res.errors[:12]) + ("\n…" if len(res.errors) > 12 else ""),
                        "mono_muted", wrap=True)
            self.body.addWidget(box)
        self.body.addWidget(label(tr("sort.done_help"), "help", wrap=True))
        self.add_button(tr("summary.see_history"), "ghost", slot=self._history, left=True)
        self.add_button(tr("summary.done"), "primary", slot=self.accept, default=True)

    def _history(self):
        self.show_history = True
        self.accept()


# ============================================================ flujo completo
def run_sort(parent, org, settings, first_run: bool = False) -> str:
    """Analiza, deja revisar y aplica. Devuelve "applied", "history" (aplicado y
    el usuario quiere ver el historial) o "cancelled"."""
    try:
        org.fix_case()
    except (OSError, ExternalEditError, CategoryFileError):
        pass
    progress = Progress(parent, tr("sort.analyzing"))
    try:
        items = S.make_plan(org, settings["sort_threshold"], progress)
    finally:
        progress.close()
    if not items:
        if not first_run:
            info(parent, tr("sort.nothing"))
        return "cancelled"
    dlg = SortDialog(parent, org, settings, items, first_run)
    if dlg.exec() != QDialog.Accepted:
        return "cancelled"
    progress = Progress(parent, tr("sort.applying"))
    try:
        res = S.apply(org, items, dlg.unsorted, progress)
    except ExternalEditError:
        progress.close()
        warn(parent, tr("yaml.external_edit"))
        return "cancelled"
    finally:
        progress.close()
    summary = SortSummary(parent, res, dlg.unsorted)
    summary.exec()
    return "history" if summary.show_history else "applied"

