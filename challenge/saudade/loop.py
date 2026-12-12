"""Bounded generate -> verify -> repair loop, plus participant review and the end-to-end build."""
import copy

from . import fidelity, guardrail
from .inputs import combine, tag_inputs
from .repair import repair
from .spec import solve
from .verify import errors, verify

MAX_ATTEMPTS = 5  # verify rounds; the draft is attempt 1


def run_loop(spec, repairer=repair, max_attempts=MAX_ATTEMPTS, log=lambda rec: None):
    """Return {"status": "converged"|"escalated", "spec", "attempts"}. Never ships a world that still has errors."""
    attempts = []
    for i in range(1, max_attempts + 1):
        diags = verify(spec)
        errs = errors(diags)
        rec = {"attempt": i, "errors": [d["code"] for d in errs], "warnings": [d["code"] for d in diags if d not in errs]}
        if errs:
            rec["detail"] = [d["message"] for d in errs]
        attempts.append(rec)
        log(rec)
        if not errs:
            return {"status": "converged", "spec": spec, "attempts": attempts, "diagnostics": diags}
        if i == max_attempts:
            break
        new = repairer(spec, errs)
        if new == spec:  # repairer made no progress: stop early
            rec["note"] = "repairer made no change"
            break
        spec = new
    return {"status": "escalated", "spec": spec, "attempts": attempts, "diagnostics": errs}


def review(spec, reject=()):
    """Participant review: drop rejected elements, mark the rest adopted. Goal elements cannot be rejected."""
    spec = copy.deepcopy(spec)
    for oid in reject:
        o = next((o for o in spec["objects"] if o["id"] == oid), None)
        if o is None or oid in spec["goal"].values():
            raise ValueError(f"cannot reject {oid!r}: unknown id or required goal element")
        spec["objects"].remove(o)
        spec["dropped"].append({"name": o["name"], "stem": o["name"], "reason": "rejected_by_participant"})
    for o in spec["objects"] + spec["areas"] + spec["doors"]:
        o["provenance"]["status"] = "adopted"
    return spec


def check_inputs(parts):
    """Run the guardrail on every input's text (typed text and the descriptions of images/video/narration)."""
    results = [(p["kind"], guardrail.check(p["text"])) for p in parts]
    flags = [{**f, "input": kind} for kind, r in results for f in r["flags"]]
    verdicts = {r["verdict"] for _, r in results}
    verdict = "redirect" if "redirect" in verdicts else "review" if "review" in verdicts else "ok"
    pick = next((r for _, r in results if r["verdict"] == verdict and verdict != "ok"), results[0][1])
    return {"verdict": verdict, "flags": flags, "notes": [{**n, "input": kind} for kind, r in results for n in r["notes"]],
            "suppressed": [s for _, r in results for s in r["suppressed"]], "message": pick["message"]}


def build(memory, generator, faults=False, reject=(), approve_flagged=False, repairer=repair, log=lambda rec: None,
          inputs=None):
    """memory -> guardrail -> draft -> loop -> review -> loop again -> fidelity. Returns a result dict with a "stage".

    inputs: optional extra parts [{"kind": "image"|"video"|"narration", "text": description, ...}]. Typed text stays
    the base; every part goes through the same guardrail and the combined text through the same pipeline."""
    parts = ([{"kind": "text", "text": memory}] if memory.strip() else []) + list(inputs or [])
    if inputs:
        memory = combine(parts)
    gr = check_inputs(parts) if inputs else guardrail.check(memory)
    if gr["verdict"] == "redirect":
        return {"stage": "guardrail", "status": "redirect", "guardrail": gr}
    if gr["verdict"] == "review" and not approve_flagged:
        return {"stage": "guardrail", "status": "needs_human", "guardrail": gr}
    first = run_loop(generator.generate(memory, faults=faults), repairer, log=log)
    if first["status"] != "converged":
        return {"stage": "loop", "status": "escalated", "guardrail": gr, **first}
    spec, attempts = review(first["spec"], reject), first["attempts"]
    if reject:  # a rejection can break the world, so verify again
        again = run_loop(spec, repairer, log=log)
        if again["status"] != "converged":
            return {"stage": "loop", "status": "escalated", "guardrail": gr, **again}
        spec, attempts = again["spec"], attempts + again["attempts"]
    tag_inputs(spec, parts)
    spec["guardrail"] = {"verdict": gr["verdict"], "human_approved": approve_flagged, "rules": guardrail.active_name(),
                         "notes": sorted({n["term"] for n in gr["notes"]})}
    spec["fidelity"] = fidelity.check(memory, spec)
    if not spec["fidelity"]["ok"]:
        return {"stage": "fidelity", "status": "fidelity_failed", "guardrail": gr, "spec": spec, "attempts": attempts}
    spec["verification"] = {"passed": True, "attempts": attempts,
                            "solution_keys": solve(spec)}
    return {"stage": "done", "status": "ok", "guardrail": gr, "spec": spec, "attempts": attempts}
