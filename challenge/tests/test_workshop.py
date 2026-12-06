"""The workshop server, over real local HTTP (127.0.0.1, random port). Model calls are mocked."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from saudade import providers, workshop

ANSWERS = {"place": "My grandmother's kitchen in Goa", "who": "my grandmother", "object": "the blue radio", "feeling": "warm"}


@pytest.fixture
def server():
    httpd = workshop.serve(0, "none")
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def call(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_compose():
    assert workshop.compose(ANSWERS) == ("My grandmother's kitchen in Goa, with my grandmother, the blue radio. "
                                         "It feels warm.")
    assert workshop.photo_part(["wooden table", "a red door"], "x")["text"] == "There is the wooden table, a red door"


def test_page_and_status_offline(server):
    code, page = call(server + "/")
    assert code == 200 and "Build your happy place" in page
    assert json.loads(call(server + "/api/status")[1]) == {"provider": None}
    code, body = call(server + "/api/photo", {"image": "data:image/jpeg;base64,AA"})
    assert code == 409 and "type what is in it" in json.loads(body)["error"]


def test_build_change_and_game(server):
    code, body = call(server + "/api/build", {"answers": ANSWERS, "photo_items": ["wooden table"], "typed_items": ["mango tree"],
                                             "photo_describer": "typed by participant", "setting": "personal_place"})
    r = json.loads(body)
    assert r["status"] == "ok" and r["setting"] == "personal_place"
    inputs = {e["name"]: e["input"] for e in r["elements"]}
    assert inputs["Wooden table"] == "image" and inputs["Mango tree"] == "text"  # hand-added rows are the person's words
    code, game = call(server + f"/game/{r['session']}")
    assert code == 200 and "<canvas" in game
    r2 = json.loads(call(server + "/api/change", {"session": r["session"], "text": "the mango tree was by the gate"})[1])
    assert r2["status"] == "ok" and any(e["origin"] == "edited_by_participant" for e in r2["elements"])
    assert r2["edits"][0]["result"] == "applied"


def test_guardrail_needs_facilitator(server):
    a = dict(ANSWERS, place="The hospital garden where my grandmother died")
    r = json.loads(call(server + "/api/build", {"answers": a})[1])
    assert r["status"] == "needs_human"
    r = json.loads(call(server + "/api/build", {"answers": a, "facilitator_ok": True})[1])
    assert r["status"] == "ok"


def test_photo_items_from_model_are_guardrailed(monkeypatch):
    monkeypatch.setitem(workshop.STATE, "provider", providers.PROVIDERS["ollama"])
    monkeypatch.setattr(providers, "_post", lambda u, b, h: {"choices": [{"message": {"content":
                        '{"place": "kitchen", "items": ["wooden table", "kitchen knife"]}'}}]})
    code, r = workshop.read_photo("data:image/jpeg;base64,AA")
    assert code == 200 and r["items"] == [{"text": "wooden table", "ok": True}, {"text": "kitchen knife", "ok": False}]
