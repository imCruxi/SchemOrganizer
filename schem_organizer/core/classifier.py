"""
Clasificador: decide en qué carpeta va una schem.

Usa estas fuentes de información, cada una con su peso (ver constantes):
  1. Tu descripción (lo que más pesa).
  2. La carpeta que elegiste de la lista (pesa menos que el texto).
  3. Las carpetas donde ya estaba el archivo (al ordenar schems existentes):
     "granjas/hierro/x.litematic" es una pista de que va en Farms.
  4. El nombre del archivo (y los códigos de catálogo tipo "BS002").
Y además lo aprendido de tus decisiones anteriores (knowledge.db).

Cada carpeta suma puntos propios. Una subcarpeta además suma los de sus
carpetas padre, así "granja de blaze" (farm + blaze) llega a Farms/Mob/Nether.

La CONFIANZA (0 a 1) compara la mejor carpeta con cada rival (que no sea ni
padre ni hija de ella), contando solo los puntos desde la carpeta que tienen
en común. Ej: Nether vs Overworld se comparan solo por lo que no comparten.
"""
import math
from dataclasses import dataclass, field

from . import text as T
from .categories import CategoryTree, is_inside, name_of
from .knowledge import Knowledge

# ----------------------------------------------------------------- pesos
W_TEXT = 3.0          # palabra clave encontrada en tu descripción
W_NAME = 1.0          # palabra clave encontrada en el nombre del archivo
W_CODE = 2.0          # código de catálogo (BS002...) - menos que tu texto
W_LIST = 2.0          # carpeta elegida en la lista - menos que tu texto
W_HINT = 2.0          # palabra clave en las carpetas donde ya estaba el archivo
W_LEARN_TEXT = 1.5    # palabra de descripción aprendida (se multiplica por log(1+veces))
W_LEARN_NAME = 0.5    # palabra de nombre de archivo aprendida
PHRASE_BONUS = 0.5    # extra por cada palabra adicional en una frase ("box sorter")
MIN_EVIDENCE = 3.0    # puntos mínimos para tener confianza total
MIN_UNEXPLAINED = 2   # palabras nuevas necesarias para sugerir una subcarpeta
WEAK = 0.3            # factor de las palabras de contexto (ver WEAK_WORDS)

# Palabras de CONTEXTO: aparecen en muchísimos nombres técnicos ("nether side",
# "end station", "block pusher", "main storage") y por sí solas no dicen de
# qué es la schem. Cuentan poco (WEAK) aunque sean el nombre de una carpeta;
# dentro de una frase ("nether mob", "end stone") cuentan normal.
WEAK_WORDS = ["nether", "overworld", "ow", "end", "side", "block", "main", "input",
              "module", "part", "parte", "modulo", "system", "sistema"]


@dataclass
class Candidate:
    path: str
    score: float


@dataclass
class Result:
    candidates: list[Candidate]           # las mejores, ordenadas
    confidence: float                     # 0..1
    suggest_parent: str | None = None     # sugerir subcarpeta nueva dentro de esta
    suggest_name: str = ""
    unexplained: list[str] = field(default_factory=list)

    @property
    def best(self) -> str | None:
        return self.candidates[0].path if self.candidates else None


def common_parent(a: str, b: str) -> str:
    common = []
    for x, y in zip(a.split("/"), b.split("/")):
        if x != y:
            break
        common.append(x)
    return "/".join(common)


def _same_phrase(a, b) -> bool:
    """Misma frase salvo plurales: cada palabra comparte alguna variante."""
    return len(a) == len(b) and all(x & y for x, y in zip(a, b))


class Classifier:
    def __init__(self, tree: CategoryTree, kb: Knowledge):
        self.tree = tree
        self.kb = kb
        self.norm = T.Normalizer(tree.synonyms)
        # las carpetas con "auto: false" (ej: Sin ordenar) nunca se proponen
        self.paths = [p for p in tree.paths() if tree.auto(p)]
        self.phrases: dict[str, list[list[frozenset]]] = {}
        self.codes: dict[str, set[str]] = {}
        self.vocabulary: set[str] = set()  # todas las palabras que conoce el árbol
        # vocabulario para corregir erratas y separar palabras pegadas
        raw, solo = set(), set()
        for p in tree.paths():
            for kw in [name_of(p)] + self.tree.keywords(p):
                ws = T.words(kw)
                raw.update(ws)
                if len(ws) == 1:  # palabra clave de una sola palabra
                    solo.update(ws)
        self.norm.set_vocabulary(raw, solo)
        self.weak = set().union(*(self.norm.token(w) for w in WEAK_WORDS))
        for p in self.paths:
            phrases = []
            for kw in [name_of(p)] + self.tree.keywords(p):
                toks = self.norm.tokens(kw)
                # sin repetir: "Decoration"/"decoration" o "mob"/"mobs" cuentan una sola vez
                if toks and not any(_same_phrase(toks, other) for other in phrases):
                    phrases.append(toks)
                    for t in toks:
                        self.vocabulary |= t
            self.phrases[p] = phrases
            self.codes[p] = set(self.tree.codes(p))

    # ------------------------------------------------------------------
    def _keyword_score(self, tokens, weight) -> dict[str, float]:
        # todas las frases que aparecen, con sus posiciones
        found = []
        for p, phrases in self.phrases.items():
            for ph in phrases:
                pos = T.match_positions(tokens, ph)
                if pos is not None:
                    found.append((len(ph), p, ph, set(pos)))
        # una palabra ya explicada por una frase más larga de OTRA rama no cuenta:
        # "box sorter" (Box Sorter) se lleva "sorter", que ya no suma en Item Sorter
        found.sort(key=lambda f: -f[0])
        scores = {}
        for n, p, ph, pos in found:
            if any(m > n and pos <= mpos and not (is_inside(p, mp) or is_inside(mp, p))
                   for m, mp, _ph, mpos in found):
                continue
            s = weight * (1 + PHRASE_BONUS * (n - 1)) * (WEAK if n == 1 and ph[0] & self.weak else 1)
            scores[p] = scores.get(p, 0) + s
        return scores

    def _code_score(self, words) -> dict[str, float]:
        found = {T.catalog_code(w) for w in words} - {None}
        return {p: W_CODE for p, codes in self.codes.items() if codes & found}

    def _learned_score(self, tokens, source, weight) -> dict[str, float]:
        keys = set().union(*tokens) if tokens else set()
        best: dict[tuple, float] = {}  # (índice de palabra, categoría) -> peso máximo
        rows = self.kb.weights_for(keys)
        by_key: dict[str, list] = {}
        for token, cat, src, w in rows:
            if src == source:
                by_key.setdefault(token, []).append((cat, w))
        for i, tok in enumerate(tokens):
            for k in tok:
                for cat, w in by_key.get(k, []):
                    best[(i, cat)] = max(best.get((i, cat), 0), w)
        scores = {}
        for (_i, cat), w in best.items():
            if cat in self.phrases:
                scores[cat] = scores.get(cat, 0) + weight * math.log1p(w)
        return scores

    # ------------------------------------------------------------------
    def classify(self, filename: str, description: str = "", chosen: str | None = None,
                 hint: str = "") -> Result:
        """hint: nombres de las carpetas donde estaba el archivo (ej: "granjas hierro")."""
        stem = filename.rsplit(".", 1)[0]
        name_tokens = self.norm.tokens(stem)
        text_tokens = self.norm.tokens(description)

        own: dict[str, float] = {}

        def add(scores):
            for p, s in scores.items():
                own[p] = own.get(p, 0) + s

        add(self._keyword_score(text_tokens, W_TEXT))
        add(self._keyword_score(name_tokens, W_NAME))
        if hint:
            add(self._keyword_score(self.norm.tokens(hint), W_HINT))
        add(self._code_score(T.words(stem) + T.words(description)))
        add(self._learned_score(text_tokens, "text", W_LEARN_TEXT))
        add(self._learned_score(name_tokens, "name", W_LEARN_NAME))
        if chosen and chosen in self.phrases:
            own[chosen] = own.get(chosen, 0) + W_LIST

        def cumulative(path):  # puntos propios + los de todas sus carpetas padre
            parts = path.split("/") if path else []
            return sum(own.get("/".join(parts[:i]), 0) for i in range(1, len(parts) + 1))

        # candidatas: solo carpetas con evidencia propia
        ranked = sorted(((p, cumulative(p)) for p in self.paths if own.get(p, 0) > 0),
                        key=lambda kv: (-kv[1], kv[0].count("/")))
        candidates = [Candidate(p, s) for p, s in ranked]
        if not candidates:
            return Result([], 0.0)

        best = candidates[0]
        confidence = 1.0
        for rival in candidates[1:]:
            if is_inside(rival.path, best.path) or is_inside(best.path, rival.path):
                continue
            common = cumulative(common_parent(best.path, rival.path))
            mine, theirs = best.score - common, rival.score - common
            if theirs > 0:
                confidence = min(confidence, mine / (mine + theirs))
        confidence *= min(1.0, best.score / MIN_EVIDENCE)
        result = Result(candidates[:10], round(confidence, 3))

        if chosen and is_inside(best.path, chosen):
            self._check_new_subfolder(result, best.path, description, text_tokens)
        return result

    def _check_new_subfolder(self, result: Result, best: str, description: str, text_tokens):
        """Si tu texto tiene varias palabras que ninguna carpeta conoce,
        puede que haga falta una subcarpeta nueva."""
        learned = {k for k, cat, _s, _w in self.kb.weights_for(set().union(*text_tokens) if text_tokens else set())
                   if is_inside(best, cat)}
        unexplained = []
        for word, original in T.original_words(description):
            tok = self.norm.token(word)
            if T.is_meaningful(word) and not (tok & self.vocabulary) and not (tok & learned):
                if original not in unexplained:
                    unexplained.append(original)
        if len(unexplained) >= MIN_UNEXPLAINED:
            result.suggest_parent = best
            result.suggest_name = " ".join(w[:1].upper() + w[1:] for w in unexplained[:3])
            result.unexplained = unexplained
