"""FAKE describer for demos and tests: prints canned text chosen by file name. It does not look at the file.
Use it as SAUDADE_VISION_CMD / SAUDADE_ASR_CMD to try the multi-input plumbing without any model."""
import sys

CANNED = {"drawing.png": "A red kite and a wooden bench in a sunny garden.",
          "story.wav": "Grandmother's kitchen with a blue table and mango jam."}
name = sys.argv[-1]
for key, text in CANNED.items():
    if name.endswith(key):
        print(text)
        break
else:
    sys.exit(f"fake describer has no canned text for {name}")
