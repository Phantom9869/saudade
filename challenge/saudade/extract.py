"""Rule-based noun extraction from a short memory (no NLP library, no model).

Splits the text into clauses and noun phrases with small word lists. It is deliberately simple:
nouns inside verb clauses ("where we flew kites") are skipped, and unknown single words are
ignored. Everything it did not understand is returned in `unclassified` so a human can see it.
"""
import re

DET = {"the", "a", "an", "my", "our", "her", "his", "their", "your", "some", "this", "these", "those", "its"}
PREP = {"of", "in", "on", "at", "behind", "near", "by", "from", "outside", "inside", "under", "beside",
        "across", "around", "into", "to", "for", "over", "through", "beyond", "along", "down", "up",
        "was", "were", "is", "are", "there", "had", "have", "has", "always", "used", "every", "all", "many"}
CLAUSE = {"i", "we", "you", "they", "he", "she", "it", "who", "that", "which", "where", "when", "while",
          "because", "so", "would", "could", "can", "will", "let"}
KEEP_ING = {"ceiling", "morning", "evening", "building", "painting", "string", "spring", "clothing", "wedding"}
PLACE = {"kitchen", "house", "home", "room", "garden", "lane", "street", "village", "town", "city", "school",
         "temple", "market", "beach", "terrace", "rooftop", "courtyard", "library", "shop", "attic", "porch",
         "playground", "neighbourhood", "neighborhood", "kingdom", "castle", "palace", "forest", "farm",
         "orchard", "hostel", "bakery", "cafe", "park", "field", "treehouse", "hall"}
PERSON = {"grandmother", "grandfather", "grandma", "grandpa", "mother", "father", "mom", "dad", "mum", "aunt",
          "uncle", "sister", "brother", "cousin", "friend", "friends", "teacher", "neighbour", "neighbor",
          "shopkeeper", "baker", "cook", "whale", "dragon", "fairy", "mermaid", "turtle", "dolphin", "cat", "dog"}
CREATURE = {"whale", "dragon", "fairy", "mermaid", "turtle", "dolphin", "cat", "dog"}
FURNITURE = {"table", "chair", "stove", "bed", "sofa", "shelf", "bench", "tree", "fountain", "stall", "cart",
             "desk", "cupboard", "swing", "well", "statue", "bridge", "palace", "castle", "counter", "oven",
             "window", "door", "fireplace", "cabinet", "reef", "rock", "boat"}
KEEPSAKE = {"jam", "photo", "letter", "locket", "shell", "pearl", "toy", "book", "kite", "ring", "bracelet",
            "doll", "coin", "candy", "jar", "ball", "marble", "bangle", "key", "lantern", "map", "pickle"}
ITEM = {"radio", "bicycle", "bike", "camera", "clock", "lamp", "basket", "pot", "kettle", "guitar", "carrom",
        "cake", "sweet", "chutney", "bat", "tape", "gramophone", "umbrella", "hammock"}
ABSTRACT = {"song", "music", "smell", "memory", "laughter", "love", "joy", "stories", "story", "sound",
            "evening", "morning", "night", "summer", "winter", "monsoon", "rain", "game"}
GENERIC = {"end", "way", "time", "day", "year", "thing", "lot", "bit", "kind", "sort", "part", "side", "place",
           "life", "one", "two", "three", "everyone", "everything", "nothing", "something"}
IMAGINARY = {"mermaid", "underwater", "dragon", "fairy", "wizard", "magic", "magical", "enchanted", "unicorn",
             "spaceship", "mermaids", "fairies", "dragons"}
SEA = {"underwater", "sea", "ocean", "mermaid", "reef", "coral", "whale", "pearl", "pearls", "dolphin"}
SEPWORDS = {"and", "with", "plus", "but", "or"}


def stem(word):
    w = word.lower().replace("'s", "")
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    return w[:-1] if w.endswith("s") and not w.endswith("ss") and len(w) > 3 else w


def _verbish(w):
    return (w.endswith("ing") and len(w) > 5 and w not in KEEP_ING) or (w.endswith("ed") and len(w) > 4)


def _adjective(toks, i):
    """Is the -ed word at toks[i] an adjective inside a noun phrase ("brown tiled floor") rather than a verb
    ("the radio played old songs")? Yes only if the next word is a known concrete noun, or the next word is a
    non-abstract word that ends the phrase (comma, full stop, "and", end of text)."""
    if not toks[i].group().lower().endswith("ed") or i + 1 >= len(toks):
        return False
    nxt = toks[i + 1].group().lower()
    if not nxt[0].isalpha() or nxt in SEPWORDS | DET | PREP | CLAUSE:
        return False
    if stem(nxt) in PLACE | PERSON | FURNITURE | KEEPSAKE | ITEM:
        return True
    ends = i + 2 >= len(toks) or not toks[i + 2].group()[0].isalpha() or toks[i + 2].group().lower() in SEPWORDS
    return ends and stem(nxt) not in ABSTRACT | GENERIC


def extract(memory):
    out = {"places": [], "people": [], "things": [], "proper": [], "abstract": [], "unclassified": []}
    used = set()
    state = {"cur": [], "det": False, "skip": False}

    def flush():
        if state["cur"]:
            _classify(state["cur"], state["det"], out, used)
        state["cur"], state["det"] = [], False

    # tokens are separators (punctuation or and/with/...) or words
    toks = list(re.finditer(r"[,:;.!?()\u2014]|\b(?:and|with|plus|but|or)\b|[A-Za-z]+(?:'[A-Za-z]+)?", memory, re.I))
    for i, m in enumerate(toks):
        raw, low = m.group(), m.group().lower()
        if not raw[0].isalpha() or low in SEPWORDS:
            flush(); state["skip"] = False
            continue
        base = low[:-2] if low.endswith("'s") else low
        before = memory[:m.start()].rstrip()
        at_start = not before or before[-1] in ".!?"
        if state["skip"]:
            continue
        if base in CLAUSE:
            flush(); state["skip"] = True
        elif base in PREP:
            flush()
        elif base in DET:
            state["det"] = state["det"] or not state["cur"]
        elif state["cur"] and _verbish(base) and not _adjective(toks, i):
            flush()
        elif raw[0].isupper() and not at_start and base not in PERSON | PLACE:
            out["proper"].append(raw); used.add(low)
        else:
            state["cur"].append((raw, base, low.endswith("'s")))
    flush()
    words = {w.lower() for w in re.findall(r"[A-Za-z]{2,}", memory)}
    known = DET | PREP | CLAUSE | SEPWORDS | {w for w in used}
    stems = {stem(u) for u in used}
    out["unclassified"] = sorted(w for w in words - known if stem(w) not in stems)
    return out


def _classify(cur, had_det, out, used):
    toks = [b for _, b, _ in cur]
    used.update(toks)
    used.update(r.lower() for r, _, _ in cur)
    head = stem(toks[-1])
    mods = [t for t in toks[:-1] if t in PERSON]
    name = " ".join(r for r, b, poss in cur if not (poss and b in PERSON) or head in PERSON)
    raw = " ".join(r for r, _, _ in cur)
    if head in ABSTRACT:
        out["abstract"].append(head)
    elif head in GENERIC:
        pass
    elif head in PLACE:
        out["places"].append({"head": head, "name": name, "raw": raw})
        out["people"] += [m for m in mods if m not in CREATURE]
    elif head in PERSON:
        out["people"].append(head)
    elif head in FURNITURE | KEEPSAKE | ITEM or had_det or len(cur) >= 2:
        out["things"].append({"head": head, "name": name or raw})
        out["people"] += [m for m in mods if m not in CREATURE]
    else:
        out["unclassified"].append(head)


def setting_of(memory, ex):
    words = {w.lower() for w in re.findall(r"[A-Za-z]+", memory)}
    if words & IMAGINARY:
        return "imaginary"
    return "real_place" if ex["proper"] else "personal_place"
