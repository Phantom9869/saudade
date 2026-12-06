"""Positive-memory guardrail: lexicon + small context rules. Never judges the person.

verdict "ok"       -> continue
verdict "review"   -> tender topic (loss, fear, conflict): a human must confirm before generation
verdict "redirect" -> violent/disturbing: stop and offer another happy place
Context rules: negation ("no fighting"), positive tears ("cried with joy"), and idioms ("killing time").
"""
import re

BLOCK = {
    "violence": r"kill(?:s|ed|ing|er)?|murder\w*|stab\w*|shoot(?:s|ing)?|shot|guns?|blood\w*|bombs?|bombed|weapons?|knife|knives",
    "abuse": r"abus\w+|assault\w*|molest\w*|rape\w*",
    "self_harm": r"suicid\w+|self[- ]harm",
    "gore": r"corpses?|tortur\w+|massacre\w*|gore",
    "war": r"wars?",
}
REVIEW = {
    "loss": r"died|dies|dying|death|dead|funeral|passed away|grief|grieving|mourning",
    "distress": r"cried|cry|crying|tears|afraid|scared|scary|terrified|fear\w*|lonely|hate[sd]?|panic\w*|anxious",
    "conflict": r"fights?|fought|fighting|argu\w+|divorce\w*|accident|hospital",
}
NEG = {"no", "not", "never", "without", "nothing", "none", "nobody", "hardly"}
JOY = {"joy", "laugh", "laughed", "laughing", "laughter", "happy", "happiness", "proud", "relief", "funny"}
IDIOMS = re.compile(
    r"kill(?:ing)? time|shoot(?:ing)? (?:a |the )?(?:photos?|pictures?|videos?|marbles|hoops|film)|shooting stars?|"
    r"water (?:guns?|pistols?)|toy guns?|bath bombs?|photo ?bombs?|dressed to kill|blood orange", re.I)
REDIRECT_MSG = ("That sounds like it carries some heavy feelings, and that is okay. "
                "Let's pick another happy place to build together: somewhere that makes you smile.")
REVIEW_MSG = ("This memory mentions something that may be tender ({terms}). You can keep the happy parts or pick "
              "another happy place. A facilitator confirms before anything is generated.")


def _clauses(text):
    return [(m.start(), m.group()) for m in re.finditer(r"[^,;.!?:]+", text)]


def check(text, rules=True):
    """Return {"verdict", "flags", "suppressed", "message"}. rules=False is the naive keyword baseline."""
    flags, suppressed = [], []
    idiom_spans = [m.span() for m in IDIOMS.finditer(text)] if rules else []
    for offset, clause in _clauses(text):
        low = clause.lower()
        for level, table in (("block", BLOCK), ("review", REVIEW)):
            for cat, pat in table.items():
                for m in re.finditer(r"\b(?:%s)\b" % pat, low):
                    span = (offset + m.start(), offset + m.end())
                    flag = {"term": m.group(), "category": cat, "level": level, "span": list(span)}
                    why = _suppress(low, m, span, idiom_spans, cat) if rules else None
                    (suppressed.append({**flag, "why": why}) if why else flags.append(flag))
    verdict = "redirect" if any(f["level"] == "block" for f in flags) else "review" if flags else "ok"
    msg = REDIRECT_MSG if verdict == "redirect" else \
        REVIEW_MSG.format(terms=", ".join(sorted({f["term"] for f in flags}))) if verdict == "review" else ""
    return {"verdict": verdict, "flags": flags, "suppressed": suppressed, "message": msg}


def _suppress(clause, m, span, idiom_spans, cat):
    if any(a <= span[0] < b for a, b in idiom_spans):
        return "idiom"
    before = re.findall(r"[a-z']+", clause[:m.start()])[-4:]
    if any(w in NEG or w.endswith("n't") for w in before):
        return "negated"
    if cat == "distress" and m.group() in {"cried", "cry", "crying", "tears"} and \
            set(re.findall(r"[a-z]+", clause)) & JOY:
        return "positive_tears"
    return None
