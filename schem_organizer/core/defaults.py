"""
Actualiza el categories.yaml de un perfil con lo nuevo del árbol recomendado.

Cuando el programa trae palabras clave, sinónimos o carpetas nuevas, los perfiles
que ya existían no los verían (su categories.yaml es una copia del de entonces).
Se hace una mezcla a tres bandas:
    base  = el árbol recomendado con el que se hizo (o se actualizó) el perfil
    nuevo = el árbol recomendado de ahora
    tuyo  = tu categories.yaml
Reglas:
  - Palabra clave nueva (en "nuevo" y no en "base")   -> se añade a tu carpeta.
  - Palabra clave que el programa dejó de usar (en "base" y no en "nuevo")
    -> se quita de tu carpeta (era del programa, no tuya).
  - Lo que escribiste tú (no está en "base") nunca se toca.
  - Carpeta nueva del programa -> se crea si su carpeta padre sigue existiendo.
    Si la borraste o la renombraste (estaba en "base"), no vuelve.
  - Sinónimos nuevos -> se suman a tu grupo equivalente (o como grupo nuevo).
"""
from dataclasses import dataclass, field

from . import text as T
from .categories import CategoryTree, _flow_list, parent_of

BASE_NAME = "defaults_base.yaml"   # copia del árbol recomendado, en la carpeta del perfil


@dataclass
class MergeReport:
    added_dirs: list[str] = field(default_factory=list)
    added_keywords: int = 0
    removed_keywords: int = 0
    added_synonyms: int = 0

    def __bool__(self):
        return bool(self.added_dirs or self.added_keywords or self.removed_keywords
                    or self.added_synonyms)

    def as_dict(self) -> dict:
        return {"added_dirs": self.added_dirs, "added_keywords": self.added_keywords,
                "removed_keywords": self.removed_keywords, "added_synonyms": self.added_synonyms}


def _k(word) -> str:
    return " ".join(T.fold(str(word)).split())


def _lists(tree: CategoryTree, path: str) -> dict[str, list[str]]:
    if not tree.has(path):
        return {"keywords": [], "codes": []}
    return {"keywords": tree.keywords(path), "codes": tree.codes(path)}


def is_based_on(tree: CategoryTree, default: CategoryTree) -> bool:
    """¿Este árbol salió del recomendado? (al menos la mitad de sus carpetas)."""
    ref = default.paths()
    mine = set(tree.paths())
    return bool(ref) and sum(p in mine for p in ref) * 2 >= len(ref)


def merge(mine: CategoryTree, base: CategoryTree, new: CategoryTree) -> MergeReport:
    rep = MergeReport()
    base_paths = set(base.paths())
    for path in new.paths():  # padres antes que hijos
        theirs = _lists(new, path)
        if not mine.has(path):
            if path in base_paths:
                continue  # la borraste o renombraste: no vuelve
            parent = parent_of(path)
            if parent and not mine.has(parent):
                continue
            mine.add(path, theirs["keywords"], theirs["codes"], new.auto(path))
            rep.added_dirs.append(path)
            continue
        old = _lists(base, path)
        for key in ("keywords", "codes"):
            current = (mine.keywords if key == "keywords" else mine.codes)(path)
            have = {_k(w) for w in current}
            was = {_k(w) for w in old[key]}
            now = {_k(w) for w in theirs[key]}
            dropped = (was - now) & have
            added = [w for w in theirs[key] if _k(w) not in was and _k(w) not in have]
            if dropped or added:
                result = [w for w in current if _k(w) not in dropped] + added
                mine.set_list(path, key, result)
                if key == "keywords":
                    rep.added_keywords += len(added)
                    rep.removed_keywords += len(dropped)
    # sinónimos
    groups = mine.data["synonyms"]
    have = {_k(w) for g in mine.synonyms for w in g}
    was = {_k(w) for g in base.synonyms for w in g}
    for group in new.synonyms:
        fresh = [w for w in group if _k(w) not in have and _k(w) not in was]
        if not fresh:
            continue
        keys = {_k(w) for w in group}
        target = next((g for g in groups if isinstance(g, list) and any(_k(w) in keys for w in g)), None)
        if target is not None:
            target.extend(fresh)
        elif len(fresh) >= 2:
            groups.append(_flow_list(fresh))
        else:
            continue
        have |= {_k(w) for w in fresh}
        rep.added_synonyms += len(fresh)
    return rep
