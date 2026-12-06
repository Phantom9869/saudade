# Real model test (6 Dec 2026, IST)

**What ran:** a real local model, **gemma3 (4B, Q4) through Ollama 0.40.21**, on CPU (8 cores, no GPU) on the dev box.
**What did not run:** Groq and Gemini. No API key was available, so those two paths are tested only with mocked HTTP
answers in the real response format (`tests/test_providers.py`). Real Groq testing is pending a free key.

Test photos (not committed; Wikimedia Commons, CC BY-SA 4.0):
- Goa kitchen: ["Interior of the kitchen in a house in Corgao, North Goa district"](https://commons.wikimedia.org/wiki/File:Interior_of_the_kitchen_in_a_house_in_Corgao,_North_Goa_district.jpg) by Alexey Komarov
- Rural stove: ["Kitchen of rural village in North India"](https://commons.wikimedia.org/wiki/File:Kitchen_of_rural_village_in_North_India.jpg) by Shagil Kannur

## Photo -> item list (what gemma3 actually said)

Files: `goa_kitchen_items_run2.json`, `goa_kitchen_items_run3_newprompt.json`, `rural_kitchen_items_run2.json`.
Speed: the first call timed out at the old 60 s limit while the model loaded (limit is now 180 s); later calls took
4-36 s each.

Goa kitchen, my own check against the photo:
- right: tiles, gas cylinder, brown floor, window frame / bars, blue wall, pink plastic (bag), metal pots, broom, sink (run 3)
- wrong: "grey gas cylinder" (it is red), "metal shelves" (it is a blue concrete shelf), "yellow window glass" (sunlight),
  "red plastic bucket" in run 3 (probably the cylinder again)
- missed in most runs: the two-burner gas stove, the water can
- it listed walls, floors and tiles even after the prompt asked it not to (run 3)

Rural stove: right: clay stove / "fire pit", black metal plate (a tawa), ash, sticks. Wrong: the matchbox was a
"white matchbox" in run 1 but a "white cigarette pack" in run 2; "small wooden box" in run 2 is not there.

**Same photo, different answers on every run.** Roughly 6-8 of 10 items are right each time, colours are unreliable,
and the item set changes between runs. This is why the participant confirms or fixes every item before anything is
built; a photo alone is not trusted.

## Plain-words changes with gemma3 (`workshop_run.txt`)

| Change typed | Model edit | Result |
|---|---|---|
| can the broom stand next to the gas cylinder | move broom near cylinder | applied |
| there was a swing by the mango tree | add swing near tree | applied |
| rename Courtyard to Back yard | rename area2 | applied |
| remove the woven mat (no mat in this world) | remove `woven-mat` (id does not exist) | check failed, rules: not understood, page lists what is there |
| can the bicycle go near the window | move the **window frame** near a **bicycle** (wrong way round, bicycle does not exist) | check failed, rules added a bicycle next to the window |

In earlier screenshot runs the model also moved the wrong object twice ("move the broom" when no broom existed -> it
moved the gas cylinder, then the metal pots). That is why `edits.validate` now only accepts objects the participant
actually named. With that check, every wrong model edit seen so far was caught and fell back to the rules.

The game built from this run is `workshop_game.html` (spec: `workshop_spec.json`, with the change log in `edits`).
