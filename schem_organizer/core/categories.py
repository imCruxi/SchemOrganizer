"""
categories.yaml: el árbol de categorías (carpetas) con sus palabras clave.

Se usa ruamel.yaml para que, cuando el programa modifica el archivo, se
conserven tus comentarios y el orden en que escribiste las cosas.

Las rutas de categoría se escriben como texto con "/":  "Redstone/Storage/Box Sorter"
"""
import os
import shutil
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import YAMLError

from ..paths import RESOURCES

DEFAULT_FILE = RESOURCES / "default_categories.yaml"
# el árbol recomendado de las versiones anteriores (perfiles creados con ellas)
LEGACY_DEFAULT_FILE = RESOURCES / "legacy_defaults_v1.yaml"

# Caracteres que Windows no permite en nombres de carpeta.
INVALID_CHARS = set('<>:"/\\|?*')


class CategoryFileError(Exception):
    """El archivo categories.yaml no se puede leer (error de formato)."""


class ExternalEditError(Exception):
    """categories.yaml se editó a mano mientras el programa estaba abierto."""


def valid_folder_name(name: str) -> bool:
    name = name.strip()
    return bool(name) and name not in (".", "..") and not (set(name) & INVALID_CHARS) \
        and not name.endswith(".")


def parent_of(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else ""


def name_of(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def is_inside(path: str, ancestor: str) -> bool:
    """¿'path' está dentro de 'ancestor' (o es el mismo)?"""
    return path == ancestor or path.startswith(ancestor + "/")


def _yaml() -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def _flow_list(items) -> CommentedSeq:
    seq = CommentedSeq(items)
    seq.fa.set_flow_style()
    return seq


class CategoryTree:
    def __init__(self, file: Path):
        self.file = Path(file)
        self._mtime = None
        self.data = CommentedMap()

    # ------------------------------------------------------------ cargar/guardar
    @classmethod
    def create_default(cls, file: Path) -> "CategoryTree":
        shutil.copyfile(DEFAULT_FILE, file)
        return cls.load(file)

    @classmethod
    def create_empty(cls, file: Path) -> "CategoryTree":
        text = DEFAULT_FILE.read_text(encoding="utf-8")
        header = text.split("synonyms:")[0]  # se conserva la explicación del formato
        tree = cls.load_text(file, header + "synonyms:\n  - [farm, granja]\n\ncategories: {}\n")
        tree.save()
        return tree

    @classmethod
    def load(cls, file: Path) -> "CategoryTree":
        tree = cls.load_text(file, Path(file).read_text(encoding="utf-8"))
        tree._mtime = os.path.getmtime(file)
        return tree

    @classmethod
    def load_text(cls, file: Path, text: str) -> "CategoryTree":
        tree = cls(file)
        try:
            data = _yaml().load(text)
        except YAMLError as e:
            raise CategoryFileError(str(e)) from e
        if data is None:
            data = CommentedMap()
        if not isinstance(data, dict):
            raise CategoryFileError("El archivo debe contener 'synonyms:' y 'categories:'")
        if data.get("categories") is None:
            data["categories"] = CommentedMap()
        if data.get("synonyms") is None:
            data["synonyms"] = CommentedSeq()
        tree.data = data
        tree._check(data["categories"], "")
        return tree

    def _check(self, level, prefix):
        if not isinstance(level, dict):
            raise CategoryFileError(f"'{prefix or 'categories'}': se esperaba una lista de carpetas")
        for name, node in level.items():
            path = f"{prefix}/{name}" if prefix else str(name)
            if not valid_folder_name(str(name)):
                raise CategoryFileError(f"Nombre de carpeta no válido: '{path}'")
            if node is None:
                continue
            if not isinstance(node, dict):
                raise CategoryFileError(f"'{path}': se esperaba keywords/codes/children")
            for key in node:
                if key not in ("keywords", "codes", "children", "auto"):
                    raise CategoryFileError(f"'{path}': clave desconocida '{key}' "
                                            "(usa keywords, codes, children o auto)")
            if node.get("children") is not None:
                self._check(node["children"], path)

    def save(self):
        """Guarda el archivo. Si lo editaste a mano con el programa abierto,
        NO lo sobrescribe (perderías tus cambios) y lanza ExternalEditError."""
        if self._mtime is not None and self.file.exists() \
                and os.path.getmtime(self.file) != self._mtime:
            raise ExternalEditError(str(self.file))
        tmp = self.file.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            _yaml().dump(self.data, f)
        tmp.replace(self.file)
        self._mtime = os.path.getmtime(self.file)

    # ------------------------------------------------------------ lectura
    @property
    def synonyms(self) -> list[list[str]]:
        return [list(g) for g in self.data.get("synonyms") or [] if isinstance(g, list)]

    def _root(self) -> CommentedMap:
        return self.data["categories"]

    def _level(self, parts: list[str], create=False):
        """Diccionario con las subcarpetas de la carpeta indicada."""
        level = self._root()
        for name in parts:
            if name not in level:
                if not create:
                    raise KeyError("/".join(parts))
                level[name] = None
            node = level[name]
            if node is None:
                if not create:
                    return {}
                node = level[name] = CommentedMap()
            children = node.get("children")
            if children is None:
                if not create:
                    return {}
                children = node["children"] = CommentedMap()
            level = children
        return level

    def _node(self, path: str):
        parts = path.split("/")
        return self._level(parts[:-1])[parts[-1]]

    def paths(self) -> list[str]:
        """Todas las rutas de categoría, en orden (padres antes que hijos)."""
        result = []

        def walk(level, prefix):
            for name, node in level.items():
                p = f"{prefix}/{name}" if prefix else str(name)
                result.append(p)
                if node and node.get("children"):
                    walk(node["children"], p)

        walk(self._root(), "")
        return result

    def has(self, path: str) -> bool:
        try:
            self._node(path)
            return True
        except KeyError:
            return False

    def keywords(self, path: str) -> list[str]:
        node = self._node(path)
        return [str(k) for k in (node or {}).get("keywords") or []]

    def codes(self, path: str) -> list[str]:
        node = self._node(path)
        return [str(c).upper() for c in (node or {}).get("codes") or []]

    def auto(self, path: str) -> bool:
        """False = el programa nunca propone esta carpeta por su cuenta
        (ej: «Sin ordenar»). Se escribe en el YAML como  auto: false"""
        node = self._node(path)
        return (node or {}).get("auto", True) is not False

    def node_data(self, path: str) -> dict:
        """Datos propios de la carpeta (sin hijos), para guardar una copia."""
        data = {"keywords": self.keywords(path), "codes": self.codes(path)}
        if not self.auto(path):
            data["auto"] = False
        return data

    # ------------------------------------------------------------ cambios
    def add(self, path: str, keywords=None, codes=None, auto=True):
        """Añade la carpeta (y las intermedias que falten)."""
        parts = path.split("/")
        level = self._level(parts[:-1], create=True)
        if parts[-1] in level:
            return
        if keywords or codes or not auto:
            node = CommentedMap()
            if keywords:
                node["keywords"] = _flow_list(keywords)
            if codes:
                node["codes"] = _flow_list(codes)
            if not auto:
                node["auto"] = False
            level[parts[-1]] = node
        else:
            level[parts[-1]] = None

    def set_list(self, path: str, key: str, items: list[str]):
        """Cambia las keywords o los codes de una carpeta (conserva el estilo)."""
        parts = path.split("/")
        level = self._level(parts[:-1])
        node = level[parts[-1]]
        if node is None:
            if not items:
                return
            node = level[parts[-1]] = CommentedMap()
        if not items:
            node.pop(key, None)
        elif isinstance(node.get(key), list):
            node[key][:] = list(items)
        else:  # keywords primero, luego codes, luego el resto
            pos = 0 if key == "keywords" else int("keywords" in node)
            node.insert(pos, key, _flow_list(list(items)))

    def remove(self, path: str):
        """Quita la carpeta y todas sus subcarpetas del árbol."""
        parts = path.split("/")
        level = self._level(parts[:-1])
        del level[parts[-1]]
        self._clean_empty(parts[:-1])

    def rename(self, old: str, new: str):
        """Renombra o mueve una carpeta (con todo su contenido)."""
        old_parts, new_parts = old.split("/"), new.split("/")
        src = self._level(old_parts[:-1])
        node = src[old_parts[-1]]
        if old_parts[:-1] == new_parts[:-1]:  # mismo padre: se conserva la posición
            pos = list(src.keys()).index(old_parts[-1])
            del src[old_parts[-1]]
            src.insert(pos, new_parts[-1], node)
        else:
            del src[old_parts[-1]]
            self._clean_empty(old_parts[:-1])
            self._level(new_parts[:-1], create=True)[new_parts[-1]] = node

    def _clean_empty(self, parts):
        """Si una carpeta se quedó sin hijos, quita el 'children:' vacío."""
        if not parts:
            return
        node = self._node("/".join(parts))
        if node is not None and node.get("children") is not None and len(node["children"]) == 0:
            del node["children"]
