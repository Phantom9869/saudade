"""Headless playtest of exported games with playwright (dev-only dependency).

For each game.html: load via file://, press the verifier's solution keys, check the win state,
save screenshots and a short GIF. Usage: python scripts/playtest.py results/ name1 name2 ...  (needs playwright + pillow;
set SAUDADE_CHROME=/path/to/chrome to use an existing browser, else run `playwright install chromium` once)
"""
import base64
import io
import json
import os
import sys
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

CHROME = os.environ.get("SAUDADE_CHROME")  # optional path to a Chrome/Chromium; default is playwright's own browser


def frame(page):
    data = page.evaluate("document.getElementById('c').toDataURL('image/png')")
    return Image.open(io.BytesIO(base64.b64decode(data.split(",", 1)[1]))).convert("P", palette=Image.ADAPTIVE)


def play(browser, html, out, name, view="flat"):
    """One full playthrough in one view ("flat" or "iso"). Files for the iso view get an _iso suffix."""
    iso = view == "iso"
    url = html.resolve().as_uri() + ("#iso" if iso else "")
    tag = f"{name}_iso" if iso else name
    page = browser.new_page(viewport={"width": 1000, "height": 760})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.goto(url)
    view_ok = page.evaluate("GAME.iso") == iso
    keys = page.evaluate("GAME.spec.verification.solution_keys")
    page.screenshot(path=str(out / f"{tag}_start.png"))
    page.keyboard.press("p")
    page.screenshot(path=str(out / f"{tag}_provenance.png"))
    page.keyboard.press("p")
    page.keyboard.press("h")  # high-contrast screenshot, then back
    page.screenshot(path=str(out / f"{tag}_highcontrast.png"))
    page.keyboard.press("h")
    frames, picked_shot, always_visible = [frame(page)], False, True
    for i, k in enumerate(keys):
        page.keyboard.press(k)
        always_visible &= page.evaluate("GAME.playerOnScreen()")  # the camera must keep the player in view in both views
        if i % 2 == 0 or i == len(keys) - 1:
            frames.append(frame(page))
        if not picked_shot and page.evaluate("GAME.state.has"):
            page.screenshot(path=str(out / f"{tag}_picked_up.png")); picked_shot = True
    page.screenshot(path=str(out / f"{tag}_win.png"))
    state = page.evaluate("GAME.state")
    frames[0].save(out / f"{tag}.gif", save_all=True, append_images=frames[1:], duration=90, loop=0)
    win_panel_visible = page.is_visible("#win")
    page.keyboard.press("v")  # the view toggle flips the mode and its button state
    toggled = page.evaluate("GAME.iso") != iso and page.get_attribute("#bIso", "aria-pressed") == str(not iso).lower()
    page.keyboard.press("v")
    page.keyboard.press("m")  # calm mode toggle is reflected in the button state
    calm_on = page.get_attribute("#bCalm", "aria-pressed") == "true"
    page.keyboard.press("m")
    page.keyboard.press("r")  # restart works and clears the win panel
    restarted = not state_won(page)
    page.close()
    mobile = page.context.browser.new_context(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True).new_page()
    mobile.goto(url)
    mobile.wait_for_timeout(300)
    mobile.screenshot(path=str(out / f"{tag}_mobile.png"))
    overflow = mobile.evaluate("document.documentElement.scrollWidth > window.innerWidth")
    pad_visible = mobile.is_visible("#pad")
    mobile.close()
    return {"name": name, "view": view, "keys": len(keys), "won": state["won"], "steps": state["steps"], "page_errors": errors,
            "win_panel_visible": win_panel_visible, "restart_ok": restarted, "mobile_horizontal_overflow": overflow,
            "mobile_dpad_visible": pad_visible, "calm_toggle_ok": calm_on, "view_toggle_ok": toggled and view_ok, "player_always_on_screen": always_visible}


def state_won(page):
    return page.evaluate("GAME.state.won")


if __name__ == "__main__":
    out = Path(sys.argv[1])
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(executable_path=CHROME or None, args=["--no-sandbox"])
        except Exception as e:  # no browser installed: skip instead of failing
            print("SKIPPED: could not start a browser (set SAUDADE_CHROME or run `playwright install chromium`):", str(e)[:200])
            sys.exit(0)
        res = [play(browser, out / f"{n}.html", out, n, v) for n in sys.argv[2:] for v in ("flat", "iso")]
        browser.close()
    json.dump(res, open(out / "playtest.json", "w"), indent=2)
    print(json.dumps(res, indent=2))
    sys.exit(0 if all(r["won"] and not r["page_errors"] and r["win_panel_visible"] and r["restart_ok"] and r["calm_toggle_ok"] and r["view_toggle_ok"] and r["player_always_on_screen"] and not r["mobile_horizontal_overflow"] for r in res) else 1)
