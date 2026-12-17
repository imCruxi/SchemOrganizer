"""
Ordenar las schems que YA existen en la carpeta schematics.

Se usa la primera vez (si la carpeta no estaba vacía) y cuando quieras con el
botón «Ordenar existentes». Funciona en tres pasos:

  1. plan()       analiza cada schem DONDE ESTÁ, sin mover nada. Para decidir
                  usa el nombre del archivo y, como pista, los nombres de las
                  carpetas donde estaba (ej: "granjas/hierro" apunta a Farms).
  2. (interfaz)   el usuario revisa la propuesta: marca, desmarca, cambia
                  destinos, describe las dudosas, resuelve nombres repetidos.
  3. apply()      mueve todo de una vez. Queda en el historial como UNA sola
                  operación que se puede deshacer entera.

Qué pasa con cada schem al aplicar:
  - marcada                    -> se mueve a su destino
  - sin marcar, "ya ordenada"  -> se queda donde está
  - sin marcar, suelta         -> va a la carpeta «Sin ordenar»
Las carpetas viejas que queden vacías se borran (y se avisa en el historial).
"""
import os
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .categories import is_inside, name_of, parent_of
from .file_ops import sha1_file
from .knowledge import FileRec
from .scanner import key, list_disk

# Estados de cada schem en el plan (los usa la interfaz para filtrar)
LOOSE = "loose"        # suelta: en la raíz o en una carpeta que no es categoría
SORTED = "sorted"      # ya está directamente en una categoría
UNSORTED = "unsorted"  # ya está en «Sin ordenar»

DEFAULT_THRESHOLD = 0.30  # confianza mínima propia de esta ordenación


@dataclass
class PlanItem:
    rel: str                     # ruta actual dentro de schematics
    kind: str                    # LOOSE, SORTED o UNSORTED
    current: str                 # categoría donde está ahora ("" si ninguna)
    hint: str                    # palabras de las carpetas donde está
    sha1: str = ""
    dest: str | None = None      # categoría propuesta (None = no hay idea)
    confidence: float = 0.0
    checked: bool = False        # True = se moverá a dest
    touched: bool = False        # el usuario cambió destino o marca
    description: str = ""        # texto que escribió el usuario (opcional)
    new_name: str = ""           # nombre nuevo para resolver un repetido

    @property
    def name(self) -> str:
        return name_of(self.rel)

    @property
    def final_name(self) -> str:
        return self.new_name or self.name

    def is_refinement(self) -> bool:
        """El destino es una subcarpeta (más concreta) de donde ya está."""
        return bool(self.dest and self.current and self.dest != self.current
                    and is_inside(self.dest, self.current))


@dataclass
class ApplyResult:
    moved: int = 0
    to_unsorted: int = 0
    kept: int = 0
    errors: list[str] = field(default_factory=list)
    removed_dirs: list[str] = field(default_factory=list)
    history_id: int | None = None


def auto_checked(item: PlanItem, threshold: float) -> bool:
    """¿Se marca sola esta schem? (si el usuario no la tocó)."""
    if not item.dest or item.confidence < threshold:
        return False
    if item.kind == SORTED:
        # ya ordenada: solo se propone moverla a una subcarpeta más concreta;
        # si el programa cree que va en otro lado, se sugiere sin marcar
        return item.is_refinement()
    return True


def target_of(item: PlanItem, unsorted: str) -> str:
    """Dónde quedará la schem al aplicar (ruta relativa)."""
    if item.checked and item.dest:
        folder = item.dest
    elif item.kind == LOOSE:
        folder = unsorted
    else:
        folder = parent_of(item.rel)
    return f"{folder}/{item.final_name}" if folder else item.final_name


def will_move(item: PlanItem, unsorted: str) -> bool:
    return key(target_of(item, unsorted)) != key(item.rel)


def conflicts(items: list[PlanItem], unsorted: str) -> dict[int, list[int]]:
    """Schems que acabarían con el mismo nombre en la misma carpeta.
    Devuelve {índice: [índices de las otras con las que choca]}."""
    by_target: dict[str, list[int]] = {}
    for i, it in enumerate(items):
        by_target.setdefault(key(target_of(it, unsorted)), []).append(i)
    result = {}
    for group in by_target.values():
        if len(group) > 1:
            for i in group:
                result[i] = [j for j in group if j != i]
    return result


def number_duplicates(items: list[PlanItem], unsorted: str) -> int:
    """Resuelve los repetidos añadiendo " (2)", " (3)"... al nombre (solo
    cuando el usuario lo pide con el botón). La que no se mueve conserva el
    nombre. Devuelve cuántas se renombraron."""
    taken = {key(target_of(it, unsorted)) for it in items}
    renamed = 0
    for group in _groups(items, unsorted):
        # primero la que se queda en su sitio (esa nunca cambia de nombre)
        group.sort(key=lambda i: will_move(items[i], unsorted))
        for i in group[1:]:
            it = items[i]
            stem, dot, ext = it.final_name.rpartition(".")
            if not dot:
                stem, ext = it.final_name, ""
            n = 2
            while True:
                it.new_name = f"{stem} ({n}){dot}{ext}"
                t = key(target_of(it, unsorted))
                if t not in taken:
                    taken.add(t)
                    break
                n += 1
            renamed += 1
    return renamed


def _groups(items, unsorted) -> list[list[int]]:
    by_target: dict[str, list[int]] = {}
    for i, it in enumerate(items):
        by_target.setdefault(key(target_of(it, unsorted)), []).append(i)
    return [g for g in by_target.values() if len(g) > 1]


# ======================================================================= plan
def make_plan(org, threshold: float = DEFAULT_THRESHOLD, progress=None) -> list[PlanItem]:
    """Analiza todas las schems de la carpeta, sin mover nada."""
    _dirs, files = list_disk(org.root)
    categories = set(org.tree.paths())
    unsorted = org.unsorted_path()
    items = []
    total = len(files)
    for i, rel_path in enumerate(sorted(files, key=str.casefold)):
        if progress:
            progress(i, total)
        folder = parent_of(rel_path)
        current = _deepest_category(folder, categories)
        if folder and folder == unsorted:
            kind = UNSORTED
        elif folder and folder == current:
            kind = SORTED
        else:
            kind = LOOSE
        # pista: todas las carpetas de la ruta, menos «Sin ordenar»
        parts = folder.split("/") if folder else []
        if unsorted and folder and is_inside(folder, unsorted):
            parts = parts[unsorted.count("/") + 1:]
        # las ya ordenadas se clasifican SIN la pista de su carpeta: así se ve si
        # el nombre apunta a otro sitio (ordenadas "con poco criterio")
        hint = "" if kind == SORTED else " ".join(parts)
        item = PlanItem(rel_path, kind, current if kind != UNSORTED else "", hint)
        try:
            item.sha1 = sha1_file(org.root / rel_path)
        except OSError:
            continue  # no se puede leer: se deja fuera del plan
        classify(org, item)
        item.checked = auto_checked(item, threshold)
        items.append(item)
    if progress:
        progress(total, total)
    # orden: primero las que se moverán, luego las que se quedan y al final las dudosas
    def group(it):
        return 0 if it.checked else (2 if it.kind == LOOSE else 1)
    items.sort(key=lambda it: (group(it), (it.dest or "").casefold(), it.name.casefold()))
    return items


def classify(org, item: PlanItem):
    """(Re)calcula destino y confianza. Usa la descripción si la hay."""
    r = org.classifier.classify(item.name, item.description, None, item.hint)
    item.dest = r.best
    item.confidence = r.confidence


def _deepest_category(folder: str, categories: set[str]) -> str:
    while folder:
        if folder in categories:
            return folder
        folder = parent_of(folder)
    return ""


# ======================================================================= aplicar
def apply(org, items: list[PlanItem], unsorted_name: str, progress=None) -> ApplyResult:
    """Mueve todo según el plan. Lanza ValueError si quedan repetidos."""
    from . import learning

    unsorted = org.unsorted_path()
    needs_unsorted = any(not (it.checked and it.dest) and it.kind == LOOSE for it in items)
    if needs_unsorted and not unsorted:
        unsorted = unsorted_name
        org.tree.add(unsorted, auto=False)
        org._commit_tree()
    unsorted = unsorted or unsorted_name
    if conflicts(items, unsorted):
        raise ValueError("conflicts")

    res = ApplyResult()
    root = org.root
    dirs_before, _ = list_disk(root)
    categories = set(org.tree.paths())

    # 1) mover. Si el destino está ocupado por otra schem que también se va,
    #    se espera a que se vaya (y si hay un ciclo, se usa un nombre temporal).
    pending = [(it, target_of(it, unsorted)) for it in items if will_move(it, unsorted)]
    moves = []                     # [origen, destino, sha1] para poder deshacer
    current = {id(it): it.rel for it, _t in pending}
    total, done = len(pending), 0
    while pending:
        progressed = False
        waiting_on = {key(current[id(x)]) for x, _t in pending}  # sitios que se van a liberar
        for entry in list(pending):
            it, target = entry
            dst = root / target
            src = root / current[id(it)]
            if dst.exists() and key(str(dst)) != key(str(src)):
                if key(target) in waiting_on:
                    continue  # la ocupa otra schem que también se va: se espera
                res.errors.append(f"{it.rel}: {target} ya existe")
                pending.remove(entry)
                continue
            try:
                if not src.exists():
                    raise FileNotFoundError(it.rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                _move(src, dst)
            except OSError as e:
                res.errors.append(f"{it.rel}: {e}")
                pending.remove(entry)
                continue
            moves.append([it.rel, target, it.sha1])
            org.kb.delete_file(it.rel)
            _index(org, dst, it.sha1)
            if it.checked and it.dest:
                res.moved += 1
            else:
                res.to_unsorted += 1
            pending.remove(entry)
            progressed = True
            done += 1
            if progress:
                progress(done, total)
        if pending and not progressed:
            # ciclo (A va donde está B y B donde está A): uno pasa por un nombre temporal
            it, _t = pending[0]
            src = root / current[id(it)]
            tmp = src.with_name(f".schemorg-{uuid.uuid4().hex[:8]}-{src.name}")
            _move(src, tmp)
            current[id(it)] = tmp.relative_to(root).as_posix()

    # 2) las que se quedan: al índice (la primera vez nadie estaba indexado)
    moved_rels = {key(m[0]) for m in moves}
    for it in items:
        if key(it.rel) not in moved_rels and (root / it.rel).exists():
            _index(org, root / it.rel, it.sha1)
            res.kept += 1

    # 3) aprender SOLO de lo que confirmó el usuario (no de lo que se colocó solo)
    learned = []
    for it in items:
        if it.checked and it.dest and (it.touched or it.description):
            learned += learning.learn(org.kb, org.normalizer, it.name, it.description, it.dest)

    # 4) borrar las carpetas viejas que quedaron vacías (nunca las categorías)
    for d in sorted(dirs_before, key=lambda p: -p.count("/")):
        if d in categories or any(is_inside(c, d) for c in categories):
            continue
        try:
            os.rmdir(root / d)
            res.removed_dirs.append(d)
        except OSError:
            pass  # no está vacía (o ya no existe)

    # 5) historial: una sola operación + un aviso de las carpetas borradas
    res.history_id = org.kb.add_history("sort", {
        "moves": moves, "learned": learned, "moved": res.moved,
        "to_unsorted": res.to_unsorted, "unsorted": unsorted,
        "removed_dirs": res.removed_dirs,
    })
    if res.removed_dirs:
        org.kb.add_history("cleanup", {"dirs": res.removed_dirs, "sort_id": res.history_id})
    org.kb.set_meta("baseline_done", "1")
    org.add_foreign_dirs(dirs_before)  # las que siguen (con otros archivos) no se preguntan
    return res


def undo(org, entry) -> tuple[bool, str]:
    """Deshace una ordenación entera. Si alguna schem se movió o cambió
    después, no se deshace nada (para no dejar todo a medias)."""
    root = org.root
    p = entry.payload
    for src, dst, sha in p["moves"]:
        d = root / dst
        if not d.exists() or sha1_file(d) != sha:
            return False, "undo.err_changed"
        if (root / src).exists():
            return False, "undo.err_occupied"
    for folder in p.get("removed_dirs", []):
        (root / folder).mkdir(parents=True, exist_ok=True)
    for src, dst, sha in reversed(p["moves"]):
        s = root / src
        s.parent.mkdir(parents=True, exist_ok=True)
        _move(root / dst, s)
        org.kb.delete_file(dst)
        _index(org, s, sha)
    from . import learning
    learning.unlearn(org.kb, p.get("learned", []))
    for e in org.kb.history():  # el aviso de carpetas borradas también queda deshecho
        if e.kind == "cleanup" and e.payload.get("sort_id") == entry.id:
            org.kb.mark_undone(e.id)
    org.kb.mark_undone(entry.id)
    restored = set(p.get("removed_dirs", []))
    for src, _dst, _sha in p["moves"]:  # la carpeta de origen y todas las de encima
        folder = parent_of(src)
        while folder:
            restored.add(folder)
            folder = parent_of(folder)
    org.add_foreign_dirs(restored)
    return True, "undo.ok"


def _move(src: Path, dst: Path):
    if key(str(src)) == key(str(dst)) and str(src) != str(dst):
        # solo cambia mayúsculas (Windows/Mac): se pasa por un nombre intermedio
        tmp = src.with_name(f".schemorg-{uuid.uuid4().hex[:8]}")
        os.rename(src, tmp)
        src = tmp
    shutil.move(str(src), str(dst))


def _index(org, path: Path, sha1: str):
    st = path.stat()
    org.kb.upsert_file(FileRec(path.relative_to(org.root).as_posix(), st.st_size,
                               st.st_mtime_ns, sha1))
