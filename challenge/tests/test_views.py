"""Round 2: the isometric view, floor textures and the player's facing. The spec drives both views; only the page changes."""
import re
import shutil
import subprocess

import pytest

from saudade.export import TEMPLATE, export_html
from saudade.generate import RuleGenerator
from saudade.loop import build, run_loop
from saudade.verify import TEXTURES, errors, verify

from conftest import KITCHEN, SEA


def codes(spec):
    return {d["code"] for d in errors(verify(spec))}


def page(spec, tmp_path):
    return export_html(spec, tmp_path / "g.html").read_text(encoding="utf-8")


def test_every_known_texture_is_valid_and_exports(good, tmp_path):
    for tex in TEXTURES:
        good["areas"][0]["texture"] = tex
        assert codes(good) == set(), tex
    assert '"texture":"none"' in page(good, tmp_path).replace(" ", "")


def test_unknown_texture_is_an_error_and_the_loop_drops_it(good, tmp_path):
    good["areas"][0]["texture"] = "lava"
    assert codes(good) == {"bad_texture"}
    res = run_loop(good)
    assert res["status"] == "converged" and "texture" not in res["spec"]["areas"][0]


def test_specs_without_textures_still_verify(good):
    assert all("texture" not in a for a in good["areas"]) and codes(good) == set()


def test_page_and_verifier_agree_on_texture_names():
    src = TEMPLATE.read_text(encoding="utf-8")
    drawn = set(re.findall(r"^  (\w+)\((?:x, y)?\) \{", src[src.index("const TEX = {"):src.index("function drawGround")], re.M))
    guessed = set(re.findall(r"/, '(\w+)'\]", src[src.index("const TEXTURES = ["):src.index("S.areas.forEach")]))
    assert drawn == set(TEXTURES) and guessed <= drawn


def test_page_has_a_view_toggle_and_documents_the_arrow_keys(tmp_path):
    html = page(build(SEA, RuleGenerator())["spec"], tmp_path)
    for needed in ('id="bIso"', "v: () =>", "location.hash === '#iso'", "up = up-right", "V: isometric view"):
        assert needed in html
    assert "innerHTML" not in html


def test_the_player_script_is_valid_javascript(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    for memory in (KITCHEN, SEA):
        html = page(build(memory, RuleGenerator())["spec"], tmp_path)
        js = tmp_path / "game.js"
        js.write_text(re.search(r"<script>(.*)</script>", html, re.S).group(1), encoding="utf-8")
        done = subprocess.run([node, "--check", str(js)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr


def test_person_sprite_faces_four_ways_and_walks():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    src = TEMPLATE.read_text(encoding="utf-8")
    fn = src[src.index("function personShapes"):src.index("// Which way is the player looking")]
    out = subprocess.run([node, "-e", fn + "console.log(JSON.stringify([personShapes(true,0,0), personShapes(false,0,0), personShapes(true,1,0),"
                          "personShapes(true,-1,0), personShapes(true,0,Math.PI/2), personShapes(true,0,-Math.PI/2)]))"],
                         capture_output=True, text=True, check=True).stdout
    import json
    front, back, right, left, step_a, step_b = json.loads(out)
    eyes = lambda shapes: [sh for sh in shapes if sh[0] == "#111" and sh[3:] == [1, 1]]
    assert len(eyes(front)) == 2 and eyes(back) == []     # we see a face from the front only
    assert right != left and right != front               # looking sideways changes the picture
    assert step_a != step_b and step_a != front           # each foot lifts in turn while walking
    assert legs_equal_when_standing(front)


def legs_equal_when_standing(shapes):
    legs = [sh for sh in shapes if sh[0] == "#2b3a55"]    # trousers: both legs the same length when standing still
    return len(legs) == 2 and legs[0][4] == legs[1][4]
