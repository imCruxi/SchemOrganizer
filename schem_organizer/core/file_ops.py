"""
Operaciones con archivos: copiar, mover, resolver conflictos de nombre.

Reglas del programa:
  - Los archivos NUNCA se renombran por su cuenta. Solo si tú escribes un
    nombre nuevo cuando hay un conflicto.
  - Antes de sobrescribir, el archivo viejo se guarda en backups/ para
    poder deshacer.
  - El contenido de las schems nunca se interpreta: solo se calcula su huella
    (sha1) para reconocer el mismo archivo si cambia de lugar.
"""
import hashlib
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

# Todo lo que abre Litematica: .litematic, .schem (Sponge/WorldEdit),
# .schematic (MCEdit/Schematica) y .nbt (bloque de estructuras).
SCHEM_EXTENSIONS = {".litematic", ".schem", ".schematic", ".nbt"}


def is_schematic(path) -> bool:
    return Path(path).suffix.lower() in SCHEM_EXTENSIONS


def sha1_file(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_inside_dir(path: Path, folder: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(folder).resolve())
        return True
    except ValueError:
        return False


def rel(path: Path, root: Path) -> str:
    """Ruta relativa a schematics, con '/' en todos los sistemas."""
    return Path(path).resolve().relative_to(Path(root).resolve()).as_posix()


@dataclass
class Resolution:
    """Respuesta del usuario cuando el archivo ya existe en el destino."""
    action: str              # "overwrite", "rename" o "skip"
    new_name: str = ""       # solo para "rename"


# Función que pregunta al usuario: recibe la ruta que ya existe.
Resolver = Callable[[Path], Resolution]


@dataclass
class Placed:
    dst: Path
    backup: str | None       # copia del archivo sobrescrito (o None)


def place_file(src: Path, dst_dir: Path, mode: str, resolver: Resolver,
               backups_dir: Path, name: str | None = None) -> Placed | None:
    """Copia (mode='copy') o mueve (mode='move') 'src' a 'dst_dir'.
    Devuelve None si el usuario decidió omitir el archivo."""
    src = Path(src)
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / (name or src.name)
    backup = None
    while dst.exists():
        if dst.resolve() == src.resolve():
            return Placed(dst, None)  # ya está en su sitio
        answer = resolver(dst)
        if answer.action == "skip":
            return None
        if answer.action == "rename":
            dst = dst_dir / answer.new_name
            continue
        # sobrescribir: primero se guarda una copia del archivo viejo
        backups_dir.mkdir(parents=True, exist_ok=True)
        backup_path = backups_dir / f"{uuid.uuid4().hex}_{dst.name}"
        shutil.move(str(dst), str(backup_path))
        backup = str(backup_path)
    if mode == "copy":
        shutil.copy2(str(src), str(dst))
    else:
        shutil.move(str(src), str(dst))
    return Placed(dst, backup)


# Archivos que crea el sistema por su cuenta (Mac, Windows). Una carpeta que
# sólo tiene esto está vacía a efectos prácticos.
JUNK_FILES = {".ds_store", "thumbs.db", "desktop.ini"}


def is_junk(name: str) -> bool:
    return name.casefold() in JUNK_FILES or name.startswith("._")


def remove_dir_if_empty(folder: Path) -> bool:
    """Borra la carpeta si está vacía (o sólo tiene basura del sistema).
    Nunca borra nada más."""
    try:
        entries = list(os.scandir(folder))
        if entries and all(e.is_file() and is_junk(e.name) for e in entries):
            for e in entries:
                os.remove(e.path)
        os.rmdir(folder)
        return True
    except OSError:
        return False  # no está vacía (o ya no existe)


def remove_empty_dirs(folder: Path):
    """Borra carpetas vacías (de abajo hacia arriba). Nunca borra archivos."""
    for dirpath, _dirs, _files in sorted(os.walk(folder), key=lambda t: -len(t[0])):
        remove_dir_if_empty(Path(dirpath))
