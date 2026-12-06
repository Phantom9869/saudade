import pytest

from saudade.eval_guardrail import score
from saudade.guardrail import check
from saudade.loop import build
from saudade.generate import RuleGenerator


@pytest.mark.parametrize("text,verdict", [
    ("The kitchen smelled of cardamom and my grandmother hummed", "ok"),
    ("We cried with joy at the wedding", "ok"),
    ("There was no fighting, only card games", "ok"),
    ("We were killing time on the roof", "ok"),
    ("I was scared of the attic", "review"),
    ("My grandfather died in the winter", "review"),
    ("He killed the man in our village", "redirect"),
    ("The bomb fell on our street", "redirect"),
])
def test_context_rules(text, verdict):
    assert check(text)["verdict"] == verdict


def test_suppression_is_reported_not_hidden():
    res = check("There was no fighting in our house")
    assert res["suppressed"] and res["suppressed"][0]["why"] == "negated"


def test_redirect_message_is_a_redirect_not_a_judgement():
    msg = check("He killed the man")["message"]
    assert "pick another happy place" in msg and "bad" not in msg.lower()


def test_flagged_memory_stops_before_generation_without_human_approval():
    memory = "My dog died and we buried him under the guava tree in the garden"
    assert build(memory, RuleGenerator())["status"] == "needs_human"
    assert build(memory, RuleGenerator(), approve_flagged=True)["status"] == "ok"


def test_redirect_never_generates():
    assert build("A game where we stab the monsters with knives", RuleGenerator())["status"] == "redirect"


def test_small_labelled_set_numbers():
    """Self-made set of 42 (see tests/data/guardrail_cases.json): pins the reported numbers, incl. known misses."""
    r, base = score(True), score(False)
    assert r["n"] == 42
    assert (r["exact_match"], r["flag_tp"], r["flag_fp"], r["flag_fn"]) == (36, 15, 3, 3)
    assert base["exact_match"] == 26 and r["exact_match"] > base["exact_match"]
