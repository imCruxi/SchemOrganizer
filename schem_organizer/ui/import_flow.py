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
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFrame, QGridLayout, QGroupBox,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
                               QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from ..core.categories import ExternalEditError, valid_folder_name
from ..core.file_ops import is_schematic
from ..core.i18n import tr
from .widgets import CategoryCombo, ask_conflict, info, warn


# =========================================================================== 1
class DescribeDialog(QDialog):
    def __init__(self, parent, files: list[Path], paths: list[str]):
        super().__init__(parent)
        self.setWindowTitle(tr("describe.title"))
        self.resize(820, min(160 + 70 * len(files), 700))
        self.rows = []

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(tr("describe.help")))

        inner = QWidget()
        grid = QGridLayout(inner)
        grid.addWidget(QLabel("<b>" + tr("describe.file") + "</b>"), 0, 0)
        grid.addWidget(QLabel("<b>" + tr("describe.category") + "</b>"), 0, 1)
        grid.addWidget(QLabel("<b>" + tr("describe.description") + "</b>"), 0, 2)
        for i, f in enumerate(files, start=1):
            name = QLabel(f.name)
            name.setToolTip(str(f))
            combo = CategoryCombo(paths, tr("describe.no_category"))
            text = QLineEdit()
            text.setPlaceholderText(tr("describe.placeholder"))
            grid.addWidget(name, i, 0)
            grid.addWidget(combo, i, 1)
            grid.addWidget(text, i, 2)
            self.rows.append((f, combo, text))
        grid.setColumnStretch(2, 1)
        grid.setRowStretch(len(files) + 1, 1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        layout.addWidget(scroll)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._check)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        if self.rows:
            self.rows[0][2].setFocus()

    def _check(self):
        missing = [t for _f, _c, t in self.rows if not t.text().strip()]
        for _f, _c, t in self.rows:
            t.setStyleSheet("border: 1px solid #d33;" if t in missing else "")
        if missing:
            warn(self, tr("describe.missing"))
            missing[0].setFocus()
            return
        self.accept()

    def entries(self):
        return [(f, c.path() or None, t.text().strip()) for f, c, t in self.rows]


# =========================================================================== 2
class ChooseDialog(QDialog):
    """El programa no está seguro: el usuario decide.

    Al cerrar, self.action es:
      "use"   -> usar self.category
      "retry" -> volver a analizar con self.extra (más descripción)
      "skip"  -> omitir este archivo
    """

    def __init__(self, parent, org, filename: str, description: str, result):
        super().__init__(parent)
        self.org = org
        self.action, self.category, self.extra = "skip", "", ""
        self.setWindowTitle(tr("choose.title"))
        self.setMinimumWidth(640)
        layout = QVBoxLayout(self)

        if result.suggest_parent:
            head = QLabel(tr("choose.header_suggest", name=filename, text=description,
                             best=result.best))
        else:
            head = QLabel(tr("choose.header", name=filename, text=description,
                             pct=round(result.confidence * 100)))
        head.setWordWrap(True)
        layout.addWidget(head)

        # --- sugerencia de subcarpeta nueva
        if result.suggest_parent:
            box = QGroupBox(tr("choose.suggest_title"))
            v = QVBoxLayout(box)
            lbl = QLabel(tr("choose.suggest_text", parent=result.suggest_parent,
                            words=", ".join(result.unexplained)))
            lbl.setWordWrap(True)
            v.addWidget(lbl)
            h = QHBoxLayout()
            self.suggest_name = QLineEdit(result.suggest_name)
            btn = QPushButton(tr("choose.create_use"))
            btn.clicked.connect(lambda: self._create(result.suggest_parent, self.suggest_name.text()))
            h.addWidget(self.suggest_name)
            h.addWidget(btn)
            v.addLayout(h)
            layout.addWidget(box)

        # --- 3 carpetas más probables
        box = QGroupBox(tr("choose.top3"))
        v = QVBoxLayout(box)
        top = result.candidates[:3]
        if not top:
            v.addWidget(QLabel(tr("choose.no_idea")))
        for cand in top:
            btn = QPushButton(cand.path)
            btn.setStyleSheet("text-align: left; padding: 6px;")
            btn.clicked.connect(lambda _=False, p=cand.path: self._use(p))
            v.addWidget(btn)
        layout.addWidget(box)

        # --- añadir descripción
        box = QGroupBox(tr("choose.more_title"))
        h = QHBoxLayout(box)
        self.more = QLineEdit()
        self.more.setPlaceholderText(tr("choose.more_placeholder"))
        btn = QPushButton(tr("choose.retry"))
        btn.clicked.connect(self._retry)
        self.more.returnPressed.connect(self._retry)
        h.addWidget(self.more)
        h.addWidget(btn)
        layout.addWidget(box)

        # --- otra carpeta existente
        box = QGroupBox(tr("choose.other_title"))
        h = QHBoxLayout(box)
        self.other = CategoryCombo(org.tree.paths())
        if result.best:
            self.other.set_path(result.best)
        btn = QPushButton(tr("choose.use"))
        btn.clicked.connect(lambda: self._use(self.other.path()))
        h.addWidget(self.other, 1)
        h.addWidget(btn)
        layout.addWidget(box)

        # --- carpeta nueva
        box = QGroupBox(tr("choose.new_title"))
        h = QHBoxLayout(box)
        self.new_parent = CategoryCombo(org.tree.paths(), tr("choose.root"))
        if result.best:
            self.new_parent.set_path(result.best)
        self.new_name = QLineEdit()
        self.new_name.setPlaceholderText(tr("choose.new_name"))
        btn = QPushButton(tr("choose.create_use"))
        btn.clicked.connect(lambda: self._create(self.new_parent.path(), self.new_name.text()))
        h.addWidget(QLabel(tr("choose.inside")))
        h.addWidget(self.new_parent, 1)
        h.addWidget(self.new_name, 1)
        h.addWidget(btn)
        layout.addWidget(box)

        skip = QPushButton(tr("choose.skip"))
        skip.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(skip)
        layout.addLayout(row)

    def _use(self, path):
        if path:
            self.action, self.category = "use", path
            self.accept()

    def _retry(self):
        if self.more.text().strip():
            self.action, self.extra = "retry", self.more.text().strip()
            self.accept()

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
class SummaryDialog(QDialog):
    def __init__(self, parent, rows: list[tuple[str, str, str, str]]):
        super().__init__(parent)
        self.setWindowTitle(tr("summary.title"))
        self.resize(900, min(180 + 32 * len(rows), 640))
        layout = QVBoxLayout(self)
        table = QTableWidget(len(rows), 4)
        table.setHorizontalHeaderLabels([tr("summary.file"), tr("summary.result"),
                                         tr("summary.how"), tr("summary.destination")])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        for r, values in enumerate(rows):
            for c, v in enumerate(values):
                table.setItem(r, c, QTableWidgetItem(v))
        table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        table.resizeColumnsToContents()
        layout.addWidget(table)
        ok = QDialogButtonBox(QDialogButtonBox.Ok)
        ok.accepted.connect(self.accept)
        layout.addWidget(ok)


# =========================================================================== flujo
def run_import(parent, org, threshold: float, files: list[Path]) -> int:
    """Ejecuta todo el flujo. Devuelve cuántos archivos se colocaron."""
    files = [Path(f) for f in files]
    valid = [f for f in files if f.is_file() and is_schematic(f)]
    ignored = [f.name for f in files if f not in valid]
    if ignored:
        warn(parent, tr("import.ignored", names="\n".join(ignored[:20])))
    if not valid:
        return 0

    dlg = DescribeDialog(parent, valid, org.tree.paths())
    if dlg.exec() != QDialog.Accepted:
        return 0

    resolver = lambda dst: ask_conflict(parent, dst)  # noqa: E731
    rows, placed = [], 0
    for path, chosen, text in dlg.entries():
        how = tr("summary.auto")
        while True:
            result = org.classify(path.name, text, chosen)
            if result.best and result.confidence >= threshold and not result.suggest_parent:
                category = result.best
                break
            how = tr("summary.manual")
            ch = ChooseDialog(parent, org, path.name, text, result)
            ch.exec()
            if ch.action == "retry":
                text = f"{text} {ch.extra}"
                continue
            category = ch.category if ch.action == "use" else None
            break

        if category is None:
            rows.append((path.name, tr("summary.skipped"), how, ""))
            continue
        try:
            res = org.import_file(path, category, text, resolver)
        except OSError as e:
            rows.append((path.name, tr("summary.error"), how, str(e)))
            continue
        if res is None:
            rows.append((path.name, tr("summary.skipped"), how, ""))
            continue
        placed += 1
        rows.append((path.name, tr("summary." + res.mode), how, res.dst))

    SummaryDialog(parent, rows).exec()
    return placed
