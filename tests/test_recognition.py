"""Reconocimiento con nombres REALES (sacados de carpetas schematics de jugadores).
Si una de estas falla después de tocar el YAML o el clasificador, algo empeoró.
Ejecutar con:  python -m pytest"""

import pytest

from schem_organizer.core import sorting as S
from schem_organizer.core import text as T
from schem_organizer.core.organizer import Organizer
from schem_organizer.core.scanner import detect_folder_changes, list_disk

THRESHOLD = 0.30


@pytest.fixture(scope="module")
def org(tmp_path_factory):
    d = tmp_path_factory.mktemp("rec")
    (d / "schematics").mkdir()
    return Organizer.create(d / "schematics", True, d / "profiles")


def best(org, name, folder=""):
    r = org.classifier.classify(name + ".litematic", "", None, folder)
    return r.best if r.confidence >= THRESHOLD else None


# ------------------------------------------------------------------ texto
def test_words_split_glued_names():
    assert T.words("IronFarm_v2") == ["iron", "farm", "v2"]
    assert T.words("XianyuMISv2") == ["xianyu", "mis", "v2"]          # sigla + versión
    assert T.words("minifarm2 BS002 MF004_x") == ["minifarm", "2", "bs002", "mf004", "x"]
    assert T.words("8gt_4D_Item_Aligner") == ["8", "gt", "4", "d", "item", "aligner"]


def test_typos_and_glued_words(org):
    n = org.normalizer
    assert n.correct("famr") == "farm"
    assert n.correct("furnance") == "furnace"
    assert n.correct("overwrold") == "overworld"
    assert n.correct("layer") is None          # palabra real, no es "player"
    assert n.correct("arms") is None           # nunca hacia siglas cortas ("ram")
    assert n.split("ironfarm") == ["iron", "farm"]
    assert n.split("tntmobfarm") == ["tnt", "mob", "farm"]
    assert n.split("frankbulk") == ["bulk"]    # apodo + palabra conocida al final
    assert n.split("acaciachan") == []         # apodo: "acacia" al principio no cuenta
    assert n.split("downloader") == []         # no es un "loader"
    assert n.split("hrepeater") == []          # no es un "eater"
    assert n.split("tecnologic") == []         # "logic" sólo vale dentro de frases


@pytest.mark.parametrize("name, expected", [
    ("Granja de Hierro 9K", "Farms/Villager"),
    ("IronFarm_v2", "Farms/Villager"),
    ("Famr Skull 315K", "Farms/Mob/Nether"),
    ("TNT Dupper", "Farms/Duper"),
    ("8gt Box Sorter", "Redstone/Storage/Box Sorter"),      # no "Item Sorter"
    ("Acaciachan_8gt_box_sorter_v5", "Redstone/Storage/Box Sorter"),
    ("Cart_Var_216k_v3.0.2", "Redstone/Storage/Variable Sorting"),
    ("Mechanists_DigSort_v6", "Redstone/Storage/Full Systems"),
    ("1overhead-lossless-bb", "Redstone/Slimestone/Bedrock Breakers"),
    ("Safe QSWE-V2 128w", "Redstone/Slimestone/World Eaters"),
    ("Shulker Loader 1.1", "Redstone/Storage/Box Loader"),
    ("perfect_shulker_unloader", "Redstone/Storage/Box Unloader"),
    ("Super_Furnace_Array_Mk_4.1", "Utility"),
    ("Granja De PaleHojas", "Farms/Tree"),
    ("Kelp Farm (430k) v1.10.litematic.来自redenmc.com在线编辑", "Farms/Crop"),
    # nombres en chino
    ("大宗五寬V2.1_125w", "Redstone/Storage/Bulk Storage"),
    ("180w猪灵交易 by nitian", "Farms/Mob/Nether"),
    ("150w双维度凋零骷髅塔_by_tuzier", "Farms/Mob/Nether"),
])
def test_real_names(org, name, expected):
    assert best(org, name) == expected


@pytest.mark.parametrize("name", [
    "untitled", "Nether Side", "100k Nether Side",   # sólo palabras de contexto
    "WDL downloader", "hrepeater",
])
def test_real_names_without_enough_evidence(org, name):
    assert best(org, name) is None


def test_folder_hint_from_real_folders(org):
    assert best(org, "v1", "hornos") == "Utility"
    assert best(org, "Kiari", "Box - Unloader") == "Redstone/Storage/Box Unloader"
    assert best(org, "VUNTF", "Trees Farms") == "Farms/Tree"


# ------------------------------------------------------------------ disco
def test_mod_folders_and_world_saves_are_left_alone(tmp_path):
    root = tmp_path / "schematics"
    for rel in ["farm.litematic", "old.schematic", "house.nbt", "notes.txt",
                "sync/server_thing.litematic", "reden-downloads/a.litematic",
                "downloads/a.schem", "downloads/World/level.dat",
                "downloads/World/region/r.0.0.mca", "downloads/World/generated/x.nbt",
                ".hidden/b.litematic"]:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(rel.encode())
    dirs, files = list_disk(root)
    assert sorted(files) == ["downloads/a.schem", "farm.litematic", "house.nbt", "old.schematic"]
    assert dirs == ["downloads"]
    # una categoría "sync" en el YAML tampoco se crea ni se da por borrada
    assert detect_folder_changes(["sync", "Farms"], ["Farms"], ["sync", "Farms"]) == []


def test_sort_removes_folders_with_only_system_junk(tmp_path):
    root = tmp_path / "schematics"
    for rel in ["old/IronFarm.litematic", "old/.DS_Store", "old/Thumbs.db"]:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(rel.encode())
    org = Organizer.create(root, True, tmp_path / "profiles")
    plan = S.make_plan(org)
    res = S.apply(org, plan, "Sin ordenar")
    assert res.removed_dirs == ["old"] and not (root / "old").exists()
    assert (root / "Farms/Villager/IronFarm.litematic").exists()
