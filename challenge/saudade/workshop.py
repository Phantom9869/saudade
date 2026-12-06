"""Small local workshop page: python -m saudade.workshop [--provider groq|ollama|gemini|none] [--port 8765]

Flow: four guided questions (+ optional photo) -> the photo is read as a list of items that the participant ticks or
fixes -> the same guardrail / generate / verify-repair loop as the CLI -> the game is previewed on the page ->
changes in plain words go through saudade.edits (same loop again). Standard library only. Binds to 127.0.0.1.
Photos are never written to disk; they stay in memory for one request. With a cloud provider the photo IS sent to
that provider; with ollama (or no provider) it stays on this computer.
"""
import argparse
import json
import re
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import edits, guardrail, providers
from .export import ExportRefused, render_html
from .generate import RuleGenerator
from .loop import build

PAGE = Path(__file__).with_name("workshop.html")
SETTINGS = ("real_place", "personal_place", "imaginary")
MAX_BODY = 8 * 1024 * 1024
STATE = {"provider": None, "sessions": {}}


def compose(answers):
    """Turn the four answers into one memory text the rule extractor can read. Empty answers are skipped."""
    place, who, thing, feel = (" ".join(str(answers.get(k, "")).split()).strip(" .") for k in ("place", "who", "object", "feeling"))
    parts = [place[:1].upper() + place[1:] if place else ""]
    if who:
        parts.append("with " + who)
    if thing:
        parts.append(thing)
    text = ", ".join(p for p in parts if p)
    return (text + "." if text else "") + (f" It feels {feel}." if feel else "")


def photo_part(items, describer):
    """Confirmed photo items -> an input part, so they go through the same guardrail and get provenance input=image."""
    items = [" ".join(re.sub(r"[^A-Za-z0-9' -]", " ", i).split()) for i in items]
    items = [i if re.match(r"(?i)(the|a|an|my|some)\b", i) else "the " + i for i in items if i]
    return {"kind": "image", "path": None, "describer": describer, "text": "There is " + ", ".join(items)} if items else None


def read_photo(data_url):
    p = STATE["provider"]
    if p is None:
        return 409, {"error": "No model is connected, so the photo can't be read. You can type what is in it instead."}
    if not str(data_url).startswith("data:image/"):
        return 400, {"error": "That doesn't look like an image."}
    try:
        res = providers.describe_image(p, data_url)
    except providers.ProviderError as e:
        return 502, {"error": f"The model could not read the photo: {e}"}
    res["items"] = [{"text": t, "ok": guardrail.check(t)["verdict"] == "ok"} for t in res["items"]]
    return 200, res


def make_game(body):
    memory = compose(body.get("answers", {}))
    typed = photo_part([i for i in body.get("typed_items", []) if str(i).strip()], "")  # rows the participant added by hand
    if typed:  # they are the participant's own words, so they count as typed text, not as something the model saw
        memory = (memory + " " + typed["text"] + ".").strip()
    confirmed = [i for i in body.get("photo_items", []) if str(i).strip()]
    part = photo_part(confirmed, body.get("photo_describer") or "typed by participant")
    if not memory and not part:
        return 400, {"error": "Tell me a little about your happy place first."}
    res = build(memory, RuleGenerator(), inputs=[part] if part else None, approve_flagged=bool(body.get("facilitator_ok")))
    if res["status"] in ("redirect", "needs_human"):
        return 200, {"status": res["status"], "message": res["guardrail"]["message"]}
    if res["status"] != "ok":
        return 200, {"status": res["status"], "message": "The checks could not make a playable world from this. A facilitator can help."}
    spec = res["spec"]
    if body.get("setting") in SETTINGS:
        spec["setting"] = body["setting"]
    spec["edits"] = []
    sid = uuid.uuid4().hex[:12]
    STATE["sessions"][sid] = spec
    return 200, {"status": "ok", "session": sid, **summary(spec), "attempts": len(res["attempts"])}


def summary(spec):
    return {"memory": spec["memory"], "setting": spec["setting"], "edits": spec.get("edits", []),
            "elements": [{"id": o["id"], "name": o["name"], "origin": o["provenance"]["origin"],
                          "input": o["provenance"].get("input")} for o in spec["areas"] + spec["objects"]]}


def make_change(body):
    spec = STATE["sessions"].get(body.get("session"))
    if spec is None:
        return 404, {"error": "unknown session"}
    text = " ".join(str(body.get("text", "")).split())[:200]
    if not text:
        return 400, {"error": "Type a change first."}
    res = edits.change(spec, text, STATE["provider"])
    STATE["sessions"][body["session"]] = res["spec"]
    return 200, {"status": res["status"], "message": res["message"], **summary(res["spec"])}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._send(200, PAGE.read_bytes(), "text/html")
        if self.path == "/api/status":
            p = STATE["provider"]
            return self._send(200, {"provider": p.info() if p else None})
        m = re.match(r"^/game/([0-9a-f]{12})", self.path)
        if m and m.group(1) in STATE["sessions"]:
            try:
                return self._send(200, render_html(STATE["sessions"][m.group(1)]).encode("utf-8"), "text/html")
            except ExportRefused as e:
                return self._send(409, {"error": str(e)})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            return self._send(413, {"error": "That photo is too big."})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return self._send(400, {"error": "bad request"})
        route = {"/api/photo": lambda b: read_photo(b.get("image", "")), "/api/build": make_game,
                 "/api/change": make_change}.get(self.path)
        if route is None:
            return self._send(404, {"error": "not found"})
        self._send(*route(body))

    def log_message(self, fmt, *args):  # keep the terminal quiet; never log request bodies (photos, memories)
        pass


def serve(port=8765, provider=None):
    STATE["provider"] = providers.pick(provider)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    return httpd


def main(argv=None):
    ap = argparse.ArgumentParser(prog="saudade.workshop", description=__doc__)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--provider", help="groq, ollama, gemini or none (default: SAUDADE_PROVIDER, else none)")
    a = ap.parse_args(argv)
    httpd = serve(a.port, a.provider)
    p = STATE["provider"]
    print(f"Saudade workshop on http://127.0.0.1:{httpd.server_address[1]}  |  model: " +
          (f"{p.name} ({p.model('vision')}, {'cloud: photos are sent to it' if p.cloud else 'local'})" if p else
           "none (built-in rules only; photo reading is off)"), flush=True)
    if p and not p.ready():
        print(f"Warning: {p.key_env} is not set, so model calls will fail and the rules will be used.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
