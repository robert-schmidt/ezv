"""From a one-line idea to a plan: roll the dice, research (web search through OpenRouter), write the scenes with an LLM
following GUIDE.md and the type's template, check it, repair once, and print the screenplay (script.md)."""
import contextlib
import io
import json
import re
import time
from pathlib import Path

from . import api, config, dice, engine, presets

GUIDE = (Path(__file__).parent / "GUIDE.md").read_text()
KEYS = ("title", "description", "tags", "style", "narrator", "characters", "pron", "scenes", "thumbnails", "cutdowns", "outro")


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
    fixed = dc["scenes"] * (0.06 if "gpt" in st["image_model"] else 0.03) + dc["seconds"] * 2.5 * 6 * api.tts_usd_char(st["tts_model"]) + 0.15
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
    lines = [
        f"IDEA: {idea}",
        f"TYPE: {dc['type']} — {dice.template(dc['type']).get('about', '')}",
        f"FORMAT: {st['format']} ({presets.FORMATS[st['format']]['about']}); frame {st['aspect']} ({W}x{H}); target length {dc['seconds']} s "
        f"(≈ {round(dc['seconds'] * 2.4)} spoken words in total); language: {st['language']}.",
        f"DICE (respect them): structure '{dc['structure']}'; pick ONE angle of {dc['hand']['angle']}; fold ONE look of {dc['hand']['look']} into 'style'; "
        f"open with ONE hook of {dc['hand']['hook']}; end with '{dc['ending']}'; about {dc['scenes']} scenes; about {dc['moving']:.0%} of scenes moving "
        f"(video, t2v, talk, footage); scene kinds to draw from: {kinds}; cameras to favour: {', '.join(dc['cameras'])}"
        + (f"; you may add per-scene fx from {dc['fx']}" if dc["fx"] else "") + ".",
        f"CAST: {dc['speakers']} speaking voice(s), {dc['characters']} recurring on-screen character(s).",
        cast,
        f"  (all voices: {voices})",
        f"MODE: {st['mode']}. Captions: {dc['captions']}. Chapters: {'yes (scene 0 starts one; 3+ chapters)' if st.get('chapters') else 'no'}. "
        f"Thumbnails: {st.get('thumbs', 0)}. Real footage: {'allowed via query' if st.get('footage') != 'off' else 'off: generate everything'}.",
        *budget_lines(plan),
    ]
    if dc.get("guide"):
        lines.append(f"TYPE GUIDE: {dc['guide']}")
    if dc.get("rules"):
        lines.append("RULES: " + " ".join(dc["rules"]))
    if research_text:
        lines.append("RESEARCH (use only these facts for numbers, dates and names; cite in 'source'):\n" + research_text[:12000])
    lines.append("Return ONE JSON object with keys: " + ", ".join(KEYS) + ". 'narrator' = {voice, delivery}. Characters keyed by short ids "
                 "(each: name, role, look, voice, delivery). No settings or dice keys. No comments, no markdown.")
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


def ask(d, plan, messages):
    st, json_mode = plan["settings"], True
    for attempt in range(3):
        try:
            text = api.chat(d, st["llm"], messages, st["max_cost"], est=0.06, json_mode=json_mode, what="script", max_tokens=16000)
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
            messages = messages + [{"role": "assistant", "content": text[:20000]},
                                   {"role": "user", "content": f"That was not valid JSON ({e}). Return the complete plan again as one valid JSON object."}]


def checked(d, plan) -> tuple[bool, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        ok = engine.check(d, plan, online=False)
    return ok, buf.getvalue()


def screenplay(plan) -> str:
    """script.md: the plan as a human reads a screenplay."""
    chars = plan.get("characters") or {}
    out = [f"# {plan.get('title', '')}", "", plan.get("description", ""), "",
           f"*{plan['settings']['format']} · {plan['settings']['aspect']} · {plan['dice']['structure']} · look: {plan.get('style', '')}*", ""]
    if chars:
        out += ["## Cast", *[f"- **{c.get('name', k)}** ({c.get('role', '')}): {c.get('look', '')} — voice {c.get('voice', '?')}, {c.get('delivery', '')}" for k, c in chars.items()], ""]
    for i, s in enumerate(plan["scenes"]):
        if s.get("chapter"):
            out += [f"## {s['chapter']}", ""]
        pic = s.get("prompt") or s.get("text") or s.get("query") or s.get("value") or (s.get("chart") or {}).get("title", "")
        out.append(f"**{i}. {s['show'].upper()}**" + (f" · camera: {s['camera']}" if s.get("camera") else "") + (f" · {s['transition']}" if s.get("transition") else ""))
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
        plan |= {k: body[k] for k in KEYS if k in body}
        ok, report = checked(d, plan)
        if ok:
            break
        if attempt == 0:
            print("  repairing the plan once:", "; ".join(l.strip("✗ ") for l in report.splitlines() if "✗" in l)[:400])
            msgs += [{"role": "assistant", "content": json.dumps(body)},
                     {"role": "user", "content": "The pipeline's check found these problems. Return the full corrected JSON:\n" + report}]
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
