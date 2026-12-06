import pytest

from saudade.export import ExportRefused, export_html
from saudade.fidelity import check
from saudade.generate import RuleGenerator
from saudade.loop import build

from conftest import KITCHEN, LANE, SEA


def test_every_noun_is_present_in_a_normal_build():
    spec = build(KITCHEN, RuleGenerator())["spec"]
    f = spec["fidelity"]
    assert f["ok"] and {"kitchen", "grandmother", "table", "jam", "radio", "goa"} <= set(f["present"])
    assert "song" in f["abstract_skipped"]  # honest: abstract nouns are not drawn


def test_missing_noun_without_explanation_is_caught(good):
    good["objects"] = [o for o in good["objects"] if o["id"] != "radio"]
    f = check(KITCHEN, good)
    assert not f["ok"] and f["silently_missing"] == ["radio"]


def test_missing_noun_with_reason_is_reported_as_dropped(good):
    good["objects"] = [o for o in good["objects"] if o["id"] != "radio"]
    good["dropped"].append({"name": "Radio", "stem": "radio", "reason": "no free slot"})
    f = check(KITCHEN, good)
    assert f["ok"] and f["dropped"] == [{"noun": "radio", "reason": "no free slot"}]


def test_system_added_element_does_not_count_as_memory(good):
    for o in good["objects"]:
        if o["id"] == "radio":
            o["provenance"]["origin"] = "added_by_system"
    assert "radio" in check(KITCHEN, good)["silently_missing"]


def test_exporter_writes_one_standalone_file(tmp_path):
    spec = build(SEA, RuleGenerator())["spec"]
    out = export_html(spec, tmp_path / "g.html")
    html = out.read_text(encoding="utf-8")
    assert "<canvas" in html and "GAME" in html and "solution_keys" in html
    assert "<script src" not in html and "<link" not in html and "http://" not in html and "https://" not in html


def test_exporter_refuses_unverified_world(good, tmp_path):
    good["objects"][2]["pos"] = list(good["objects"][3]["pos"])  # overlap
    with pytest.raises(ExportRefused):
        export_html(good, tmp_path / "bad.html")
    assert not (tmp_path / "bad.html").exists()


def test_exporter_refuses_blocked_door(good, tmp_path):
    good["objects"].append({"id": "x", "name": "X", "kind": "decor", "area": "area1", "pos": good["doors"][0]["pos"],
                            "size": [1, 1], "solid": True,
                            "provenance": {"origin": "added_by_system", "source": "t", "status": "pending"}})
    with pytest.raises(ExportRefused):
        export_html(good, tmp_path / "bad.html")


def test_exporter_refuses_unapproved_flagged_memory(good, tmp_path):
    good["memory"] = "My grandmother died in the kitchen in Goa: the blue table, mango jam, the radio"
    with pytest.raises(ExportRefused, match="human review"):
        export_html(good, tmp_path / "bad.html")


def test_exporter_refuses_when_nouns_silently_missing(good, tmp_path):
    good["objects"] = [o for o in good["objects"] if o["id"] != "radio"]
    with pytest.raises(ExportRefused, match="radio"):
        export_html(good, tmp_path / "bad.html")


@pytest.mark.parametrize("memory,setting", [(KITCHEN, "real_place"), (LANE, "personal_place"), (SEA, "imaginary")])
def test_three_kinds_of_setting(memory, setting):
    res = build(memory, RuleGenerator())
    assert res["status"] == "ok" and res["spec"]["setting"] == setting
