"""
settings.json: preferencias generales del programa.

Se guarda en data/settings.json (junto al ejecutable).
"""
import json
from pathlib import Path

from ..paths import data_dir

DEFAULTS = {
    "language": None,          # "es", "en"... (None = preguntar la primera vez)
    "threshold": 0.75,         # confianza mínima (0.5 - 1.0) para mover sin preguntar
    "schematics_path": None,   # carpeta schematics activa
    "sort_threshold": 0.30,    # confianza mínima de «Ordenar existentes»
}


class Settings:
    def __init__(self, path: Path | None = None):
        self.path = path or (data_dir() / "settings.json")
        self.values = dict(DEFAULTS)
        if self.path.exists():
            try:
                self.values.update(json.loads(self.path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass  # archivo dañado: se usan los valores por defecto

    def __getitem__(self, key):
        return self.values.get(key, DEFAULTS.get(key))

    def __setitem__(self, key, value):
        self.values[key] = value
        self.save()

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.values, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)  # escritura atómica: nunca queda un archivo a medias
