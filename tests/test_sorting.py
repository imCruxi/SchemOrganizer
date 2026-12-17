"""Pruebas de «Ordenar existentes» (core/sorting.py). Ejecutar con:  python -m pytest"""

import pytest

from schem_organizer.core import sorting as S
from schem_organizer.core.organizer import Organizer

UNSORTED = "Sin ordenar"


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / "schematics"
    root.mkdir()

    def make(rel, content=None):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content if content is not None else rel.encode())
        return p

    def org(tree=True):
        return Organizer.create(root, tree, tmp_path / "profiles")

    return root, make, org


def by_rel(plan):
    return {it.rel: it for it in plan}


def files(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


# ------------------------------------------------------------------ plan
def test_plan_uses_folder_hint_and_respects_sorted(setup):
    root, make, new_org = setup
    make("granjas/hierro/v1.litematic")           # solo la carpeta dice qué es
    make("untitled.litematic")                    # imposible saberlo
    make("Farms/Villager/zero tick.litematic")    # ya ordenada: se queda
    make("Redstone/box sorter.litematic")         # ordenada "a medias": se afina
    make("Decoration/witch farm.litematic")       # el usuario la puso ahí: no se toca sola
    org = new_org()
    plan = by_rel(S.make_plan(org, 0.3))

    hierro = plan["granjas/hierro/v1.litematic"]
    assert hierro.kind == S.LOOSE and hierro.dest == "Farms/Villager" and hierro.checked
    assert not plan["untitled.litematic"].checked and plan["untitled.litematic"].dest is None
    zero = plan["Farms/Villager/zero tick.litematic"]
    assert zero.kind == S.SORTED and not zero.checked
    refine = plan["Redstone/box sorter.litematic"]
    assert refine.is_refinement() and refine.checked
    assert refine.dest == "Redstone/Storage/Box Sorter"
    assert not plan["Decoration/witch farm.litematic"].checked
    # orden: primero las que se mueven, al final las dudosas
    order = [it.rel for it in S.make_plan(org, 0.3)]
    assert order[-1] == "untitled.litematic"


def test_threshold_changes_what_is_checked(setup):
    _root, make, new_org = setup
    make("bridge.litematic")  # una sola palabra clave en el nombre (~33 %)
    org = new_org()
    item = S.make_plan(org, 0.3)[0]
    assert item.checked
    assert not S.auto_checked(item, 0.6)


# ------------------------------------------------------------------ aplicar
def test_apply_moves_unsorted_cleanup_and_history(setup):
    root, make, new_org = setup
    make("old/stuff/iron farm.litematic")
    make("old/notes.txt", b"no es una schem")
    make("downloads/untitled.litematic")
    make("empty/inner/.keep_nothing_here_dir_only", b"")  # archivo no-schem: la carpeta NO queda vacía
    (root / "really empty" / "sub").mkdir(parents=True)
    make("Farms/Villager/ok.litematic")
    org = new_org()
    plan = S.make_plan(org)
    res = S.apply(org, plan, UNSORTED)

    assert res.moved == 1 and res.to_unsorted == 1 and res.kept == 1 and not res.errors
    got = files(root)
    assert "Farms/Villager/iron farm.litematic" in got
    assert f"{UNSORTED}/untitled.litematic" in got
    assert "Farms/Villager/ok.litematic" in got
    # carpetas viejas vacías borradas; las que tienen otros archivos se quedan
    assert not (root / "downloads").exists() and not (root / "old" / "stuff").exists()
    assert not (root / "really empty").exists()
    assert (root / "old" / "notes.txt").exists()
    assert set(res.removed_dirs) >= {"downloads", "old/stuff", "really empty", "really empty/sub"}
    # «Sin ordenar» es categoría, pero nunca se propone sola
    assert org.unsorted_path() == UNSORTED and not org.tree.auto(UNSORTED)
    assert UNSORTED not in [c.path for c in org.classify("untitled sin ordenar", "", None).candidates]
    # todo queda indexado y en el historial (ordenación + aviso de carpetas)
    assert set(org.kb.all_files()) == {f for f in got if f.endswith(".litematic")}
    kinds = [e.kind for e in org.kb.history()]
    assert kinds[:2] == ["cleanup", "sort"]
    assert not org.needs_baseline()
    # la carpeta "old" (con notes.txt) no se pregunta como carpeta nueva
    assert org.folder_changes() == []


def test_conflicts_block_apply_until_resolved(setup):
    root, make, new_org = setup
    make("iron farm.litematic", b"A")
    make("downloads/iron farm.litematic", b"B")
    make("untitled.litematic", b"C")
    make("old/untitled.litematic", b"D")
    org = new_org()
    plan = S.make_plan(org)
    clashes = S.conflicts(plan, UNSORTED)
    assert len(clashes) == 4
    with pytest.raises(ValueError):
        S.apply(org, plan, UNSORTED)
    assert files(root) == ["downloads/iron farm.litematic", "iron farm.litematic",
                           "old/untitled.litematic", "untitled.litematic"]  # nada se movió
    assert S.number_duplicates(plan, UNSORTED) == 2
    assert not S.conflicts(plan, UNSORTED)
    S.apply(org, plan, UNSORTED)
    got = files(root)
    assert "Farms/Villager/iron farm.litematic" in got and "Farms/Villager/iron farm (2).litematic" in got
    assert f"{UNSORTED}/untitled.litematic" in got and f"{UNSORTED}/untitled (2).litematic" in got
    # el contenido de cada archivo sigue intacto
    contents = sorted((root / f).read_bytes() for f in got)
    assert contents == [b"A", b"B", b"C", b"D"]


def test_duplicate_that_stays_keeps_its_name(setup):
    root, make, new_org = setup
    make("Farms/Villager/iron farm.litematic", b"keep")
    make("iron farm.litematic", b"move")
    org = new_org()
    plan = S.make_plan(org)
    S.number_duplicates(plan, UNSORTED)
    staying = by_rel(plan)["Farms/Villager/iron farm.litematic"]
    assert staying.new_name == ""
    S.apply(org, plan, UNSORTED)
    assert (root / "Farms/Villager/iron farm.litematic").read_bytes() == b"keep"
    assert (root / "Farms/Villager/iron farm (2).litematic").read_bytes() == b"move"


def test_swap_cycle(setup):
    root, make, new_org = setup
    make("Farms/Crop/a.litematic", b"1")
    make("Farms/Tree/a.litematic", b"2")
    org = new_org(True)
    plan = by_rel(S.make_plan(org))
    x, y = plan["Farms/Crop/a.litematic"], plan["Farms/Tree/a.litematic"]
    x.dest, x.checked, x.touched = "Farms/Tree", True, True
    y.dest, y.checked, y.touched = "Farms/Crop", True, True
    S.apply(org, list(plan.values()), UNSORTED)
    assert (root / "Farms/Tree/a.litematic").read_bytes() == b"1"
    assert (root / "Farms/Crop/a.litematic").read_bytes() == b"2"
    assert not [f for f in files(root) if ".schemorg-" in f]


# ------------------------------------------------------------------ aprender y deshacer
def test_learns_only_from_user_decisions(setup):
    _root, make, new_org = setup
    make("zorblax.litematic")
    make("qwerty.litematic")
    make("iron farm.litematic")
    org = new_org()
    plan = by_rel(S.make_plan(org))
    z = plan["zorblax.litematic"]
    z.dest, z.checked, z.touched = "Utility", True, True       # elegida a mano
    q = plan["qwerty.litematic"]
    q.description = "box sorter compacto"                       # descrita
    S.classify(org, q)
    q.checked = True
    assert q.dest == "Redstone/Storage/Box Sorter"
    S.apply(org, list(plan.values()), UNSORTED)
    learned = {c for _k, c, _s, _w in org.kb.weights_for({"zorblax", "qwerty", "iron"})}
    assert learned == {"Utility", "Redstone/Storage/Box Sorter"}  # "iron farm" (automática) no
    assert org.classify("zorblax v2.litematic", "", None).best == "Utility"


def test_undo_restores_everything(setup):
    root, make, new_org = setup
    make("old/deep/iron farm.litematic")
    make("zorblax.litematic")
    make("empty/x/.gitkeep")  # no es schem: "empty/x" no queda vacía
    org = new_org()
    before = files(root)
    plan = by_rel(S.make_plan(org))
    z = plan["zorblax.litematic"]
    z.dest, z.checked, z.touched = "Utility", True, True
    S.apply(org, list(plan.values()), UNSORTED)
    sort_entry = next(e for e in org.kb.history() if e.kind == "sort")
    assert org.undo(sort_entry.id) == (True, "undo.ok")
    assert files(root) == before
    assert (root / "old" / "deep").is_dir()
    assert all(e.undone for e in org.kb.history())          # también el aviso de carpetas
    assert not org.kb.weights_for({"zorblax"})               # olvidó lo aprendido
    assert set(org.kb.all_files()) == {f for f in before if f.endswith(".litematic")}
    assert org.folder_changes() == []                         # "old" vuelve a ser ajena


def test_undo_refused_if_a_file_changed(setup):
    root, make, new_org = setup
    make("old/iron farm.litematic")
    org = new_org()
    S.apply(org, S.make_plan(org), UNSORTED)
    (root / "Farms/Villager/iron farm.litematic").write_bytes(b"cambiado")
    entry = next(e for e in org.kb.history() if e.kind == "sort")
    assert org.undo(entry.id) == (False, "undo.err_changed")
    assert (root / "Farms/Villager/iron farm.litematic").exists()   # no se tocó nada


# ------------------------------------------------------------------ carpetas ajenas y volumen
def test_keep_path_does_not_ask_about_old_folders(setup):
    root, make, new_org = setup
    make("mis cosas/a.litematic")
    make("mis cosas/b/c.litematic")
    org = new_org()
    assert [c.kind for c in org.folder_changes()] == ["disk_added"]
    org.add_foreign_dirs(["mis cosas", "mis cosas/b"])
    assert org.folder_changes() == []
    (root / "nueva").mkdir()                                  # creada después: sí se pregunta
    assert [c.path for c in org.folder_changes()] == ["nueva"]
    assert org.loose_count() == 2


def test_many_files_is_fast(setup):
    import time
    root, make, new_org = setup
    words = ["farm", "door", "sorter", "base", "test", "build", "tower", "storage", "iron", "x"]
    for i in range(3000):
        make(f"dump/{i % 7}/{words[i % 10]}_{words[(i * 3) % 10]}_{i}.litematic")
    org = new_org()
    t = time.time()
    plan = S.make_plan(org)
    assert len(plan) == 3000
    assert time.time() - t < 20
    S.number_duplicates(plan, UNSORTED)
    res = S.apply(org, plan, UNSORTED)
    assert res.moved + res.to_unsorted == 3000 and not res.errors
    assert not (root / "dump").exists()
