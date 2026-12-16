"""
Rutas del programa.

El programa es PORTABLE: todo lo que guarda va a la carpeta "data" que está
junto al ejecutable (o junto a run.py si se ejecuta desde el código fuente).
Nunca se usa AppData ni carpetas del sistema.
"""
import sys
from pathlib import Path


def app_dir() -> Path:
    """Carpeta donde vive el programa."""
    if getattr(sys, "frozen", False):  # ejecutable creado con PyInstaller
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Carpeta 'data' (ajustes, perfiles, traducciones extra)."""
    d = app_dir() / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


# Archivos incluidos con el programa (categorías por defecto, idiomas).
RESOURCES = Path(__file__).resolve().parent / "resources"
