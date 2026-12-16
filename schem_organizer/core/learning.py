"""
Aprendizaje: cada vez que confirmas dónde va una schem, el programa recuerda
que las palabras de su nombre y de tu descripción apuntan a esa carpeta.

Cada aprendizaje devuelve la lista exacta de lo que sumó, para que "deshacer"
pueda restarlo después (olvidar lo aprendido de esa operación).
"""
from . import text as T
from .knowledge import Knowledge

STEP = 1.0  # cuánto suma cada confirmación


def _keys(norm: T.Normalizer, text: str) -> set[str]:
    keys = set()
    for w in T.words(text):
        if T.is_meaningful(w) or T.catalog_code(w):
            keys |= norm.token(w)
    return keys


def learn(kb: Knowledge, norm: T.Normalizer, filename: str, description: str,
          category: str) -> list[list]:
    """Aprende que (nombre + descripción) -> categoría. Devuelve lo sumado."""
    if not category:
        return []  # la raíz de schematics no es una categoría
    stem = filename.rsplit(".", 1)[0]
    added = []
    for source, keys in (("name", _keys(norm, stem)), ("text", _keys(norm, description))):
        for key in sorted(keys):
            kb.add_weight(key, category, source, STEP)
            added.append([key, category, source, STEP])
    return added


def unlearn(kb: Knowledge, added: list[list]):
    """Resta exactamente lo que se sumó en un aprendizaje anterior."""
    for key, category, source, delta in added:
        kb.add_weight(key, category, source, -delta)
