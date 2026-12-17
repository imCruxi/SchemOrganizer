"""
Tema visual "Graphite": colores, fuentes, iconos y hoja de estilos (QSS).

Todo el aspecto del programa sale de aquí. Para cambiar un color basta con
editar el diccionario C; la hoja de estilos se genera a partir de él.
Los widgets eligen su estilo con objectName (#nombre) o con propiedades
(ej: kind="primary"), que el QSS lee como [kind="primary"].
"""
from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from ..paths import RESOURCES

# ============================================================ colores
C = {
    "page": "#010409",         # fondo más oscuro (barra superior y de estado)
    "bg": "#0d1117",           # fondo de la ventana
    "surface": "#151b23",      # diálogos, paneles
    "surface2": "#212830",     # botones, filas destacadas
    "hover": "#262c36",
    "footer": "#0f141a",       # pie de los diálogos, zona de arrastre
    "border": "#30363d",
    "border2": "#3d444d",
    "text": "#e6edf3",
    "muted": "#9198a1",
    "faint": "#6e7681",
    "accent": "#238636",       # verde de los botones principales
    "accent_border": "#2ea043",
    "accent_hover": "#29903b",
    "accent_ink": "#3fb950",   # verde para texto e iconos
    "accent_soft": "rgba(46,160,67,0.15)",
    "ring": "rgba(46,160,67,0.35)",
    "danger": "#f85149",
    "danger_soft": "rgba(248,81,73,0.15)",
    "warn": "#d29922",
    "warn_soft": "rgba(210,153,34,0.15)",
    "sel": "rgba(56,139,253,0.12)",  # fila seleccionada
    "blue": "#388bfd",
}

def qcolor(value: str) -> QColor:
    """QColor desde "#rrggbb" o "rgba(r,g,b,a)" (QColor no entiende rgba de CSS)."""
    if value.startswith("rgba("):
        r, g, b, a = (x.strip() for x in value[5:-1].split(","))
        return QColor(int(r), int(g), int(b), round(float(a) * 255))
    return QColor(value)


FONT = "Inter"
MONO = "JetBrains Mono"
RADIUS = 8
RADIUS_SM = 6
CONTROL_H = 32     # alto de botones, campos y listas desplegables
SMALL_H = 28

# ============================================================ iconos (SVG, trazo de 24x24)
_ICONS = {
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "upload": '<path d="M12 16V4M7 9l5-5 5 5M4 20h16"/>',
    "refresh": '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>',
    "history": '<path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 2"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5"/>',
    "check": '<path d="M5 12l5 5L20 7"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "chev_down": '<path d="M6 9l6 6 6-6"/>',
    "chev_right": '<path d="M9 6l6 6-6 6"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "undo": '<path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/>',
    "alert": '<path d="M12 3l10 18H2z"/><path d="M12 10v4M12 17.5v.5"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.5"/>',
    "edit": '<path d="M4 20h4L19 9l-4-4L4 16z"/>',
    "sparkle": '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
}


def pixmap(name: str, color: str = C["muted"], size: int = 16, stroke: float = 1.8) -> QPixmap:
    """Dibuja un icono del juego de arriba, del color y tamaño pedidos."""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" '
           f'stroke-linejoin="round">{_ICONS[name]}</svg>')
    ratio = 2  # se dibuja al doble para que se vea nítido en pantallas HiDPI
    pm = QPixmap(size * ratio, size * ratio)
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(0, 0, size * ratio, size * ratio))
    painter.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name: str, color: str = C["muted"], size: int = 16) -> QIcon:
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size))
    return ic


def _icon_file(name: str, color: str, size: int = 16) -> str:
    """Algunos iconos del QSS (flechas, check) necesitan un archivo."""
    from ..paths import data_dir
    folder = data_dir() / "cache" / "icons"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{name}_{color.strip('#')}_{size}.png"
    if not f.exists():
        pixmap(name, color, size, 2.2).save(str(f))
    return f.as_posix()


# ============================================================ fuentes
def ui_font(px: int = 13, weight=QFont.Normal) -> QFont:
    f = QFont(FONT)
    f.setPixelSize(px)
    f.setWeight(weight)
    try:  # Inter convierte "3x3" en "3×3": se desactiva esa sustitución
        f.setFeature(QFont.Tag("calt"), 0)
    except (AttributeError, TypeError):
        pass
    return f


def mono_font(px: int = 12) -> QFont:
    f = QFont(MONO)
    f.setPixelSize(px)
    f.setWeight(QFont.Medium)
    f.setStyleHint(QFont.Monospace)
    return f


def _load_fonts():
    for f in (RESOURCES / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))


# ============================================================ hoja de estilos
def stylesheet() -> str:
    c = dict(C)
    c.update(r=RADIUS, rs=RADIUS_SM,
             chev=_icon_file("chev_down", C["muted"]),
             chev_r=_icon_file("chev_right", C["faint"], 12),
             chev_d=_icon_file("chev_down", C["faint"], 12),
             check=_icon_file("check", "#ffffff", 14))
    return """
* { outline: 0; }
QWidget { color: %(text)s; }
QMainWindow, #central { background: %(bg)s; }
QDialog { background: %(surface)s; }
QLabel { background: transparent; }
QToolTip { background: %(text)s; color: %(bg)s; border: 0; padding: 6px 8px; border-radius: %(rs)spx; }

/* ---------------------------------------------------------------- botones */
QPushButton {
    background: %(surface2)s; color: %(text)s; border: 1px solid %(border)s;
    border-radius: %(rs)spx; padding: 0 14px; font-weight: 500;
}
QPushButton:hover { background: %(hover)s; border-color: %(border2)s; }
QPushButton:pressed { background: %(border)s; }
QPushButton:disabled { color: %(faint)s; background: %(surface2)s; border-color: %(border)s; }
QPushButton[small="true"] { padding: 0 10px; }
QPushButton[kind="primary"] { background: %(accent)s; border-color: %(accent_border)s; color: #ffffff; }
QPushButton[kind="primary"]:hover { background: %(accent_hover)s; }
QPushButton[kind="primary"]:disabled { background: %(surface2)s; border-color: %(border)s; color: %(faint)s; }
QPushButton[kind="ghost"] { background: transparent; border-color: transparent; }
QPushButton[kind="ghost"]:hover { background: %(surface2)s; }
QPushButton[kind="danger"] { color: %(danger)s; }
QPushButton[kind="danger"]:hover { background: %(danger_soft)s; border-color: %(danger)s; }
QPushButton[kind="icon"] { padding: 0; }
QPushButton[kind="bare"] { padding: 0; background: transparent; border: 0; }
QPushButton[kind="bare"]:hover { background: %(surface2)s; }
QPushButton[kind="link"] { padding: 0; background: transparent; border: 0; color: %(warn)s;
                           text-decoration: underline; font-weight: 400; }

/* candidatos del diálogo "no estoy seguro" */
QPushButton#cand { text-align: left; padding: 0 12px; }
QPushButton#cand:checked { background: %(sel)s; border-color: %(accent_border)s; }

/* selector de carpeta (botón que abre el árbol) */
QPushButton#picker { background: %(bg)s; padding: 0 10px; font-weight: 400; }
QPushButton#picker:hover { border-color: %(border2)s; }

/* control segmentado (pestañas del panel) */
#seg { background: %(bg)s; border: 1px solid %(border)s; border-radius: %(rs)spx; }
#seg QPushButton { background: transparent; border: 0; border-radius: 4px; color: %(muted)s;
                   padding: 0 10px; font-size: 12px; }
#seg QPushButton:checked { background: %(surface2)s; color: %(text)s; }
#seg QPushButton:disabled { color: %(faint)s; }

/* ---------------------------------------------------------------- campos */
QLineEdit {
    background: %(bg)s; border: 1px solid %(border)s; border-radius: %(rs)spx;
    padding: 0 10px; selection-background-color: %(blue)s;
}
QLineEdit:focus { border-color: %(accent_border)s; }
QLineEdit[error="true"] { border-color: %(danger)s; }
QComboBox {
    background: %(bg)s; border: 1px solid %(border)s; border-radius: %(rs)spx; padding: 0 10px;
}
QComboBox:hover { border-color: %(border2)s; }
QComboBox:focus { border-color: %(blue)s; }
QComboBox::drop-down { border: 0; width: 28px; }
QComboBox::down-arrow { image: url(%(chev)s); width: 14px; height: 14px; }
QComboBox QAbstractItemView {
    background: %(surface)s; border: 1px solid %(border)s; padding: 4px;
    selection-background-color: %(surface2)s; selection-color: %(text)s;
}
QCheckBox { spacing: 10px; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px;
                       border: 1px solid %(border2)s; background: %(bg)s; }
QCheckBox::indicator:checked { background: %(accent)s; border-color: %(accent_border)s;
                               image: url(%(check)s); }
QSlider::groove:horizontal { height: 4px; background: %(border)s; border-radius: 2px; }
QSlider::sub-page:horizontal { background: %(accent)s; border-radius: 2px; }
QSlider::handle:horizontal { width: 16px; height: 16px; margin: -6px 0; border-radius: 8px;
                             background: %(text)s; border: 2px solid %(accent)s; }

/* ---------------------------------------------------------------- listas y árbol */
QTreeWidget, QListWidget { background: transparent; border: 0; }
QTreeView::item { height: 28px; border-radius: 4px; color: %(muted)s; padding-left: 2px; }
QTreeView::item:hover { background: %(surface2)s; color: %(text)s; }
QTreeView { show-decoration-selected: 0; }
QTreeView::item:selected { background: %(sel)s; color: %(text)s; }
#catTree::item { border-radius: 0; }
#catTree::item:selected:first { border-left: 2px solid %(accent_border)s; font-weight: 600; }
QTreeView::branch, QTreeView::branch:selected, QTreeView::branch:hover { background: transparent; }
QTreeView::branch:has-children:closed { image: url(%(chev_r)s); }
QTreeView::branch:has-children:open { image: url(%(chev_d)s); }
#popupTree::item { color: %(text)s; height: 30px; }
#popupTree::branch { image: none; }

/* tabla de «Ordenar existentes» (las celdas las dibuja sort_flow.PlanDelegate) */
QTableView#sortTable { background: %(bg)s; border: 1px solid %(border)s; border-radius: %(r)spx;
                       selection-background-color: transparent; }
QTableView#sortTable QHeaderView { background: transparent; }
QTableView#sortTable QHeaderView::section {
    background: %(footer)s; color: %(muted)s; border: 0; border-bottom: 1px solid %(border)s;
    padding: 0 10px; font-size: 12px; font-weight: 600;
}
QTableView#sortTable QHeaderView::section:first { border-top-left-radius: %(r)spx; }
QTableView#sortTable QTableCornerButton::section { background: %(footer)s; border: 0; }
QLineEdit#cellEdit { padding: 0 8px; border-color: %(accent_border)s; }

QScrollArea { background: transparent; border: 0; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: %(border)s; border-radius: 3px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: %(border2)s; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: %(border)s; border-radius: 3px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ---------------------------------------------------------------- textos */
QLabel[role="title"] { font-size: 15px; font-weight: 600; }
QLabel[role="sub"], QLabel[role="help"] { color: %(muted)s; }
QLabel[role="help"] { font-size: 12px; }
QLabel[role="label"] { font-size: 12px; font-weight: 600; }
QLabel[role="caps"] { color: %(muted)s; font-size: 12px; font-weight: 600; letter-spacing: 0.5px; }
QLabel[role="error"] { color: %(danger)s; font-size: 12px; }
QLabel[role="mono"] { color: %(text)s; }
QLabel[role="mono_muted"] { color: %(muted)s; }
QLabel[role="undone"] { color: %(faint)s; text-decoration: line-through; }

QLabel#pill { border-radius: 10px; padding: 0 8px; font-size: 11px; font-weight: 600; }
QLabel#pill[tone="hi"], QLabel#pill[tone="acc"] { background: %(accent_soft)s; color: %(accent_ink)s; }
QLabel#pill[tone="mid"] { background: %(warn_soft)s; color: %(warn)s; }
QLabel#pill[tone="lo"] { background: %(danger_soft)s; color: %(danger)s; }
QLabel#pill[tone="neu"] { background: %(surface2)s; color: %(muted)s; }

#chip { background: %(surface2)s; border: 1px solid %(border)s; border-radius: %(rs)spx;
              color: %(muted)s; padding: 0 10px; }

/* ---------------------------------------------------------------- diálogos */
#dlgHeader { border-bottom: 1px solid %(border)s; }
#dlgFooter { background: %(footer)s; border-top: 1px solid %(border)s; }
#popup { background: %(surface)s; border: 1px solid %(border)s; border-radius: %(r)spx; }
#table { border: 1px solid %(border)s; border-radius: %(r)spx; }
#tableHead { background: %(footer)s; border-top-left-radius: %(r)spx; border-top-right-radius: %(r)spx; }
#tableHead QLabel { color: %(muted)s; font-size: 12px; font-weight: 600; }
#tableRow { border-top: 1px solid %(border)s; }
#fileRow { background: %(surface2)s; border-radius: %(rs)spx; }
#suggestBox { background: %(accent_soft)s; border: 1px solid %(accent_border)s; border-radius: %(rs)spx; }
#suggestBox QLabel#suggestTitle { color: %(accent_ink)s; font-weight: 600; }
#warnBox { background: %(warn_soft)s; border-radius: %(rs)spx; }
#warnBox QLabel { color: %(warn)s; font-weight: 500; font-size: 12px; }
#dangerBox { background: %(danger_soft)s; border-radius: %(rs)spx; }
#dangerBox QLabel { color: %(danger)s; font-weight: 500; font-size: 12px; }
#checkCard { border: 1px solid %(border)s; border-radius: %(rs)spx; }
#checkCard[on="true"] { border-color: %(accent_border)s; background: %(sel)s; }

/* ---------------------------------------------------------------- ventana principal */
#toolbar { background: %(bg)s; border-bottom: 1px solid %(border)s; }
#logo { background: %(accent)s; border-radius: %(rs)spx; }
#dropzone { background: %(footer)s; border: 2px dashed %(border2)s; border-radius: %(r)spx; }
#dropzone[hover="true"] { border-color: %(accent_border)s; background: %(accent_soft)s; }
#dropIcon { background: %(accent_soft)s; border-radius: %(r)spx; }
#panel { background: %(surface)s; border: 1px solid %(border)s; border-radius: %(r)spx; }
#panelRow { border-top: 1px solid %(border)s; }
#side { background: %(bg)s; border-left: 1px solid %(border)s; }
#statusbar { background: %(page)s; border-top: 1px solid %(border)s; }
#statusbar QLabel { color: %(muted)s; font-size: 12px; }
#toast { background: %(surface)s; border: 1px solid %(border)s; border-radius: %(r)spx; }

QProgressDialog { background: %(surface)s; }
QProgressBar { background: %(bg)s; border: 1px solid %(border)s; border-radius: 4px; height: 8px;
               text-align: center; color: transparent; }
QProgressBar::chunk { background: %(accent)s; border-radius: 3px; }
QMessageBox { background: %(surface)s; }
""" % c


def apply(app: QApplication):
    """Aplica el tema a toda la aplicación."""
    _load_fonts()
    app.setStyle("Fusion")
    app.setFont(ui_font(13))
    pal = QPalette()
    for role, color in ((QPalette.Window, C["bg"]), (QPalette.Base, C["bg"]),
                        (QPalette.AlternateBase, C["surface"]), (QPalette.Button, C["surface2"]),
                        (QPalette.Text, C["text"]), (QPalette.WindowText, C["text"]),
                        (QPalette.ButtonText, C["text"]), (QPalette.PlaceholderText, C["faint"]),
                        (QPalette.Highlight, C["blue"]), (QPalette.HighlightedText, "#ffffff"),
                        (QPalette.ToolTipBase, C["text"]), (QPalette.ToolTipText, C["bg"])):
        pal.setColor(role, QColor(color))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(C["faint"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(C["faint"]))
    app.setPalette(pal)
    app.setStyleSheet(stylesheet())


ICON_SIZE = QSize(16, 16)
