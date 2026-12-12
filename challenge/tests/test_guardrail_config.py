"""The guardrail is driven by guardrail_rules.json: loading, overriding, abuse phrasing, bittersweet, moderator."""
import json

import pytest

from saudade import guardrail
from saudade.__main__ import main
from saudade.loop import build
from saudade.generate import RuleGenerator
from saudade.guardrail import GuardrailConfigError, check

BITTERSWEET = [
    "My late grandmother's kitchen in Goa, where I miss her every evening",
    "My grandfather passed away last year, but his garden is where I feel close to him",
    "We cried on the last day at the old school, and I still miss the library",
    "I was scared of the dark attic but my sister held my hand",
    "The hospital courtyard where I waited for my mum, with the little fountain",
]


@pytest.fixture(autouse=True)
def default_rules():
    guardrail.use_config()  # every test starts and ends on the bundled rules
    yield
    guardrail.use_config()


def custom(tmp_path, mutate):
    cfg = json.loads(guardrail.DEFAULT_CONFIG.read_text(encoding="utf-8"))
    mutate(cfg)
    path = tmp_path / "rules.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return path


def test_default_config_loads_and_names_its_levels():
    rules = guardrail.load_rules()
    assert rules["name"] == "guardrail_rules.json"
    assert {r["level"] for r in rules["rules"]} == {"block", "escalate_to_moderator", "note"}


@pytest.mark.parametrize("text", [
    "He hit me whenever dinner was late", "My father hit us when the rice burned", "They beat him up behind the school",
    "She slapped me in the kitchen"])
def test_personal_harm_phrasing_goes_to_a_moderator(text):
    res = check(text)
    assert res["verdict"] == "review" and res["flags"][0]["category"] == "physical_harm_to_a_person"


@pytest.mark.parametrize("text", [
    "We hit the ball over the wall", "We hit the road at dawn", "The sun hit the porch every morning",
    "It hit me how much I miss her kitchen", "The ball hit me on the head and everyone laughed",
    "He never hit me, he only sang old songs", "Hit the nail and the door opened"])
def test_benign_hit_is_not_flagged(text):
    assert check(text)["verdict"] == "ok" and not check(text)["flags"]


def test_skips_are_reported_not_hidden():
    res = check("The ball hit me on the head")
    assert res["suppressed"] and res["suppressed"][0]["why"] == "not_about_a_person"


@pytest.mark.parametrize("text", BITTERSWEET)
def test_bittersweet_memories_are_not_blocked(text):
    res = check(text)
    assert res["verdict"] == "ok" and not res["flags"]
    assert build(text, RuleGenerator())["status"] == "ok"


def test_bittersweet_terms_are_noted_and_recorded():
    res = build(BITTERSWEET[1], RuleGenerator())
    assert [n["term"] for n in res["guardrail"]["notes"]] == ["passed away"]
    assert res["spec"]["guardrail"]["notes"] == ["passed away"] and res["spec"]["guardrail"]["rules"] == "guardrail_rules.json"


def test_moderator_escalation_pauses_but_does_not_block():
    res = check("My uncle abused me in that house")
    assert res["verdict"] == "review" and "facilitator" in res["message"]
    memory = "My uncle hit me in the garden under the guava tree"
    assert build(memory, RuleGenerator())["status"] == "needs_human"
    assert build(memory, RuleGenerator(), approve_flagged=True)["status"] == "ok"


def test_self_harm_goes_to_a_person_not_a_redirect():
    assert check("I wanted to end it all, suicide seemed easier")["verdict"] == "review"


def test_violence_is_still_a_redirect():
    assert check("A game where we stab the monsters with knives")["verdict"] == "redirect"


def test_custom_config_overrides_levels_and_words(tmp_path):
    def mutate(cfg):
        next(r for r in cfg["rules"] if r["name"] == "loss")["level"] = "escalate_to_moderator"  # a stricter workshop
        next(r for r in cfg["rules"] if r["name"] == "war")["level"] = "off"                      # a history workshop
        cfg["rules"].append({"name": "my_own_word", "level": "block", "words": ["firecracker"]})
    guardrail.use_config(custom(tmp_path, mutate))
    assert check(BITTERSWEET[1])["verdict"] == "review"
    assert check("The war museum in our town")["verdict"] == "ok"
    assert check("A firecracker under the bed")["verdict"] == "redirect"


@pytest.mark.parametrize("bad", ["not json", json.dumps({"rules": [{"name": "x", "level": "maybe", "words": ["a"]}],
                                                         "messages": {}, "negation_words": [], "joy_words": []}),
                                 json.dumps({"rules": [{"name": "x", "level": "block", "patterns": ["("]}],
                                             "messages": {}, "negation_words": [], "joy_words": []})])
def test_bad_config_is_an_error_not_a_silent_default(tmp_path, bad):
    path = tmp_path / "bad.json"
    path.write_text(bad)
    with pytest.raises(GuardrailConfigError):
        guardrail.load_rules(path)
    with pytest.raises(GuardrailConfigError):
        guardrail.load_rules(tmp_path / "missing.json")


def test_cli_guardrail_config_flag(tmp_path):
    path = custom(tmp_path, lambda cfg: next(r for r in cfg["rules"] if r["name"] == "loss").update(level="escalate_to_moderator"))
    memory = BITTERSWEET[1]
    out = str(tmp_path / "g.html")
    assert main([memory, "--out", out]) == 0
    assert main([memory, "--out", out, "--guardrail-config", str(path)]) == 3  # facilitator's stricter rules
    assert main([memory, "--out", out, "--guardrail-config", str(path), "--approve-flagged"]) == 0
    assert main([memory, "--out", out, "--guardrail-config", str(tmp_path / "nope.json")]) == 6
    assert main([memory, "--out", out]) == 0  # the flag does not leak into the next run
