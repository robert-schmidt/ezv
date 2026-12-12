"""From a one-line idea to a plan: roll the dice, research (web search through OpenRouter), write the outline and then the scenes with
an LLM following GUIDE.md and the type's template, check it, repair once, have an editor read it (settings.edit), and print the
screenplay (script.md)."""
import contextlib
import copy
import io
import json
import re
import time
from pathlib import Path

from . import api, config, dice, engine, presets

GUIDE = (Path(__file__).parent / "GUIDE.md").read_text()
# the order the writer answers in: the outline first, so the scenes are written to follow it
KEYS = ("logic", "beats", "title", "description", "tags", "style", "narrator", "characters", "places", "pron", "scenes", "thumbnails", "cutdowns", "outro")
PATCH = ('Return ONLY what changes, as one JSON object: {"set": {"<top-level key>": its whole new value}, "scenes": {"<scene number>": the whole '
         'corrected scene}}. To add or remove scenes, put the whole new list in set.scenes.')
EDITOR = """You are the script editor. Read this plan as a viewer who knows nothing about the subject, then fix it. CHECK, in this order:
1. The argument: does the video answer logic.question with logic.answer? Does every beat follow from the one before (because / but / therefore)? Name any step a viewer needs that no line says, and any beat the ending doesn't use.
2. Each line: does it make sense where it stands, to someone who has heard only the lines before it?
3. Picture and line: does each scene show what its line says, and something the scene before did not? One action per clip, one camera move.
4. Continuity: the same place and people keep the same 'place', 'cast' and wardrobe words; nobody changes side of the frame within a place.
5. Truth: every number, date and name is in the research below, or it is cut or softened.
6. The checker's warnings below: fix what they name.
Rewrite only the scenes that need it (and 'logic' or 'beats' if the outline itself is wrong); every scene keeps its number.
Return ONLY JSON: {"problems": ["one short line per change: the scene, what was wrong, what you did"], "set": {"<top-level key>": its whole new value}, "scenes": {"<scene number>": the whole corrected scene}}; {"problems": []} if the plan is sound.
List nothing that was fine, and nothing you did not change: every scene named in 'problems' is in 'scenes'."""


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return "-".join(s.split("-")[:6])[:48] or time.strftime("video-%Y%m%d-%H%M%S")


def new(slug, type_name=None, fmt=None, mode=None, overrides=None, idea=None, seed=None, force=False):
    """Create the video folder with resolved settings and rolled dice (the plan's empty skeleton)."""
    cfg = config.load()
    type_name = type_name or cfg["type"]
    settings = presets.resolve(mode, fmt, overrides, cfg)
    d = config.video_dir(slug)
    f = d / "plan.json"
    if f.exists() and not force:
        plan = json.loads(f.read_text())
        if plan.get("scenes"):
            raise SystemExit(f"{f} already has scenes: pick another slug, or --force to start over")
    d.mkdir(parents=True, exist_ok=True)
    plan = {"slug": d.name, "idea": idea or "", "type": type_name, "settings": settings, "dice": dice.roll(type_name, settings, seed, cfg),
            "title": "", "description": "", "tags": [], "style": "", "characters": {}, "scenes": []}
    f.write_text(json.dumps(plan, indent=1, ensure_ascii=False))
    return d, plan


def budget_lines(plan) -> list:
    st, dc = plan["settings"], plan["dice"]
    usd_s = api.video_usd_s(api.model("video", st["video_model"]), st["video_res"]) or 0.12
    talk_s = api.video_usd_s(api.model("video", st["talk_model"]), "1080p") or 0.1
    fixed = dc["scenes"] * engine.still_usd(st["image_model"]) + dc["seconds"] * 2.5 * 6 * api.tts_usd_char(st["tts_model"]) + 0.15
    room = max(0.0, st["max_cost"] * 0.85 - fixed)
    out = [f"- Budget: ${st['max_cost']:.2f} for everything. Stills cost ~${fixed / max(dc['scenes'], 1):.2f} each; "
           f"AI clips (video/t2v) cost ${usd_s:.3f}/s and bill at least ~5 s each: at most ~{int(room / usd_s)} s of AI clips in total."]
    if st.get("talk") == "lipsync":
        out.append(f"- Lip-synced talk scenes cost ${talk_s:.2f}/s of speech and share that budget (~{int(room / talk_s)} s if you used no clips).")
    else:
        out.append("- Talk scenes are cheap in this mode (the speaker's portrait, animated): use them freely for dialogue.")
    return out


def brief(plan, idea, research_text) -> str:
    st, dc = plan["settings"], plan["dice"]
    W, H = presets.size(st["aspect"])
    kinds = ", ".join(f"{k} (weight {v})" for k, v in dc["kinds"].items())
    cast = "\n".join(f"  - {c['id']}: voice '{c['voice']}' ({c['about']}), delivery: {c['delivery']}" for c in dc["cast"])
    voices = ", ".join(f"{k} ({v})" for k, v in dice.VOICES.items() if k not in (config.load().get("avoid_voices") or []))
    framings = [engine.OLD_SHOTS.get(c, c) for c in dc["cameras"]]  # a template's 'cameras' pool may hold framings too
    moves, shots = [c for c in framings if c in engine.CAMERAS], [c for c in framings if c in engine.SHOTS]
    lines = [
        f"IDEA: {idea}",
        f"TYPE: {dc['type']} — {dice.template(dc['type']).get('about', '')}",
        f"FORMAT: {st['format']} ({presets.FORMATS[st['format']]['about']}); frame {st['aspect']} ({W}x{H}); target length {dc['seconds']} s "
        f"(≈ {round(dc['seconds'] * 2.4)} spoken words in total); language: {st['language']}.",
        f"DICE (respect them): structure '{dc['structure']}'; pick ONE angle of {dc['hand']['angle']}; fold ONE look of {dc['hand']['look']} into 'style'; "
        f"open with ONE hook of {dc['hand']['hook']}; end with '{dc['ending']}'; about {dc['scenes']} scenes; about {dc['moving']:.0%} of scenes moving "
        f"(video, t2v, talk, footage); scene kinds to draw from: {kinds}; camera moves to favour, on pictures only and only where the move "
        f"serves the line: {', '.join(moves)}" + (f"; framings this type leans on: {', '.join(shots)}" if shots else "")
        + (f"; you may add per-scene fx from {dc['fx']}" if dc["fx"] else "") + ".",
        f"CAST: {dc['speakers']} speaking voice(s), {dc['characters']} recurring on-screen character(s).",
        cast,
        f"  (all voices: {voices})",
        f"MODE: {st['mode']}. Captions: {dc['captions']}. Chapters: {'yes (scene 0 starts one; 3+ chapters)' if st.get('chapters') else 'no'}. "
        f"Thumbnails: {st.get('thumbs', 0)}" + (" (the free form: {\"scene\", \"text\"})" if st.get("thumbs") and st["mode"] == "low" else "")
        + f". Real footage: {'allowed via query' if st.get('footage') != 'off' else 'off: generate everything'}.",
        *budget_lines(plan),
    ]
    if dc.get("guide"):
        lines.append(f"TYPE GUIDE: {dc['guide']}")
    if dc.get("rules"):
        lines.append("RULES: " + " ".join(dc["rules"]))
    if not re.search(r"eleven-v[34]|fish-audio", st["tts_model"]):
        lines.append("VOICE ENGINE: reads plain text. No [audio tags] and no *stress* marks.")
    lines.append("RESEARCH (use only these facts for numbers, dates and names; cite in 'source'):\n" + research_text[:12000] if research_text else
                 "RESEARCH: none. Use only numbers, dates and names you are sure of, say 'about' where you are not, prefer no stat or chart "
                 "scene, and never invent a source.")
    lines.append("Return ONE JSON object with these keys, in this order: " + ", ".join(KEYS) + ". 'logic' and 'beats' come first: they are your "
                 "outline, and every scene names the beat it shows. 'narrator' = {voice, delivery}. Characters keyed by short ids (each: name, "
                 "role, look, voice, delivery); places keyed by short ids (each: look, and blocking when two or more people share it). "
                 "No settings or dice keys. No comments, no markdown.")
    return "\n".join(lines)


def research(d, plan, idea) -> str:
    st = plan["settings"]
    if not st.get("research"):
        return ""
    q = (f"Research this for a short {plan['dice']['type']} video: {idea}\nToday is {time.strftime('%Y-%m-%d')}. Find the key facts, numbers "
         "(with units and dates), names, a surprising angle and one counterpoint. Markdown: '## Facts' as bullets, each ending with its source URL; "
         "'## Angle'; '## Sources' (title + URL). Only facts you found in sources; mark anything uncertain.")
    text = api.chat(d, st["llm"], [{"role": "user", "content": q}], st["max_cost"], est=0.08, web=True, what="research")
    (d / "research.md").write_text(f"# Research: {idea}\n\n{text}\n")
    print(f"research ✓ {d / 'research.md'}")
    return text


def parse_json(text) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def ask(d, plan, messages, what="script"):
    """One JSON answer from the writer model. A model that thinks first can spend its whole allowance thinking and answer nothing
    (paid for all the same), so its effort is set (settings.effort) and an answer that does not parse is asked for again at low effort."""
    st, json_mode, effort = plan["settings"], True, plan["settings"].get("effort")
    for attempt in range(3):
        try:
            text = api.chat(d, st["llm"], messages, st["max_cost"], est=0.06, json_mode=json_mode, what=what,
                            max_tokens=32000 if effort == "high" else 16000, effort=effort)
        except RuntimeError as e:
            if "HTTP 400" not in str(e) or not json_mode:
                raise
            json_mode = False  # a model without response_format support
            continue
        try:
            return parse_json(text)
        except ValueError as e:
            if attempt == 2:
                raise SystemExit(f"the writer ({st['llm']}) returned invalid JSON twice: {e}. Try --llm with another model.")
            print(f"  the {what} answer was not valid JSON ({str(e)[:60]}; {len(text)} characters): asking again")
            effort = "low"
            if text.strip():  # an empty answer was cut off mid-thought: the same question again; anything else is shown its mistake
                messages = messages + [{"role": "assistant", "content": text[:20000]},
                                       {"role": "user", "content": f"That was not valid JSON ({e}). Return your answer again, complete, as one valid JSON object."}]


def patch(plan, body):
    """Apply an answer to the plan: a whole plan (scenes as a list), or only what changes ({"set": {key: value}, "scenes": {"3": scene}})."""
    if isinstance(body.get("scenes"), list):
        plan |= {k: body[k] for k in KEYS if k in body}
        return
    plan |= {k: v for k, v in (body.get("set") or {}).items() if k in KEYS}
    for i, s in (body.get("scenes") or {}).items():  # ponytail: one scene for one scene, so scene numbers (ref, cutdowns) hold; set.scenes for more
        if str(i).isdigit() and int(i) < len(plan["scenes"]) and isinstance(s, dict):
            plan["scenes"][int(i)] = s


def checked(d, plan) -> tuple[bool, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ok = engine.check(d, engine.norm(plan), online=False)
    return ok, buf.getvalue()


def edit(d, plan, report, research_text, system) -> str:
    """One read by an editor (settings.edit): the argument, each line where it stands, picture against line, continuity, sources. It is
    given what the writer did not have, the checker's report, and returns only the scenes it changes. Fixes that break the check are
    dropped. → the check report of the plan that stands"""
    view = {k: plan[k] for k in KEYS if plan.get(k)} | {"scenes": {str(i): s for i, s in enumerate(plan["scenes"])}}
    brief = (EDITOR + "\n\nTHE CHECKER:\n" + report + "\n\nRESEARCH:\n" + (research_text[:12000] or "none: every number is unverified")
             + "\n\nTHE PLAN (scenes by number):\n" + json.dumps(view, ensure_ascii=False))
    saved = copy.deepcopy(plan)
    try:
        body = ask(d, plan, [{"role": "system", "content": system}, {"role": "user", "content": brief}], "edit")
    except (RuntimeError, SystemExit) as e:  # the writer's plan passed its check: it stands
        print(f"  ! the editor pass failed ({str(e)[:100]}): the writer's plan stands")
        return report
    patch(plan, body)
    notes = [str(x) for x in body.get("problems") or []][:20]
    ok, new = checked(d, plan)
    if not ok:
        plan.clear(), plan.update(saved)
        notes, new = ["the editor's fixes broke the check and were dropped: " + "; ".join(notes)[:600]], report
    plan["review"] = notes
    changed = sum(a != b for a, b in zip(saved["scenes"], plan["scenes"])) + abs(len(saved["scenes"]) - len(plan["scenes"]))
    print(f"edit ✓ {len(notes)} notes, {changed} scenes rewritten")
    return new


def screenplay(plan) -> str:
    """script.md: the plan as a human reads a screenplay."""
    chars, lg = plan.get("characters") or {}, plan.get("logic") or {}
    out = [f"# {plan.get('title', '')}", "", plan.get("description", ""), "",
           f"*{plan['settings']['format']} · {plan['settings']['aspect']} · {plan['dice']['structure']} · look: {plan.get('style', '')}*", ""]
    if plan.get("beats"):
        out += ["## Argument", f"**Question**: {lg.get('question', '')}", f"**Answer**: {lg.get('answer', '')}", "",
                *[f"{n}. " + (f"*{b['link']}* " if b.get("link") else "") + str(b.get("point", "")) for n, b in enumerate(plan["beats"])], ""]
    if plan.get("review"):
        out += ["## Editor's notes", *[f"- {x}" for x in plan["review"]], ""]
    if chars:
        out += ["## Cast", *[f"- **{c.get('name', k)}** ({c.get('role', '')}): {c.get('look', '')} — voice {c.get('voice', '?')}, {c.get('delivery', '')}" for k, c in chars.items()], ""]
    if plan.get("places"):
        out += ["## Places", *[f"- **{k}**: {p.get('look', '')}" + (f" — _{p['blocking']}_" if p.get("blocking") else "") for k, p in plan["places"].items()], ""]
    for i, s in enumerate(plan["scenes"]):
        if s.get("chapter"):
            out += [f"## {s['chapter']}", ""]
        pic = s.get("prompt") or s.get("text") or s.get("query") or s.get("value") or (s.get("chart") or {}).get("title", "")
        out.append(f"**{i}. {s['show'].upper()}**" + "".join(f" · {k}: {s[k]}" for k in ("beat", "place", "shot", "camera") if s.get(k) is not None)
                   + (f" · {s['transition']}" if s.get("transition") else ""))
        out.append(f"> {pic}" + (f" — *{s['action']}*" if s.get("action") else ""))
        if s.get("direction"):
            out.append(f"> _direction: {s['direction']}_")
        if s.get("say"):
            who = chars.get(s.get("speaker"), {}).get("name") or (s.get("speaker") or "narrator").upper()
            out.append(f"**{who.upper()}**: {s['say']}")
        out.append("")
    return "\n".join(out)


def write(d, plan, idea, research_text=""):
    system = (GUIDE + "\n\nYou are the writer-director. Write the complete plan for ONE video from the brief. Be specific and visual; "
              "original; respect the dice, the budget and the rules. Never name footage sources or licences, and never write chapter "
              "timestamps, in the description: ezv appends the real credits and chapters after the render. Output JSON only.")
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": brief(plan, idea, research_text)}]
    for attempt in range(2):
        body = ask(d, plan, msgs)
        patch(plan, body)
        ok, report = checked(d, plan)
        if ok:
            break
        if attempt == 0:  # the fix comes back as a patch: writing the whole plan out again is most of what a repair costs
            print("  repairing the plan once:", "; ".join(l.strip("✗ ") for l in report.splitlines() if "✗" in l)[:400])
            msgs += [{"role": "assistant", "content": json.dumps(body)},
                     {"role": "user", "content": "The pipeline's check found these problems. " + PATCH + "\n" + report}]
    if ok and plan["settings"].get("edit"):
        report = edit(d, plan, report, research_text, system)
    (d / "plan.json").write_text(json.dumps(plan, indent=1, ensure_ascii=False))
    (d / "script.md").write_text(screenplay(plan))
    print(report.rstrip())
    print(f"script ✓ {d / 'plan.json'} + {d / 'script.md'} ({len(plan['scenes'])} scenes) · writing cost ${api.spent(d):.3f}")
    return ok


def script(idea, type_name=None, fmt=None, mode=None, overrides=None, slug=None, seed=None, force=False):
    d, plan = new(slug or slugify(idea), type_name, fmt, mode, overrides, idea, seed, force)
    print(f"{d.name}: {plan['type']} · {plan['settings']['format']} · {plan['settings']['mode']} · {plan['dice']['structure']} · ~{plan['dice']['seconds']} s")
    ok = write(d, plan, idea, research(d, plan, idea))
    return d, ok
