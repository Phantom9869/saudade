# World spec (version 1)

Coordinates are `[x, y]` grid cells, y down. Walkable = floor (inside an area, or a door cell) and not covered by a solid object.

```jsonc
{
  "version": 1,
  "memory": "original text",
  "setting": "real_place | personal_place | imaginary",
  "title": "Grandmother's kitchen, Goa",
  "theme": {"name": "warm | sea", "bg": "#hex", "floor": ["#hex", "#hex"],
            "tint": "#hex", "accent": "#hex",                 // optional visual hints; the game has defaults
            "extra_areas": [...], "decor": [...]},
  "grid": {"w": 23, "h": 12},
  "areas": [{"id": "area1", "name": "...", "rect": [x, y, w, h], "provenance": {...},
             "texture": "planks | grass | pebbles | ripples | none"}],   // texture is optional: without it the game picks one from the area's name
  "doors": [{"id": "door1", "pos": [x, y], "connects": ["area1", "area2"], "provenance": {...}}],
  "objects": [{
    "id": "mango-jam", "name": "Mango jam",
    "kind": "host | keepsake | furniture | item | decor",
    "area": "area2", "pos": [x, y], "size": [w, h], "solid": false,
    "provenance": {"origin": "from_memory | added_by_system", "source": "text it came from or reason", "status": "pending | adopted",
                   "input": "text | image | video | narration",   // from_memory only: first input that contains it
                   "also_in": []}                                  // other inputs that also contain it
  }],
  "spawn": [x, y],
  "goal": {"keepsake": "<object id>", "host": "<object id>"},   // pick up the keepsake, bump into the host
  "hint_line": "...", "win_line": "...",
  "inputs": [{"kind": "text | image | video | narration", "path": "file name", "describer": "how it became text", "text": "..."}],
  "dropped": [{"name": "...", "stem": "...", "reason": "..."}],  // memory nouns that did not make it, with reasons
  // added by the pipeline:
  "guardrail": {"verdict": "ok | review", "human_approved": false, "rules": "guardrail_rules.json", "notes": ["passed away"]},
  "fidelity": {...}, "verification": {"passed": true, "attempts": [...], "solution_keys": ["w", "d", ...]}
}
```

Rules: keepsake is non-solid (walk onto it), host and furniture/items/decor are solid. `provenance.status` is `pending` until the participant review step marks it `adopted`; rejected elements are removed and listed in `dropped`.

## Diagnostic codes (verify.py)

| sensor | code | meaning |
|---|---|---|
| schema | `schema` | missing keys or malformed spec |
| layout | `area_out_of_bounds`, `area_overlap`, `out_of_bounds`, `outside_area`, `overlap` | geometry |
| collision | `spawn_blocked`, `door_misplaced`, `door_blocked`, `target_blocked` | spawn/doors/targets not on walkable cells |
| playability | `unreachable`, `door_unreachable`, `not_finishable`, `missing_goal` | BFS from spawn |
| anti_trap | `sealed_pocket` | walkable cells not connected to spawn |
| safety | `unsafe_text` (error), `review_text` (warning) | guardrail on every text in the spec |
| visual | `bad_color`, `low_contrast`, `bad_texture` | theme colours must be `#rrggbb`; floor vs wall contrast >= 2; accent vs page background >= 4.5 (WCAG ratio); an area's `texture`, if given, must be a known one. A spec with no theme, no `tint`/`accent` and no `texture` is valid |
| provenance | `false_provenance` | `from_memory` element whose source words are not in the memory |
