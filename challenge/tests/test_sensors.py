from saudade.spec import solve
from saudade.verify import errors, verify

from conftest import KITCHEN


def codes(spec):
    return {d["code"] for d in errors(verify(spec))}


def obj(spec, oid):
    return next(o for o in spec["objects"] if o["id"] == oid)


def test_good_draft_has_no_errors_and_is_solvable(good):
    assert codes(good) == set()
    assert solve(good)


def test_layout_object_overlap(good):
    obj(good, "radio")["pos"] = list(obj(good, "blue-table")["pos"])
    assert "overlap" in codes(good)


def test_layout_out_of_bounds_and_outside_area(good):
    obj(good, "radio")["pos"] = [99, 99]
    assert "out_of_bounds" in codes(good)
    obj(good, "radio")["pos"] = [13, 1]  # on the wall column between areas
    assert "outside_area" in codes(good)


def test_layout_area_overlap(good):
    good["areas"][1]["rect"][0] = 5
    assert "area_overlap" in codes(good)


def test_collision_spawn_door_and_target(good):
    obj(good, "radio")["pos"] = good["spawn"]
    assert "spawn_blocked" in codes(good)
    good["objects"].append({"id": "x", "name": "X", "kind": "decor", "area": "area1", "pos": good["doors"][0]["pos"],
                            "size": [1, 1], "solid": True,
                            "provenance": {"origin": "added_by_system", "source": "t", "status": "pending"}})
    assert "door_blocked" in codes(good)


def test_playability_unreachable_keepsake_and_anti_trap(good):
    kp = obj(good, "mango-jam")
    kx, ky = kp["pos"]
    kp["pos"] = [good["areas"][1]["rect"][0], good["areas"][1]["rect"][1]]
    cx, cy = kp["pos"]
    for i, (dx, dy) in enumerate(((1, 0), (0, 1))):
        good["objects"].append({"id": f"w{i}", "name": "Wall", "kind": "decor", "area": "area2", "pos": [cx + dx, cy + dy],
                                "size": [1, 1], "solid": True,
                                "provenance": {"origin": "added_by_system", "source": "t", "status": "pending"}})
    found = codes(good)
    assert "unreachable" in found
    assert solve(good) is None


def test_anti_trap_sealed_pocket_without_goal_inside(good):
    # wall in a free corner cell of area1 (not the keepsake): pocket, but game still finishable
    x0, y0 = good["areas"][0]["rect"][:2]
    good["spawn"] = [x0 + 3, y0 + 9]
    for i, (dx, dy) in enumerate(((1, 0), (0, 1))):
        good["objects"].append({"id": f"p{i}", "name": "Pot", "kind": "decor", "area": "area1", "pos": [x0 + dx, y0 + dy],
                                "size": [1, 1], "solid": True,
                                "provenance": {"origin": "added_by_system", "source": "t", "status": "pending"}})
    found = codes(good)
    assert "sealed_pocket" in found and "unreachable" not in found


def test_content_safety_flags_unsafe_names(good):
    obj(good, "radio")["name"] = "Bloody knife"
    assert "unsafe_text" in codes(good)


def test_provenance_claim_must_trace_to_memory(good):
    obj(good, "radio")["provenance"]["source"] = "spaceship"
    assert "false_provenance" in codes(good)


def test_malformed_spec_reports_schema_instead_of_crashing():
    assert codes({"memory": KITCHEN}) == {"schema"}
