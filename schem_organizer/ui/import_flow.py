"""
Flujo al arrastrar schems al programa:

  1. DescribeDialog: por CADA archivo eliges una carpeta (opcional) y escribes
     una descripción (obligatoria).
  2. Para cada archivo se clasifica:
       - confianza >= umbral  -> se coloca directamente
       - si no                -> ChooseDialog (3 opciones, más descripción,
                                 otra carpeta, carpeta nueva u omitir)
  3. SummaryDialog: resumen final de dónde fue cada archivo.
"""
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QPushButton,
                               QScrollArea, QVBoxLayout, QWidget)

from ..core.categories import ExternalEditError, parent_of, valid_folder_name
from ..core.file_ops import is_schematic
from ..core.i18n import tr
from .theme import C
from .widgets import (CategoryPicker, Dialog, ElidedLabel, Pill, Table, ask_conflict, button,
                      hbox, icon_label, label, line_edit, right, set_error, warn)


def nice(path: str) -> str:
    """"Redstone/Storage" -> "Redstone / Storage"."""
    return path.replace("/", " / ")


# =========================================================================== 1
class DescribeDialog(Dialog):
    def __init__(self, parent, files: list[Path], paths: list[str]):
        super().__init__(parent, tr("describe.title"), "file", sub=tr("describe.sub"), width=820)
        self.rows = []
        self.body.addWidget(label(tr("describe.help"), "help", wrap=True))

        inner = QWidget()
        grid = QGridLayout(inner)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        for col, key in enumerate(("describe.file", "describe.category", "describe.description")):
            grid.addWidget(label(tr(key), "help"), 0, col)
        for i, f in enumerate(files, start=1):
            name = QWidget()
            name.setLayout(hbox(icon_label("file", C["muted"], 14), (ElidedLabel(f.name, "mono"), 1),
                                spacing=6))
            name.setFixedWidth(200)
            picker = CategoryPicker(paths, tr("describe.no_category"))
            picker.setFixedWidth(230)
            text = line_edit(placeholder=tr("describe.placeholder"))
            grid.addWidget(name, i, 0)
            grid.addWidget(picker, i, 1)
            grid.addWidget(text, i, 2)
            self.rows.append((f, picker, text))
        grid.setColumnStretch(2, 1)
        grid.setRowStretch(len(files) + 1, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(inner)
        scroll.setMinimumHeight(min(28 + 42 * len(files), 420))
        self.body.addWidget(scroll, 1)
        self.error = label("", "error")
        self.error.hide()
        self.body.addWidget(self.error)

        n = len(files)
        self.add_button(tr("ui.cancel"), slot=self.reject)
        self.add_button(tr("describe.organize1") if n == 1 else tr("describe.organize", n=n),
                        "primary", "check", slot=self._check, default=True)
        if self.rows:
            self.rows[0][2].setFocus()

    def _check(self):
        missing = [t for _f, _p, t in self.rows if not t.text().strip()]
        for _f, _p, t in self.rows:
            set_error(t, t in missing)
        if missing:
            self.error.setText(tr("describe.missing"))
            self.error.show()
            missing[0].setFocus()
            return
        self.accept()

    def entries(self):
        return [(f, p.path() or None, t.text().strip()) for f, p, t in self.rows]


# =========================================================================== 2
class _Candidate(QPushButton):
    """Botón grande con la ruta de la carpeta y una etiqueta (probable / posible)."""

    def __init__(self, path: str, level: str, tone: str):
        super().__init__()
        self.setObjectName("cand")
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setFixedHeight(40)
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 0, 12, 0)
        h.setSpacing(10)
        parts = [icon_label("folder", C["muted"], 15), ElidedLabel(nice(path)), Pill(level, tone)]
        for w in parts:
            w.setAttribute(Qt.WA_TransparentForMouseEvents)  # el clic lo recibe el botón
        h.addWidget(parts[0])
        h.addWidget(parts[1], 1)
        h.addWidget(parts[2])


class ChooseDialog(Dialog):
    """El programa no está seguro: el usuario decide.

    Al cerrar, self.action es:
      "use"   -> usar self.category
      "retry" -> volver a analizar con self.extra (más descripción)
      "skip"  -> omitir este archivo
    """

    def __init__(self, parent, org, filename: str, description: str, result):
        super().__init__(parent, tr("choose.title2"), "info",
                         sub=tr("choose.quote", text=description), width=600)
        self.org = org
        self.action, self.category, self.extra = "skip", "", ""
        self.selected = result.best

        # --- archivo + confianza
        pct = round(result.confidence * 100)
        file_row = QFrame()
        file_row.setObjectName("fileRow")
        file_row.setFixedHeight(40)
        h = hbox(icon_label("file", C["muted"], 15), (ElidedLabel(filename, "mono"), 1),
                 Pill(tr("choose.confidence", n=pct), "mid" if pct >= 60 else "lo"), spacing=10)
        h.setContentsMargins(12, 0, 12, 0)
        file_row.setLayout(h)
        self.body.addWidget(file_row)

        # --- sugerencia de subcarpeta nueva
        self.suggest_name = None
        if result.suggest_parent:
            box = QFrame()
            box.setObjectName("suggestBox")
            v = QVBoxLayout(box)
            v.setContentsMargins(12, 12, 12, 12)
            v.setSpacing(8)
            title = label(tr("choose.suggest_head", parent=nice(result.suggest_parent)), wrap=True)
            title.setObjectName("suggestTitle")
            v.addLayout(hbox(icon_label("sparkle", C["accent_ink"], 15), (title, 1), spacing=6))
            v.addWidget(label(tr("choose.unknown_words", words=", ".join(result.unexplained)),
                              "help", wrap=True))
            self.suggest_name = line_edit(result.suggest_name)
            v.addLayout(hbox((self.suggest_name, 1), button(
                tr("choose.create_use"), "primary",
                slot=lambda: self._create(result.suggest_parent, self.suggest_name.text()))))
            self.body.addWidget(box)

        # --- 3 carpetas más probables
        self.section(tr("choose.top3"))
        top = result.candidates[:3]
        if not top:
            self.body.addWidget(label(tr("choose.no_idea"), "help"))
        levels = (("choose.probable", "mid"), ("choose.possible", "neu"), ("choose.unlikely", "neu"))
        cands = QVBoxLayout()
        cands.setSpacing(6)
        for cand, (key, tone) in zip(top, levels):
            b = _Candidate(cand.path, tr(key), tone)
            b.setChecked(cand.path == self.selected)
            b.clicked.connect(lambda _=False, p=cand.path: self._select(p))
            cands.addWidget(b)
        self.body.addLayout(cands)

        # --- añadir descripción
        self.section(tr("choose.more_title"))
        self.more = line_edit(placeholder=tr("choose.more_placeholder"))
        self.more.returnPressed.connect(self._retry)
        self.body.addLayout(hbox((self.more, 1), button(tr("choose.analyze"), icon_name="refresh",
                                                        slot=self._retry)))

        # --- otra carpeta / carpeta nueva (ocultas hasta pulsar "Otra carpeta…")
        self.other_box = QWidget()
        ov = QVBoxLayout(self.other_box)
        ov.setContentsMargins(0, 0, 0, 0)
        ov.setSpacing(10)
        ov.addWidget(label(tr("choose.other_title"), "label"))
        self.other = CategoryPicker(org.tree.paths())
        if result.best:
            self.other.set_path(result.best)
        ov.addLayout(hbox((self.other, 1), button(tr("choose.use"),
                                                  slot=lambda: self._use(self.other.path()))))
        ov.addWidget(label(tr("choose.new_title"), "label"))
        self.new_parent = CategoryPicker(org.tree.paths(), tr("choose.root"))
        if result.best:
            self.new_parent.set_path(result.best)
        self.new_name = line_edit(placeholder=tr("choose.new_name"))
        ov.addLayout(hbox((self.new_parent, 1), (self.new_name, 1), button(
            tr("choose.create_use"),
            slot=lambda: self._create(self.new_parent.path(), self.new_name.text()))))
        self.other_box.hide()
        self.body.addWidget(self.other_box)

        self.add_button(tr("choose.skip"), "ghost", slot=self.reject)
        self.add_button(tr("choose.other_btn"), slot=self._toggle_other)
        self.use_btn = self.add_button("", "primary", "check", slot=lambda: self._use(self.selected))
        self._update_use()
        (self.suggest_name or self.more).setFocus()

    def _select(self, path):
        self.selected = path
        self._update_use()

    def _update_use(self):
        self.use_btn.setEnabled(bool(self.selected))
        if self.selected:  # si la ruta es larga se corta por la izquierda: se ve la carpeta final
            short = QFontMetrics(self.use_btn.font()).elidedText(nice(self.selected), Qt.ElideLeft, 240)
            self.use_btn.setText(tr("choose.use_sel", path=short))
            self.use_btn.setToolTip(nice(self.selected))
        else:
            self.use_btn.setText(tr("choose.use"))

    def _toggle_other(self):
        self.other_box.setVisible(not self.other_box.isVisible())
        self.resize(self.width(), self.sizeHint().height())

    def _use(self, path):
        if path:
            self.action, self.category = "use", path
            self.accept()

    def _retry(self):
        if self.more.text().strip():
            self.action, self.extra = "retry", self.more.text().strip()
            self.accept()
        else:
            self.more.setFocus()

    def _create(self, parent_path, name):
        name = name.strip()
        if not valid_folder_name(name):
            warn(self, tr("folder.invalid"))
            return
        path = f"{parent_path}/{name}" if parent_path else name
        if not create_category(self, self.org, path):
            return
        self._use(path)


def create_category(parent, org, path) -> bool:
    """Crea una categoría mostrando los errores posibles."""
    try:
        org.create_category(path)
        return True
    except ExternalEditError:
        warn(parent, tr("yaml.external_edit"))
    except (ValueError, OSError) as e:
        warn(parent, tr("folder.invalid") + f"\n{e}")
    return False


# =========================================================================== 3
@dataclass
class Row:
    name: str
    mode: str                 # copy, move, none, skipped, error
    auto: bool
    confidence: float = 0.0
    dst: str = ""             # ruta relativa del archivo colocado (o el texto del error)


class SummaryDialog(Dialog):
    def __init__(self, parent, rows: list[Row]):
        n = sum(r.mode in ("copy", "move", "none") for r in rows)
        counts = tr("summary.counts", c=sum(r.mode == "copy" for r in rows),
                    m=sum(r.mode in ("move", "none") for r in rows), s=len(rows) - n)
        super().__init__(parent, tr("summary.title1") if n == 1 else tr("summary.title_n", n=n),
                         "check", sub=counts, width=700)
        self.show_history = False
        table = Table([(tr("summary.file"), 0), (tr("summary.destination"), 0), ("", 150)])
        for r in rows:
            if r.mode == "error":
                pill, dst = Pill(tr("summary.error"), "lo"), r.dst
            elif r.mode == "skipped":
                pill, dst = Pill(tr("summary.skipped"), "neu"), "—"
            elif r.auto:
                pill = Pill(f"{tr('summary.auto')} · {round(r.confidence * 100)} %", "hi")
                dst = nice(parent_of(r.dst)) or tr("fic.root")
            else:
                pill, dst = Pill(tr("summary.manual"), "acc"), nice(parent_of(r.dst)) or tr("fic.root")
            placed = r.mode in ("copy", "move", "none")
            table.add_row([ElidedLabel(r.name, "mono"),
                           ElidedLabel(dst, "mono" if placed else "mono_muted"), right(pill)])
        self.body.addWidget(table, 1)

        self.add_button(tr("summary.see_history"), "ghost", "history", slot=self._history)
        self.add_button(tr("summary.done"), "primary", slot=self.accept, default=True)

    def _history(self):
        self.show_history = True
        self.accept()


# =========================================================================== flujo
def run_import(parent, org, threshold: float, files: list[Path]) -> bool:
    """Ejecuta todo el flujo. Devuelve True si al final el usuario pidió ver
    el historial."""
    files = [Path(f) for f in files]
    valid = [f for f in files if f.is_file() and is_schematic(f)]
    ignored = [f.name for f in files if f not in valid]
    if ignored:
        warn(parent, tr("import.ignored", names="\n".join(ignored[:20])))
    if not valid:
        return False

    dlg = DescribeDialog(parent, valid, org.tree.paths())
    if dlg.exec() != QDialog.Accepted:
        return False

    resolver = lambda dst: ask_conflict(parent, dst)  # noqa: E731
    rows = []
    for path, chosen, text in dlg.entries():
        auto, confidence = True, 0.0
        while True:
            result = org.classify(path.name, text, chosen)
            if result.best and result.confidence >= threshold and not result.suggest_parent:
                category, confidence = result.best, result.confidence
                break
            auto = False
            ch = ChooseDialog(parent, org, path.name, text, result)
            ch.exec()
            if ch.action == "retry":
                text = f"{text} {ch.extra}"
                continue
            category = ch.category if ch.action == "use" else None
            break

        if category is None:
            rows.append(Row(path.name, "skipped", auto))
            continue
        try:
            res = org.import_file(path, category, text, resolver, confidence if auto else None)
        except OSError as e:
            rows.append(Row(path.name, "error", auto, dst=str(e)))
            continue
        if res is None:
            rows.append(Row(path.name, "skipped", auto))
            continue
        rows.append(Row(path.name, res.mode, auto, confidence, res.dst))

    summary = SummaryDialog(parent, rows)
    summary.exec()
    return summary.show_history
