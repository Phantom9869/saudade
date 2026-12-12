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
    ("I was scared of the attic", "ok"),  # fear is noted, not blocked (see test_guardrail_config.py)
    ("My grandfather died in the winter", "ok"),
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


def test_escalated_memory_waits_for_a_moderator_before_generation():
    memory = "My uncle hit me in that house, but the mango tree in the yard was my hiding place"
    assert build(memory, RuleGenerator())["status"] == "needs_human"
    assert build(memory, RuleGenerator(), approve_flagged=True)["status"] == "ok"


def test_redirect_never_generates():
    assert build("A game where we stab the monsters with knives", RuleGenerator())["status"] == "redirect"


def test_small_labelled_set_numbers():
    """Self-made set of 52 (see tests/data/guardrail_cases.json): pins the reported numbers, incl. known misses."""
    r, base = score(True), score(False)
    assert r["n"] == 52
    assert (r["exact_match"], r["flag_tp"], r["flag_fp"], r["flag_fn"]) == (50, 11, 1, 1)
    assert base["exact_match"] == 42 and r["exact_match"] > base["exact_match"]
