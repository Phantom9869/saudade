"""Multi-input tests. The describers here are FAKE commands (a script that prints canned text), so these tests prove
the plumbing (adapter -> guardrail -> extraction -> loop -> provenance), not real vision or speech quality."""
import json
import shutil
import subprocess
import sys

import pytest

from saudade.__main__ import main
from saudade.export import export_html
from saudade.generate import RuleGenerator
from saudade.inputs import InputError, describe
from saudade.loop import build

from conftest import KITCHEN

FAKE = """import sys
name = sys.argv[-1]
canned = {"pic.png": "A red kite and a wooden bench in a sunny garden.",
          "bad.png": "A man with a gun and blood on the floor.",
          "tears.png": "People laughing until they cried at a picnic table.",
          "talk.wav": "Grandfather's workshop with a green lamp.",
          "frame": "A small boat on a quiet lake."}
key = next((k for k in canned if name.endswith(k) or k in name), None)
if key is None:
    sys.exit(1)
print(canned[key])
"""


@pytest.fixture
def fake(tmp_path, monkeypatch):
    script = tmp_path / "fake_describer.py"
    script.write_text(FAKE)
    monkeypatch.setenv("SAUDADE_VISION_CMD", f"{sys.executable} {script}")
    monkeypatch.setenv("SAUDADE_ASR_CMD", f"{sys.executable} {script}")
    for n in ("pic.png", "bad.png", "tears.png", "talk.wav"):
        (tmp_path / n).write_bytes(b"x")  # contents are never read by the fake
    return tmp_path


def test_image_without_describer_fails_clearly(tmp_path, monkeypatch):
    monkeypatch.delenv("SAUDADE_VISION_CMD", raising=False)
    (tmp_path / "pic.png").write_bytes(b"x")
    with pytest.raises(InputError, match="SAUDADE_VISION_CMD"):
        describe("image", tmp_path / "pic.png")
    assert main([KITCHEN, "--image", str(tmp_path / "pic.png"), "--out", str(tmp_path / "g.html")]) == 6
    assert not (tmp_path / "g.html").exists()


def test_audio_narration_without_asr_fails_clearly(tmp_path, monkeypatch):
    monkeypatch.delenv("SAUDADE_ASR_CMD", raising=False)
    (tmp_path / "talk.wav").write_bytes(b"x")
    with pytest.raises(InputError, match="SAUDADE_ASR_CMD"):
        describe("narration", tmp_path / "talk.wav")


def test_missing_file_and_empty_description_fail(fake, monkeypatch):
    with pytest.raises(InputError, match="not found"):
        describe("image", fake / "nope.png")
    (fake / "empty.png").write_bytes(b"x")
    with pytest.raises(InputError):  # fake exits 1 for unknown names: tool failure is reported, not hidden
        describe("image", fake / "empty.png")


def test_transcript_txt_is_read_directly_without_any_command(tmp_path, monkeypatch):
    monkeypatch.delenv("SAUDADE_ASR_CMD", raising=False)
    (tmp_path / "t.txt").write_text("We sat on the porch swing with a jug of lemonade.")
    d = describe("narration", tmp_path / "t.txt")
    assert d["text"].startswith("We sat") and d["describer"] == "transcript file"


def test_text_plus_image_plus_narration_builds_and_tags_sources(fake, tmp_path):
    (tmp_path / "t.txt").write_text("My grandfather's workshop smelled of sawdust.")
    parts = [describe("image", fake / "pic.png"), describe("narration", tmp_path / "t.txt")]
    res = build("The lane outside my childhood home: a neem tree", RuleGenerator(), inputs=parts)
    assert res["status"] == "ok"
    spec = res["spec"]
    by_name = {o["name"].lower(): o["provenance"] for o in spec["objects"]}
    assert by_name["neem tree"]["input"] == "text"
    assert by_name["red kite"]["input"] == "image"
    assert [i["kind"] for i in spec["inputs"]] == ["text", "image", "narration"]
    assert spec["fidelity"]["ok"]


def test_image_only_works_when_text_is_empty(fake):
    res = build("", RuleGenerator(), inputs=[describe("image", fake / "pic.png")])
    assert res["status"] == "ok" and res["spec"]["setting"] in ("personal_place", "real_place")
    assert all(o["provenance"].get("input") == "image" for o in res["spec"]["objects"] if o["provenance"]["origin"] == "from_memory")


def test_guardrail_runs_on_image_description(fake):
    res = build(KITCHEN, RuleGenerator(), inputs=[describe("image", fake / "bad.png")])
    assert res["status"] == "redirect"
    assert {f["input"] for f in res["guardrail"]["flags"]} == {"image"}  # typed text was fine; the picture was not


def test_guardrail_context_rules_apply_to_descriptions(fake):
    res = build(KITCHEN, RuleGenerator(), inputs=[describe("image", fake / "tears.png")])
    assert res["status"] == "ok"  # "laughing until they cried" is suppressed, as for typed text


def test_flagged_narration_needs_human_then_passes(tmp_path):
    (tmp_path / "t.txt").write_text("My dog died and we buried him under the guava tree in the garden.")
    parts = [describe("narration", tmp_path / "t.txt")]
    assert build(KITCHEN, RuleGenerator(), inputs=parts)["status"] == "needs_human"
    assert build(KITCHEN, RuleGenerator(), inputs=parts, approve_flagged=True)["status"] == "ok"


def test_exporter_rechecks_every_input_text(fake, tmp_path):
    spec = build(KITCHEN, RuleGenerator(), inputs=[describe("image", fake / "pic.png")])["spec"]
    spec["memory"] += " Someone had a gun."
    from saudade.export import ExportRefused
    with pytest.raises(ExportRefused):
        export_html(spec, tmp_path / "x.html")


def test_cli_text_default_path_has_text_tag_only(tmp_path):
    out, js = tmp_path / "g.html", tmp_path / "s.json"
    assert main([KITCHEN, "--out", str(out), "--json", str(js)]) == 0
    spec = json.loads(js.read_text())
    assert {o["provenance"].get("input") for o in spec["objects"] if o["provenance"]["origin"] == "from_memory"} == {"text"}


def test_cli_with_image_and_narration(fake, tmp_path):
    (tmp_path / "t.txt").write_text("Grandmother's kitchen in Goa, with a blue table and mango jam.")
    out, js = tmp_path / "g.html", tmp_path / "s.json"
    code = main(["--image", str(fake / "pic.png"), "--narration", str(tmp_path / "t.txt"), "--out", str(out),
                 "--json", str(js), "--inject-faults"])
    assert code == 0 and out.exists()
    kinds = {o["provenance"].get("input") for o in json.loads(js.read_text())["objects"]}
    assert {"image", "narration"} <= kinds


def test_no_input_at_all_is_an_error(capsys):
    with pytest.raises(SystemExit):
        main([])


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg not installed")
def test_video_frames_sampled_with_ffmpeg_then_described_by_fake_command(fake, tmp_path):
    video = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=duration=4:size=160x120:rate=5",
                    str(video)], check=True)
    # the fake describer matches on the frame file name ("frame0.jpg"... contains "frame")
    d = describe("video", video)
    assert d["text"] == "A small boat on a quiet lake." and "4 frames" in d["describer"]
    res = build("", RuleGenerator(), inputs=[d])
    assert res["status"] == "ok" and res["spec"]["inputs"][0]["kind"] == "video"


def test_video_without_ffmpeg_fails_clearly(fake, tmp_path, monkeypatch):
    (tmp_path / "clip.mp4").write_bytes(b"x")
    monkeypatch.setenv("PATH", "")
    with pytest.raises(InputError, match="ffmpeg"):
        describe("video", tmp_path / "clip.mp4")


def test_cli_text_plus_image_prints_and_stores_inputs(fake, tmp_path, capsys):
    js = tmp_path / "s.json"
    assert main([KITCHEN, "--image", str(fake / "pic.png"), "--out", str(tmp_path / "g.html"), "--json", str(js)]) == 0
    assert "inputs:" in capsys.readouterr().out
    assert [i["kind"] for i in json.loads(js.read_text())["inputs"]] == ["text", "image"]
