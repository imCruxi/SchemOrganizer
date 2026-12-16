"""
Perfiles: uno por cada carpeta schematics usada.

data/profiles/<id>/
    profile.json      -> ruta de la carpeta schematics de este perfil
    categories.yaml   -> árbol de categorías (editable a mano)
    knowledge.db      -> lo aprendido, índice de archivos e historial
    backups/          -> archivos sobrescritos (para poder deshacer, 30 días)

Si cambias de carpeta schematics se usa otro perfil; si vuelves a una carpeta
que ya usaste, su perfil se carga tal cual estaba.
"""
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from ..paths import data_dir


def profile_id(schematics: Path) -> str:
    norm = os.path.normcase(os.path.abspath(str(schematics)))
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16]


class Profile:
    def __init__(self, schematics: Path, base: Path | None = None):
        self.root = Path(schematics).resolve()
        self.dir = (base or data_dir() / "profiles") / profile_id(self.root)
        self.categories_file = self.dir / "categories.yaml"
        self.db_file = self.dir / "knowledge.db"
        self.backups_dir = self.dir / "backups"

    @property
    def exists(self) -> bool:
        return (self.dir / "profile.json").exists()

    def create(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(exist_ok=True)
        info = {"schematics_path": str(self.root), "created": datetime.now().isoformat(timespec="seconds")}
        (self.dir / "profile.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
