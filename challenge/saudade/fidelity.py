"""Fidelity check: every concrete noun in the memory must be in the game or explicitly reported as dropped.

Nouns come from the rule extractor run on the memory text itself, independent of whichever generator
made the draft. A noun is "present" only if a from_memory element carries it.
"""
from .extract import extract, stem


def check(memory, spec):
    ex = extract(memory)
    nouns = [p["head"] for p in ex["places"]] + ex["people"] + [t["head"] for t in ex["things"]] + ex["proper"]
    nouns = list(dict.fromkeys(stem(n) for n in nouns))
    carried = {}
    elements = [(a["name"], a["provenance"]) for a in spec["areas"]] + [(o["name"], o["provenance"]) for o in spec["objects"]]
    elements.append((spec.get("title", ""), {"origin": "from_memory"}))
    for text, prov in elements:
        if prov["origin"] == "from_memory":
            for w in text.replace("'s", "").replace(",", " ").split():
                carried[stem(w)] = text
    present, dropped, silent = [], [], []
    for n in nouns:
        if n in carried:
            present.append(n)
            continue
        why = next((d["reason"] for d in spec.get("dropped", []) if n in {stem(w) for w in d["stem"].split()}), None)
        (dropped if why else silent).append({"noun": n, "reason": why} if why else n)
    return {"concrete_nouns": nouns, "present": present, "dropped": dropped, "silently_missing": silent,
            "abstract_skipped": ex["abstract"], "unclassified_words": ex["unclassified"], "ok": not silent}
