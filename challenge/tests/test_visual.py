"""Visual layer: optional theme fields in the spec, the visual sensor, and properties of the exported HTML."""
import copy
import re

import pytest

from saudade.export import ExportRefused, TEMPLATE, export_html
from saudade.generate import RuleGenerator, THEMES
from saudade.loop import build, run_loop
from saudade.verify import contrast, errors, verify

from conftest import KITCHEN, SEA


def codes(spec):
    return {d["code"] for d in errors(verify(spec))}


def test_generated_themes_carry_valid_tint_and_accent():
    for memory in (KITCHEN, SEA):
        th = RuleGenerator().generate(memory)["theme"]
        assert re.fullmatch(r"#[0-9a-f]{6}", th["tint"]) and re.fullmatch(r"#[0-9a-f]{6}", th["accent"])
    assert {t for t in THEMES} == {"warm", "sea"}


def test_old_specs_without_new_fields_still_verify_and_export(good, tmp_path):
    del good["theme"]["tint"], good["theme"]["accent"]
    assert codes(good) == set()
    export_html(good, tmp_path / "a.html")
    del good["theme"]  # no theme at all (oldest specs): the game falls back to defaults
    assert codes(good) == set()
    export_html(good, tmp_path / "b.html")


def test_bad_hex_colour_is_an_error(good):
    good["theme"]["bg"] = "dark brown"
    assert codes(good) == {"bad_color"}
    good["theme"]["bg"] = "#2b2118"
    good["theme"]["floor"] = ["#d9b98a"]  # needs two colours
    assert "bad_color" in codes(good)


def test_low_contrast_floor_and_accent_are_errors(good):
    good["theme"]["floor"] = ["#2c2219", "#2b2118"]
    assert "low_contrast" in codes(good)
    good["theme"] = copy.deepcopy(RuleGenerator().generate(KITCHEN)["theme"])
    good["theme"]["accent"] = "#3a3126"
    assert "low_contrast" in codes(good)


def test_contrast_function_matches_known_values():
    assert contrast("#000000", "#ffffff") == pytest.approx(21.0)
    assert contrast("#777777", "#777777") == pytest.approx(1.0)


def test_loop_repairs_a_bad_palette_and_exporter_refuses_it_unrepaired(good, tmp_path):
    good["theme"]["floor"] = ["#2c2219", "#2b2118"]
    with pytest.raises(ExportRefused, match="contrast|too close"):
        export_html(good, tmp_path / "x.html")
    res = run_loop(good)
    assert res["status"] == "converged" and res["spec"]["theme"]["floor"] == THEMES["warm"]["floor"]


def test_exported_page_is_offline_and_accessible(tmp_path):
    html = export_html(build(SEA, RuleGenerator())["spec"], tmp_path / "g.html").read_text(encoding="utf-8")
    assert not re.search(r"https?://", html) and "<script src" not in html and "<link" not in html and "@import" not in html
    for needed in ("aria-live", "aria-pressed", "prefers-reduced-motion", 'name="viewport"', "pointer:coarse", "aria-label"):
        assert needed in html
    assert "innerHTML" not in html  # names from the memory are only ever inserted as text


def test_script_tag_in_a_name_cannot_break_out_of_the_page(good, tmp_path):
    mat = next(o for o in good["objects"] if o["id"] == "woven-mat")  # a system addition, so no memory noun is lost
    mat["name"] = "Mat</script><b>x"
    html = export_html(good, tmp_path / "g.html").read_text(encoding="utf-8")
    assert html.count("</script>") == 1


def test_every_sprite_the_lookup_table_names_exists():
    src = TEMPLATE.read_text(encoding="utf-8")
    sprites = set(re.findall(r"^\s{2}(\w+): \[", src[src.index("const SPRITES"):src.index("const LOOKS")], re.M))
    looks = src[src.index("const LOOKS"):src.index("const spriteName")]  # the word->sprite table and the kind fallbacks
    used = set(re.findall(r"/, '(\w+)'\]", looks)) | set(re.findall(r"(?:host|keepsake|furniture|item|decor): '(\w+)'", looks))
    assert used and used <= sprites, used - sprites
