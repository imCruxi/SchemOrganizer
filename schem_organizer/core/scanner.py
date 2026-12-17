"""
Escáner: compara la carpeta schematics real con lo que el programa recuerda.

Detecta dos tipos de cambios:

1) CARPETAS (categorías). Se comparan tres cosas:
     - el YAML (categories.yaml, lo que tú escribes)
     - el disco (las carpetas reales)
     - la copia del árbol guardada la última vez (snapshot)
   Con la copia se sabe DÓNDE hiciste el cambio:
     en YAML y en copia, pero no en disco  -> la borraste/renombraste en el disco
     en disco y en copia, pero no en YAML  -> la borraste/renombraste en el YAML
     solo en el disco                      -> carpeta nueva creada en el explorador
     solo en el YAML                       -> carpeta nueva escrita en el YAML
   Si en el mismo lugar desaparece una carpeta y aparece otra, se pregunta si
   fue un renombrado. Si aparece con el mismo nombre en otro lugar, si se movió.

2) ARCHIVOS (schems). Usando el índice de knowledge.db:
     archivo en una ruta desconocida, con huella conocida -> se movió
     archivo en una ruta desconocida, con huella nueva    -> archivo nuevo
     archivo del índice que ya no existe                   -> se borró
"""
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from .categories import name_of, parent_of
from .file_ops import is_schematic, sha1_file
from .knowledge import FileRec, Knowledge

# En Windows y Mac "Farms" y "farms" son la misma carpeta.
FOLD_CASE = os.name == "nt" or sys.platform == "darwin"


def key(path: str) -> str:
    return path.casefold() if FOLD_CASE else path


# ======================================================================= disco
# Carpetas que el programa NO toca (ni las ordena ni las vigila):
#  - schematics/sync: ahí Syncmatica guarda las schems compartidas del servidor;
#    si se mueven, el mod las vuelve a descargar (y quedan repetidas).
#  - schematics/reden-downloads: las descargas del mod Reden.
MOD_FOLDERS = {"sync", "reden-downloads"}
#  - las partidas guardadas (las trae, por ejemplo, Reden con sus descargas)
WORLD_MARKERS = {"level.dat", "level.dat_old"}


def ignored_dir(rel_path: str) -> bool:
    """¿Está esta carpeta (ruta relativa) fuera del alcance del programa?"""
    first = rel_path.split("/", 1)[0]
    return first.casefold() in MOD_FOLDERS or any(p.startswith(".") for p in rel_path.split("/"))


def list_disk(root: Path) -> tuple[list[str], dict[str, os.stat_result]]:
    """Todas las carpetas y todas las schems dentro de schematics (menos las
    carpetas de mods, las ocultas y las partidas guardadas)."""
    dirs, files = [], {}
    root = Path(root)
    for dirpath, dirnames, filenames in os.walk(root):
        base = Path(dirpath)
        here = base.relative_to(root).as_posix() if base != root else ""
        if here and WORLD_MARKERS & {f.casefold() for f in filenames}:
            dirs.remove(here)  # es una partida guardada: ni ella ni lo de dentro
            dirnames.clear()
            continue
        dirnames[:] = sorted(d for d in dirnames
                             if not ignored_dir(f"{here}/{d}" if here else d))
        for d in dirnames:
            dirs.append((base / d).relative_to(root).as_posix())
        for f in filenames:
            if is_schematic(f):
                p = base / f
                try:
                    files[p.relative_to(root).as_posix()] = p.stat()
                except OSError:
                    pass
    return dirs, files


# ======================================================================= carpetas
@dataclass
class FolderChange:
    kind: str            # ver KINDS
    path: str            # ruta afectada (la anterior en renombrados/movidos)
    new_path: str = ""   # ruta nueva en renombrados/movidos


KINDS = ("disk_renamed", "disk_moved", "disk_deleted", "disk_added",
         "yaml_renamed", "yaml_moved", "yaml_deleted", "yaml_added")


def case_mismatches(yaml_paths, disk_dirs) -> list[tuple[str, str]]:
    """Carpetas que solo difieren en mayúsculas (Windows/Mac): (yaml, disco)."""
    disk = {key(p): p for p in disk_dirs}
    return [(p, disk[key(p)]) for p in yaml_paths
            if key(p) in disk and name_of(disk[key(p)]) != name_of(p)]


def detect_folder_changes(yaml_paths, disk_dirs, snapshot_paths) -> list[FolderChange]:
    Y = {key(p): p for p in yaml_paths if not ignored_dir(p)}
    D = {key(p): p for p in disk_dirs}
    S = {key(p) for p in snapshot_paths}
    yaml_only = set(Y) - set(D)
    disk_only = set(D) - set(Y)

    def top(keys):  # solo la carpeta de más arriba; sus hijas van con ella
        return {k for k in keys if not any(k.startswith(o + "/") for o in keys if o != k)}

    yaml_top, disk_top = top(yaml_only), top(disk_only)
    lost_on_disk = sorted(k for k in yaml_top if k in S)
    new_in_yaml = sorted(k for k in yaml_top if k not in S)
    lost_in_yaml = sorted(k for k in disk_top if k in S)
    new_on_disk = sorted(k for k in disk_top if k not in S)

    changes: list[FolderChange] = []

    def children(index, k):  # nombres de sus subcarpetas (relativos)
        return frozenset(x[len(k):] for x in index if x.startswith(k + "/"))

    def pair(lost, new, renamed_kind, moved_kind, lost_index, new_index):
        """Empareja desaparecidas con aparecidas, solo si no hay dudas:
        o es la única opción, o es la única con las mismas subcarpetas."""
        for how, kind in ((parent_of, renamed_kind), (name_of, moved_kind)):
            for k in list(lost):
                matches = [n for n in new if how(n) == how(k)]
                rivals = [o for o in lost if how(o) == how(k)]
                if len(matches) != 1 or len(rivals) != 1:
                    mine = children(lost_index, k)
                    matches = [n for n in matches if mine and children(new_index, n) == mine]
                    if len(matches) != 1 or any(
                            children(lost_index, o) == mine for o in rivals if o != k):
                        continue
                n = matches[0]
                changes.append(FolderChange(kind, lost_index[k], new_index[n]))
                lost.remove(k)
                new.remove(n)

    pair(lost_on_disk, new_on_disk, "disk_renamed", "disk_moved", Y, D)
    pair(lost_in_yaml, new_in_yaml, "yaml_renamed", "yaml_moved", D, Y)
    changes += [FolderChange("disk_deleted", Y[k]) for k in lost_on_disk]
    changes += [FolderChange("disk_added", D[k]) for k in new_on_disk]
    changes += [FolderChange("yaml_deleted", D[k]) for k in lost_in_yaml]
    changes += [FolderChange("yaml_added", Y[k]) for k in new_in_yaml]
    return changes


# ======================================================================= archivos
@dataclass
class FileChange:
    kind: str            # "new" o "moved"
    rel_path: str        # dónde está ahora
    rec: FileRec         # datos para guardar en el índice si se confirma
    old_rel: str = ""    # dónde estaba (solo "moved")


def detect_file_changes(root: Path, kb: Knowledge, progress=None):
    """Devuelve (cambios, rutas_borradas). Los archivos que siguen en su sitio
    se actualizan en el índice sin preguntar."""
    root = Path(root)
    _dirs, disk = list_disk(root)
    known = kb.all_files()

    def record(rel_path, st, sha=None):
        return FileRec(rel_path, st.st_size, st.st_mtime_ns, sha or sha1_file(root / rel_path))

    # archivos que siguen en el mismo lugar
    for i, (rp, st) in enumerate(disk.items()):
        if progress:
            progress(i, len(disk))
        rec = known.get(rp)
        if rec and (rec.size != st.st_size or rec.mtime_ns != st.st_mtime_ns):
            kb.upsert_file(record(rp, st))  # cambió su contenido (ej: lo volviste a guardar)

    missing = {rp: rec for rp, rec in known.items() if rp not in disk}
    missing_by_sha: dict[str, list[str]] = {}
    for rp, rec in missing.items():
        missing_by_sha.setdefault(rec.sha1, []).append(rp)

    changes = []
    for rp in sorted(set(disk) - set(known)):
        rec = record(rp, disk[rp])
        olds = missing_by_sha.get(rec.sha1)
        if olds:
            old = olds.pop(0)
            missing.pop(old)
            changes.append(FileChange("moved", rp, rec, old))
        else:
            changes.append(FileChange("new", rp, rec))
    return changes, sorted(missing)
