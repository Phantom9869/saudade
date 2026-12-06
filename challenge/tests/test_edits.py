"""Plain-words changes -> one edit -> the same verify/repair loop."""
import json

import pytest

from saudade import edits, providers
from saudade.export import render_html
from saudade.loop import build
from saudade.generate import RuleGenerator
from saudade.verify import errors, verify

MEM = "My grandmother's kitchen in Goa, with my grandmother, the blue radio. There is the wooden table, the mango tree."


@pytest.fixture
def spec():
    s = build(MEM, RuleGenerator())["spec"]
    s["edits"] = []
    return s


def ok(res):
    assert res["status"] == "ok", res["message"]
    assert not errors(verify(res["spec"]))
    render_html(res["spec"])  # exporter re-checks everything
    return res["spec"]


@pytest.mark.parametrize("text,op", [
    ("the mango tree was by the gate", {"op": "add", "name": "gate", "near": "mango-tree"}),
    ("Move the radio next to the wooden table.", {"op": "move", "target": "blue-radio", "near": "wooden-table"}),
    ("rename Courtyard to Mango orchard", {"op": "rename", "target": "area2", "name": "mango orchard"}),
    ("remove the woven mat", {"op": "remove", "target": "woven-mat"}),
    ("add a swing near the mango tree", {"op": "add", "name": "swing", "near": "mango-tree"}),
    ("can the broom stand next to the mango tree", {"op": "add", "name": "broom", "near": "mango-tree"}),
])
def test_rule_parse(spec, text, op):
    assert edits.rule_parse(text, spec) == op


def test_add_is_logged_with_provenance(spec):
    s = ok(edits.change(spec, "the mango tree was by the gate"))
    gate = next(o for o in s["objects"] if o["id"] == "gate")
    assert gate["provenance"]["origin"] == "edited_by_participant" and gate["provenance"]["change"] == 1
    tree = next(o for o in s["objects"] if o["id"] == "mango-tree")
    assert abs(gate["pos"][0] - tree["pos"][0]) + abs(gate["pos"][1] - tree["pos"][1]) <= 3
    assert s["edits"][0]["result"] == "applied" and s["edits"][0]["how"] == "rules"


def test_rename_memory_element_is_reported_not_lost(spec):
    s = ok(edits.change(spec, "rename the wooden table to ammas table"))
    assert any(d["reason"].startswith("renamed by participant") for d in s["dropped"])
    assert s["fidelity"]["ok"]


def test_goal_cannot_be_removed(spec):
    res = edits.change(spec, "remove the blue radio")
    assert res["status"] == "refused" and res["spec"] is spec


def test_guardrail_and_unknown(spec):
    assert edits.change(spec, "add a knife near the table")["status"] == "guardrail"
    assert edits.change(spec, "make it nicer")["status"] == "not_understood"
    assert [e["result"] for e in spec["edits"]] == ["guardrail_redirect", "not_understood"]


def test_forged_participant_provenance_is_caught(spec):
    spec["objects"][-1]["provenance"] = {"origin": "edited_by_participant", "source": "never typed", "status": "adopted"}
    assert "false_provenance" in {d["code"] for d in verify(spec)}


def test_unplayable_change_keeps_old_world(spec, monkeypatch):
    monkeypatch.setattr(edits, "run_loop", lambda s, max_attempts=5: {"status": "escalated", "attempts": [{"attempt": 1}]})
    res = edits.change(spec, "add a swing near the mango tree")
    assert res["status"] == "escalated" and res["spec"] is spec
    assert not any(o["id"] == "swing" for o in spec["objects"])


def _answer(content):
    return {"choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]}


def test_model_edit_used_when_valid(spec, monkeypatch):
    monkeypatch.setattr(providers, "_post", lambda u, b, h: _answer('{"op":"move","target":"blue-radio","near":"mango-tree"}'))
    op, how = edits.interpret("can the radio sit under the mango tree", spec, providers.PROVIDERS["ollama"])
    assert op == {"op": "move", "target": "blue-radio", "near": "mango-tree"} and how.startswith("ollama")


def test_model_cannot_invent_words(spec, monkeypatch):
    monkeypatch.setattr(providers, "_post", lambda u, b, h: _answer('{"op":"add","name":"golden throne","near":null}'))
    op, how = edits.interpret("add a swing", spec, providers.PROVIDERS["ollama"])
    assert op == {"op": "add", "name": "swing", "near": None} and "failed the checks" in how


def test_model_failure_falls_back_to_rules(spec, monkeypatch):
    def down(u, b, h):
        raise providers.ProviderError("could not reach the provider")
    monkeypatch.setattr(providers, "_post", down)
    op, how = edits.interpret("remove the woven mat", spec, providers.PROVIDERS["ollama"])
    assert op["op"] == "remove" and "model call failed" in how


def test_model_cannot_pick_something_not_named(spec, monkeypatch):
    # seen with a real local model: asked to move "the broom" (not in the world), it moved the radio instead
    monkeypatch.setattr(providers, "_post", lambda u, b, h: _answer('{"op":"move","target":"blue-radio","near":"mango-tree"}'))
    op, how = edits.interpret("can the broom stand next to the mango tree", spec, providers.PROVIDERS["ollama"])
    assert op == {"op": "add", "name": "broom", "near": "mango-tree"} and how.startswith("rules") and "failed the checks" in how
