"""Rule-based noun extraction, including the "-ed" adjective fix."""
from saudade.extract import extract
from saudade.generate import RuleGenerator
from saudade.loop import build


def names(memory):
    return [t["name"] for t in extract(memory)["things"]]


def test_ed_adjective_keeps_the_whole_name():
    # bug found with real photo items: "brown tiled floor" used to become an object called "Brown"
    assert names("There is the brown tiled floor, the blue painted wall.") == ["brown tiled floor", "blue painted wall"]
    assert names("a hand painted kite and the polished table") == ["hand painted kite", "polished table"]


def test_ed_verb_still_ends_the_phrase():
    assert names("the radio played old songs") == ["radio"]
    assert names("the radio played songs") == ["radio"]


def test_photo_items_with_ed_words_build_named_objects():
    spec = build("My aunt's kitchen in Goa, with my aunt, the steel tiffin. There is the brown tiled floor, the carved door",
                 RuleGenerator())["spec"]
    objs = {o["name"] for o in spec["objects"]}
    assert "Brown tiled floor" in objs and "Brown" not in objs


def test_places_people_and_unclassified_words_are_reported():
    ex = extract("The lane where we played cricket, a red kite and uncle's chai stall")
    assert [p["head"] for p in ex["places"]] == ["lane"] and "uncle" in ex["people"]
    assert "cricket" in ex["unclassified"]  # skipped inside a verb clause, and said so
