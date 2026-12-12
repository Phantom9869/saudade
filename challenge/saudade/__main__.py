"""CLI: python -m saudade "memory text" --out game.html [--inject-faults] [--json spec.json]
     [--image PATH] [--video PATH] [--narration PATH]   (each needs a describer command, see saudade/inputs.py)"""
import argparse
import json
import subprocess
import sys

from . import guardrail
from .export import ExportRefused, export_html
from . import providers
from .generate import get_generator
from .inputs import InputError, describe
from .loop import build
from .repair import llm_repair, repair

EXIT = {"ok": 0, "redirect": 2, "needs_human": 3, "escalated": 4, "fidelity_failed": 5}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="saudade", description=__doc__)
    ap.add_argument("memory", nargs="?", default="", help="1-3 sentence memory description (the base input)")
    ap.add_argument("--image", help="photo or drawing; needs SAUDADE_VISION_CMD")
    ap.add_argument("--video", help="video file; needs ffmpeg and SAUDADE_VISION_CMD")
    ap.add_argument("--narration", help="transcript .txt, or audio file with SAUDADE_ASR_CMD")
    ap.add_argument("--provider", help="free model for --image / audio --narration: groq, ollama, gemini (see providers.py)")
    ap.add_argument("--out", default="game.html")
    ap.add_argument("--json", help="also write the verified world spec here")
    ap.add_argument("--inject-faults", action="store_true", help="break the draft on purpose so the loop has work")
    ap.add_argument("--generator", choices=["rule", "llm"], default="rule")
    ap.add_argument("--reject", default="", help="comma-separated element ids the participant rejects")
    ap.add_argument("--approve-flagged", action="store_true", help="a facilitator confirms a memory escalated to a moderator")
    ap.add_argument("--guardrail-config", help="JSON rules file (default: the bundled saudade/guardrail_rules.json)")
    ap.add_argument("--log", help="write one JSON line per loop attempt to this file")
    ap.add_argument("--seed", type=int)
    a = ap.parse_args(argv)

    try:
        guardrail.use_config(a.guardrail_config)
    except guardrail.GuardrailConfigError as e:
        print("Guardrail config error:", e)
        return 6
    extra = [(k, v) for k, v in (("image", a.image), ("video", a.video), ("narration", a.narration)) if v]
    if not a.memory.strip() and not extra:
        ap.error("give a memory text and/or --image/--video/--narration")
    try:
        prov = providers.pick(a.provider) if a.provider else None
        parts = [describe(k, v, prov) for k, v in extra]
    except (InputError, providers.ProviderError) as e:
        print("Input error:", e)
        return 6
    records = []
    log = lambda rec: (records.append(rec), print("attempt", json.dumps(rec), file=sys.stderr))
    try:
        res = build(a.memory, get_generator(a.generator, a.seed), a.inject_faults,
                    [r for r in a.reject.split(",") if r], a.approve_flagged,
                    llm_repair if a.generator == "llm" else repair, log, parts)
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as e:  # bad --reject id, LLM hook failure
        print("Error:", e)
        return 6
    if a.log:
        open(a.log, "w").write("".join(json.dumps(r) + "\n" for r in records))
    status = res["status"]
    if status in ("redirect", "needs_human"):
        print(res["guardrail"]["message"])
        print("flagged:", [(f["term"], f["category"], f.get("input", "text")) for f in res["guardrail"]["flags"]])
        if status == "needs_human":
            print("Escalated to a moderator. After the facilitator has talked it through, run again with --approve-flagged.")
    elif status == "escalated":
        print("Loop did not converge in", len(res["attempts"]), "attempts. Needs a human. Remaining problems:")
        for d in res["diagnostics"]:
            print(" -", d["code"], d["message"])
    elif status == "fidelity_failed":
        print("Nouns silently missing:", res["spec"]["fidelity"]["silently_missing"])
    else:
        spec = res["spec"]
        try:
            export_html(spec, a.out)
        except ExportRefused as e:
            print("Export refused:", e)
            return 5
        if a.json:
            json.dump(spec, open(a.json, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
        if res["guardrail"]["notes"]:
            print("noted, not blocked:", sorted({n["term"] for n in res["guardrail"]["notes"]}))
        added = [o["id"] for o in spec["objects"] if o["provenance"]["origin"] == "added_by_system"]
        if parts:
            print("inputs:", [(p["kind"], p["describer"]) for p in spec["inputs"]])
        print(f"Wrote {a.out} | setting={spec['setting']} | attempts={len(res['attempts'])}")
        print("added by system (reject with --reject id,id):", added)
        print("dropped from memory:", spec["fidelity"]["dropped"], "| silently missing:", spec["fidelity"]["silently_missing"])
    return EXIT[status]


if __name__ == "__main__":
    sys.exit(main())
