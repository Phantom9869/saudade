"""Draft generators: memory text -> world spec. Same interface: generate(memory, faults=False) -> spec.

RuleGenerator is offline and deterministic. LLMGenerator shells out to a command named in the
SAUDADE_LLM_CMD env var (stdin: JSON task, stdout: spec JSON); it is optional and untested against a real model.
"""
import hashlib
import json
import os
import random
import re
import shlex
import subprocess

from .extract import FURNITURE, KEEPSAKE, SEA, extract, setting_of

THEMES = {
    "warm": {"bg": "#2b2118", "floor": ["#d9b98a", "#cfae7e"], "tint": "#ffb347", "accent": "#f0e442", "extra_areas": ["Courtyard", "Garden"],
             "decor": ["potted plant", "woven mat", "wall clock"]},
    "sea": {"bg": "#06233a", "floor": ["#2f7fa8", "#2a739b"], "tint": "#2a9df4", "accent": "#f0e442", "extra_areas": ["Coral Garden", "Kelp Forest"],
            "decor": ["seaweed", "bubble stone", "sea fan"]},
}
WIDTHS = [12, 8, 8]
GRID_H = 12


def _slug(name, taken):
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "item"
    slug, i = base, 2
    while slug in taken:
        slug, i = f"{base}-{i}", i + 1
    taken.add(slug)
    return slug


def _prov(origin, source):
    return {"origin": origin, "source": source, "status": "adopted" if origin == "from_memory" else "pending"}


def _slots(area, rng):
    """Lattice cells spaced 3 apart: solid objects placed here can never wall off a room."""
    x0, y0, w, _ = area["rect"]
    slots = [(x0 + dx, y0 + dy) for dy in (1, 4, 7) for dx in (1, 4, 7) if dx + 2 <= w]
    rng.shuffle(slots)
    return slots


class RuleGenerator:
    name = "rule"

    def __init__(self, seed=None):
        self.seed = seed

    def generate(self, memory, faults=False):
        ex = extract(memory)
        seed = self.seed if self.seed is not None else int(hashlib.sha256(memory.encode()).hexdigest(), 16) % 10**9
        rng = random.Random(seed)
        setting = setting_of(memory, ex)
        theme = "sea" if {w.lower() for w in re.findall(r"[A-Za-z]+", memory)} & SEA else "warm"
        th, taken, dropped = THEMES[theme], set(), []

        # areas: place nouns from the memory, topped up with system areas to reach 2
        dropped += [{"name": p["name"], "stem": p["head"], "reason": "more than 3 places in the memory"}
                    for p in ex["places"][3:]]
        names = [(p["raw"][0].upper() + p["raw"][1:], _prov("from_memory", p["raw"])) for p in ex["places"][:3]]
        for extra in th["extra_areas"]:
            if len(names) < 2:
                names.append((extra, _prov("added_by_system", "second area so the keepsake has to be fetched")))
        areas, doors, x = [], [], 1
        for i, (nm, prov) in enumerate(names):
            areas.append({"id": f"area{i + 1}", "name": nm, "rect": [x, 1, WIDTHS[i], 10], "provenance": prov})
            if i:
                doors.append({"id": f"door{i}", "pos": [x - 1, 6], "connects": [f"area{i}", f"area{i + 1}"],
                              "provenance": _prov("added_by_system", "connects two areas")})
            x += WIDTHS[i] + 1
        slots = {a["id"]: _slots(a, rng) for a in areas}
        objects = []

        def place(name, kind, area, prov, solid, size, src=None):
            if not slots[area["id"]]:
                dropped.append({"name": name, "stem": src or name, "reason": "no free slot in " + area["name"]})
                return None
            sx, sy = slots[area["id"]].pop()
            o = {"id": _slug(name, taken), "name": name, "kind": kind, "area": area["id"], "pos": [sx, sy],
                 "size": size, "solid": solid, "provenance": prov}
            objects.append(o)
            return o

        # host (person/creature from the memory, else a system guide)
        host_noun = ex["people"][0] if ex["people"] else None
        host_name = host_noun.capitalize() if host_noun else "Guide"
        host = place(host_name, "host", areas[0],
                     _prov("from_memory", host_noun) if host_noun else _prov("added_by_system", "someone to hand the keepsake to"),
                     True, [1, 1])
        # memory things: pick the keepsake, spread the rest over areas
        things = list({t["head"]: t for t in ex["things"]}.values())
        keep = next((t for t in things if t["head"] in KEEPSAKE), None) or \
            next((t for t in things if t["head"] not in FURNITURE), None)
        last = areas[-1]
        if keep:
            things.remove(keep)
            k = place(keep["name"].capitalize(), "keepsake", last, _prov("from_memory", keep["name"]), False, [1, 1], keep["head"])
        else:
            k = place("Memory token", "keepsake", last, _prov("added_by_system", "the memory had no portable object"), False, [1, 1])
        for i, t in enumerate(things):
            target = areas[0] if i < 3 or len(areas) == 1 else areas[1 if len(areas) == 2 else 1 + i % 2]
            big = t["head"] in FURNITURE
            place(t["name"].capitalize(), "furniture" if big else "item", target,
                  _prov("from_memory", t["name"]), True, [2, 1] if big else [1, 1], t["head"])
        for i, a in enumerate(areas):  # system decor so each area is not empty
            if sum(o["area"] == a["id"] for o in objects) < 2:
                place(th["decor"][i % len(th["decor"])].capitalize(), "decor", a,
                      _prov("added_by_system", "fills an empty area"), True, [1, 1])

        a1, host_ok = areas[0], host is not None
        spec = {
            "version": 1, "memory": memory, "setting": setting, "theme": {"name": theme, **th},
            "title": areas[0]["name"] + (", " + " ".join(ex["proper"]) if ex["proper"] else ""),
            "grid": {"w": x, "h": GRID_H}, "areas": areas, "doors": doors, "objects": objects,
            "spawn": [a1["rect"][0], a1["rect"][1] + 9],
            "goal": {"keepsake": k["id"] if k else None, "host": host["id"] if host_ok else None},
            "hint_line": "I miss my {k}. Could you look in the {a}?".format(
                k=(k["name"].lower() if k else "keepsake"), a=last["name"]),
            "win_line": "You found it! Thank you for bringing it back.",
            "dropped": dropped, "generator": self.name,
        }
        return inject_faults(spec) if faults else spec


def inject_faults(spec):
    """Break a good draft on purpose: overlap, blocked door, keepsake sealed in a corner."""
    solids = [o for o in spec["objects"] if o["solid"] and o["kind"] in ("furniture", "item") and
              o["area"] == spec["areas"][0]["id"]]
    if len(solids) >= 2:
        solids[1]["pos"] = list(solids[0]["pos"])  # overlap
    sys = _prov("added_by_system", "draft fault")
    door = spec["doors"][0]
    spec["objects"].append({"id": "stacked-crates", "name": "Stacked crates", "kind": "decor", "area": door["connects"][0],
                            "pos": list(door["pos"]), "size": [1, 1], "solid": True, "provenance": sys})  # blocked door
    kp = next(o for o in spec["objects"] if o["id"] == spec["goal"]["keepsake"])
    area = next(a for a in spec["areas"] if a["id"] == kp["area"])
    cx, cy = area["rect"][0], area["rect"][1]
    kp["pos"] = [cx, cy]  # corner, then wall it in
    for i, (dx, dy) in enumerate(((1, 0), (0, 1))):
        spec["objects"].append({"id": f"crate-{i + 1}", "name": "Crate", "kind": "decor", "area": area["id"],
                                "pos": [cx + dx, cy + dy], "size": [1, 1], "solid": True, "provenance": sys})
    return spec


class LLMGenerator:
    """Optional hook. SAUDADE_LLM_CMD receives {"task":"generate","memory":...} on stdin, prints a spec JSON."""
    name = "llm"

    def generate(self, memory, faults=False):
        spec = call_llm({"task": "generate", "memory": memory, "schema": "docs/world-spec.md"})
        spec["memory"], spec["generator"] = memory, self.name
        for o in spec.get("objects", []):
            o.setdefault("provenance", _prov("added_by_system", "no provenance given by model"))
        spec.setdefault("dropped", [])
        return spec


def call_llm(payload):
    cmd = os.environ.get("SAUDADE_LLM_CMD")
    if not cmd:
        raise RuntimeError("SAUDADE_LLM_CMD is not set")
    out = subprocess.run(shlex.split(cmd), input=json.dumps(payload), capture_output=True, text=True, timeout=120, check=True)
    return json.loads(out.stdout)


def get_generator(name, seed=None):
    return LLMGenerator() if name == "llm" else RuleGenerator(seed)
