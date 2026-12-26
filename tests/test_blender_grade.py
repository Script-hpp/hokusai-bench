"""Graders of the Blender test tasks against hand-built scenes: good ones pass, broken ones lose points."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "blender_grade", Path(__file__).parents[1] / "experiments" / "blender" / "grade.py")
grade = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(grade)

BROWN, RED, WHITE, YELLOW, BLACK = [0.5, 0.3, 0.1], [0.8, 0.05, 0.05], [0.9, 0.9, 0.9], [1, 0.9, 0.1], [0, 0, 0]


def o(name, kind, center, size, color=None, verts=8):
    return {"name": name, "type": "MESH", "kind": kind, "center": center, "size": size, "color": color or BROWN,
            "bbox_min": [c - s / 2 for c, s in zip(center, size)],
            "bbox_max": [c + s / 2 for c, s in zip(center, size)], "parent": None, "verts": verts}


def furniture(name, x, y, w, height, thick=0.05):
    legs = [o(f"{name}_leg{i}", "cube", [x + sx * (w / 2 - 0.04), y + sy * (w / 2 - 0.04), (height - thick) / 2],
              [0.05, 0.05, height - thick]) for i, (sx, sy) in enumerate([(1, 1), (1, -1), (-1, 1), (-1, -1)])]
    return [o(f"{name}_top", "cube", [x, y, height - thick / 2], [w, w, thick]), *legs]


def table_scene(back=1, sides=((1, 0), (-1, 0), (0, 1), (0, -1))):
    objs = furniture("table", 0, 0, 1.2, 0.75)
    for i, (dx, dy) in enumerate(sides):
        x, y = dx * 1.0, dy * 1.0
        objs += furniture(f"chair{i}", x, y, 0.42, 0.45)
        size = [0.04, 0.42, 0.5] if dx else [0.42, 0.04, 0.5]
        objs.append(o(f"back{i}", "cube", [x + back * dx * 0.19, y + back * dy * 0.19, 0.7], size))
    return objs


def lighthouse_scene():
    objs = [o(f"ring{i}", "cylinder", [0, 0, 0.5 + i], [1.2, 1.2, 1.0], RED if i % 2 == 0 else WHITE, 64)
            for i in range(4)]
    return objs + [o("gallery", "cylinder", [0, 0, 4.05], [1.6, 1.6, 0.1], BLACK, 64),
                   o("lamp", "cylinder", [0, 0, 4.35], [0.6, 0.6, 0.5], YELLOW, 64),
                   o("roof", "cone", [0, 0, 4.8], [0.9, 0.9, 0.4], RED, 33),
                   o("door", "cube", [0, -0.6, 0.35], [0.4, 0.1, 0.7], BROWN)]


def wheelbarrow_scene():
    return [o("tray", "cube", [0, 0, 0.5], [0.6, 0.9, 0.3], verts=16),
            o("wheel", "cylinder", [0, -0.6, 0.2], [0.1, 0.4, 0.4], BLACK, 64),
            *[o(f"handle{s}", "cube", [s * 0.25, 0.2, 0.34], [0.05, 1.6, 0.05]) for s in (-1, 1)],
            *[o(f"leg{s}", "cube", [s * 0.25, 0.35, 0.17], [0.05, 0.05, 0.34]) for s in (-1, 1)],
            o("axle", "cube", [0, -0.6, 0.3], [0.6, 0.05, 0.05])]


def snowman_scene(gap=0.0):
    head = 1.5 + gap
    return [o("bottom", "sphere", [0, 0, 0.4], [0.8, 0.8, 0.8], WHITE), o("middle", "sphere", [0, 0, 1.05], [0.55] * 3, WHITE),
            o("head", "sphere", [0, 0, head], [0.4] * 3, WHITE),
            *[o(f"eye{s}", "sphere", [s * 0.08, -0.18, head + 0.07], [0.05] * 3, BLACK) for s in (-1, 1)],
            o("nose", "cone", [0, -0.3, head], [0.07, 0.25, 0.07], [1.0, 0.5, 0.0]),
            o("hat", "cylinder", [0, 0, head + 0.3], [0.35, 0.35, 0.25], BLACK),
            o("arm", "cube", [0.5, 0, 1.05], [0.5, 0.04, 0.04])]


def without(objs, *names):
    return [x for x in objs if x["name"] not in names]


def test_good_scenes_reach_100():
    for name, scene in (("snowman", snowman_scene()), ("table", table_scene()), ("lighthouse", lighthouse_scene()),
                        ("wheelbarrow", wheelbarrow_scene())):
        assert grade.GRADERS[name](scene) == (100.0, []), name


def test_snowman_gap_costs_contact_and_floating_points():
    score, notes = grade.snowman(snowman_scene(gap=0.2))
    assert score == 70 and "Lücke unter head" in notes


def test_snowman_balls_must_be_round():
    eggs = [{**x, "size": [x["size"][0] / 2, x["size"][1] / 2, x["size"][2]]} if x["kind"] == "sphere" else x for x in snowman_scene()]
    assert "Kugeln sind verzerrt" in grade.snowman(eggs)[1]


def test_snowman_may_have_a_long_nose_but_a_scarf_is_none():
    scene = without(snowman_scene(), "nose")
    assert grade.snowman(scene + [o("nose", "cone", [0, -0.4, 1.5], [0.07, 0.5, 0.07], [1.0, 0.5, 0.0])]) == (100.0, [])
    scarf = o("scarf", "cylinder", [0, -0.02, 1.35], [0.4, 0.4, 0.1], RED)
    assert "keine orange Nase vorn am Kopf" in grade.snowman(scene + [scarf])[1]


def test_open_lid_is_not_taken_for_the_chest():
    brown = [0.5, 0.25, 0.1]
    body = o("truhe", "cube", (0, 0, 0.15), (0.4, 0.2, 0.3), brown, verts=16)
    lid = o("deckel", "cube", (0, 0.2, 0.43), (0.4, 0.35, 0.29), brown)  # tilted: larger bounding box than the body
    lock = o("schloss", "sphere", (0, -0.12, 0.15), (0.05, 0.05, 0.05), [1, 0.84, 0])
    assert grade.chest([body, lid, lock]) == (100.0, [])


def test_table_faults():
    assert grade.table(table_scene(back=-1))[0] == 85  # backrests between seat and table
    three = grade.table(table_scene(sides=((1, 0), (-1, 0), (0, 1))))
    assert three[0] < 90 and "3 frei stehende Stühle statt 4" in three[1]
    assert grade.table(furniture("table", 0, 0, 1.2, 0.75))[0] <= 35  # no chairs at all
    lifted = table_scene()
    for x in lifted[:5]:
        x["bbox_min"][2] += 0.3
        x["bbox_max"][2] += 0.3
    assert grade.table(lifted)[0] < 60


def test_lighthouse_faults():
    good = lighthouse_scene()
    assert grade.lighthouse(without(good, "door"))[0] == 85
    assert grade.lighthouse(without(good, "roof"))[0] == 90
    assert grade.lighthouse(without(good, "gallery"))[0] < 85  # lamp also loses contact
    plain = [{**x, "color": WHITE} if x["name"].startswith("ring") else x for x in good]
    assert grade.lighthouse(plain)[0] == 75
    assert grade.lighthouse([])[0] == 0


def test_wheelbarrow_faults():
    good = wheelbarrow_scene()
    assert grade.wheelbarrow(without(good, "wheel"))[0] == 75
    assert grade.wheelbarrow(without(good, "handle1"))[0] == 80
    assert grade.wheelbarrow(without(good, "leg-1", "leg1"))[0] == 85
    flat = [{**x, "size": [0.4, 0.4, 0.1], "bbox_min": [-0.2, -0.8, 0.0], "bbox_max": [0.2, -0.4, 0.1]}
            if x["name"] == "wheel" else x for x in good]
    assert grade.wheelbarrow(flat)[0] <= 75  # wheel lying on its side


def test_dev_and_test_tasks_do_not_overlap():
    assert not set(grade.DEV_TASKS) & set(grade.TEST_TASKS)
    assert set(grade.DEV_TASKS) | set(grade.TEST_TASKS) == set(grade.GRADERS)


def test_cream_is_white():
    assert grade._hue([0.87, 0.84, 0.74]) == "white" and grade._hue([0.9, 0.8, 0.2]) == "yellow"
