# Saudade code challenge prototype (full exploration branch)

This branch keeps everything I explored for the Saudade code challenge: the verify/repair loop, two game views
(flat and isometric), image/video/narration inputs, free-model providers (Groq, Gemini, local Ollama) and a small local
workshop page with photo confirmation and plain-words changes. The pull request itself uses a much smaller slice
(branch `saudade-challenge`), as the mentors asked for no large implementations during the application period.

Short memory (typed text, optionally plus an image, video or narration) -> guardrail -> world spec (JSON) -> verify/repair loop -> standalone HTML5 Canvas game.

Python 3.10+ (developed on 3.13), standard library only. `pytest` for tests. `playwright` + `pillow` only for `scripts/playtest.py`. `ffmpeg` only for video input.

## Run

Run these from this folder.

```bash
python -m saudade "My grandmother's kitchen in Goa: the blue table, mango jam, the radio playing old songs" \
    --out game.html --json spec.json
python -m saudade "..." --out game.html --inject-faults      # break the draft so the loop has work
python -m saudade "..." --reject woven-mat                   # participant rejects a system addition
python -m saudade "..." --approve-flagged                    # a facilitator confirms a memory escalated to a moderator
python -m saudade "..." --guardrail-config my_rules.json   # your own guardrail rules (JSON, see below)
```

Open `game.html` directly in a browser (no server). Keys: WASD or arrows to walk, P toggles provenance (with the input each element came from), H high contrast, M calm mode (less motion), V flat / isometric view, R restart. Opening `game.html#iso` starts in the isometric view.

## The game page

One HTML file, no network requests, no external assets (see `ASSETS.md`). Everything is drawn in canvas by code:

- pixel-style sprites from small shape lists (a table, tree, stall, bicycle, jar, whale, ... chosen by words in the element's name; other elements fall back to a sprite for their kind), tiled floors, wall edges and a soft vignette;
- the player slides between cells and bobs when idle; the memory node glows with sparkles and a bouncing arrow, then the arrow moves to the host; light tint per theme, drifting motes (warm) or bubbles (sea); confetti on the win;
- a two-step goal bar, a win panel that shows how many things came from the memory and how many were added by the system;
- accessibility: provenance is shown with a letter badge and outline style as well as colour (`M` solid = from memory, `+` dashed = added by the system); Okabe-Ito colour-blind-safe colours for the player, markers and badges; a high-contrast mode (H); calm mode (M, also on by default when the browser asks for reduced motion); real buttons with `aria-pressed`; an `aria-live` message line; a canvas `aria-label`; on-screen arrow buttons on touch screens; on narrow screens the map becomes a window that follows the player instead of shrinking.
- optional visual fields in the spec (theme `tint` and `accent`, an area's `texture`) are checked by the `visual` sensor (valid `#rrggbb`, floor/wall contrast >= 2, accent contrast >= 4.5, known texture name); missing fields fall back to defaults.

### Two views of the same world

The spec is the same; only the drawing code changes (the game rules and the verifier never see the view).

- **Flat** (default): top-down, the clearest view, best on small screens.
- **Isometric** (V, or the on-screen button): a tilted view with floor tiles as diamonds, walls with height, upright sprites with soft shadows, and everything sorted back to front so the player walks behind and in front of things. Walls behind the floor are tall, walls in front are low rims, and partitions between rooms are low, so a wall never hides the floor. If the player is hidden behind something, a faint copy is drawn on top.
- **Arrow keys in the isometric view**: the grid is rotated 45 degrees, so each arrow moves along the tile edge it points to: up = up-right, right = down-right, down = down-left, left = up-left (the same keys and the same moves as in the flat view, so nothing changes in the rules). The on-screen arrows change to diagonal arrows. Each arrow still points to the screen side its name says (up goes up, left goes left, ...).
- Both views: high contrast, calm mode, the camera that follows the player, the touch arrows and the labels work the same.
- The player faces the way it walks (front, back, left and right; in the isometric view it follows the screen direction) and swings its legs while sliding between cells (not in calm mode).
- Labels under objects try five spots around the sprite, keep clear of each other, the goal arrow and the player, and are skipped when nothing is free (the origin list under the buttons, shown with P, has every name).
- Floors have a light texture per area (`planks`, `grass`, `pebbles`, `ripples`): from the optional `texture` field, otherwise guessed from the area's name. High contrast turns textures off.

Exit codes: 0 ok, 2 guardrail redirect, 3 escalated to a moderator and waiting, 4 loop escalated, 5 export refused / fidelity failed, 6 bad option, bad guardrail config, missing describer or LLM hook error.

## Workshop page (for participants, not programmers)

```bash
python -m saudade.workshop                     # built-in rules only, no model, nothing leaves the computer
python -m saudade.workshop --provider ollama   # local free model: photos stay on this computer
python -m saudade.workshop --provider groq     # Groq free tier: photos are sent to Groq
```

Then open http://127.0.0.1:8765. One page, three steps:

1. **Tell me about it**: where is your happy place, who is there, one special thing, how it feels, and what kind of
   place it is (a real town, a personal place, an imaginary world; or let the computer guess).
2. **A photo or drawing (optional)**: the model lists the concrete things it sees. The list comes back as ticked
   checkboxes with editable text, so the person unticks what is wrong, fixes words ("grey cylinder" -> "red cylinder")
   and adds what was missed. Nothing is built from the photo until they press "Build my game". Every item also goes
   through the positive-memory guardrail (a flagged item comes back unticked). Without a model, the person types the
   things in the photo instead.
3. **Your game**: the same guardrail -> rule generator -> verify/repair loop -> exporter as the CLI builds the game and
   shows it on the page. The person can then type a change in plain words ("the mango tree was by the gate",
   "rename Courtyard to Back yard", "remove the woven mat"). `saudade/edits.py` turns it into one small edit, by the
   model if one is chosen, else by rules, and the same loop re-checks the world before it is shown again. If the loop
   cannot fix it, the old world stays. Every change is logged with how it was understood, and elements carry
   `from_memory` (M), `added_by_system` (+) or `edited_by_participant` (Y) in the page and in the game.

A memory escalated to a moderator (harm to a person, self-harm; not loss or tears) waits until "A facilitator has read this with me" is ticked, as in the
CLI. There is no peer-feedback box yet.

### Free models only

`saudade/providers.py` is about 170 lines of standard-library code (urllib). All three providers use the same
OpenAI-style chat format, so one function talks to all of them. The world itself is always built by the rules and
checked by the sensors; a model only (a) lists what is in a photo, (b) turns a typed change into one edit, and
(c) transcribes audio narration in the CLI (Groq Whisper).

| Provider | Cost | Where the photo goes | Default model (read 6 Dec 2026; override with `SAUDADE_VISION_MODEL` / `SAUDADE_TEXT_MODEL`) |
|---|---|---|---|
| none (default) | free | nowhere | rules only, photo reading off |
| `ollama` | free, runs locally | stays on this computer | `gemma3` (set `OLLAMA_MODEL`) |
| `groq` | free tier, needs a free key | sent to Groq | `qwen/qwen3.8-27b` (vision + text), `whisper-large-v3-turbo` (speech) |
| `gemini` | free tier, needs a free key | sent to Google; free-tier prompts may be used to improve Google's products | `gemini-3.5-flash-lite` |

Groq free-plan limits (from [console.groq.com/docs/rate-limits](https://console.groq.com/docs/rate-limits), 6 Dec 2026):
`qwen/qwen3.8-27b` 30 requests/min, 1,000/day, 8K tokens/min (each image counts as about 2K tokens);
Whisper 20 requests/min, 2,000/day. A workshop of 10 people stays well inside that. A 429 answer is shown as
"rate limit reached, try again in N s"; nothing is retried in a loop.

A key in the environment is never enough to send a photo anywhere: the provider must be named with `--provider` or
`SAUDADE_PROVIDER`. The server binds to 127.0.0.1 only, does not log request bodies, and never writes photos to
disk. The browser shrinks the photo to at most 1024 px before upload; re-drawing it on a canvas also drops hidden
EXIF data such as GPS location.

**What was tested for real.** A local `gemma3` (4B) through Ollama on CPU, on two Wikimedia Commons kitchen photos and
in the full workshop flow: see `results/real_model/NOTES.md` for the actual outputs, including the mistakes
(about 6-8 of 10 items right, colours unreliable, a different list on every run; wrong edits that the checks caught).
**Groq and Gemini were not run** (no key on the dev box); they are tested only with mocked HTTP answers in the real
response format.

### Setup on Windows (WSL2 + Ubuntu) with a free Groq key

1. Make a free account at https://console.groq.com (Google or GitHub login works). The free plan should not ask for a card; if a page asks for payment, stop, that is not the free plan.
2. Open **API Keys** -> **Create API Key**, copy it (it starts with `gsk_`). Keep it private; don't commit it.
3. In the WSL2 Ubuntu terminal:
   ```bash
   cd challenge
   export GROQ_API_KEY="gsk_..."          # only for this terminal; add to ~/.bashrc to keep it
   python3 -m pytest -q                   # tests use mocks, no key needed
   python3 -m saudade.workshop --provider groq
   ```
4. Open http://127.0.0.1:8765 in your Windows browser (WSL2 forwards localhost).
5. Local alternative with no key and no upload: install Ollama (https://ollama.com), `ollama pull gemma3`, then
   `python3 -m saudade.workshop --provider ollama`. On a CPU, a photo takes about 5-40 s.

CLI with a model: `python -m saudade "..." --image photo.jpg --provider groq` (or `ollama`), and
`--narration story.m4a --provider groq` uses Whisper.

### The guardrail is a config file

The memory is treated as fact. The rules only decide what a happy-place *game* is built from, and they live in
`saudade/guardrail_rules.json`, not in the code. A facilitator copies that file, edits it and runs with
`--guardrail-config my_rules.json`; a broken file is an error (exit 6), never a silent fallback. Each rule has a `level`:

| level | what happens | in the bundled rules |
|---|---|---|
| `block` | stop, offer another happy place (exit 2) | violence and weapons, gore, war |
| `escalate_to_moderator` | pause for a human; nothing is blocked. The facilitator talks it through, then `--approve-flagged` (exit 3) | harm done to a person ("He hit me whenever dinner was late", "abused me", being yelled at or threatened), self-harm |
| `note` | allowed, listed as "noted, not blocked", kept in the spec | loss and grief ("my late grandmother", "passed away"), tears, fear, loneliness, conflict, hospital |
| `off` | rule ignored | |

**Bittersweet is welcome**, following the mentor's guidance on discussion #14: "I don't think we should limit warm
memories or even bittersweet ones". "My late grandmother's kitchen, where I miss her every evening" builds a game.

Rules are literal `words` or regular `patterns`, applied one clause at a time, and are skipped (and the skip is
reported under `suppressed`) after a negation ("never hit me"), inside an idiom ("killing time"), for `unless_joy`
rules when the clause has a joy word ("cried with joy"), and per rule via `unless`. The personal-harm rule skips "it hit
me how much I miss her", "the ball hit me", "the sun hit the porch" and "hit the road".

## Other inputs (image, video, narration)

Typed text stays the base and the default path. Extra inputs are optional:

```bash
python -m saudade "The lane outside my childhood home" --image drawing.png --narration story.txt --out game.html
python -m saudade --video clip.mp4 --out game.html            # text may be omitted if another input is given
```

Each extra input is turned into a short text description by an adapter in `saudade/inputs.py`. That text then goes through the **same** guardrail (every input is checked separately, and the exporter checks the combined text again), the same extraction, loop, fidelity check and export. Each from-memory element records which input it came from (`provenance.input`: `text`, `image`, `video` or `narration`, plus `also_in`).

| Input | Describer | Notes |
|---|---|---|
| `--image PATH` | `SAUDADE_VISION_CMD`: a command run as `<cmd> PATH`, prints a description | no model is bundled |
| `--video PATH` | `ffmpeg` samples up to 4 evenly spaced frames; each is described by `SAUDADE_VISION_CMD`; identical descriptions are merged | needs `ffmpeg` (and `ffprobe` for the video length) on PATH |
| `--narration PATH` | a `.txt`/`.md` transcript is read as-is; an audio file runs `SAUDADE_ASR_CMD` as `<cmd> PATH` and uses its stdout | no ASR is bundled |

If a describer is not configured the run stops with exit code 6 and a message naming the variable. Nothing is described or guessed.

**What was and was not tested.** The adapters, the guardrail on descriptions, the provenance tags, the missing-describer errors and ffmpeg frame sampling are tested with **fake describer commands** that print canned text. `ffmpeg` itself was run on a synthetic test video. **No real vision model or speech recognizer was run, so nothing here says how well a real model describes a drawing, a video or a voice.** The description quality, and what a real model writes about a real photo, is the main unknown of this feature.

## Tests

```bash
python -m pytest -q
python -m saudade.eval_guardrail          # guardrail scores on the small self-made set
```

## Why these technologies

- **Python for the generator, verifier, repair loop and guardrails.** Standard library only, so there is nothing to install and every run is reproducible and offline. The checks are plain functions that are easy to unit test. The lab's DREAMS project is also Python, so the same language can later call its models (embeddings, sentiment) from this loop. Python is also on the idea's skills list.
- **A small JS Canvas page for the game.** The exported game is one HTML file that runs in any browser and can be served from GitHub Pages without a build step or server. The lab's `memories` game is plain JavaScript with no dependencies and a data/engine split, so this keeps the same shape.
- **JSON spec between the two.** The generator, the verifier and the game only agree on the JSON (`docs/world-spec.md`). A different generator (a rule set, a model, a person) can be swapped in, and the same verifier checks it.
- **Tradeoffs.** The verification logic lives in Python, so the exported game cannot re-verify a world after someone edits it in the browser; a JS port of the sensors would be needed for that. Two languages means two sets of tooling. The default generator is hand-written rules, which keeps tests deterministic but gives little variety. The optional LLM hook is only tested with a fake command.

See also `docs/loop-engineering.md` for how this pipeline maps to loop engineering and where it does not fit.

## Layout

| File | Role |
|---|---|
| `saudade/extract.py` | rule-based noun extraction (places, people, things, proper nouns) |
| `saudade/inputs.py` | image/video/narration adapters: file -> text via describer commands or a free model; per-element input tags |
| `saudade/providers.py` | free model providers (groq, gemini, ollama) behind one small interface, stdlib HTTP |
| `saudade/edits.py` | plain-words change -> one checked edit (model or rules) -> same verify/repair loop; change log |
| `saudade/workshop.py`, `workshop.html` | local workshop page: guided questions, photo item check, preview, changes |
| `saudade/guardrail.py` | lexicon + context rules (negation, positive tears, idioms) |
| `saudade/generate.py` | `RuleGenerator` (offline, deterministic), `inject_faults`, optional `LLMGenerator` hook |
| `saudade/spec.py` | grid helpers, BFS, `solve()` (winning key sequence) |
| `saudade/verify.py` | sensors: layout, collision, playability, anti-trap, content safety, provenance, visual palette |
| `saudade/repair.py` | diagnostics -> spec fixes (rule-based) and optional LLM repair hook |
| `saudade/loop.py` | bounded loop (max 5 verify rounds), participant review, end-to-end `build()` |
| `saudade/fidelity.py` | every concrete memory noun is in the game or listed as dropped |
| `saudade/export.py` | re-verifies, then writes one HTML file from `template.html`; raises `ExportRefused` |
| `saudade/template.html` | the game page: rules, sprites, drawing, accessibility (no dependencies) |
| `saudade/eval_guardrail.py` | scores the guardrail on `tests/data/guardrail_cases.json` |
| `docs/world-spec.md` | spec schema, diagnostic codes |
| `ASSETS.md` | no external assets; colour palette credit |
| `docs/loop-engineering.md` | sources and mapping to the loop-engineering idea |
| `scripts/playtest.py` | headless playwright playthrough (screenshots + GIF); `SAUDADE_CHROME` optional |
| `results/real_model/` | real local-model (gemma3) outputs on two photos and a workshop run, with notes |
| `results/` | sample outputs: 4 games, specs, attempt logs, two screenshots (flat and isometric), playtest.json (the other screenshots and GIFs were removed to keep the branch small; `scripts/playtest.py` makes them again) |

## Optional LLM hook

`SAUDADE_LLM_CMD="python my_model.py"` with `--generator llm`. The command receives JSON on stdin
(`{"task":"generate","memory":...}` or `{"task":"repair","spec":...,"diagnostics":[...]}`) and prints a spec JSON.
Output goes through the same verifier, loop and exporter. Not tested against a real model; tested with a fake command.

## Known limits

One layout template; plain rectangles for graphics; the extractor skips nouns inside verb clauses; the guardrail is keyword/pattern rules in a JSON file (see above) and was scored only on a 52-sentence self-made set, partly written after the rules; area-level layout faults are detected but not repaired; no portfolio or peer-review module, no Pages workflow. Workshop page: the game still uses one layout and generic sprites, so a photo changes *what* is in the world, not how it looks; the change vocabulary is four edits (add, move, rename, remove); surfaces such as walls and floors are listed by the model but can't be placed; no audio recording in the page (CLI only); tried only in headless Chrome, never with real participants. Details are in the numbers printed by `python -m saudade.eval_guardrail`.
