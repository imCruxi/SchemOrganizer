"""
Análisis de texto: convierte nombres de archivo y descripciones en "tokens"
(palabras normalizadas) para poder compararlos con las palabras clave.

IMPORTANTE: esto solo trabaja con copias del texto en memoria.
El nombre real del archivo NUNCA se modifica.

Reglas:
  - minúsculas y sin tildes:     "Máquina"  -> "maquina"
  - se separan palabras pegadas:  "IronFarm_v2" -> "iron", "farm", "v2"
                                  "528SmallTrench" -> "528", "small", "trench"
                                  "mobswitch" -> "mob", "switch" (si conoce las dos)
  - plurales simples:             "doors" coincide con "door", "boxes" con "box"
  - sinónimos (categories.yaml):  "puerta" coincide con "door"
                                  (también en chino: "仓库" coincide con "storage")
  - erratas de una letra:         "Furnance" -> "furnace", "Fram" -> "farm"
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
    "fix", "fixed", "temp", "tmp", "wip", "edit", "edited", "updated", "old", "viejo",
    "litematic", "litematica", "schem", "schematic", "nbt", "redenmc", "com", "www",
    "abfielder",  # sitio de descargas ("Castle-from-abfielder")
}

# Palabras corrientes que NO son de ninguna carpeta, pero que el corrector
# tiene que conocer para no "arreglarlas" ni partirlas mal: "layer" no es
# "player", "repeater" no es "re+peater", "downloader" no es un loader.
COMMON_WORDS = {
    "layer", "layers", "steam", "render", "piston", "pistons", "pistonless", "sticky",
    "repeater", "comparator", "observer", "dropper", "dispenser", "hopper", "hoppers",
    "noteblock", "fullblock", "poweredrail", "redstone", "lever", "button", "torch",
    "downloader", "download", "database", "selectable", "workshop", "crossroad",
    "crossroads", "prefill", "prefilled", "technologic", "technological", "tecnologic",
    "tecnologico", "lechero", "monkeyproof", "hopperspeed", "budline", "totemfull",
    "version", "original", "simple", "smaller", "bigger", "faster", "better",
    "example", "examples", "setup", "design", "tutorial", "world", "survival",
    "creative", "server", "season", "spawner", "spawn", "player", "players", "sider",
}

# dónde se separan palabras pegadas: "ironFarm", "XMLFile", "528Small", "farmv2"
_SPLIT = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z]{2})|(?<=[0-9])(?=[A-Za-z])"
                    r"|(?<=[A-Za-z]{3})(?=[vV][0-9])"          # "misv2" -> mis v2
                    r"|(?<=[A-Za-z]{5})(?<![vV])(?=[0-9])")   # "minifarm2" (pero "BS002" queda junto)
_VERSION = re.compile(r"(?<=[a-z]{3})(?=v\d)")
_WORD = re.compile(r"[a-z0-9]+")
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")
_CODE = re.compile(r"^([a-z]{1,4})(\d{2,4})$")  # BS002, MF004, CKL001...


def fold(text: str) -> str:
    """Minúsculas y sin tildes."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.lower()


def words(text: str) -> list[str]:
    """Palabras normalizadas de un texto (o de un nombre de archivo)."""
    return _WORD.findall(_VERSION.sub(" ", fold(_SPLIT.sub(" ", text))))


def has_cjk(text: str) -> bool:
    return bool(_CJK.search(text))


def original_words(text: str) -> list[tuple[str, str]]:
    """Pares (palabra_normalizada, palabra_original) para sugerir nombres."""
    pairs = []
    for raw in re.findall(r"[^\W_]+", _SPLIT.sub(" ", text)):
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
    """Convierte palabras en tokens comparables, aplicando sinónimos.

    Si conoce el vocabulario (las palabras de categories.yaml), además:
      - corrige erratas de una letra:  "furnance" -> "furnace"
      - separa palabras pegadas:       "mobswitch" -> "mob" + "switch"
    """

    def __init__(self, synonym_groups: list[list[str]]):
        self.synonyms: dict[str, str] = {}
        self.cjk: dict[str, str] = {}      # términos en chino/japonés -> palabra canónica
        for group in synonym_groups or []:
            group_words = [fold(str(w)).strip() for w in group if str(w).strip()]
            group_words = [w for w in group_words if " " not in w]  # solo palabras sueltas
            if not group_words:
                continue
            canonical = group_words[0]
            for w in group_words:
                self.synonyms.setdefault(w, canonical)
                if has_cjk(w):
                    self.cjk.setdefault(w, canonical)
        self.vocab: set[str] = set()
        self._inserted: dict[str, str] = {}  # palabra con una letra de menos -> palabra
        self._cache: dict = {}

    def set_vocabulary(self, vocab_words, solo_words=()):
        """Palabras conocidas (de las palabras clave, carpetas y sinónimos).
        `solo_words`: las que son una palabra clave por sí solas; sólo ésas
        se aceptan como pedazo suelto al final ("frankbulk" -> bulk)."""
        self.vocab = {w for w in vocab_words if len(w) >= 3 and w.isalpha()}
        self.vocab |= {w for w in self.synonyms if len(w) >= 3 and w.isalpha()}
        self.solo = {self.synonyms.get(f, f) for w in solo_words for f in variants(w)}
        self.vocab |= COMMON_WORDS
        self._inserted = {}
        for v in self.vocab:
            if len(v) >= 5:
                for i in range(len(v)):
                    self._inserted.setdefault(v[:i] + v[i + 1:], v)
        self._cache = {}

    def _known(self, word: str, min_len: int = 3) -> str | None:
        """La palabra (o una variante suya) si está en el vocabulario."""
        for f in variants(word):
            if f in self.vocab and len(f) >= min_len:
                return f
        return None

    def correct(self, word: str) -> str | None:
        """Errata de una letra (sobra, falta o dos cambiadas de sitio)."""
        if len(word) < 4 or not word.isalpha() or not self.vocab or self._known(word):
            return None
        for i in range(len(word) - 1):  # transposición: "fram" -> "farm"
            t = word[:i] + word[i + 1] + word[i] + word[i + 2:]
            if t != word and self._known(t, 4):  # nunca hacia siglas cortas (ram, mis...)
                return self._known(t, 4)
        if len(word) < 5:
            return None
        for i in range(len(word)):      # sobra una letra: "furnance" -> "furnace"
            k = self._known(word[:i] + word[i + 1:])
            if k and len(k) >= 5:
                return k
        for f in variants(word):        # falta una letra: "trding" -> "trading"
            if f in self._inserted:
                return self._inserted[f]
        return None

    def split(self, word: str) -> list[str]:
        """Palabra pegada -> partes conocidas ("mobswitch" -> [mob, switch]).
        Devuelve [] si no se puede separar con seguridad."""
        if len(word) < 6 or not word.isalpha() or not self.vocab or self._known(word):
            return []

        def parts(w):  # todas las partes conocidas (de 3+ letras)
            if self._known(w):
                return [w]
            for i in range(len(w) - 3, 2, -1):  # prefijo conocido lo más largo posible
                if self._known(w[:i]):
                    rest = parts(w[i:])
                    if rest:
                        return [w[:i]] + rest
            return []

        full = parts(word)
        if len(full) >= 2:
            return full
        # varias partes conocidas al principio y algo más: "ironfarmnico" -> iron, farm
        for i in range(len(word) - 3, 5, -1):
            head = parts(word[:i])
            if len(head) >= 2:
                return head
        # una sola parte conocida, AL FINAL ("frankbulk" -> bulk, "dustmoss" -> moss).
        # Al principio no: suelen ser apodos ("acaciachan" no es "acacia").
        for i in range(1, len(word) - 3):
            known = self._known(word[i:], 4)
            if known:
                # "hrepeater" es "repeater" con una letra delante: no se parte
                if i < 3 or not any(self.synonyms.get(f, f) in self.solo for f in variants(known)):
                    return []
                return [word[i:]]
        return []

    def token(self, word: str) -> frozenset[str]:
        """Conjunto de claves de una palabra. Dos palabras coinciden si
        sus conjuntos tienen algo en común."""
        hit = self._cache.get(word)
        if hit is not None:
            return hit
        forms = set(variants(word))
        fixed = self.correct(word)
        if fixed:
            forms |= variants(fixed)
        out = None
        for f in sorted(forms, key=len, reverse=True):
            if f in self.synonyms:
                out = frozenset({"=" + self.synonyms[f]})
                break
        out = out or frozenset(forms)
        self._cache[word] = out
        return out

    def tokens(self, text: str) -> list[frozenset[str]]:
        out = []
        for w in words(text):
            out.append(self.token(w))
            for part in self.split(w):  # además, sus partes ("mobswitch" -> mob, switch)
                out.append(self.token(part))
        if self.cjk and has_cjk(text):
            folded = fold(text)
            for term, canonical in self.cjk.items():
                if term in folded:
                    out.append(frozenset({"=" + canonical}))
        return out


def match_positions(tokens: list[frozenset[str]], phrase: list[frozenset[str]]) -> list[int] | None:
    """Dónde están las palabras de la frase dentro de 'tokens': en cualquier
    orden pero cerca unas de otras. Así "granja de hierro" encaja con
    "iron farm", pero "Almacen Oro 1.2M TEMP" no encaja con "temp storage".
    Devuelve las posiciones, o None si no está."""
    if not phrase:
        return None
    spots = []
    for p in phrase:
        where = [i for i, t in enumerate(tokens) if t & p]
        if not where:
            return None
        spots.append(where)
    if len(phrase) == 1:
        return [spots[0][0]]
    window = 2 * len(phrase)
    for i in spots[0]:
        chosen = [i]
        for where in spots[1:]:
            near = [j for j in where if abs(j - i) < window and j not in chosen]
            if not near:
                break
            chosen.append(min(near, key=lambda j: abs(j - i)))
        else:
            return chosen
    return None


def contains_all(tokens: list[frozenset[str]], phrase: list[frozenset[str]]) -> bool:
    return match_positions(tokens, phrase) is not None


def contains_phrase(tokens: list[frozenset[str]], phrase: list[frozenset[str]]) -> bool:
    """¿Aparece la frase (lista de tokens) seguida dentro de 'tokens'?"""
    n = len(phrase)
    if n == 0 or n > len(tokens):
        return False
    for i in range(len(tokens) - n + 1):
        if all(tokens[i + j] & phrase[j] for j in range(n)):
            return True
    return False
