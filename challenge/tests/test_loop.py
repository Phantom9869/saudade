import json
import sys

from saudade.__main__ import main
from saudade.generate import LLMGenerator, RuleGenerator
from saudade.loop import build, review, run_loop
from saudade.repair import repair
from saudade.verify import errors, verify

import pytest
from conftest import KITCHEN, LANE, SEA


@pytest.mark.parametrize("memory", [KITCHEN, LANE, SEA])
def test_loop_repairs_injected_faults_within_cap(memory):
    draft = RuleGenerator().generate(memory, faults=True)
    assert errors(verify(draft)), "the fault option must really break the draft"
    res = run_loop(draft)
    assert res["status"] == "converged"
    assert 2 <= len(res["attempts"]) <= 5
    assert not errors(verify(res["spec"]))


def test_attempts_are_logged_with_error_codes():
    seen = []
    run_loop(RuleGenerator().generate(KITCHEN, faults=True), log=seen.append)
    assert seen[0]["errors"] and seen[-1]["errors"] == []


def test_loop_escalates_instead_of_shipping_when_repair_does_nothing():
    draft = RuleGenerator().generate(KITCHEN, faults=True)
    res = run_loop(draft, repairer=lambda spec, diags: spec)
    assert res["status"] == "escalated" and res["diagnostics"]


def test_loop_respects_attempt_cap():
    calls = []

    def churn(spec, diags):  # changes the spec every time but never fixes it
        calls.append(1)
        spec = json.loads(json.dumps(spec))
        spec["version"] += 1
        return spec

    res = run_loop(RuleGenerator().generate(KITCHEN, faults=True), repairer=churn)
    assert res["status"] == "escalated" and len(res["attempts"]) == 5 and len(calls) == 4


def test_cli_exit_4_and_no_file_when_escalated(tmp_path, monkeypatch):
    import saudade.__main__ as cli
    monkeypatch.setattr(cli, "repair", lambda spec, diags: spec)
    out = tmp_path / "g.html"
    assert main([KITCHEN, "--out", str(out), "--inject-faults"]) == 4
    assert not out.exists()


def test_build_is_deterministic():
    a = build(KITCHEN, RuleGenerator())["spec"]
    b = build(KITCHEN, RuleGenerator())["spec"]
    assert a == b


def test_reject_removes_element_and_reports_it_as_dropped():
    spec = build(KITCHEN, RuleGenerator(), reject=["radio"])["spec"]
    assert all(o["id"] != "radio" for o in spec["objects"])
    assert {"noun": "radio", "reason": "rejected_by_participant"} in spec["fidelity"]["dropped"]


def test_goal_elements_cannot_be_rejected():
    spec = RuleGenerator().generate(KITCHEN)
    with pytest.raises(ValueError):
        review(spec, ["mango-jam"])


def test_adopt_marks_everything_adopted():
    spec = build(KITCHEN, RuleGenerator())["spec"]
    assert all(o["provenance"]["status"] == "adopted" for o in spec["objects"])


def test_llm_hook_output_goes_through_the_same_verifier(tmp_path, monkeypatch):
    """A fake 'model' that returns a broken world: the loop must repair it (or escalate), not trust it."""
    broken = RuleGenerator().generate(KITCHEN, faults=True)
    (tmp_path / "draft.json").write_text(json.dumps(broken))
    script = tmp_path / "fake_llm.py"
    script.write_text("import sys\nsys.stdin.read()\nprint(open(%r).read())\n" % str(tmp_path / "draft.json"))
    monkeypatch.setenv("SAUDADE_LLM_CMD", f"{sys.executable} {script}")
    res = build(KITCHEN, LLMGenerator(), repairer=repair)
    assert res["status"] == "ok" and res["spec"]["generator"] == "llm"
    assert len(res["attempts"]) > 1


def test_cli_exit_codes(tmp_path):
    out = str(tmp_path / "g.html")
    assert main([KITCHEN, "--out", out]) == 0
    assert main(["A game where we stab the monsters with knives", "--out", out]) == 2
    assert main(["My dog died and we buried him under the guava tree in the garden", "--out", out]) == 3
    assert main([KITCHEN, "--out", out, "--reject", "mango-jam"]) == 6


def test_extra_places_are_reported_as_dropped_not_silently_lost():
    memory = "The lane near our home, the garden, the school and the temple: a red kite and a blue bench"
    res = build(memory, RuleGenerator())
    assert res["status"] == "ok"
    reasons = {d["noun"]: d["reason"] for d in res["spec"]["fidelity"]["dropped"]}
    assert reasons and all("more than 3 places" in r for r in reasons.values())
