"""Pruebas del núcleo (sin interfaz). Ejecutar con:  python -m pytest"""
import os
import time
from pathlib import Path

import pytest

from schem_organizer.core import text as T
from schem_organizer.core.categories import CategoryTree, ExternalEditError
from schem_organizer.core.file_ops import Resolution
from schem_organizer.core.organizer import Organizer
from schem_organizer.core.scanner import detect_folder_changes


# ------------------------------------------------------------------ utilidades
@pytest.fixture
def env(tmp_path):
    root = tmp_path / "schematics"
    root.mkdir()
    profiles = tmp_path / "profiles"
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    return root, profiles, downloads


def make(path: Path, content=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def skip_all(_dst):
    return Resolution("skip")


# ------------------------------------------------------------------ texto
def test_words_and_variants():
    assert T.words("IronFarm_v2-Máquina") == ["iron", "farm", "v2", "maquina"]
    n = T.Normalizer([["door", "puerta"]])
    assert n.token("puertas") == n.token("door")
    assert n.token("trees") & n.token("tree")
    assert T.catalog_code("bs002") == "BS"


# ------------------------------------------------------------------ YAML
def test_yaml_roundtrip_keeps_comments(tmp_path):
    f = tmp_path / "c.yaml"
    tree = CategoryTree.create_default(f)
    tree.rename("Farms/Mob", "Farms/Mobs")
    tree.add("Farms/Mobs/Nether/Piglin", ["piglin"])
    tree.save()
    text = f.read_text(encoding="utf-8")
    assert "#  FORMATO DE CADA CARPETA" in text
    again = CategoryTree.load(f)
    assert again.has("Farms/Mobs/Nether/Piglin")
    assert again.paths().index("Farms/Mobs") < again.paths().index("Farms/Villager")  # mismo orden


def test_yaml_external_edit_is_not_overwritten(tmp_path):
    f = tmp_path / "c.yaml"
    tree = CategoryTree.create_default(f)
    time.sleep(0.01)
    f.write_text(f.read_text(encoding="utf-8") + "\n# editado a mano\n", encoding="utf-8")
    os.utime(f, (time.time() + 5, time.time() + 5))
    tree.add("Nueva")
    with pytest.raises(ExternalEditError):
        tree.save()


# ------------------------------------------------------------------ clasificador
def test_classifier(env):
    root, profiles, _ = env
    org = Organizer.create(root, True, profiles)
    r = org.classify("shulker_sorter_v3.litematic", "un box sorter de shulkers", None)
    assert r.best == "Redstone/Storage/Box Sorter" and r.confidence >= 0.75
    r = org.classify("farm.litematic", "granja de blaze", None)
    assert r.best == "Farms/Mob/Nether"
    r = org.classify("puerta.schem", "puerta de pistones 3x3", None)
    assert r.best == "Redstone/Buildstone/Doors"
    # el código del catálogo ayuda, pero el texto manda
    r = org.classify("BS002_thing.litematic", "", None)
    assert r.best == "Redstone/Storage/Box Sorter"
    r = org.classify("BS002_thing.litematic", "granja de hierro", None)
    assert r.best == "Farms/Villager"
    # texto mucho más descriptivo que la carpeta elegida -> sugiere subcarpeta
    r = org.classify("x.litematic", "decoracion con lianas colgantes", "Decoration/Wall")
    assert r.suggest_parent == "Decoration/Wall" and "Lianas" in r.suggest_name
    # sin pistas -> confianza 0
    assert org.classify("asdf.litematic", "qwerty", None).confidence == 0


def test_learning_and_undo(env):
    root, profiles, downloads = env
    org = Organizer.create(root, True, profiles)
    before = org.classify("zz.litematic", "zorblax contraption", None)
    assert before.confidence == 0
    src = make(downloads / "zorblax.litematic")
    res = org.import_file(src, "Utility", "zorblax contraption", skip_all)
    assert res.mode == "copy" and src.exists() and (root / "Utility/zorblax.litematic").exists()
    after = org.classify("zz.litematic", "zorblax contraption", None)
    assert after.best == "Utility"
    ok, _ = org.undo(res.history_id)
    assert ok and not (root / "Utility/zorblax.litematic").exists() and src.exists()
    assert org.classify("zz.litematic", "zorblax contraption", None).confidence == 0


def test_import_move_conflict_and_undo_overwrite(env):
    root, profiles, downloads = env
    org = Organizer.create(root, True, profiles)
    make(root / "Utility/a.schem", b"old")
    loose = make(root / "a.schem", b"new")  # ya dentro de schematics -> se mueve
    res = org.import_file(loose, "Utility", "beacon", lambda d: Resolution("overwrite"))
    assert res.mode == "move" and not loose.exists()
    assert (root / "Utility/a.schem").read_bytes() == b"new"
    org.undo(res.history_id)
    assert loose.read_bytes() == b"new" and (root / "Utility/a.schem").read_bytes() == b"old"
    # renombrar (nombre elegido por el usuario)
    res = org.import_file(make(downloads / "a.schem", b"third"), "Utility", "beacon",
                          lambda d: Resolution("rename", "a (2).schem"))
    assert res.dst == "Utility/a (2).schem"


def test_undo_refused_if_file_moved_later(env):
    root, profiles, downloads = env
    org = Organizer.create(root, True, profiles)
    res = org.import_file(make(downloads / "b.schem"), "Utility", "beacon", skip_all)
    (root / "Utility/b.schem").rename(root / "b.schem")
    ok, msg = org.undo(res.history_id)
    assert not ok and msg == "undo.err_changed"


# ------------------------------------------------------------------ escaneo de archivos
def test_file_scan_new_moved_deleted(env):
    root, profiles, _ = env
    make(root / "old.schem", b"1")
    org = Organizer.create(root, True, profiles)
    assert org.needs_baseline()
    org.baseline_index()
    assert org.file_changes() == []           # la primera vez no pregunta nada

    (root / "old.schem").rename(root / "Utility/old.schem")
    make(root / "Decoration/Wall/fancyvine.litematic", b"2")
    make(root / "Decoration/Wall/notes.txt", b"ignored")
    changes = {c.kind: c for c in org.file_changes()}
    assert changes["moved"].old_rel == "old.schem"
    assert changes["new"].rel_path == "Decoration/Wall/fancyvine.litematic"
    for c in changes.values():
        org.apply_file_decision(c, "accept", skip_all)
    assert org.file_changes() == []
    # se aprendió del nombre "fancyvine" -> Decoration/Wall
    assert any(cat == "Decoration/Wall" for _k, cat, _s, _w in org.kb.weights_for({"fancyvine"}))

    # revertir un movimiento
    (root / "Utility/old.schem").rename(root / "Builds/old.schem")
    [c] = org.file_changes()
    org.apply_file_decision(c, "revert", skip_all)
    assert (root / "Utility/old.schem").exists() and org.file_changes() == []

    # borrado: se olvida del índice pero lo aprendido queda
    (root / "Decoration/Wall/fancyvine.litematic").unlink()
    assert org.file_changes() == []
    assert org.kb.weights_for({"fancyvine"})


# ------------------------------------------------------------------ sincronizar carpetas
def test_detect_folder_changes_pure():
    snap = ["A", "A/x", "B", "B/y", "C", "D"]
    yaml = ["A", "A/x", "B2", "B2/y", "C", "E"]           # B -> B2 en YAML, D borrada, E nueva
    disk = ["A2", "A2/x", "B", "B/y", "D", "F", "C"]      # A -> A2 en disco, F nueva
    kinds = {(c.kind, c.path, c.new_path) for c in detect_folder_changes(yaml, disk, snap)}
    assert ("disk_renamed", "A", "A2") in kinds
    assert ("yaml_renamed", "B", "B2") in kinds
    assert ("yaml_renamed", "D", "E") in kinds    # única pareja posible: se pregunta
    assert ("disk_added", "F", "") in kinds


def test_manual_rename_pairing(env):
    root, profiles, _ = env
    org = Organizer.create(root, True, profiles)
    (root / "Utility").rename(root / "Utilidades")
    (root / "Extra").mkdir()                      # dos carpetas nuevas: no se puede adivinar
    changes = {c.kind: c for c in org.folder_changes()}
    assert set(changes) == {"disk_deleted", "disk_added"}
    org.apply_folder_changes([(changes["disk_deleted"], "rename:Utilidades")]
                             + [(c, "later") for c in org.folder_changes() if c.kind == "disk_added"],
                             skip_all)
    assert org.tree.has("Utilidades") and not org.tree.has("Utility")
    assert [c.path for c in org.folder_changes()] == ["Extra"]


def test_folder_sync_flow(env):
    root, profiles, _ = env
    org = Organizer.create(root, True, profiles)
    org.baseline_index()
    make(root / "Farms/Mob/Nether/blaze.schem", b"b")

    # renombrado en disco -> aceptar: el YAML se adapta
    (root / "Builds").rename(root / "Construcciones")
    [ch] = org.folder_changes()
    assert ch.kind == "disk_renamed"
    org.apply_folder_changes([(ch, "accept")], skip_all)
    assert org.tree.has("Construcciones/Houses") and not org.tree.has("Builds")

    # carpeta nueva en el explorador -> añadir como categoría
    (root / "Farms/Mob/Nether/Piglin").mkdir()
    [ch] = org.folder_changes()
    assert ch.kind == "disk_added"
    org.apply_folder_changes([(ch, "later")], skip_all)
    assert org.folder_changes()  # "más tarde": vuelve a preguntar
    org.apply_folder_changes([(org.folder_changes()[0], "accept")], skip_all)
    assert org.tree.has("Farms/Mob/Nether/Piglin")

    # borrada en el YAML -> aceptar: sus archivos van a la carpeta padre
    org.tree.remove("Farms/Mob/Nether")
    org.tree.save()
    [ch] = org.folder_changes()
    assert ch.kind == "yaml_deleted"
    org.apply_folder_changes([(ch, "accept")], skip_all)
    assert (root / "Farms/Mob/blaze.schem").exists() and not (root / "Farms/Mob/Nether").exists()

    # borrada en disco -> rechazar: se vuelve a crear
    (root / "Decoration/Floor").rmdir()
    [ch] = org.folder_changes()
    assert ch.kind == "disk_deleted"
    org.apply_folder_changes([(ch, "reject")], skip_all)
    assert (root / "Decoration/Floor").is_dir()

    # renombrada en el YAML -> aceptar: se renombra en disco
    org.tree.rename("Decoration", "Deco")
    org.tree.save()
    [ch] = org.folder_changes()
    assert (ch.kind, ch.path, ch.new_path) == ("yaml_renamed", "Decoration", "Deco")
    org.apply_folder_changes([(ch, "accept")], skip_all)
    assert (root / "Deco/Wall").is_dir() and org.folder_changes() == []


def test_reopen_profile_keeps_learning(env):
    root, profiles, downloads = env
    org = Organizer.create(root, True, profiles)
    org.import_file(make(downloads / "q.schem"), "Utility", "quuxifier", skip_all)
    org.close()
    org2 = Organizer.open(root, profiles)
    assert org2.classify("x.schem", "quuxifier", None).best == "Utility"
