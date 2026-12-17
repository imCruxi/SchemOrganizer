"""
Organizer: el "cerebro" del programa. Une todas las piezas de core/.

La interfaz gráfica solo muestra preguntas y llama a estos métodos, así que
toda la lógica se puede leer (y probar) aquí sin pensar en ventanas.

Secuencia al iniciar (la ejecuta ui/startup.py):
  1. abrir (o crear) el perfil de la carpeta schematics
  2. borrar historial de más de 30 días
  3. sincronizar carpetas: folder_changes() -> preguntar -> apply_folder_changes()
  4. archivos: la primera vez solo se indexan (baseline, sin aprender);
     después: file_changes() -> preguntar -> apply_file_decision()
"""
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import defaults, learning
from .categories import (DEFAULT_FILE, LEGACY_DEFAULT_FILE, CategoryTree, is_inside, name_of,
                         parent_of, valid_folder_name)
from .classifier import Classifier, Result
from .file_ops import (Resolver, is_inside_dir, place_file, rel, remove_empty_dirs,
                       sha1_file, is_junk, is_schematic)
from .knowledge import FileRec, Knowledge
from .profiles import Profile
from .scanner import (FileChange, FolderChange, case_mismatches, detect_file_changes,
                      detect_folder_changes, list_disk)

HISTORY_DAYS = 30


@dataclass
class ImportResult:
    name: str          # nombre del archivo
    src: str           # de dónde vino
    dst: str           # ruta relativa dentro de schematics
    mode: str          # "copy", "move" o "none" (ya estaba en su sitio)
    history_id: int


class Organizer:
    def __init__(self, profile: Profile, tree: CategoryTree, kb: Knowledge):
        self.profile = profile
        self.root = profile.root
        self.tree = tree
        self.kb = kb
        self.classifier = Classifier(tree, kb)

    # ================================================================ perfiles
    @classmethod
    def open(cls, root: Path, profiles_dir: Path | None = None) -> "Organizer | None":
        """Abre el perfil de esa carpeta. None si es la primera vez."""
        profile = Profile(root, profiles_dir)
        if not profile.exists:
            return None
        if not profile.categories_file.exists():
            CategoryTree.create_empty(profile.categories_file)
        tree = CategoryTree.load(profile.categories_file)  # puede lanzar CategoryFileError
        return cls(profile, tree, Knowledge(profile.db_file))

    @classmethod
    def create(cls, root: Path, default_tree: bool, profiles_dir: Path | None = None) -> "Organizer":
        """Primera vez con esta carpeta: crea el perfil."""
        profile = Profile(root, profiles_dir)
        profile.create()
        if default_tree:
            tree = CategoryTree.create_default(profile.categories_file)
        else:
            tree = CategoryTree.create_empty(profile.categories_file)
        org = cls(profile, tree, Knowledge(profile.db_file))
        for p in tree.paths():
            (org.root / p).mkdir(parents=True, exist_ok=True)
        org._save_snapshot()
        if default_tree:  # para poder pasarle después lo nuevo del árbol recomendado
            shutil.copyfile(DEFAULT_FILE, profile.dir / defaults.BASE_NAME)
        else:
            org.kb.set_meta("defaults", "off")
        return org

    def update_defaults(self) -> "defaults.MergeReport | None":
        """Si el árbol recomendado del programa cambió desde la última vez,
        pasa lo nuevo a tu categories.yaml (ver core/defaults.py)."""
        if self.kb.get_meta("defaults") == "off":
            return None
        base_file = self.profile.dir / defaults.BASE_NAME
        current = DEFAULT_FILE.read_text(encoding="utf-8")
        if base_file.exists():
            base_text = base_file.read_text(encoding="utf-8")
            if base_text == current:
                return None
        else:  # perfil de una versión anterior, que no guardaba la copia
            base_text = LEGACY_DEFAULT_FILE.read_text(encoding="utf-8")
        base = CategoryTree.load_text(base_file, base_text)
        if not base_file.exists() and not defaults.is_based_on(self.tree, base):
            self.kb.set_meta("defaults", "off")  # tu árbol no salió del recomendado
            return None
        new = CategoryTree.load_text(DEFAULT_FILE, current)
        report = defaults.merge(self.tree, base, new)
        if report:
            self._commit_tree()
            for p in report.added_dirs:
                (self.root / p).mkdir(parents=True, exist_ok=True)
            self.kb.add_history("defaults", report.as_dict())
        base_file.write_text(current, encoding="utf-8")
        return report

    def close(self):
        self.kb.close()

    def _save_snapshot(self):
        self.kb.set_snapshot({p: self.tree.node_data(p) for p in self.tree.paths()})

    def _commit_tree(self):
        """Guarda categories.yaml + copia del árbol y recarga el clasificador."""
        self.tree.save()
        self._save_snapshot()
        self.classifier = Classifier(self.tree, self.kb)

    @property
    def normalizer(self):
        return self.classifier.norm

    # ================================================================ historial viejo
    def purge_history(self):
        for entry in self.kb.pop_old_history(HISTORY_DAYS):
            backup = entry.payload.get("backup")
            if backup and Path(backup).exists():
                Path(backup).unlink()

    # ================================================================ carpetas
    def fix_case(self):
        """Windows/Mac: si el YAML y el disco solo difieren en mayúsculas,
        se usa lo que hay en el disco (es la misma carpeta)."""
        dirs, _ = list_disk(self.root)
        changed = False
        while True:
            fixes = case_mismatches(self.tree.paths(), dirs)
            if not fixes:
                break
            yaml_path, disk_path = min(fixes, key=lambda f: f[0].count("/"))
            new = (parent_of(yaml_path) + "/" if "/" in yaml_path else "") + name_of(disk_path)
            self.tree.rename(yaml_path, new)
            changed = True
        if changed:
            self._commit_tree()

    # ---------------------------------------------------------- carpetas "ajenas"
    # Carpetas que ya existían (o quedaron) tras ordenar y que no son categorías.
    # No se pregunta por ellas como "carpeta nueva": el usuario ya las vio al
    # ordenar (o eligió no ordenar todavía).
    def foreign_dirs(self) -> set[str]:
        raw = self.kb.get_meta("foreign_dirs")
        return set(json.loads(raw)) if raw else set()

    def add_foreign_dirs(self, dirs):
        cats = self.tree.paths()
        keep = set()
        for d in self.foreign_dirs() | {d for d in dirs if d}:
            if (self.root / d).is_dir() and not any(is_inside(c, d) for c in cats):
                keep.add(d)
        self.kb.set_meta("foreign_dirs", json.dumps(sorted(keep)))

    def _folder_changes(self, dirs) -> list[FolderChange]:
        foreign = self.foreign_dirs()
        changes = detect_folder_changes(self.tree.paths(), dirs, self.kb.get_snapshot().keys())
        return [c for c in changes
                if not (c.kind == "disk_added" and any(is_inside(c.path, f) for f in foreign))]

    def unsorted_path(self) -> str:
        """La carpeta «Sin ordenar» (la que tiene auto: false), o "" si no hay."""
        return next((p for p in self.tree.paths() if not self.tree.auto(p)), "")

    def loose_count(self) -> int:
        """Schems que no están dentro de una categoría (o están en «Sin ordenar»)."""
        _dirs, files = list_disk(self.root)
        cats, unsorted = set(self.tree.paths()), self.unsorted_path()
        return sum(1 for r in files if parent_of(r) not in cats or parent_of(r) == unsorted)

    def pending_count(self) -> int:
        """Cuántos cambios hechos fuera del programa hay sin revisar.
        Versión rápida (no calcula huellas): para la barra de estado."""
        if self.needs_baseline():
            return 0
        dirs, files = list_disk(self.root)
        known = self.kb.all_files()
        return len(self._folder_changes(dirs)) + sum(1 for r in files if r not in known)

    def folder_changes(self) -> list[FolderChange]:
        dirs, _ = list_disk(self.root)
        return self._folder_changes(dirs)

    def apply_folder_changes(self, decisions: list[tuple[FolderChange, str]], resolver: Resolver):
        """decisions: [(cambio, "accept" | "reject" | "later" | "rename:<ruta>")].

        "rename:<ruta>" sirve cuando el programa no pudo adivinar un renombrado:
        tú indicas que la carpeta borrada es la misma que <ruta> (la nueva)."""
        snapshot = self.kb.get_snapshot()
        consumed = set()
        for change, decision in decisions:
            if decision.startswith("rename:"):
                target = decision[len("rename:"):]
                kind = "disk_renamed" if change.kind == "disk_deleted" else "yaml_renamed"
                self._apply_folder_change(FolderChange(kind, change.path, target), True,
                                          resolver, snapshot)
                consumed.add(target)
        for change, decision in decisions:
            if decision.startswith("rename:") or decision == "later":
                continue
            if change.kind in ("disk_added", "yaml_added") and change.path in consumed:
                continue
            self._apply_folder_change(change, decision == "accept", resolver, snapshot)
        self._commit_tree()

    def _rename_disk(self, old: str, new: str):
        dst = self.root / new
        dst.parent.mkdir(parents=True, exist_ok=True)
        (self.root / old).rename(dst)

    def _renamed_everywhere(self, old: str, new: str):
        self.kb.rename_category(old, new)
        self.kb.rename_folder_in_index(old, new)

    def _apply_folder_change(self, ch: FolderChange, accept: bool, resolver: Resolver, snapshot):
        k = ch.kind
        if k in ("disk_renamed", "disk_moved"):
            if accept:                       # el YAML se adapta al disco
                self.tree.rename(ch.path, ch.new_path)
                self._renamed_everywhere(ch.path, ch.new_path)
            else:                            # se deshace el cambio del disco
                self._rename_disk(ch.new_path, ch.path)

        elif k in ("yaml_renamed", "yaml_moved"):
            if accept:                       # el disco se adapta al YAML
                self._rename_disk(ch.path, ch.new_path)
                self._renamed_everywhere(ch.path, ch.new_path)
            else:                            # se deshace el cambio del YAML
                self.tree.rename(ch.new_path, ch.path)

        elif k == "disk_deleted":
            if accept:
                self.tree.remove(ch.path)
                self.kb.merge_category_into_parent(ch.path, parent_of(ch.path))
            else:                            # se vuelve a crear la carpeta
                for p in self.tree.paths():
                    if is_inside(p, ch.path):
                        (self.root / p).mkdir(parents=True, exist_ok=True)

        elif k == "disk_added":
            if accept:
                dirs, _ = list_disk(self.root)
                for d in dirs:
                    if is_inside(d, ch.path):
                        self.tree.add(d)

        elif k == "yaml_deleted":
            if accept:
                self._dissolve_folder(ch.path, resolver)
                self.kb.merge_category_into_parent(ch.path, parent_of(ch.path))
            else:                            # se vuelve a poner en el YAML
                dirs, _ = list_disk(self.root)
                for d in dirs:
                    if is_inside(d, ch.path):
                        data = snapshot.get(d, {})
                        self.tree.add(d, data.get("keywords"), data.get("codes"))

        elif k == "yaml_added":
            if accept:
                for p in self.tree.paths():
                    if is_inside(p, ch.path):
                        (self.root / p).mkdir(parents=True, exist_ok=True)
            else:
                self.tree.remove(ch.path)

    def _dissolve_folder(self, path: str, resolver: Resolver):
        """Categoría borrada: TODO su contenido pasa a la carpeta padre.
        Nunca se borra ningún archivo."""
        folder = self.root / path
        parent = folder.parent
        for f in sorted(p for p in folder.rglob("*") if p.is_file()):
            if is_junk(f.name):
                continue  # se borra junto con la carpeta
            old_rel = rel(f, self.root)
            placed = place_file(f, parent, "move", resolver, self.profile.backups_dir)
            if placed and is_schematic(f):
                self.kb.delete_file(old_rel)
                self._index(placed.dst)
        remove_empty_dirs(folder)

    def create_category(self, path: str):
        """Crea una carpeta nueva (desde el programa)."""
        for part in path.split("/"):
            if not valid_folder_name(part):
                raise ValueError(part)
        self.tree.add(path)
        (self.root / path).mkdir(parents=True, exist_ok=True)
        self._commit_tree()

    # ================================================================ archivos
    def _index(self, path: Path) -> FileRec:
        st = path.stat()
        rec = FileRec(rel(path, self.root), st.st_size, st.st_mtime_ns, sha1_file(path))
        self.kb.upsert_file(rec)
        return rec

    def needs_baseline(self) -> bool:
        return self.kb.get_meta("baseline_done") != "1"

    def baseline_index(self, progress=None):
        """Primera vez: se registran las schems que ya existen SIN aprender
        de ellas (pueden estar desordenadas)."""
        _dirs, files = list_disk(self.root)
        for i, rp in enumerate(files):
            if progress:
                progress(i, len(files))
            self._index(self.root / rp)
        self.kb.set_meta("baseline_done", "1")

    def file_changes(self, progress=None) -> list[FileChange]:
        changes, deleted = detect_file_changes(self.root, self.kb, progress)
        for rp in deleted:  # borrada: se olvida del índice, pero NO lo aprendido
            self.kb.delete_file(rp)
        return changes

    def category_of(self, rel_path: str) -> str:
        folder = parent_of(rel_path)
        return folder if folder and self.tree.has(folder) else ""

    def apply_file_decision(self, change: FileChange, decision: str, resolver: Resolver):
        """decision: "accept" (ubicación correcta), "revert" (volver a su sitio),
        "classify" / "later" (no se hace nada aquí)."""
        if decision == "accept":
            if change.kind == "moved":
                self.kb.delete_file(change.old_rel)
            self.kb.upsert_file(change.rec)
            category = self.category_of(change.rel_path)
            added = learning.learn(self.kb, self.normalizer, name_of(change.rel_path), "", category)
            self.kb.add_history("confirm", {"name": name_of(change.rel_path),
                                            "dst": change.rel_path, "learned": added})
        elif decision == "revert" and change.kind == "moved":
            src = self.root / change.rel_path
            old = self.root / change.old_rel
            placed = place_file(src, old.parent, "move", resolver, self.profile.backups_dir,
                                name=old.name)
            if placed:
                self._index(placed.dst)

    # ================================================================ importar
    def classify(self, filename: str, description: str, chosen: str | None) -> Result:
        return self.classifier.classify(filename, description, chosen)

    def import_file(self, src: Path, category: str, description: str,
                    resolver: Resolver, confidence: float | None = None) -> ImportResult | None:
        """Pone la schem en su carpeta. Si viene de fuera de schematics se
        COPIA; si ya estaba dentro, se MUEVE. Luego aprende.
        confidence: la del clasificador si se colocó sola; None si la eligió el usuario."""
        src = Path(src)
        inside = is_inside_dir(src, self.root)
        src_rel = rel(src, self.root) if inside else ""
        mode = "move" if inside else "copy"
        placed = place_file(src, self.root / category, mode, resolver, self.profile.backups_dir)
        if placed is None:
            return None
        dst_rel = rel(placed.dst, self.root)
        if inside and src_rel == dst_rel:
            mode = "none"
        elif inside:
            self.kb.delete_file(src_rel)
        rec = self._index(placed.dst)
        added = learning.learn(self.kb, self.normalizer, src.name, description, category)
        hid = self.kb.add_history("import", {
            "name": placed.dst.name, "action": mode, "src": src_rel or str(src),
            "dst": dst_rel, "sha1": rec.sha1, "backup": placed.backup, "learned": added,
            "confidence": confidence,
        })
        return ImportResult(placed.dst.name, str(src), dst_rel, mode, hid)

    # ================================================================ deshacer
    def undo(self, entry_id: int) -> tuple[bool, str]:
        """Deshace una operación. Devuelve (ok, clave_de_mensaje)."""
        e = self.kb.get_history(entry_id)
        if e is None or e.undone:
            return False, "undo.err_done"
        if e.kind == "sort":
            from . import sorting
            return sorting.undo(self, e)
        if e.kind == "cleanup":
            return False, "undo.err_cleanup"  # se deshace junto con su ordenación
        if e.kind == "defaults":
            return False, "undo.err_done"  # es solo un aviso
        p = e.payload
        if e.kind == "import" and p["action"] in ("copy", "move"):
            dst = self.root / p["dst"]
            if not dst.exists() or sha1_file(dst) != p["sha1"]:
                return False, "undo.err_changed"     # se movió o modificó después
            if p["action"] == "move":
                src = self.root / p["src"]
                if src.exists():
                    return False, "undo.err_occupied"
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(src))
                self._index(src)
            else:
                dst.unlink()
            self.kb.delete_file(p["dst"])
            backup = p.get("backup")
            if backup and Path(backup).exists():     # se recupera el archivo sobrescrito
                shutil.move(backup, str(dst))
                self._index(dst)
        learning.unlearn(self.kb, p.get("learned", []))
        self.kb.mark_undone(entry_id)
        return True, "undo.ok"
