"""
Piezas de interfaz reutilizables (todas con el tema Graphite de theme.py).

  button()        botón normal / principal / fantasma / peligro / icono
  Pill            etiqueta redondeada ("Automática · 92 %")
  ElidedLabel     texto de una línea que se corta con "…" si no cabe
  CategoryPicker  botón que abre el árbol de carpetas con buscador
  Dialog          diálogo con cabecera (icono + título), cuerpo y pie con botones
  Table           tabla sencilla hecha con filas (cabecera gris, separadores)
  message / question / ask_conflict / Progress
"""
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QProgressDialog, QPushButton,
                               QScrollArea, QSizePolicy, QTreeWidget, QTreeWidgetItem,
                               QTreeWidgetItemIterator, QVBoxLayout, QWidget)

from ..core.categories import valid_folder_name
from ..core.file_ops import Resolution
from ..core.i18n import tr
from ..core.text import fold
from . import theme
from .theme import C, CONTROL_H, SMALL_H, icon, pixmap


# ============================================================ piezas básicas
def button(text: str = "", kind: str = "default", icon_name: str | None = None,
           small: bool = False, tip: str | None = None, slot=None) -> QPushButton:
    """kind: default, primary, ghost, danger, icon (cuadrado), bare (sin borde), link."""
    b = QPushButton(text)
    b.setProperty("kind", kind)
    b.setProperty("small", small)
    b.setCursor(Qt.PointingHandCursor)
    h = SMALL_H if small else CONTROL_H
    if kind in ("icon", "bare"):
        side = 24 if kind == "bare" else h
        b.setFixedSize(side, side)
    elif kind != "link":
        b.setFixedHeight(h)
    if icon_name:
        color = {"primary": "#ffffff", "danger": C["danger"], "icon": C["muted"],
                 "bare": C["muted"]}.get(kind, C["text"])
        size = 16 if kind in ("icon", "bare") else 15
        b.setIcon(icon(icon_name, color, size))
        b.setIconSize(QSize(size, size))
    if tip:
        b.setToolTip(tip)
    if slot:
        b.clicked.connect(slot)
    return b


def label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    """role: title, sub, help, label, caps, error, mono, mono_muted."""
    lbl = QLabel(text)
    if role:
        lbl.setProperty("role", role)
    if role in ("mono", "mono_muted"):
        lbl.setFont(theme.mono_font(12))
    if wrap:
        lbl.setWordWrap(True)
    return lbl


def icon_label(name: str, color: str = C["muted"], size: int = 16) -> QLabel:
    lbl = QLabel()
    lbl.setPixmap(pixmap(name, color, size))
    lbl.setFixedSize(size, size)
    return lbl


def line_edit(text: str = "", placeholder: str = "") -> QLineEdit:
    e = QLineEdit(text)
    e.setPlaceholderText(placeholder)
    e.setFixedHeight(CONTROL_H)
    return e


def combo(items: list[tuple[str, str]], current: str | None = None) -> QComboBox:
    """Lista desplegable simple. items = [(valor, texto), ...]."""
    c = QComboBox()
    c.setFixedHeight(CONTROL_H)
    c.setCursor(Qt.PointingHandCursor)
    for value, text in items:
        c.addItem(text, value)
    if current is not None:
        c.setCurrentIndex(max(c.findData(current), 0))
    return c


def set_error(widget: QWidget, on: bool):
    widget.setProperty("error", on)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def hbox(*items, spacing: int = 8) -> QHBoxLayout:
    """Fila de widgets. None = espacio elástico; (widget, n) = widget que se estira."""
    h = QHBoxLayout()
    h.setSpacing(spacing)
    h.setContentsMargins(0, 0, 0, 0)
    for it in items:
        if it is None:
            h.addStretch()
        elif isinstance(it, tuple):
            h.addWidget(it[0], it[1])
        else:
            h.addWidget(it)
    return h


class Pill(QLabel):
    """Etiqueta redondeada. tone: hi / acc (verde), mid (ámbar), lo (rojo), neu (gris)."""

    def __init__(self, text: str, tone: str = "neu"):
        super().__init__(text)
        self.setObjectName("pill")
        self.setProperty("tone", tone)
        self.setFixedHeight(20)
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)


class ElidedLabel(QLabel):
    """Una línea de texto que se corta con "…" (el texto completo va en el tooltip)."""

    def __init__(self, text: str = "", role: str | None = None):
        super().__init__()
        self._full = ""
        if role:
            self.setProperty("role", role)
        if role in ("mono", "mono_muted"):
            self.setFont(theme.mono_font(12))
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(20)
        self.set_text(text)

    def set_text(self, text: str):
        self._full = text
        self.setToolTip(text)
        self._elide()

    def full_text(self) -> str:
        return self._full

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def _elide(self):
        width = max(self.width(), 20)
        self.setText(QFontMetrics(self.font()).elidedText(self._full, Qt.ElideRight, width))


# ============================================================ selector de carpeta
class _CategoryPopup(QFrame):
    """Ventanita flotante con buscador y el árbol de carpetas."""
    chosen = Signal(str)

    def __init__(self, parent, paths: list[str], current: str, empty_text: str | None = None):
        super().__init__(parent, Qt.Popup)
        self.setObjectName("popup")
        self.setAttribute(Qt.WA_DeleteOnClose)
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 6)
        v.setSpacing(6)
        self.search = None
        if len(paths) > 8:
            self.search = line_edit(placeholder=tr("ui.search_folder"))
            self.search.addAction(icon("search", C["faint"], 14), QLineEdit.LeadingPosition)
            self.search.textChanged.connect(self._filter)
            self.search.returnPressed.connect(self._enter)
            self.search.installEventFilter(self)
            v.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setObjectName("popupTree")
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setRootIsDecorated(False)
        self.tree.setIconSize(QSize(14, 14))
        self.tree.setCursor(Qt.PointingHandCursor)
        v.addWidget(self.tree)
        self.empty = label(tr("ui.no_results"), "help")
        self.empty.setContentsMargins(10, 6, 10, 6)
        self.empty.hide()
        v.addWidget(self.empty)

        folder, check = icon("folder", C["muted"], 14), icon("check", C["accent_ink"], 14)
        items, current = {}, None
        selected = current
        current = None
        if empty_text is not None:
            it = QTreeWidgetItem([empty_text])
            it.setData(0, Qt.UserRole, "")
            self.tree.addTopLevelItem(it)
            if selected == "":
                current = it
        for p in paths:
            parent, _, name = p.rpartition("/")
            it = QTreeWidgetItem([name])
            it.setData(0, Qt.UserRole, p)
            it.setData(0, Qt.UserRole + 1, fold(p.replace("/", " / ")))
            it.setIcon(0, folder)
            if parent in items:
                items[parent].addChild(it)
            else:
                self.tree.addTopLevelItem(it)
            items[p] = it
            if p == selected:
                current = it
        self.tree.expandAll()
        if current is not None:  # la opción elegida: en negrita y con ✓
            current.setIcon(0, check)
            f = current.font(0)
            f.setWeight(QFont.DemiBold)
            current.setFont(0, f)
            self.tree.setCurrentItem(current)
            self.tree.scrollToItem(current)
        self.tree.itemClicked.connect(lambda it, _c: self._pick(it))
        self.tree.itemActivated.connect(lambda it, _c: self._pick(it))

    def eventFilter(self, obj, e):
        # flechas desde el buscador = moverse por el árbol
        if obj is self.search and e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Down, Qt.Key_Up):
            self.tree.setFocus()
            QApplication.sendEvent(self.tree, e)
            return True
        return super().eventFilter(obj, e)

    def _filter(self, text):
        q = fold(text.strip())
        match = lambda item: not q or q in (item.data(0, Qt.UserRole + 1) or fold(item.text(0)))  # noqa: E731
        visible, first = set(), None
        it = QTreeWidgetItemIterator(self.tree)
        while it.value():
            item = it.value()
            if match(item):
                first = first or (item if q else None)
                p = item
                while p:  # los padres de una coincidencia también se ven
                    visible.add(id(p))
                    p = p.parent()
            it += 1
        it = QTreeWidgetItemIterator(self.tree)
        while it.value():
            it.value().setHidden(id(it.value()) not in visible)
            it += 1
        if first:
            self.tree.setCurrentItem(first)
        self.tree.setVisible(bool(visible))
        self.empty.setVisible(not visible)

    def _enter(self):
        item = self.tree.currentItem()
        if item and not item.isHidden():
            self._pick(item)

    def _pick(self, item):
        self.chosen.emit(item.data(0, Qt.UserRole))
        self.close()


def open_category_popup(anchor: QWidget, rect, paths: list[str], current: str,
                        empty_text: str | None, on_chosen):
    """Abre el árbol de carpetas debajo de `rect` (coordenadas de `anchor`)."""
    pop = _CategoryPopup(anchor, paths, current, empty_text)
    pop.chosen.connect(on_chosen)
    width = max(rect.width(), 280)
    rows = len(paths) + (empty_text is not None)
    height = min(14 + 30 * rows + (38 if pop.search else 0), 380)
    pop.resize(width, height)
    pos = anchor.mapToGlobal(QPoint(rect.left(), rect.bottom() + 4))
    screen = anchor.screen().availableGeometry()
    if pos.y() + height > screen.bottom():
        pos = anchor.mapToGlobal(QPoint(rect.left(), rect.top() - height - 4))
    pos.setX(max(screen.left() + 8, min(pos.x(), screen.right() - width - 8)))
    pop.move(pos)
    pop.show()
    (pop.search or pop.tree).setFocus()
    return pop


class CategoryPicker(QPushButton):
    """Botón que muestra la carpeta elegida (ruta completa) y al pulsarlo abre
    el árbol con buscador. Hace lo mismo que una lista desplegable."""
    changed = Signal(str)

    def __init__(self, paths: list[str], empty_text: str | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("picker")
        self.setFixedHeight(CONTROL_H)
        self.setCursor(Qt.PointingHandCursor)
        self.paths = list(paths)
        self.empty_text = empty_text
        self._path = "" if empty_text is not None or not self.paths else self.paths[0]
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 0, 8, 0)
        h.setSpacing(6)
        self._icon = icon_label("folder", C["muted"], 14)
        self._text = ElidedLabel()
        arrow = icon_label("chev_down", C["muted"], 14)
        for w in (self._icon, self._text, arrow):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        h.addWidget(self._icon)
        h.addWidget(self._text, 1)
        h.addWidget(arrow)
        self.setMinimumWidth(140)
        self.clicked.connect(self._open)
        self._show()

    def path(self) -> str:
        return self._path

    def set_path(self, path: str):
        if path in self.paths or (path == "" and self.empty_text is not None):
            self._path = path
            self._show()

    def _show(self):
        self._text.set_text(self._path.replace("/", " / ") if self._path else (self.empty_text or ""))
        self._icon.setVisible(bool(self._path))

    def _open(self):
        open_category_popup(self, self.rect(), self.paths, self._path, self.empty_text, self._chosen)

    def _chosen(self, path):
        if path != self._path:
            self._path = path
            self._show()
            self.changed.emit(path)


# ============================================================ diálogo base
class Dialog(QDialog):
    """Cabecera (icono + título + subtítulo), cuerpo (self.body) y pie con botones.

        d = Dialog(parent, "Título", "info", sub="texto")
        d.body.addWidget(...)
        d.add_button("Cancelar", slot=d.reject)
        d.add_button("Aceptar", "primary", slot=d.accept, default=True)
    """

    def __init__(self, parent, title: str, icon_name: str | None = None, sub: str | None = None,
                 width: int = 440, icon_color: str = C["accent_ink"]):
        super().__init__(parent)
        self.setWindowTitle("Schem Organizer")
        self.setMinimumWidth(min(width, 360))
        self.resize(width, 10)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        head = QFrame()
        head.setObjectName("dlgHeader")
        hv = QVBoxLayout(head)
        hv.setContentsMargins(18, 16, 18, 16)
        hv.setSpacing(4)
        row = QHBoxLayout()
        row.setSpacing(10)
        if icon_name:
            row.addWidget(icon_label(icon_name, icon_color, 18))
        self.title_label = label(title, "title")
        row.addWidget(self.title_label, 1)
        hv.addLayout(row)
        if sub:
            hv.addWidget(label(sub, "sub", wrap=True))
        outer.addWidget(head)

        content = QWidget()
        self.body = QVBoxLayout(content)
        self.body.setContentsMargins(18, 18, 18, 18)
        self.body.setSpacing(14)
        outer.addWidget(content, 1)

        foot = QFrame()
        foot.setObjectName("dlgFooter")
        self.footer = QHBoxLayout(foot)
        self.footer.setContentsMargins(18, 12, 18, 12)
        self.footer.setSpacing(8)
        self.footer.addStretch()
        self._left = 0
        outer.addWidget(foot)

    def showEvent(self, e):
        """Al abrirse, el alto se ajusta al contenido (incluidos los textos de
        varias líneas, que Qt no calcula bien por su cuenta)."""
        super().showEvent(e)
        if not getattr(self, "_sized", False):
            self._sized = True
            lay = self.layout()
            lay.activate()
            h = lay.totalHeightForWidth(self.width()) if lay.hasHeightForWidth() else -1
            h = max(h, lay.totalMinimumSize().height())
            screen = self.screen().availableGeometry().height() if self.screen() else 900
            self.resize(self.width(), min(h, int(screen * 0.9)))

    def add_button(self, text, kind="default", icon_name=None, slot=None, left=False,
                   default=False) -> QPushButton:
        b = button(text, kind, icon_name, slot=slot)
        if left:  # a la izquierda del espacio elástico
            self.footer.insertWidget(self._left, b)
            self._left += 1
        else:
            self.footer.addWidget(b)
        b.setAutoDefault(default)
        b.setDefault(default)
        return b

    def section(self, text: str) -> QLabel:
        lbl = label(text, "label")
        self.body.addWidget(lbl)
        return lbl


class CheckCard(QFrame):
    """Casilla grande con título y explicación (borde verde si está marcada)."""

    def __init__(self, title: str, sub: str, checked: bool = False):
        super().__init__()
        self.setObjectName("checkCard")
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 12, 12, 12)
        h.setSpacing(10)
        self.box = QCheckBox()
        self.box.setChecked(checked)
        h.addWidget(self.box, 0, Qt.AlignVCenter)
        v = QVBoxLayout()
        v.setSpacing(2)
        v.addWidget(label(title, "label"))
        v.addWidget(label(sub, "help", wrap=True))
        h.addLayout(v, 1)
        self.box.toggled.connect(self._update)
        self._update()

    def mousePressEvent(self, _e):
        self.box.toggle()

    def _update(self):
        self.setProperty("on", self.box.isChecked())
        self.style().unpolish(self)
        self.style().polish(self)

    def isChecked(self) -> bool:
        return self.box.isChecked()


def warn_box(text: str) -> QFrame:
    """Recuadro ámbar de aviso."""
    f = QFrame()
    f.setObjectName("warnBox")
    h = QHBoxLayout(f)
    h.setContentsMargins(12, 12, 12, 12)
    h.setSpacing(10)
    h.addWidget(icon_label("alert", C["warn"], 15), 0, Qt.AlignTop)
    h.addWidget(label(text, wrap=True), 1)
    return f


# ============================================================ tabla
class Table(QFrame):
    """Tabla hecha con filas. columns = [(título, ancho)], ancho 0 = elástico.
    Todas las filas usan los mismos anchos, así las columnas quedan alineadas."""

    def __init__(self, columns: list[tuple[str, int]], max_height: int = 380):
        super().__init__()
        self.setObjectName("table")
        self.columns = columns
        self.max_height = max_height
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QFrame()
        head.setObjectName("tableHead")
        head.setLayout(self._row_layout([QLabel(t) for t, _w in columns], 10))
        v.addWidget(head)
        inner = QWidget()
        self.rows = QVBoxLayout(inner)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(0)
        self.rows.addStretch()
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setWidget(inner)
        v.addWidget(self.area, 1)

    def _row_layout(self, widgets, vpad) -> QHBoxLayout:
        h = QHBoxLayout()
        h.setContentsMargins(14, vpad, 14, vpad)
        h.setSpacing(12)
        for w, (_t, width) in zip(widgets, self.columns):
            if width:
                w.setSizePolicy(QSizePolicy.Fixed, w.sizePolicy().verticalPolicy())
                w.setFixedWidth(width)
                h.addWidget(w)
            else:
                w.setSizePolicy(QSizePolicy.Ignored, w.sizePolicy().verticalPolicy())
                h.addWidget(w, 1)
        return h

    def add_row(self, widgets: list[QWidget]):
        row = QFrame()
        row.setObjectName("tableRow")
        row.setMinimumHeight(48)
        row.setLayout(self._row_layout(widgets, 8))
        self.rows.insertWidget(self.rows.count() - 1, row)
        self._fit()

    def add_message(self, text: str):
        lbl = label(text, "help")
        lbl.setContentsMargins(14, 14, 14, 14)
        self.rows.insertWidget(self.rows.count() - 1, lbl)
        self._fit()

    def clear(self):
        while self.rows.count() > 1:
            w = self.rows.takeAt(0).widget()
            w.setParent(None)
            w.deleteLater()

    def _fit(self):
        """La tabla crece con sus filas hasta max_height; después, barra de desplazamiento."""
        h = 0
        for i in range(self.rows.count() - 1):
            h += max(self.rows.itemAt(i).widget().sizeHint().height(), 48)
        self.area.setFixedHeight(min(max(h, 48), self.max_height))


def right(widget: QWidget) -> QWidget:
    """Envuelve un widget para alinearlo a la derecha de su celda."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.addStretch()
    h.addWidget(widget)
    return w


# ============================================================ mensajes
def message(parent, text: str, kind: str = "info", title: str = "Schem Organizer"):
    """kind: info (verde), warn (ámbar), error (rojo)."""
    color = {"info": C["accent_ink"], "warn": C["warn"], "error": C["danger"]}[kind]
    d = Dialog(parent, title, "info" if kind == "info" else "alert", width=440, icon_color=color)
    d.body.addWidget(label(text, wrap=True))
    d.add_button(tr("ui.ok"), "primary", slot=d.accept, default=True)
    d.exec()


def info(parent, text):
    message(parent, text, "info")


def warn(parent, text):
    message(parent, text, "warn")


def question(parent, text: str, title: str = "Schem Organizer") -> bool:
    d = Dialog(parent, title, "info", width=440)
    d.body.addWidget(label(text, wrap=True))
    d.add_button(tr("ui.no"), slot=d.reject)
    d.add_button(tr("ui.yes"), "primary", slot=d.accept, default=True)
    return d.exec() == QDialog.Accepted


def ask_conflict(parent: QWidget | None, dst: Path) -> Resolution:
    """El archivo ya existe en el destino: sobrescribir, renombrar u omitir."""
    stem, suffix = dst.stem, dst.suffix
    n = 2
    while (dst.parent / f"{stem} ({n}){suffix}").exists():
        n += 1
    d = Dialog(parent, tr("conflict.title"), "alert", width=480, icon_color=C["warn"])
    d.body.addWidget(label(tr("conflict.body", name=dst.name, folder=str(dst.parent)), "sub", wrap=True))
    d.section(tr("conflict.name_label"))
    name = line_edit(f"{stem} ({n}){suffix}")
    d.body.addWidget(name)
    err = label("", "error")
    err.hide()
    d.body.addWidget(err)
    result = [Resolution("skip")]

    def done(res):
        result[0] = res
        d.accept()

    def rename():
        new = name.text().strip()
        if new and not Path(new).suffix:
            new += suffix
        if valid_folder_name(new) and not (dst.parent / new).exists():
            done(Resolution("rename", new))
        else:
            set_error(name, True)
            err.setText(tr("conflict.invalid"))
            err.show()

    d.add_button(tr("conflict.skip"), "ghost", slot=d.reject)
    d.add_button(tr("conflict.overwrite"), "danger", slot=lambda: done(Resolution("overwrite")))
    d.add_button(tr("conflict.rename"), "primary", slot=rename, default=True)
    name.setFocus()
    name.selectAll()
    d.exec()
    return result[0]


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
