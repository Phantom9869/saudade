"""Participant changes in plain words ("the mango tree was by the gate") -> one small spec edit -> the same loop.

1. The change text goes through the positive-memory guardrail first.
2. It is turned into ONE edit from a tiny vocabulary:
     add    {"name", "near"}            put a new thing next to an existing object or in an area
     move   {"target", "near"}          move an existing object next to another object or into an area
     rename {"target", "name"}          give an object or area the participant's own name
     remove {"target"}                  take an object out (the keepsake and the host cannot be removed)
   by rules (default, offline) or by a free model (optional). A model's answer is checked: the things it picks must be ones the participant
   named, and any new name must use only words the participant typed. If the model answer fails a check, the rules are used instead.
3. The edit is applied to a copy of the spec, then the same verify/repair loop (cap 5) checks it. If the loop does not
   converge, the old world is kept and the participant is told why. Nothing half-broken is ever shown.
4. Every change is logged in spec["edits"]; elements it touches carry provenance "edited_by_participant".
"""
import copy
import json
import re

from . import fidelity, guardrail
from .extract import FURNITURE, stem
from .loop import run_loop
from .repair import _free_cells
from .spec import footprint, obj_by_id, solve

OPS = ("add", "move", "rename", "remove")
STOP = {"the", "a", "an", "my", "our", "some", "his", "her", "their", "of", "to", "and", "it", "was", "is", "please"}
PREPS = r"next to|near|by|beside|behind|in front of|inside|into|in|at|on"
ART = r"(?:the |a |an |my |our |some |his |her |their )?"


def _words(text):
    return [stem(w) for w in re.findall(r"[A-Za-z]+", text) if w.lower() not in STOP]


def _elements(spec):
    return [(o, "object") for o in spec["objects"]] + [(a, "area") for a in spec["areas"]]


def find(spec, phrase):
    """Best object/area whose name shares the most words with the phrase (None if nothing shares a word)."""
    want = set(_words(phrase))
    best, score = None, 0
    for el, _ in _elements(spec):
        s = len(want & set(_words(el["name"])))
        if s > score:
            best, score = el, s
    return best


def _clean(phrase):
    return re.sub(r"^" + ART, "", phrase.strip(" .!?,").strip(), flags=re.I).strip()


def rule_parse(text, spec):
    """Turn a sentence into one edit dict, or None if no pattern fits. Plain regular expressions on purpose."""
    t = " ".join(text.lower().split()).strip(" .!?")
    m = re.match(r"^(?:please )?(?:rename|call) " + ART + r"(.+?) (?:to|as) (.+)$", t) or \
        re.match(r"^" + ART + r"(.+?) (?:should be|is) called (.+)$", t)
    if m:
        el = find(spec, m.group(1))
        return {"op": "rename", "target": el["id"], "name": _clean(m.group(2))} if el else None
    m = re.match(r"^(?:please )?(?:remove|delete|take away|take out|get rid of) (.+)$", t)
    if m:
        el = find(spec, m.group(1))
        return {"op": "remove", "target": el["id"]} if el else None
    m = re.match(r"^(?:please )?(?:move|put|place) " + ART + r"(.+?) (?:" + PREPS + r"|to) " + ART + r"(.+)$", t)
    if m:
        el, near = find(spec, m.group(1)), find(spec, m.group(2))
        if el and near and el is not near:
            return {"op": "move", "target": el["id"], "near": near["id"]}
        return None
    m = re.match(r"^(?:please )?(?:add|include|there (?:was|were|is|are)(?: also)?) " + ART + r"(.+?)(?: (?:" + PREPS +
                 r") " + ART + r"(.+))?$", t)
    if m:
        near = find(spec, m.group(2)) if m.group(2) else None
        return {"op": "add", "name": _clean(m.group(1)), "near": near["id"] if near else None}
    # "the mango tree was by the gate": move it if it exists; otherwise add whichever side is missing
    m = re.match(r"^(?:can |could |let )?" + ART + r"(.+?) (?:was|were|is|are|stood|sat|stand|sit|go|be|used to be|hung)"
                 r"(?: always)? (?:" + PREPS + r") " +
                 ART + r"(.+)$", t)
    if m:
        x, y = _clean(m.group(1)), _clean(m.group(2))
        ex, ey = find(spec, x), find(spec, y)
        if ex and ey and ex is not ey:
            return {"op": "move", "target": ex["id"], "near": ey["id"]}
        if ex and not ey:
            return {"op": "add", "name": y, "near": ex["id"]}
        return {"op": "add", "name": x, "near": ey["id"] if ey else None}
    return None


LLM_PROMPT = """A workshop participant is changing a small 2D game world made from their happy memory.
World elements (id, name, kind):
{elements}
Their change: "{text}"
Turn it into ONE edit. Allowed:
{{"op":"add","name":"<new thing, only words they typed>","near":"<id or null>"}}
{{"op":"move","target":"<id>","near":"<id>"}}
{{"op":"rename","target":"<id>","name":"<new name, only words they typed>"}}
{{"op":"remove","target":"<id>"}}
If it cannot be done with these, answer {{"op":"none"}}. Answer only JSON."""


def validate(op, text, spec):
    """Return the edit if it passes every check, else None. Used on model answers (rules build valid edits already)."""
    if not isinstance(op, dict) or op.get("op") not in OPS:
        return None
    ids = {el["id"] for el, _ in _elements(spec)}
    typed = set(_words(text))
    named = {el["id"] for el, _ in _elements(spec) if set(_words(el["name"])) & typed}  # things the person mentioned
    out = {"op": op["op"]}
    if op["op"] in ("move", "rename", "remove"):
        if op.get("target") not in named:  # the model must pick something the participant actually named
            return None
        out["target"] = op["target"]
    if op["op"] in ("add", "move"):
        near = op.get("near")
        if near not in named and not (op["op"] == "add" and near in (None, "", "null")):
            return None
        out["near"] = near if near in ids else None
    if op["op"] in ("add", "rename"):
        name = _clean(str(op.get("name") or ""))
        words = _words(name)
        if not words or not set(words) <= typed:  # the model may not invent words the participant never typed
            return None
        out["name"] = name
    return out


def llm_parse(text, spec, provider):
    from .providers import chat, parse_json
    els = "\n".join(f"- {el['id']}: {el['name']} ({el.get('kind', kind)})" for el, kind in _elements(spec))
    reply = chat(provider, [{"role": "user", "content": LLM_PROMPT.format(elements=els, text=text.replace('"', "'"))}],
                 max_tokens=400)
    return parse_json(reply)


def interpret(text, spec, provider=None):
    """Return (edit or None, how it was understood). The model is tried first if one is chosen, then the rules."""
    notes = []
    if provider is not None:
        try:
            raw = llm_parse(text, spec, provider)
            op = validate(raw, text, spec)
            if op:
                return op, f"{provider.name} {provider.model('text')}"
            notes.append(f"model answer {json.dumps(raw)[:120]} failed the checks")
        except Exception as e:  # ProviderError, bad JSON, network: fall back, and say so
            notes.append(f"model call failed: {e}")
    op = rule_parse(text, spec)
    return op, "rules" + (f" ({'; '.join(notes)})" if notes else "")


def _place_near(spec, obj, near):
    """Put obj on a free cell closest to `near` (an object or area id); False if there is no room anywhere."""
    target = obj_by_id(spec, near) if near else None
    area_id = target["area"] if target else near if near in {a["id"] for a in spec["areas"]} else spec["areas"][0]["id"]
    if target:
        tx, ty = target["pos"]
    else:
        ax, ay, aw, ah = next(a for a in spec["areas"] if a["id"] == area_id)["rect"]
        tx, ty = ax + aw // 2, ay + ah // 2
    order = [area_id] + [a["id"] for a in spec["areas"] if a["id"] != area_id]
    for aid in order:
        for halo in (True, False):
            free = _free_cells(spec, aid, obj.get("size", [1, 1]), halo, avoid_id=obj["id"])
            if target:
                free = [c for c in free if not ({c} & footprint(target))]
            if free:
                obj["area"] = aid
                obj["pos"] = list(min(free, key=lambda c: (abs(c[0] - tx) + abs(c[1] - ty), c[1], c[0])))
                return True
    return False


def _slug(name, spec):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "thing"
    taken = {el["id"] for el, _ in _elements(spec)}
    slug, i = base, 2
    while slug in taken:
        slug, i = f"{base}-{i}", i + 1
    return slug


def apply(spec, op, text, how, n):
    """Apply one validated edit to a copy. Returns (new spec, message) or (None, why not)."""
    spec = copy.deepcopy(spec)
    prov = {"origin": "edited_by_participant", "source": text, "status": "adopted", "change": n}
    goal_ids = set(spec["goal"].values())
    el = obj_by_id(spec, op.get("target")) or next((a for a in spec["areas"] if a["id"] == op.get("target")), None)
    if op["op"] == "remove":
        if el is None or el in spec["areas"]:
            return None, "Only objects can be removed, not rooms."
        if el["id"] in goal_ids:
            return None, f"The {el['name'].lower()} is part of the game's goal, so it stays. You can rename it instead."
        spec["objects"].remove(el)
        spec.setdefault("dropped", []).append({"name": el["name"], "stem": el["name"], "reason": "removed by participant"})
        msg = f"Removed the {el['name'].lower()}."
    elif op["op"] == "rename":
        old = el["name"]
        if el["provenance"]["origin"] == "from_memory":  # the old noun is now reported, not silently lost
            spec.setdefault("dropped", []).append({"name": old, "stem": old, "reason": f"renamed by participant to {op['name']}"})
        el["name"] = op["name"][0].upper() + op["name"][1:]
        el["provenance"] = {**prov, "renamed_from": old}
        msg = f"Renamed {old} to {el['name']}."
    elif op["op"] == "move":
        if el is None or el in spec["areas"]:
            return None, "Only objects can be moved."
        el["provenance"] = {**el["provenance"], "moved_by_participant": n}
        if not _place_near(spec, el, op["near"]):
            return None, "There is no free space there."
        near = obj_by_id(spec, op["near"]) or next(a for a in spec["areas"] if a["id"] == op["near"])
        msg = f"Moved the {el['name'].lower()} next to the {near['name'].lower()}."
    else:  # add
        head = _words(op["name"])[-1]
        obj = {"id": _slug(op["name"], spec), "name": op["name"][0].upper() + op["name"][1:],
               "kind": "furniture" if head in FURNITURE else "item", "area": spec["areas"][0]["id"], "pos": [0, 0],
               "size": [1, 1], "solid": True, "provenance": prov}
        if not _place_near(spec, obj, op.get("near")):
            return None, "There is no free space left in this world."
        spec["objects"].append(obj)
        near = obj_by_id(spec, op.get("near")) if op.get("near") else None
        msg = f"Added {obj['name'].lower()}" + (f" next to the {near['name'].lower()}." if near else ".")
    return spec, msg


def change(spec, text, provider=None, max_attempts=5):
    """The whole step. Returns {"status", "spec", "message", "edit"}; status ok | guardrail | not_understood |
    refused | escalated. On anything but ok, "spec" is the unchanged old spec."""
    log = spec.setdefault("edits", [])
    n = len(log) + 1
    entry = {"n": n, "text": text, "how": None, "op": None, "result": None}
    gr = guardrail.check(text)
    if gr["verdict"] != "ok":
        entry.update(how="guardrail", result="guardrail_" + gr["verdict"])
        log.append(entry)
        return {"status": "guardrail", "spec": spec, "edit": entry,
                "message": "Let's keep this world a happy place. Could you describe the change another way?"}
    op, how = interpret(text, spec, provider)
    entry.update(how=how, op=op)
    if op is None:
        entry["result"] = "not_understood"
        log.append(entry)
        return {"status": "not_understood", "spec": spec, "edit": entry,
                "message": "I didn't understand that change yet. Try: 'add a swing near the tree', 'move the radio "
                           "next to the table', 'rename Garden to Mango orchard' or 'remove the woven mat'. Things in your world now: " +
                           ", ".join(el["name"] for el, _ in _elements(spec)) + "."}
    new, msg = apply(spec, op, text, how, n)
    if new is None:
        entry["result"] = "refused: " + msg
        log.append(entry)
        return {"status": "refused", "spec": spec, "edit": entry, "message": msg}
    new["edits"] = log + [entry]
    res = run_loop(new, max_attempts=max_attempts)
    entry["attempts"] = res["attempts"]
    if res["status"] != "converged":
        entry["result"] = "escalated: old world kept"
        log.append(entry)
        return {"status": "escalated", "spec": spec, "edit": entry,
                "message": "That change made the world unplayable and the checks could not fix it, so I kept the "
                           "previous version. A facilitator can help."}
    new = res["spec"]
    new["fidelity"] = fidelity.check(new["memory"], new)
    new["verification"] = {"passed": True, "attempts": new.get("verification", {}).get("attempts", []) + res["attempts"],
                           "solution_keys": solve(new)}
    entry["result"] = "applied"
    new["edits"][-1] = entry
    return {"status": "ok", "spec": new, "edit": entry, "message": msg}
