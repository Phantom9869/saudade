"""Non-text inputs. Each one is turned into a short text description by a pluggable command, then treated
exactly like typed text (same guardrail, extraction, loop). Nothing is described here without a configured command.

  image      SAUDADE_VISION_CMD   "<cmd> IMAGE_PATH"  -> prints a description
  video      ffmpeg + SAUDADE_VISION_CMD: up to 4 frames are sampled, each described, descriptions joined
  narration  a .txt transcript is read directly; audio needs SAUDADE_ASR_CMD "<cmd> AUDIO_PATH" -> prints transcript
"""
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

KINDS = ("text", "image", "video", "narration")  # priority order when an element appears in several inputs
MAX_FRAMES = 4


class InputError(RuntimeError):
    """An input could not be turned into text (no describer configured, missing file, tool failure)."""


def _run(env_var, path, what):
    cmd = os.environ.get(env_var)
    if not cmd:
        raise InputError(f"{what} needs a describer: set {env_var} to a command that takes the file path "
                         f"as its last argument and prints text. Nothing was described.")
    try:
        out = subprocess.run(shlex.split(cmd) + [str(path)], capture_output=True, text=True, timeout=300, check=True)
    except (OSError, subprocess.SubprocessError) as e:
        raise InputError(f"{env_var} command failed for {path}: {e}") from e
    text = out.stdout.strip()
    if not text:
        raise InputError(f"{env_var} returned an empty description for {path}")
    return text


def _frames(video, workdir):
    """Sample up to MAX_FRAMES evenly spaced frames with ffmpeg (ffprobe gives the length when available)."""
    if not shutil.which("ffmpeg"):
        raise InputError("video input needs ffmpeg on PATH to sample frames. Nothing was described.")
    duration = 0.0
    if shutil.which("ffprobe"):
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                           capture_output=True, text=True)
        try:
            duration = float(r.stdout.strip())
        except ValueError:
            pass
    times = [duration * (i + 0.5) / MAX_FRAMES for i in range(MAX_FRAMES)] if duration > 0 else [0, 2, 4, 6]
    frames = []
    for i, t in enumerate(times):
        out = Path(workdir) / f"frame{i}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", str(out)],
                       capture_output=True)
        if out.exists():
            frames.append(out)
    if not frames:
        raise InputError(f"ffmpeg could not read any frame from {video}")
    return frames


def _with_provider(kind, path, provider):
    """Use a free model (saudade/providers.py) instead of a describer command. Errors are InputErrors, nothing is faked."""
    from . import providers
    try:
        if kind == "image":
            res = providers.describe_image_file(provider, path)
            if not res["items"]:
                raise InputError(f"{provider.name} saw nothing it could list in {path}")
            return "There is " + ", ".join("the " + i for i in res["items"]), f"{provider.name} {res['model']}"
        return providers.transcribe(provider, path), f"{provider.name} {provider.model('asr')}"
    except providers.ProviderError as e:
        raise InputError(f"{provider.name} could not describe {path}: {e}") from e


def describe(kind, path, provider=None):
    """Return {"kind", "path", "text", "describer"} for one non-text input. provider: optional providers.Provider."""
    path = Path(path)
    if not path.is_file():
        raise InputError(f"{kind} file not found: {path}")
    if provider is not None and (kind == "image" or (kind == "narration" and path.suffix.lower() not in (".txt", ".md"))):
        text, how = _with_provider(kind, path, provider)
    elif kind == "image":
        text, how = _run("SAUDADE_VISION_CMD", path, "image input"), "SAUDADE_VISION_CMD"
    elif kind == "video":
        with tempfile.TemporaryDirectory() as tmp:
            frames = _frames(path, tmp)
            texts = [_run("SAUDADE_VISION_CMD", f, "video input") for f in frames]
        text, how = " ".join(dict.fromkeys(_sentence(t) for t in texts)), f"ffmpeg + SAUDADE_VISION_CMD ({len(frames)} frames)"
    elif kind == "narration":
        if path.suffix.lower() in (".txt", ".md"):
            text, how = path.read_text(encoding="utf-8").strip(), "transcript file"
        else:
            text, how = _run("SAUDADE_ASR_CMD", path, "audio narration"), "SAUDADE_ASR_CMD"
        if not text:
            raise InputError(f"narration is empty: {path}")
    else:
        raise InputError(f"unknown input kind {kind!r}")
    return {"kind": kind, "path": path.name, "text": " ".join(text.split()), "describer": how}


def _sentence(text):
    text = " ".join(text.split())
    return text if text[-1:] in ".!?" else text + "."


def combine(parts):
    """Join the texts of all inputs into one memory string (typed text first)."""
    return " ".join(_sentence(p["text"]) for p in parts if p["text"].strip())


def tag_inputs(spec, parts):
    """Record which input each from_memory element came from (first match in KINDS order, plus any others)."""
    from .extract import stem
    words = {p["kind"]: {stem(w) for w in re.findall(r"[A-Za-z]+", p["text"])} for p in parts}
    order = [k for k in KINDS if k in words]
    for el in spec["areas"] + spec["objects"]:
        prov = el["provenance"]
        if prov["origin"] != "from_memory":
            continue
        src = {stem(w) for w in re.findall(r"[A-Za-z]+", str(prov["source"]))}
        found = [k for k in order if src & words[k]]
        prov["input"] = found[0] if found else "text"
        prov["also_in"] = found[1:]
    spec["inputs"] = [{"kind": p["kind"], "path": p.get("path"), "describer": p.get("describer", "typed"), "text": p["text"]}
                      for p in parts]
