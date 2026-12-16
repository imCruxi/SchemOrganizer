"""
knowledge.db (SQLite): la "memoria" del programa para un perfil.

Tablas:
  files     -> índice de schems conocidas (ruta, tamaño, fecha, huella sha1)
               para detectar archivos nuevos, movidos o borrados.
  weights   -> lo aprendido: cuánto se asocia cada palabra a cada carpeta.
  snapshot  -> copia del árbol de categorías tal como quedó la última vez,
               para saber si un cambio lo hiciste en el YAML o en el disco.
  history   -> registro de operaciones (para deshacer). Se borra a los 30 días.
"""
import json
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    rel_path TEXT PRIMARY KEY,
    size     INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    sha1     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS weights (
    token    TEXT NOT NULL,
    category TEXT NOT NULL,
    source   TEXT NOT NULL,          -- 'text' (descripción) o 'name' (nombre de archivo)
    weight   REAL NOT NULL,
    PRIMARY KEY (token, category, source)
);
CREATE TABLE IF NOT EXISTS snapshot (
    path TEXT PRIMARY KEY,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      REAL NOT NULL,
    kind    TEXT NOT NULL,
    payload TEXT NOT NULL,
    undone  INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


@dataclass
class FileRec:
    rel_path: str
    size: int
    mtime_ns: int
    sha1: str


@dataclass
class HistoryEntry:
    id: int
    ts: float
    kind: str
    payload: dict
    undone: bool


def _prefix_sql(column: str) -> str:
    """Condición SQL: la columna es la ruta o algo dentro de ella."""
    return f"({column} = ? OR substr({column}, 1, length(?) + 1) = ? || '/')"


class Knowledge:
    def __init__(self, db_file: Path):
        self.db = sqlite3.connect(str(db_file))
        self.db.executescript(SCHEMA)
        self.db.commit()

    def close(self):
        self.db.close()

    # ------------------------------------------------------------ meta
    def get_meta(self, key, default=None):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row[0] if row else default

    def set_meta(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))
        self.db.commit()

    # ------------------------------------------------------------ índice de archivos
    def all_files(self) -> dict[str, FileRec]:
        rows = self.db.execute("SELECT rel_path, size, mtime_ns, sha1 FROM files")
        return {r[0]: FileRec(*r) for r in rows}

    def upsert_file(self, rec: FileRec):
        self.db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?)",
                        (rec.rel_path, rec.size, rec.mtime_ns, rec.sha1))
        self.db.commit()

    def delete_file(self, rel_path: str):
        self.db.execute("DELETE FROM files WHERE rel_path=?", (rel_path,))
        self.db.commit()

    def rename_folder_in_index(self, old: str, new: str):
        """Una carpeta cambió de nombre/lugar: actualiza las rutas de sus archivos."""
        self.db.execute(
            "UPDATE files SET rel_path = ? || substr(rel_path, length(?) + 1) "
            "WHERE substr(rel_path, 1, length(?) + 1) = ? || '/'",
            (new, old, old, old))
        self.db.commit()

    # ------------------------------------------------------------ pesos aprendidos
    def add_weight(self, token: str, category: str, source: str, delta: float):
        self.db.execute(
            "INSERT INTO weights VALUES (?, ?, ?, ?) "
            "ON CONFLICT(token, category, source) DO UPDATE SET weight = weight + excluded.weight",
            (token, category, source, delta))
        self.db.execute("DELETE FROM weights WHERE weight <= 0.0001")
        self.db.commit()

    def weights_for(self, tokens: set[str]) -> list[tuple[str, str, str, float]]:
        """Filas (token, categoría, origen, peso) de las palabras indicadas."""
        if not tokens:
            return []
        tokens = list(tokens)
        rows = []
        for i in range(0, len(tokens), 500):  # SQLite limita la cantidad de parámetros
            chunk = tokens[i:i + 500]
            marks = ",".join("?" * len(chunk))
            rows += self.db.execute(
                f"SELECT token, category, source, weight FROM weights WHERE token IN ({marks})",
                chunk).fetchall()
        return rows

    def rename_category(self, old: str, new: str):
        """La carpeta 'old' ahora se llama/está en 'new' (con sus subcarpetas)."""
        rows = self.db.execute(
            f"SELECT token, category, source, weight FROM weights WHERE {_prefix_sql('category')}",
            (old, old, old)).fetchall()
        self.db.execute(f"DELETE FROM weights WHERE {_prefix_sql('category')}", (old, old, old))
        for token, cat, source, weight in rows:
            self.add_weight(token, new + cat[len(old):], source, weight)
        self.db.commit()

    def merge_category_into_parent(self, path: str, parent: str):
        """Se borró la carpeta: lo aprendido pasa a la carpeta padre
        (o se olvida si no hay padre)."""
        rows = self.db.execute(
            f"SELECT token, category, source, weight FROM weights WHERE {_prefix_sql('category')}",
            (path, path, path)).fetchall()
        self.db.execute(f"DELETE FROM weights WHERE {_prefix_sql('category')}", (path, path, path))
        if parent:
            for token, _cat, source, weight in rows:
                self.add_weight(token, parent, source, weight)
        self.db.commit()

    # ------------------------------------------------------------ copia del árbol
    def get_snapshot(self) -> dict[str, dict]:
        rows = self.db.execute("SELECT path, data FROM snapshot")
        return {p: json.loads(d) for p, d in rows}

    def set_snapshot(self, snapshot: dict[str, dict]):
        self.db.execute("DELETE FROM snapshot")
        self.db.executemany("INSERT INTO snapshot VALUES (?, ?)",
                            [(p, json.dumps(d, ensure_ascii=False)) for p, d in snapshot.items()])
        self.db.commit()

    # ------------------------------------------------------------ historial
    def add_history(self, kind: str, payload: dict) -> int:
        cur = self.db.execute("INSERT INTO history (ts, kind, payload) VALUES (?, ?, ?)",
                              (time.time(), kind, json.dumps(payload, ensure_ascii=False)))
        self.db.commit()
        return cur.lastrowid

    def history(self) -> list[HistoryEntry]:
        rows = self.db.execute("SELECT id, ts, kind, payload, undone FROM history ORDER BY id DESC")
        return [HistoryEntry(r[0], r[1], r[2], json.loads(r[3]), bool(r[4])) for r in rows]

    def get_history(self, entry_id: int) -> HistoryEntry | None:
        r = self.db.execute("SELECT id, ts, kind, payload, undone FROM history WHERE id=?",
                            (entry_id,)).fetchone()
        return HistoryEntry(r[0], r[1], r[2], json.loads(r[3]), bool(r[4])) if r else None

    def mark_undone(self, entry_id: int):
        self.db.execute("UPDATE history SET undone=1 WHERE id=?", (entry_id,))
        self.db.commit()

    def pop_old_history(self, max_age_days: int) -> list[HistoryEntry]:
        """Borra el historial más viejo que 'max_age_days' y lo devuelve
        (para poder borrar también sus copias de seguridad)."""
        limit = time.time() - max_age_days * 86400
        rows = self.db.execute("SELECT id, ts, kind, payload, undone FROM history WHERE ts < ?",
                               (limit,)).fetchall()
        self.db.execute("DELETE FROM history WHERE ts < ?", (limit,))
        self.db.commit()
        return [HistoryEntry(r[0], r[1], r[2], json.loads(r[3]), bool(r[4])) for r in rows]
