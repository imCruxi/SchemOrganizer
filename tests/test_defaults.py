"""Pasar lo nuevo del árbol recomendado a perfiles que ya existían
(core/defaults.py). Ejecutar con:  python -m pytest"""
import shutil

from schem_organizer.core import defaults
from schem_organizer.core.categories import LEGACY_DEFAULT_FILE
from schem_organizer.core.organizer import Organizer


def old_profile(tmp_path, edit=lambda text: text):
    """Un perfil hecho con la versión anterior (sin copia del árbol base)."""
    root = tmp_path / "schematics"
    root.mkdir()
    org = Organizer.create(root, True, tmp_path / "profiles")
    shutil.copyfile(LEGACY_DEFAULT_FILE, org.profile.categories_file)
    (org.profile.dir / defaults.BASE_NAME).unlink()
    org.close()
    f = org.profile.categories_file
    f.write_text(edit(f.read_text(encoding="utf-8")), encoding="utf-8")
    return root, Organizer.open(root, tmp_path / "profiles")


def test_old_profile_gets_new_things_and_keeps_yours(tmp_path):
    def edit(text):
        text = text.replace("keywords: [logic, clock,", "keywords: [mis cosas, logic, clock,")  # tuya
        text = text.replace(", piston bolt, ", ", ")                     # quitaste una del programa
        return text.replace("          Elevators:\n            keywords: [elevator]\n", "")  # borraste

    root, org = old_profile(tmp_path, edit)
    report = org.update_defaults()
    t = org.tree
    assert "Redstone/Storage/Encoded Storage/Decoders" in report.added_dirs
    assert "Map Art" in report.added_dirs and (root / "Map Art/Flat").is_dir()
    assert report.added_keywords and report.added_synonyms
    logic = t.keywords("Redstone/Logic")
    assert "mis cosas" in logic                       # lo tuyo se queda
    assert "decoder" not in logic                     # se fue a Encoded Storage/Decoders
    assert "decoder" in t.keywords("Redstone/Storage/Encoded Storage/Decoders")
    assert "piston bolt" not in t.keywords("Redstone/Transport/Entity Transport")  # no vuelve
    assert not t.has("Redstone/Buildstone/Elevators")                              # no vuelve
    assert "SINÓNIMOS" in org.profile.categories_file.read_text(encoding="utf-8")  # comentarios
    assert any("decodificador" in g for g in t.synonyms)
    assert org.classifier.classify("DC008_8bits_decoders.litematic").best == \
        "Redstone/Storage/Encoded Storage/Decoders"
    assert [e.kind for e in org.kb.history()] == ["defaults"]
    assert org.update_defaults() is None              # una sola vez


def test_new_profile_and_empty_tree_are_left_alone(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert Organizer.create(tmp_path / "a", True, tmp_path / "p").update_defaults() is None
    empty = Organizer.create(tmp_path / "b", False, tmp_path / "p")
    assert empty.update_defaults() is None and empty.tree.paths() == []


def test_own_tree_from_an_old_version_is_not_touched(tmp_path):
    root = tmp_path / "schematics"
    root.mkdir()
    org = Organizer.create(root, False, tmp_path / "profiles")
    org.tree.add("Granjas", ["granja"])
    org._commit_tree()
    org.kb.set_meta("defaults", "")  # versión anterior: no se sabía de dónde salió
    assert org.update_defaults() is None
    assert org.tree.paths() == ["Granjas"]
