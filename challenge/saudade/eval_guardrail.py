"""Score the guardrail on the small hand-written test set: python -m saudade.eval_guardrail"""
import json
from pathlib import Path
from .guardrail import check

CASES = Path(__file__).resolve().parent.parent / "tests" / "data" / "guardrail_cases.json"


def score(rules=True):
    cases = json.load(open(CASES, encoding="utf-8"))
    rows = [(text, label, check(text, rules)["verdict"]) for text, label, _ in cases]
    tp = sum(1 for _, l, p in rows if l != "ok" and p != "ok")
    fp = sum(1 for _, l, p in rows if l == "ok" and p != "ok")
    fn = sum(1 for _, l, p in rows if l != "ok" and p == "ok")
    return {"n": len(rows), "exact_match": sum(l == p for _, l, p in rows),
            "flag_tp": tp, "flag_fp": fp, "flag_fn": fn,
            "precision": round(tp / (tp + fp), 2) if tp + fp else None,
            "recall": round(tp / (tp + fn), 2) if tp + fn else None,
            "wrong": [(t, l, p) for t, l, p in rows if l != p]}


if __name__ == "__main__":
    for name, rules in (("with context rules", True), ("keyword-only baseline", False)):
        r = score(rules)
        print(f"{name}: {json.dumps({k: v for k, v in r.items() if k != 'wrong'})}")
        for t, l, p in r["wrong"]:
            print(f"   labelled {l:8} got {p:8} | {t}")
