"""Standalone HTML5 Canvas exporter. Re-verifies everything itself and refuses unverified worlds."""
import json
from pathlib import Path

from . import fidelity, guardrail
from .spec import solve
from .verify import errors, verify

TEMPLATE = Path(__file__).with_name("template.html")


class ExportRefused(Exception):
    """The world failed a check; nothing was written."""


def export_html(spec, path):
    Path(path).write_text(render_html(spec), encoding="utf-8")
    return path


def render_html(spec):
    """Same checks as export_html, but return the page as a string (the workshop shows it without writing a file)."""
    problems = [d["message"] for d in errors(verify(spec))]
    if problems:
        raise ExportRefused("verification failed: " + "; ".join(problems))
    gr = guardrail.check(spec["memory"])
    if gr["verdict"] == "redirect":
        raise ExportRefused("memory failed the positive-memory guardrail")
    if gr["verdict"] == "review" and not spec.get("guardrail", {}).get("human_approved"):
        raise ExportRefused("memory was escalated to a moderator and not approved")
    fid = fidelity.check(spec["memory"], spec)
    if not fid["ok"]:
        raise ExportRefused("nouns silently missing from the game: " + ", ".join(fid["silently_missing"]))
    spec = {**spec, "fidelity": fid, "verification": {"passed": True, "solution_keys": solve(spec)}}
    blob = json.dumps(spec, ensure_ascii=False).replace("</", "<\\/")
    html = TEMPLATE.read_text(encoding="utf-8").replace("__TITLE__", _esc(spec["title"])).replace("__SPEC__", blob)
    return html


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;")
