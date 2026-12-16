"""
Análisis de texto: convierte nombres de archivo y descripciones en "tokens"
(palabras normalizadas) para poder compararlos con las palabras clave.

IMPORTANTE: esto solo trabaja con copias del texto en memoria.
El nombre real del archivo NUNCA se modifica.

Reglas:
  - minúsculas y sin tildes:     "Máquina"  -> "maquina"
  - se separan palabras pegadas:  "IronFarm_v2" -> "iron", "farm", "v2"
  - plurales simples:             "doors" coincide con "door", "boxes" con "box"
  - sinónimos (categories.yaml):  "puerta" coincide con "door"
"""
import re
import unicodedata

# Palabras que no aportan significado (no se usan para aprender ni para
# sugerir carpetas nuevas). Puedes añadir más.
STOPWORDS = {
    # español
    "de", "del", "la", "el", "los", "las", "un", "una", "unos", "unas", "para",
    "con", "sin", "que", "y", "o", "en", "por", "mi", "mis", "su", "sus", "es",
    "muy", "mas", "al", "lo", "se", "este", "esta", "esto", "como", "tipo",
    # inglés
    "the", "a", "an", "of", "for", "with", "without", "and", "or", "in", "on",
    "by", "my", "is", "to", "very", "this", "that", "type", "from",
    # comunes en nombres de schems
    "v", "ver", "version", "new", "nuevo", "nueva", "final", "copy", "copia",
}

_CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])")
_WORD = re.compile(r"[a-z0-9]+")
_CODE = re.compile(r"^([a-z]{1,4})(\d{2,4})$")  # BS002, MF004, CKL001...


def fold(text: str) -> str:
    """Minúsculas y sin tildes."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.lower()


def words(text: str) -> list[str]:
    """Palabras normalizadas de un texto (o de un nombre de archivo)."""
    return _WORD.findall(fold(_CAMEL.sub(" ", text)))


def original_words(text: str) -> list[tuple[str, str]]:
    """Pares (palabra_normalizada, palabra_original) para sugerir nombres."""
    pairs = []
    for raw in re.findall(r"[^\W_]+", _CAMEL.sub(" ", text)):
        w = words(raw)
        if len(w) == 1:
            pairs.append((w[0], raw))
    return pairs


def variants(word: str) -> frozenset[str]:
    """Formas equivalentes por plural: 'boxes' -> {boxes, boxe, box}."""
    out = {word}
    if word.endswith("s") and len(word) > 3:
        out.add(word[:-1])
    if word.endswith("es") and len(word) > 4:
        out.add(word[:-2])
    return frozenset(out)


def catalog_code(word: str) -> str | None:
    """'bs002' -> 'BS' (prefijo de código de catálogo), si lo parece."""
    m = _CODE.match(word)
    return m.group(1).upper() if m else None


def is_meaningful(word: str) -> bool:
    return len(word) >= 3 and not word.isdigit() and word not in STOPWORDS


class Normalizer:
    """Convierte palabras en tokens comparables, aplicando sinónimos."""

    def __init__(self, synonym_groups: list[list[str]]):
        self.synonyms: dict[str, str] = {}
        for group in synonym_groups or []:
            group_words = [fold(str(w)).strip() for w in group if str(w).strip()]
            group_words = [w for w in group_words if " " not in w]  # solo palabras sueltas
            if not group_words:
                continue
            canonical = group_words[0]
            for w in group_words:
                self.synonyms.setdefault(w, canonical)

    def token(self, word: str) -> frozenset[str]:
        """Conjunto de claves de una palabra. Dos palabras coinciden si
        sus conjuntos tienen algo en común."""
        forms = variants(word)
        for f in sorted(forms, key=len, reverse=True):
            if f in self.synonyms:
                return frozenset({"=" + self.synonyms[f]})
        return forms

    def tokens(self, text: str) -> list[frozenset[str]]:
        return [self.token(w) for w in words(text)]


def contains_all(tokens: list[frozenset[str]], phrase: list[frozenset[str]]) -> bool:
    """¿Están todas las palabras de la frase en 'tokens', en cualquier orden?
    Así "granja de hierro" encaja con "iron farm"."""
    return bool(phrase) and all(any(t & p for t in tokens) for p in phrase)


def contains_phrase(tokens: list[frozenset[str]], phrase: list[frozenset[str]]) -> bool:
    """¿Aparece la frase (lista de tokens) seguida dentro de 'tokens'?"""
    n = len(phrase)
    if n == 0 or n > len(tokens):
        return False
    for i in range(len(tokens) - n + 1):
        if all(tokens[i + j] & phrase[j] for j in range(n)):
            return True
    return False
