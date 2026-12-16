"""
Traducciones de la interfaz.

Los textos están en resources/lang/<idioma>.json. Si existe
data/lang/<idioma>.json, sus textos reemplazan a los incluidos
(así cualquiera puede corregir o añadir un idioma sin tocar el código).
"""
import json
from pathlib import Path

from ..paths import RESOURCES, data_dir

FALLBACK = "en"
_strings: dict = {}
_fallback: dict = {}


def _read(lang: str) -> dict:
    result = {}
    for folder in (RESOURCES / "lang", data_dir() / "lang"):
        f = folder / f"{lang}.json"
        if f.exists():
            result.update(json.loads(f.read_text(encoding="utf-8")))
    return result


def available() -> dict:
    """{codigo: nombre visible} de todos los idiomas encontrados."""
    langs = {}
    for folder in (RESOURCES / "lang", data_dir() / "lang"):
        if folder.exists():
            for f in sorted(folder.glob("*.json")):
                langs[f.stem] = _read(f.stem).get("_name", f.stem)
    return langs


def load(lang: str) -> None:
    global _strings, _fallback
    _fallback = _read(FALLBACK)
    _strings = _read(lang)


def tr(key: str, **kwargs) -> str:
    """Devuelve el texto traducido. Ej: tr("summary.copied", n=3)."""
    text = _strings.get(key) or _fallback.get(key) or key
    return text.format(**kwargs) if kwargs else text
