"""A universe: the rules, the look and the cast that several videos share. Each video made in it is an episode.

A folder in the workdir like a video's, with universe.json (no plan.json, so it is never taken for a video) and cast/ (the portraits).
An episode is an ordinary video whose plan carries `universe`: a copy of what it took from there (rules, look, the characters in it, what
happened before), so it stays whole when the universe changes, moves or is deleted. `hold` puts that copy back over whatever a writer
model answers: the cast and the look are the universe's, never the model's."""
import json
import random
import re
import shutil
import time
from pathlib import Path

from . import api, config, dice, engine, presets, spend

STORIES = {"alone": "every episode stands on its own", "continues": "each episode carries on from the ones before it"}
FIELDS = ("name", "rules", "look", "story", "type", "format", "mode", "voice", "budget", "limit")  # what `edit` may change, with any setting of its episodes
OWN = ("name", "role", "voice", "delivery")  # what may be changed about a character without drawing it again
FRAMING = "From the waist up, facing the camera, neutral expression, both hands empty, even soft light, plain mid-grey background."
CASTING = ("This is the reference portrait of {name}, a character of a series{asked}. Every later picture of them is drawn from it and from your words. Return ONLY JSON: "
           '{{"look": "one line, at most 45 words, to know them by: age (the one given, if one is), build, skin, hair, face, clothes with their colours, one signature detail. Only what the '
           'portrait shows, no mood, no background", "voice": "the one of these that suits them best: {voices}", "delivery": "3 to 6 words: how they speak"}}')
PITCH = """You are the head writer of a series. Pitch {n} episodes that could only happen in this universe. Each is ONE situation with a want, an obstacle and a turn, told in one or two plain sentences that say who (by name, never by id) and what goes wrong. The {n} must differ in place, in who drives it and in how it ends. Nothing that happened before happens again.

{universe}

Return ONLY JSON: {{"pitches": [{{"title": "2-5 words", "idea": "the one or two sentences", "cast": ["character ids"]}}]}}"""
# a random episode starts from one of each, drawn here: a model asked for "something random" writes the same few stories
SPARKS = (("a wrong delivery", "a bet nobody should have made", "a surprise inspection", "a lost key", "a power cut", "an uninvited guest", "a birthday everyone forgot",
           "a rumour", "a broken machine", "a secret door", "a very bad review", "a job interview", "a missing pet", "an old photograph", "a contest with one entrant",
           "a letter meant for someone else", "a storm", "a borrowed thing that comes back changed", "the last one of something", "a noise nobody else hears"),
          ("someone has to lie to be kind", "the plan works too well", "two of them want the same thing", "the quiet one knew all along", "the fix is worse than the problem",
           "they were wrong about who needs help", "it was never lost", "the smallest person in the room decides it", "they have ten minutes", "nobody can say what is really going on"))


def folder(slug) -> Path:
    return config.video_dir(slug)


def load(slug) -> dict:
    f = folder(slug) / "universe.json"
    if not f.exists():
        raise SystemExit(f"no universe '{slug}' in {config.workdir()}")
    return json.loads(f.read_text())


def save(slug, fn) -> dict:
    """Read, change, write, in one go: a portrait takes half a minute to draw, and what was edited meanwhile must survive it."""
    u = load(slug)
    fn(u)
    api.save(folder(slug) / "universe.json", json.dumps(u, indent=1, ensure_ascii=False).encode())
    return u


def settings(u) -> dict:
    return presets.resolve(u["mode"], u["format"], (u.get("settings") or {}) | {"voice": u.get("voice"), "max_cost": u["budget"]}, kind=u["type"])


def create(name, rules="", look="", story="alone", type=None, format=None, mode=None, overrides=None) -> dict:
    """Free: a name and its rules. What is left open is rolled once, here, and then stays: the look, the narrator, the colours and
    lettering of the titles, the instrument of the music."""
    from . import writer
    name = " ".join(str(name).split())[:80]
    if not name:
        raise SystemExit("a universe needs a name")
    cfg = config.load()
    base = slug = writer.slugify(name)
    for n in range(2, 999):
        if not folder(slug).exists():
            break
        slug = f"{base}-{n}"
    if type in (None, "", dice.AUTO):
        type = dice.pick(f"{name}. {rules}")[0] or "story"
    st = presets.resolve(mode, format, overrides, cfg, type)
    roll = dice.roll(type, st, cfg=cfg)
    u = {"slug": slug, "name": name, "rules": rules.strip(), "look": look.strip() or roll["hand"]["look"][0], "story": story or "alone", "type": type, "format": st["format"],
         "mode": st["mode"], "settings": overrides or {}, "voice": st.get("voice") or roll["cast"][0]["voice"], "budget": 2.0, "characters": {},
         "brand": {"theme": {k: v for k, v in roll["theme"].items() if k != "size"}, "music": roll["music"]}, "created": time.strftime("%F %T")}
    checked(u)
    api.save(folder(slug) / "universe.json", json.dumps(u, indent=1, ensure_ascii=False).encode())
    return u


def checked(u):
    if u["story"] not in STORIES:
        raise SystemExit(f"story must be one of {', '.join(STORIES)}")
    if u["type"] not in dice.names():
        raise SystemExit(f"type must be one of {', '.join(dice.names())}")
    if not u["name"].strip() or not u["look"].strip():
        raise SystemExit("a universe needs a name and a look")
    if not float(u["budget"]) > 0:
        raise SystemExit("the budget must be more than 0")
    if not 0 <= float(u.get("limit") or 0) < 1e6:
        raise SystemExit("the limit: an amount in $ for its cast and its episodes together, or 0 for none of its own")
    settings(u)  # the mode and the format


def edit(slug, changes) -> dict:
    """The universe's own words and defaults. They count from the next episode on: what is written stays as it is."""
    if bad := [k for k in changes if k not in FIELDS and k not in presets.SETTINGS]:
        raise SystemExit(f"cannot change {', '.join(bad)}: a universe has {', '.join(FIELDS)}, and any setting (`ezv options settings`)")

    def fn(u):
        for k, v in changes.items():
            try:
                if k in FIELDS:
                    u[k] = float(v or 0) if k in ("budget", "limit") else str(v).strip()
                elif v in ("", None):  # back to what the mode and the format say
                    u["settings"].pop(k, None)
                else:
                    u["settings"][k] = presets.parse(k, v)
            except ValueError:
                raise SystemExit(f"{k}: '{v}' is not a number")
        checked(u)
    return save(slug, fn)


# ---------- episodes ----------
def episodes(slug) -> list:
    """(folder, plan) of every video made in it, in order."""
    out = []
    for f in config.workdir().glob("*/plan.json"):
        try:
            plan = json.loads(f.read_text())
        except ValueError:
            continue
        if (plan.get("universe") or {}).get("slug") == slug:
            out.append((f.parent, plan))
    return sorted(out, key=lambda e: (e[1]["universe"].get("episode") or 0, e[0].name))


def made(d) -> bool:  # is there anything of it but words?
    return any((d / x).is_dir() and any((d / x).iterdir()) for x in ("img", "audio", "clips", "out"))


def locked(slug, eps=None) -> dict:
    """{character: the title of the first episode made with them}. Their face, voice and name stay: an edit would split the series in two."""
    out = {}
    for d, plan in episodes(slug) if eps is None else eps:
        for c in plan["universe"].get("cast") or {}:
            if c in (plan.get("characters") or {}) and made(d):
                out.setdefault(c, plan.get("title") or d.name)
    return out


def free(slug, u, cid) -> dict:
    """The character, if it can still be changed."""
    if cid not in u["characters"]:
        raise SystemExit(f"no character '{cid}' in {u['name']}: " + (", ".join(u["characters"]) or "it has none yet"))
    if title := locked(slug).get(cid):
        raise SystemExit(f"{u['characters'][cid]['name']} is in “{title}”, which is already made, so they stay as they are. Make them older or younger instead: that is a new character.")
    return u["characters"][cid]


# ---------- the cast ----------
def draw_usd(u) -> float:  # a portrait, and the look at it
    return round(engine.still_usd(settings(u)["image_model"]) + 0.003, 4)


def eyes(st) -> str | None:
    """A model that takes pictures, to put a portrait into words: the cheap one, else the writer."""
    return next((m for m in (presets.LOOKUP, st["llm"]) if not config.denied(m)
                 and "image" in ((api.model("text", m).get("architecture") or {}).get("input_modalities") or [])), None)


def words_for(d, st, u, name, f, said, keep) -> dict:
    """The finished portrait in words, with a voice to suit: pictures are drawn from both, so the words must say what the portrait shows.
    keep: what stands when nobody can look at it."""
    from . import writer
    taken = {c.get("voice") for c in u["characters"].values()} | {u.get("voice")} | set(config.load().get("avoid_voices") or [])
    pool = [v for v in dice.VOICES if v not in taken] or list(dice.VOICES)
    out = {"voice": random.choice(pool), "delivery": "natural"} | keep
    if not (llm := eyes(st)):
        return out
    ask = CASTING.format(name=name, asked=f" ({said})", voices="; ".join(f"{v} ({dice.VOICES[v]})" for v in pool))
    try:
        got = writer.parse_json(api.chat(d, llm, [{"role": "user", "content": [{"type": "text", "text": ask}, engine.ref_image(f)]}], st["max_cost"], est=0.005, what="casting",
                                         json_mode=True, max_tokens=3000, effort="low"))
    except (RuntimeError, ValueError) as e:
        print(f"  ! the portrait was not read ({str(e)[:90]}): your own words stand")
        return out
    out |= {"look": str(got["look"]).strip()} if got.get("look") else {}
    out |= {"voice": got["voice"]} if got.get("voice") in pool and "voice" not in keep else {}
    out |= {"delivery": str(got["delivery"]).strip()} if got.get("delivery") and "delivery" not in keep else {}
    return out


def character(slug, name="", look="", photo=None, agreed=False, as_is=False, cid=None, change="", age="") -> str:
    """Draw a character and keep it. → its id
    new: `look` in words, or a `photo` (`agreed`: it shows the person asking, or someone who said yes; `as_is`: the photo itself is the portrait);
    `cid` + `change`: drawn again from its portrait with only that changed; `cid` + `age`: a new character, the same person at another age."""
    from . import writer
    u, d = load(slug), folder(slug)
    st, was = settings(u), u["characters"].get(cid) if cid else None
    if cid and not was:
        raise SystemExit(f"no character '{cid}' in {u['name']}")
    name, look, change, age = (" ".join(str(x or "").split()) for x in (name, look, change, age))
    engine.status(d, stage="casting", error=None)
    (d / "cast").mkdir(exist_ok=True)
    refs, source, asked = [], None, look
    end = f"{FRAMING} {u['look']}.{engine.NO_TEXT}"
    if was and age:
        if was.get("of"):
            raise SystemExit(f"{was['name']} is already another age of {was['of']}: make it from {was['of']}, so the face does not drift")
        asked = f"at {age} years old" if re.fullmatch(r"\d{1,3}", age) else age
        name = name or f"{was['name']} {asked.removesuffix(' years old')}"
        refs = [d / was["ref"]]
        prompt = (f"The same person as in the reference portrait, {asked}: unmistakably them, with the same bone structure, eyes, nose, mouth and skin tone, and the hair, skin, build and "
                  f"clothes of that age. Keep one thing they always wear or carry. {end}")
    elif was:
        free(slug, u, cid)
        if not change:
            raise SystemExit("say what to change about them")
        name, asked, refs = was["name"], change, [d / was["ref"]]
        prompt = f"The same character as in the reference portrait, with only this changed: {change}. Everything else stays exactly as it is: the same face, hair, clothes and light. {end}"
    elif photo:
        src = Path(photo).expanduser()
        if not agreed:
            raise SystemExit("a character from a photo needs a yes: that it is you, or that the person in it agreed to be in your videos (--agreed)")
        if not src.is_file() or writer.look(src)["kind"] != "picture":
            raise SystemExit(f"{src.name}: not a picture ezv can read (jpg, png, webp)")
        source = d / "cast" / f"photo-{api.h(src.read_bytes())}.jpg"
        if not source.exists():
            engine.ff("-i", src, "-vf", "scale=1536:1536:force_original_aspect_ratio=decrease:force_divisible_by=2", "-frames:v", "1", "-q:v", "2", source)
        refs = [source]
        prompt = (f"The same person as in the reference photograph, recognisably them: their own face, age, hair and skin tone. {look.rstrip('.') + '. ' if look else ''}{end}")
    elif look:
        prompt = f"Character reference portrait: {look.rstrip('.')}. {end}"
    else:
        raise SystemExit("describe the character, or give a photo")
    name = name or "New character"
    if source and as_is:
        f = source
        print(f"{name}: the photo itself is the portrait")
    else:
        f = d / "cast" / f"{api.h(prompt, st['image_model'], *[r.name for r in refs], time.time())}.png"  # asked again, it is drawn again
        engine.gen(d, {"settings": st}, prompt, f, aspect="1:1", refs=refs, vf="scale=1024:1024")
    keep = {k: was[k] for k in (("voice", "delivery") if not age else ()) if was and was.get(k)}
    said = f"{was['look']}; now {asked}" if was else look or "the person in the photograph"
    entry = words_for(d, st, u, name, f, said, {"look": said} | keep)  # with what was known before: a face does not show its exact age
    entry |= {"ref": f"cast/{f.name}", "asked": asked}

    def fn(u):
        nonlocal cid
        if was and not age:
            c = u["characters"].get(cid)
            if not c:
                raise SystemExit(f"{name} was removed meanwhile")
            c["tries"] = [*c["tries"], {k: entry[k] for k in ("ref", "look", "asked")}][-12:]
            c |= {k: entry[k] for k in ("ref", "look")}
            return
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:32] or "character"
        new = next(x for x in (base, *(f"{base}-{n}" for n in range(2, 999))) if x not in u["characters"] and x != "narrator" and not re.fullmatch(r"speaker\d+", x))
        c = {"name": name, "role": was.get("role", "") if was else "", **{k: entry[k] for k in ("look", "voice", "delivery", "ref")},
             "tries": [{k: entry[k] for k in ("ref", "look", "asked")}]}
        c |= {"photo": f"cast/{source.name}"} if source else {}
        c |= {"of": cid, "age": age} if was else {}
        u["characters"][new] = c
        cid = new
    u = save(slug, fn)
    refresh(slug, u, cid)
    engine.status(d, stage="done")
    print(f"cast ✓ {u['characters'][cid]['name']} ({cid}): {u['characters'][cid]['look']}")
    return cid


def recast(slug, cid, changes=None, pick=None, remove=False) -> dict:
    """Free: a character's name, role, voice or delivery, an earlier portrait of them, or out of the universe."""
    changes = changes or {}
    if bad := [k for k in changes if k not in OWN]:
        raise SystemExit(f"cannot change {', '.join(bad)}: {', '.join(OWN)}; how they look is drawn again from words")
    if changes.get("voice") and not dice.about(changes["voice"]):
        raise SystemExit(f"no voice '{changes['voice']}': {', '.join(dice.VOICES)}")

    def fn(u):
        c = free(slug, u, cid)
        if remove:
            if kids := [x["name"] for x in u["characters"].values() if x.get("of") == cid]:
                raise SystemExit(f"{', '.join(kids)} is drawn from {c['name']}: remove that one first")
            del u["characters"][cid]
            return
        if pick is not None:
            if not 0 <= int(pick) < len(c["tries"]):
                raise SystemExit(f"{c['name']} has portraits 0-{len(c['tries']) - 1}")
            c |= {k: c["tries"][int(pick)][k] for k in ("ref", "look")}
        c |= {k: " ".join(str(v).split()) for k, v in changes.items()}
        c["name"] = c["name"] or cid
    u = save(slug, fn)
    refresh(slug, u, cid)
    return u


def refresh(slug, u, cid):
    """An episode that is only written gets the character as it is now; one that is made was never open to the change."""
    from . import writer
    for d, plan in episodes(slug):
        if cid in (plan["universe"].get("cast") or {}) and cid in u["characters"] and not made(d):
            plan["universe"]["cast"][cid] = carry(d, u, cid)
            if plan.get("scenes"):
                hold(plan)
                writer.keep(d, plan, undo=False)
            else:
                (d / "plan.json").write_text(json.dumps(plan, indent=1, ensure_ascii=False))


# ---------- a universe in an episode ----------
def carry(d, u, cid) -> dict:
    """A character as the plan has it, its portrait copied into the episode's folder."""
    c = u["characters"][cid]
    (d / "cast").mkdir(parents=True, exist_ok=True)
    if not (d / c["ref"]).exists():
        shutil.copy2(folder(u["slug"]) / c["ref"], d / c["ref"])
    return {k: c[k] for k in ("name", "role", "look", "voice", "delivery", "ref", "of", "age") if c.get(k)}


def enter(d, plan, u, cast=None, surprise=False) -> dict:
    """Make a new plan an episode: the universe's cast (`cast`: only these, and all of them), look, narrator, titles and sound, and what
    happened in the episodes before."""
    if bad := [c for c in cast or [] if c not in u["characters"]]:
        raise SystemExit(f"not in {u['name']}: {', '.join(bad)} (it has {', '.join(u['characters']) or 'no characters yet'})")
    past = [(e, p) for e, p in episodes(u["slug"]) if e != d]
    told = lambda p: " ".join(str(b["point"]) for b in p.get("beats") or [] if isinstance(b, dict) and b.get("point"))[:600] or p.get("description", "")[:300]
    before = [{"n": p["universe"].get("episode"), "title": p.get("title", ""), "what": told(p)} for _, p in past if p.get("scenes")][-12:]
    sets = {}
    for _, p in past:
        sets |= {k: {"look": x["look"]} | ({"blocking": x["blocking"]} if x.get("blocking") else {}) for k, x in (p.get("places") or {}).items() if isinstance(x, dict) and x.get("look")}
    plan["universe"] = {"slug": u["slug"], "name": u["name"], "episode": max([p["universe"].get("episode") or 0 for _, p in past], default=0) + 1, "rules": u["rules"], "story": u["story"],
                        "look": u["look"], "brand": u["brand"], "chosen": bool(cast), "cast": {c: carry(d, u, c) for c in cast or u["characters"]}, "before": before,
                        "places": dict(list(sets.items())[-12:]), "voices": sorted({c["voice"] for c in u["characters"].values() if c.get("voice")})}
    if surprise:
        plan["universe"]["spark"] = [random.choice(s) for s in SPARKS]
    return settle(plan)


def settle(plan) -> dict:
    """The dice of an episode, held to its universe (after every roll: an answer can roll them again)."""
    w, dc = plan["universe"], plan["dice"]
    dc["theme"] |= w["brand"]["theme"]
    if dc.get("music") and w["brand"].get("music"):  # the same instrument in the same key; this episode's own tune and pace
        dc["music"] |= {k: w["brand"]["music"][k] for k in ("instrument", "mode", "room")}
    if w["cast"]:
        dc["cast"] = dc["cast"][:1]  # the narrator; everyone else is the universe's
        if w["chosen"]:
            dc["characters"], dc["speakers"] = len(w["cast"]), max(dc["speakers"], len(w["cast"]))
    return hold(plan)


def hold(plan) -> dict:
    """The cast, the look and the known places as the universe has them, whatever the last answer made of them. Free of files."""
    w = plan.get("universe")
    if not w:
        return plan
    plan["style"] = w["look"]
    chars = plan["characters"] if isinstance(plan.get("characters"), dict) else {}
    sc = [s for s in plan.get("scenes") or [] if isinstance(s, dict)]
    used = {c for s in sc for c in [*engine.cast_of(s), s.get("speaker")] if isinstance(c, str)}
    plan["characters"] = {k: v for k, v in chars.items() if k not in w["cast"]} | {c: v for c, v in w["cast"].items() if w["chosen"] or not sc or c in used}
    for c, v in plan["characters"].items():  # a guest never speaks with the voice of one of the cast, in this episode or not
        if c not in w["cast"] and isinstance(v, dict) and v.get("voice") in w.get("voices", ()):
            busy = {*w["voices"], *(x.get("voice") for x in plan["characters"].values() if isinstance(x, dict)), engine.voice_of(plan, {})[1]}
            sort = dice.about(v["voice"]).split(",")[0]
            left = [x for x in dice.VOICES if x not in busy]
            v["voice"] = next((x for x in left if dice.VOICES[x].split(",")[0] == sort), (left or [v["voice"]])[0])  # of the same kind while there is one
    for k, p in (plan.get("places") or {}).items() if isinstance(plan.get("places"), dict) else ():
        if isinstance(p, dict) and k in w["places"]:
            p["look"] = w["places"][k]["look"]
    return plan


def brief(w) -> str:
    """The universe as its writer reads it."""
    who = "\n".join(f"- {c}: {x['name']}" + (f", {x['role']}" if x.get("role") else "") + f". {x['look']} Speaks: {x.get('delivery', '')}."
                    + (f" This is {w['cast'].get(x['of'], {}).get('name', x['of'])} at another age ({x['age']}): the same person, and the others know it." if x.get("of") else "")
                    for c, x in w["cast"].items())
    out = [f"UNIVERSE: “{w['name']}”, episode {w['episode']}. Its author's rules, which win over the dice and the type guide:\n{w['rules'] or '(none given)'}"]
    if who:
        out.append(("THE CAST of this episode, chosen by the author: every one of them is in it, on screen, and matters to the story" if w["chosen"]
                    else "THE CAST: use the ones this story needs, by these ids")
                   + f":\n{who}\nThey are fixed: use these ids in 'cast' and 'speaker', and leave them out of 'characters' (ezv fills them in). Write what each would do and say, in "
                     "their own manner. Someone new is added to 'characters' only when the story cannot do without them.")
    if w["places"]:
        out.append("PLACES seen in earlier episodes. When this one goes back to one of them, use its id and its look word for word:\n"
                   + "\n".join(f"- {k}: {p['look']}" + (f" ({p['blocking']})" if p.get("blocking") else "") for k, p in w["places"].items()))
    if w["before"]:
        out.append(("THE STORY SO FAR. This episode carries on from it: what happened stays true, and something left open there is picked up here" if w["story"] == "continues" else
                    "EARLIER EPISODES. This one stands on its own: a viewer needs none of them, and it repeats none of them")
                   + ":\n" + "\n".join(f"- {b['n']}. {b['title']}: {b['what']}" for b in w["before"]))
    if w.get("spark"):
        out.append(f"The author wants to be surprised: invent this episode. Start from {w['spark'][0]}, and the turn: {w['spark'][1]}. Make both this universe's own.")
    return "\n\n".join(out)


def sets(d, plan):
    """A place an earlier episode drew is the same picture here, and free."""
    w = plan.get("universe")
    if not w:
        return
    todo = [f for p in engine.places(plan) if isinstance(engine.places(plan)[p], dict) and not (f := engine.place_path(d, plan, p)).exists()]
    for e, _ in episodes(w["slug"]) if todo else []:
        for f in todo:
            if e != d and (e / "img" / f.name).exists() and not f.exists():
                f.parent.mkdir(exist_ok=True)
                shutil.copy2(e / "img" / f.name, f)
                print(f"  {f.stem.split('_', 1)[1].rsplit('_', 1)[0]}: the picture from “{e.name}”, free")


def pitch_usd(u) -> float:
    p = api.model("text", settings(u)["llm"]).get("pricing") or {}
    return round(2500 * float(p.get("prompt") or 1e-6) + 1800 * float(p.get("completion") or 4e-6), 4)


def pitch(slug, cast=None, n=3) -> list:
    """Ideas for the next episode, kept in universe.json until the next ones."""
    from . import writer
    u, d = load(slug), folder(slug)
    engine.status(d, stage="pitching", error=None)
    st = settings(u)
    dc = {"theme": {}, "cast": [], "speakers": 1, "characters": 0, "music": None}
    w = enter(d, {"dice": dc}, u, cast)["universe"]  # as an episode would see it (the portraits it copies are already here)
    got = writer.ask(d, {"settings": st}, [{"role": "user", "content": PITCH.format(n=n, universe=brief(w))
                                            + f"\n\nStart each from a different one of these: {'; '.join(random.sample(SPARKS[0], n))}."}], "pitch", est=pitch_usd(u))
    out = [{"title": str(p.get("title") or "")[:80], "idea": str(p["idea"]), "cast": [c for c in p.get("cast") or [] if c in u["characters"]] or list(cast or [])}
           for p in got.get("pitches") or [] if isinstance(p, dict) and p.get("idea")][:n]
    if not out:
        raise SystemExit("the writer came back with no ideas: try again")
    save(slug, lambda u: u.update(pitches=out))
    engine.status(d, stage="done")
    for p in out:
        print(f"  {p['title']}: {p['idea']}")
    print(f"pitch ✓ {len(out)} ideas")
    return out


def view(slug) -> dict:
    """Everything a page about it shows: the universe, who can still be changed, its episodes, and what the paid steps cost."""
    u, eps = load(slug), episodes(slug)
    lock = locked(slug, eps)
    for c, x in u["characters"].items():
        x["locked"] = lock.get(c)
        x["episodes"] = sum(c in (p.get("characters") or {}) for _, p in eps)
    with spend.locked():
        total = sum(r[1] for r in spend.record([folder(slug), *(d for d, _ in eps)]) if r[3] == spend.name_of(u))  # episodes that were deleted too
    return u | {"folder": str(folder(slug)), "episodes": [d.name for d, _ in eps], "spent_usd": round(api.spent(folder(slug)), 4), "total_usd": round(total, 4),
                "limit": u.get("limit") or (config.load().get("limits") or {}).get("universe"), "own_limit": u.get("limit") or None,
                "usd": {"draw": draw_usd(u), "pitch": pitch_usd(u)},
                "by": {"draw": api.first("image", settings(u)["image_model"]), "pitch": api.first("text", settings(u)["llm"])}}


def voices() -> dict:
    """The voices to choose from: those that stay, and an old one only while a universe here still has it (a menu without it would change it)."""
    has = set()
    for f in config.workdir().glob("*/universe.json"):
        try:
            u = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        has |= {u.get("voice"), *(c.get("voice") for c in u["characters"].values())}
    return dice.VOICES | {v: f"{about} (until ElevenLabs takes it away, then {after})" for v, (after, about) in dice.RETIRED.items() if v in has}


def every() -> list:
    """The universes in the workdir, for a list."""
    w = config.workdir()
    out = []
    for f in sorted(w.glob("*/universe.json")) if w.exists() else []:
        try:
            u = json.loads(f.read_text())
        except ValueError:
            continue
        out.append({"slug": f.parent.name, "name": u["name"], "faces": [c["ref"] for c in u["characters"].values() if not c.get("of")][:4], "characters": len(u["characters"]),
                    "episodes": len(episodes(f.parent.name)), "updated": time.strftime("%F %T", time.localtime(f.stat().st_mtime))})
    return sorted(out, key=lambda x: x["updated"], reverse=True)
