"""Templates (one per video type) and the dice that draw each video's shape from them.

A template is a JSON file of pools: structures, angles, looks, deliveries, endings, hooks, cameras, palettes, fonts, captions, fx,
music, plus the scene-kind weights and how many speakers and on-screen characters the type has. ezv ships one per type in
ezv/templates; yours go in ~/.config/ezv/templates/*.json or ./ezv-templates/*.json. A file with a shipped name extends it (lists
are added, values replaced; "replace": ["looks"] swaps a pool outright); a new name is a new type ("extends": "documentary" to
start from one). The dice draw a hand from the pools and the writer (an LLM or your AI tool) picks what fits the idea."""
import json
import random
import re
from pathlib import Path

from . import config

SHIPPED = Path(__file__).parent / "templates"
# ElevenLabs' Infinity voices, which it says stay for good: name → (its id, who they sound like, so the writer can cast characters)
ELEVEN = {
    "darian": ("gOupLcAkjEnguROwi4oS", "male, American, warm, grounded storyteller"),
    "talia": ("OZ0L6eISlOejga3XjDFt", "female, American, warm, soft"),
    "elara": ("WQP7cQUF5aAS6Axh5yaa", "female, American, crisp narrator"),
    "baxter": ("jSuBIjxMKhqIfb0wCK1F", "male, Australian, dry, calm"),
    "eldrin": ("6WwXjDDEMyNmFG95zycZ", "male, British, crisp baritone"),
    "callum": ("fs2OqxduwXgp9foh2xjK", "male, transatlantic, intense"),
    "elowen": ("dvbL7qkNGZY1IqPGZAjM", "female, American, upbeat, modern"),
    "kaelen": ("10NkTYmU7tSz3Kkl3Lex", "male, American, young, rough"),
    "lawrence": ("ktkP7Nsj67dw2zcplQYt", "male, American, bright, informative"),
    "alicia": ("BFd5oBc2DDna33pSi4Gf", "female, British, polished anchor"),
    "maisie": ("QtY3JBOUKEB5xzrRfOKc", "female, American, friendly, casual"),
    "warren": ("7QN34D2r3hCNwbOYIeK0", "male, American, effortless, cool"),
    "jade": ("g7LVvkPWALzPxOQbF6OE", "female, American, young, upbeat"),
    "eddie": ("l7kNoIfnJKPg7779LI2t", "male, American, natural, helpful"),
    "caleb": ("AaOhDHYJ1XLZk74lXhdE", "male, American, trusted guide"),
    "sawyer": ("8dEUmyPMdDdK91vboYih", "male, American, deep midnight storyteller"),
    "finley": ("fnYMz3F5gMEDGMWcH1ex", "male, British, articulate anchor"),
    "florence": ("22N9cF8z0o7y23njdyaY", "female, low, atmospheric storyteller"),
    "wyatt": ("FrS6cKLB1wg4WYgPa9GW", "male, American, older, seasoned mentor"),
}
VOICES = {k: about for k, (_, about) in ELEVEN.items()}
# Its old voices, which it takes away from 2026-12-31 on, or in 2027: never cast any more, but a plan or a character that has one keeps it until
# it is refused; then the one ElevenLabs suggests speaks (adam and bella: my pick, it names none). name → (who comes after, who they sound like)
RETIRED = {
    "adam": ("sawyer", "male, American, deep"),
    "alice": ("alicia", "female, British, confident"),
    "bella": ("talia", "female, American, soft"),
    "bill": ("wyatt", "male, American, older, trustworthy"),
    "brian": ("sawyer", "male, American, deep narrator"),
    "charlie": ("baxter", "male, Australian, casual"),
    "chris": ("caleb", "male, American, casual"),
    "daniel": ("finley", "male, British, authoritative"),
    "eric": ("eddie", "male, American, friendly"),
    "george": ("eldrin", "male, British, warm storyteller"),
    "harry": ("kaelen", "male, American, young, anxious"),
    "jessica": ("jade", "female, American, young, expressive"),
    "laura": ("elara", "female, American, upbeat"),
    "liam": ("lawrence", "male, American, young, energetic"),
    "lily": ("florence", "female, British, warm"),
    "matilda": ("maisie", "female, American, friendly"),
    "river": ("elowen", "neutral, American, relaxed"),
    "roger": ("darian", "male, American, laid-back"),
    "sarah": ("talia", "female, American, soft, confident"),
    "will": ("warren", "male, American, young, friendly"),
}


def about(voice) -> str:
    return VOICES.get(voice) or RETIRED.get(voice, ("", ""))[1]


def known(voice) -> bool:
    """One of ours, or the id of any other ElevenLabs voice."""
    return isinstance(voice, str) and bool(about(voice.lower()) or re.fullmatch(r"[A-Za-z0-9]{20}", voice))


INSTRUMENTS = ("harpsichord", "harp", "music box", "pizzicato", "banjo", "bass", "pad")
ROOMS = ("hall", "cathedral", "small room", "dry")
ENTERS = ("fade", "slide", "zoom", "blur", "flash", "cut", "cut")


def dirs():
    return [SHIPPED, config.home() / "templates", Path.cwd() / "ezv-templates"]


def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        if k in ("replace", "extends"):
            continue
        if k in b.get("replace", []) or k not in out:
            out[k] = v
        elif isinstance(v, list) and isinstance(out[k], list) and k not in ("speakers", "characters"):
            out[k] = out[k] + [x for x in v if x not in out[k]]
        elif isinstance(v, dict) and isinstance(out[k], dict):
            out[k] = out[k] | v
        else:
            out[k] = v
    return out


def raw_templates() -> dict:
    """name -> [layers in load order] across the shipped and user folders."""
    out = {}
    for d in dirs():
        for f in sorted(d.glob("*.json")) if d.is_dir() else []:
            out.setdefault(f.stem, []).append(json.loads(f.read_text()))
    return out


def template(name: str, _seen=()) -> dict:
    raw = raw_templates()
    if name not in raw:
        raise SystemExit(f"no template '{name}': pick one of {', '.join(names())} or add ezv-templates/{name}.json")
    t = {"name": name}
    base = next((l.get("extends") for l in raw[name] if l.get("extends")), None)
    if name != "_base":
        t = _merge(template(base, _seen + (name,)) if base and base not in _seen else template("_base"), {})
    # a type's own lists replace the base's "kinds" weights and structures; other pools are added to the base's
    for layer in raw[name]:
        t = _merge(t, {**layer, "replace": layer.get("replace", []) + (["kinds", "structures", "speakers", "characters"] if layer is raw[name][0] else [])})
    t["name"] = name
    return t


def names() -> list:
    return [n for n in raw_templates() if not n.startswith("_")]


AUTO, FALLBACK = "auto", "explainer"  # auto: the type picked from the idea's words and the author's own files; the fallback when nothing tells


def types() -> dict:
    """Every type the user can pick, auto first, each with what it makes."""
    return {AUTO: "ezv picks the kind from your words and your own files"} | {n: template(n).get("about", "") for n in names()}


def pick(idea: str, files=()) -> tuple:
    """`auto`: the type whose cue words (a template's 'cues', regular expressions) the idea matches most; with the author's own photos
    or videos and no cue, the type made for them ('own'). → (type, the words or the reason), or (None, "") when nothing tells, and the
    writer model picks. ponytail: a count of cue words, not a reading: free and instant, so the app shows the pick before anything is
    paid and one click changes it."""
    best, why, top = None, "", 0
    for n in names():
        t = template(n)
        if t.get("own") and not files:
            continue
        hits = [m[0] for c in t.get("cues", []) if (m := re.search(c, idea, re.I | re.M))]
        if len(hits) > top:
            best, why, top = n, f"from “{hits[0].strip()}”", len(hits)
    if not best and files:
        best = next((n for n in names() if template(n).get("own")), None)
        why = "because you added your own " + ("pictures and videos" if len(set(files)) > 1 else f"{files[0]}s" if len(files) > 1 else files[0])
    return best, why if best else ""


def roll(type_name: str, settings: dict, seed=None, cfg=None) -> dict:
    """The dice for one video: a hand of 3 angles, 3 looks and 2 hooks (the writer picks what fits), single draws for the
    rest, all within the template's rules and the settings (length, aspect, budget)."""
    cfg, t = cfg or config.load(), template(type_name)
    r = random.Random(seed) if seed is not None else random.SystemRandom()
    secs = int(settings["length"])  # the asked length wins: draw only structures that fit it
    fits = [k for k, v in t["structures"].items() if v.get("lo", 0) <= secs <= v.get("hi", 10 ** 6)]
    name = r.choice(fits or list(t["structures"]))
    st = t["structures"][name]
    tall = settings["aspect"] in ("9:16", "4:5")
    avg = (st.get("pace") and 10 / st["pace"]) or r.choice([3, 3.5, 4, 5] if tall or secs <= 90 else [5, 6, 7, 8])
    scenes = max(3, min(90, round(secs / avg)))
    kinds = dict(t["kinds"])
    if settings.get("footage") == "off":
        kinds.pop("footage", None)
    lo, hi = t["speakers"]
    n_speak = r.randint(lo, hi)
    clo, chi = t["characters"]
    n_chars = r.randint(clo, min(chi, max(clo, n_speak)))
    avoid = set(cfg.get("avoid_voices") or [])
    pool = [v for v in VOICES if v not in avoid]
    narrator = settings.get("voice") or r.choice(pool)
    cast = [{"id": "narrator", "voice": narrator, "about": about(narrator), "delivery": r.choice(t["deliveries"])}]
    for _ in range(n_speak - 1):
        v = r.choice([x for x in pool if x not in [c["voice"] for c in cast]])
        cast.append({"id": f"speaker{len(cast)}", "voice": v, "about": VOICES[v], "delivery": r.choice(t["deliveries"])})
    brand = cfg.get("brand") or {}
    bg, text, accent, hi_ = brand.get("palette") or r.choice(t["palettes"])
    m = t["music"]
    caps = settings.get("captions", "karaoke")
    return {
        "type": type_name, "structure": name, "seconds": secs, "scenes": scenes, "moving": 1 if settings["moving"] >= 1 else round(min(1, max(0, settings["moving"] + r.uniform(-0.1, 0.1))), 2),
        "kinds": kinds, "speakers": n_speak, "characters": n_chars, "cast": cast,
        "hand": {"angle": r.sample(t["angles"], min(3, len(t["angles"]))), "look": r.sample(t["looks"], min(3, len(t["looks"]))),
                 "hook": r.sample(t["hooks"], min(2, len(t["hooks"])))},
        "ending": r.choice(t["endings"]), "cameras": r.sample(t["cameras"], min(6, len(t["cameras"]))),
        "fx": r.sample(t["fx"], r.choice([0, 1, 1, 2])),
        "captions": r.choice(t["captions"]) if caps == "auto" else caps,
        "music": None if r.random() < m.get("silence", 0.1) else {
            "instrument": r.choice([i for i in m["instruments"] if i in INSTRUMENTS] or ["pizzicato"]), "mode": r.choice(m["modes"]),
            "beats": r.choice([3, 4, 4]), "bpm": r.randint(*m["bpm"]), "detune": r.choice([0, 0, 0.15, 0.4]), "room": r.choice(ROOMS)},
        "theme": {"bg": bg, "text": text, "accent": accent, "hi": hi_, "display": brand.get("display") or r.choice(t["display_fonts"]),
                  "body": brand.get("body") or r.choice(t["body_fonts"]), "caps": r.random() < 0.6, "size": r.randint(64, 92) if tall else r.randint(52, 68),
                  "enter": r.choice(ENTERS), "stroke": r.random() < 0.5, "tilt": round(r.uniform(-2, 2), 1)},
        "guide": t.get("guide", ""), "rules": t.get("rules", []),
    }
