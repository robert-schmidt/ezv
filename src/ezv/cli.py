"""ezv command line. `ezv --help`, `ezv <command> --help`."""
import argparse
import json
import sys
from pathlib import Path

from . import __version__, api, config, dice, engine, presets, spend, universe

SHAPE_FLAGS = {  # flag → setting (the rest via --set key=value)
    "aspect": "aspect", "res": "res", "fps": "fps", "length": "length", "max-cost": "max_cost", "image-model": "image_model",
    "video-model": "video_model", "tts-model": "tts_model", "talk-model": "talk_model", "voice": "voice", "llm": "llm", "moving": "moving",
    "talk": "talk", "captions": "captions", "music": "music", "thumbs": "thumbs", "footage": "footage", "language": "language", "polish": "polish",
    "video-res": "video_res", "image-res": "image_res",
}


def shape_args(p):
    g = p.add_argument_group("shape (any setting; see `ezv options settings`)")
    g.add_argument("-t", "--type", help=f"video type: {', '.join(dice.types())} (auto: picked from the idea and your files)")
    g.add_argument("-f", "--format", help=f"format: {', '.join(presets.FORMATS)}")
    g.add_argument("-m", "--mode", help="low | medium | high")
    for flag, key in SHAPE_FLAGS.items():
        g.add_argument(f"--{flag}", dest=f"s_{key}", help=presets.SETTINGS[key][1])
    g.add_argument("--no-fx", action="store_true", help="plain cuts, no grade or whooshes")
    g.add_argument("--research", dest="s_research", action="store_const", const="1", help="web research before writing")
    g.add_argument("--no-research", dest="s_research", action="store_const", const="0")
    g.add_argument("--sfx", dest="s_sfx", action="store_const", const="1")
    g.add_argument("--no-sfx", dest="s_sfx", action="store_const", const="0")
    g.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="any other setting")
    g.add_argument("--seed", type=int, help="make the dice repeatable")


def overrides(a) -> dict:
    out = {k[2:]: presets.parse(k[2:], v) for k, v in vars(a).items() if k.startswith("s_") and v is not None}
    if getattr(a, "no_fx", False):
        out["fx"] = False
    for kv in a.set:
        k, _, v = kv.partition("=")
        if k not in presets.SETTINGS:
            raise SystemExit(f"unknown setting '{k}': {', '.join(presets.SETTINGS)}")
        out[k] = presets.parse(k, v)
    return out


def options(what):
    if what in (None, "modes"):
        print("MODES (--mode)")
        for k, m in presets.MODES.items():
            print(f"  {k:7} {m['about']}\n          res {m['res']}p · max ${m['max_cost']} · moving {m['moving']:.0%} · images {m['image_model']} · writer {m['llm']}")
    if what in (None, "formats"):
        print("FORMATS (--format)")
        for k, f in presets.FORMATS.items():
            print(f"  {k:10} {f['aspect']:5} ~{f['length']}s  {f['about']}")
    if what in (None, "types"):
        print("TYPES (--type)  [yours: ~/.config/ezv/templates/*.json or ./ezv-templates/*.json]")
        for n, about in dice.types().items():
            print(f"  {n:12} {about}")
    if what in (None, "settings"):
        print("SETTINGS (--flag or --set key=value; defaults in config 'settings')")
        for k, (t, h) in presets.SETTINGS.items():
            print(f"  {k:12} {t.__name__:5} {h}")
    if what == "voices":
        for k, v in dice.VOICES.items():
            print(f"  {k:9} {v}")
    if what == "cameras":
        for name, pool in (("camera (the move)", engine.CAMERAS), ("shot (the framing)", engine.SHOTS)):
            print(name)
            for k, v in pool.items():
                print(f"  {k:18} {v}")


MCP_SNIPPETS = {
    "claude": ("Claude Code", "claude mcp add ezv -- ezv mcp      # or the plugin: /plugin marketplace add robert-schmidt/ezv"),
    "cursor": ("Cursor (~/.cursor/mcp.json)", json.dumps({"mcpServers": {"ezv": {"command": "ezv", "args": ["mcp"]}}}, indent=2)),
    "vscode": ("VS Code / GitHub Copilot (.vscode/mcp.json)", json.dumps({"servers": {"ezv": {"type": "stdio", "command": "ezv", "args": ["mcp"]}}}, indent=2)),
    "opencode": ("opencode (opencode.json)", json.dumps({"$schema": "https://opencode.ai/config.json", "mcp": {"ezv": {"type": "local", "command": ["ezv", "mcp"], "enabled": True}}}, indent=2)),
    "codex": ("Codex (~/.codex/config.toml)", '[mcp_servers.ezv]\ncommand = "ezv"\nargs = ["mcp"]\nstartup_timeout_sec = 30\ntool_timeout_sec = 600'),
    "gemini": ("Gemini CLI (~/.gemini/settings.json)", json.dumps({"mcpServers": {"ezv": {"command": "ezv", "args": ["mcp"]}}}, indent=2)),
    "windsurf": ("Windsurf (~/.codeium/windsurf/mcp_config.json)", json.dumps({"mcpServers": {"ezv": {"command": "ezv", "args": ["mcp"]}}}, indent=2)),
}


IN = "make it an episode of this universe (`ezv universe`): its rules, look, cast and defaults hold; with no idea, ezv invents one"
WITH = "the universe's characters in this episode, comma-separated ids (default: whoever the story needs)"
USE = "a video or a picture of your own to build the video from: it becomes a scene, free (repeat for more)"


def idea_of(s: str) -> str:
    """The idea as typed, or the text of the file after an @: a long brief or a whole script does not fit a command line everywhere
    (Windows stops at 32k characters) and is easier kept in a file."""
    try:
        f = Path(s[1:]).expanduser() if s.startswith("@") and "\n" not in s else None
        return f.read_text(encoding="utf-8").strip() if f and f.is_file() else s
    except OSError:  # an idea that merely starts with @
        return s


def ids(s):
    return [x.strip() for x in s.split(",") if x.strip()] if s else None


def pairs(xs) -> dict:
    if bad := [x for x in xs if "=" not in x]:
        raise SystemExit(f"write it as field=value: {', '.join(bad)}")
    return {k.strip(): idea_of(v) for k, _, v in (x.partition("=") for x in xs)}


def universes(a):
    if a.what == "list":
        for u in universe.every():
            print(f"  {u['slug']:32} {u['episodes']} episodes · {u['characters']} characters  {u['name']}")
        return
    if a.what == "new":
        u = universe.create(a.name, idea_of(a.rules), a.look, a.story, a.type, a.format, a.mode, overrides(a))
        print(f"universe ✓ {u['name']} ({u['slug']}): {u['type']} · {u['format']} · {u['mode']} · {universe.STORIES[u['story']]}\n  look: {u['look']}\n"
              f"next: `ezv universe character {u['slug']} \"who they are and how they look\" --name …`, then `ezv script \"an idea\" --universe {u['slug']}`")
        return
    if a.what == "edit":
        universe.edit(a.slug, pairs(a.changes))
    elif a.what == "character":
        universe.character(a.slug, a.name, a.look, a.photo, a.agreed, a.as_is)
    elif a.what == "redraw":
        universe.character(a.slug, cid=a.id, change=a.change)
    elif a.what == "age":
        universe.character(a.slug, a.name, cid=a.id, age=a.age)
    elif a.what == "recast":
        universe.recast(a.slug, a.id, pairs(a.changes), a.pick, a.remove)
    elif a.what == "pitch":
        universe.pitch(a.slug, ids(a.cast))
        return
    if a.what in ("show", "edit", "recast"):
        u = universe.view(a.slug)
        cap = f" of ${u['limit']:.2f} at most" if u["limit"] else ""
        print(f"{u['name']} ({u['slug']}): {u['type']} · {u['format']} · {u['mode']} · {universe.STORIES[u['story']]} · ${u['spent_usd']:.2f} spent on its cast, ${u['total_usd']:.2f} in all{cap}\n  look: {u['look']}\n  {u['rules']}")
        for k, c in u["characters"].items():
            print(f"  {k:20} {c['name']}: {c['look']} · voice {c['voice']}, {c['delivery']}" + (f" · in “{c['locked']}”, so they stay as they are" if c["locked"] else ""))
        print(f"  episodes: {', '.join(u['episodes']) or 'none yet'}")


def run(argv=None):
    p = argparse.ArgumentParser(prog="ezv", description="ezv: an AI video director. One line in, a finished video out.")
    p.add_argument("--version", action="version", version=f"ezv {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    x = sub.add_parser("init", help="first-time setup: keys and defaults")
    x.add_argument("--key", help="OpenRouter API key; '-' reads it from stdin (else asked, hidden, or $OPENROUTER_API_KEY)")
    x.add_argument("--fal-key", help="fal API key, to use fal too or instead; '-' asks for it, hidden, or reads it from stdin")
    x.add_argument("--mode"), x.add_argument("--format"), x.add_argument("--type"), x.add_argument("--workdir")
    x.add_argument("--deny", help="comma-separated model id prefixes never to use, e.g. google/")
    x = sub.add_parser("login", help="sign in with OpenRouter in the browser (instead of pasting a key)")
    x.add_argument("--no-browser", action="store_true", help="print the address instead of opening it")
    x = sub.add_parser("providers", help="who makes things, OpenRouter or fal, with the credit left: which are on, which is asked first")
    x.add_argument("--openrouter", choices=["on", "off"]), x.add_argument("--fal", choices=["on", "off"])
    x.add_argument("--first", choices=["cheapest", "openrouter", "fal"], help="which one is asked first for each thing (default: the cheaper one)")
    x.add_argument("--fallback", choices=["on", "off"], help="when that one cannot (no credit, busy, offline), the other makes it with the same model (default: on)")
    x = sub.add_parser("limits", help="what was spent this month, and what you will spend at most: a month, a universe, a video")
    x.add_argument("--month", metavar="$", help="everything together, each calendar month (0: no limit)")
    x.add_argument("--universe", metavar="$", help="each universe, its cast and its episodes together, unless it has its own (`ezv universe edit <slug> limit=$`)")
    x.add_argument("--video", metavar="$", help="each video, unless it says otherwise (0: by quality, $1 / $4 / $15)")
    sub.add_parser("setup", help="install the renderer (Remotion, one time)")
    sub.add_parser("doctor", help="check tools, key, credit and renderer")
    x = sub.add_parser("options", help="modes, formats, types, settings, voices, cameras")
    x.add_argument("what", nargs="?", choices=["modes", "formats", "types", "settings", "voices", "cameras"])  # cameras: moves and framings
    sub.add_parser("guide", help="the director's guide: workflow and plan format")
    x = sub.add_parser("roll", help="roll the dice for a type/format/mode (no cost)")
    shape_args(x)
    x = sub.add_parser("new", help="create a video folder with settings and dice, to write plan.json yourself")
    x.add_argument("slug"), shape_args(x)
    x.add_argument("--force", action="store_true")
    x = sub.add_parser("script", help="idea → research → plan.json + script.md (LLM)")
    x.add_argument("idea", nargs="?", default="", help="one line, a detailed brief or a finished script; @file reads it from a text file"), x.add_argument("--slug"), shape_args(x)
    x.add_argument("--universe", help=IN), x.add_argument("--cast", help=WITH)
    x.add_argument("--force", action="store_true"), x.add_argument("--use", action="append", metavar="FILE", help=USE)
    x.add_argument("--ask", action="store_true", help="read the idea and your files first and ask what is unclear, before anything is written (a cent or two)")
    x = sub.add_parser("make", help="idea → finished video (script + every stage)")
    x.add_argument("idea", nargs="?", help="as for `script`; @file reads it from a text file"), x.add_argument("--slug"), shape_args(x)
    x.add_argument("--universe", help=IN), x.add_argument("--cast", help=WITH)
    x.add_argument("--force", action="store_true"), x.add_argument("--use", action="append", metavar="FILE", help=USE)
    x.add_argument("--preview", action="store_true", help="stop at a half-resolution preview instead of the final render")
    x.add_argument("--ask", action="store_true", help="read the idea and your files first and ask what is unclear, before anything is written (a cent or two)")
    x = sub.add_parser("answer", help="answer the questions a video asked (--ask), then write its script (and make it, if it was `make`)")
    x.add_argument("slug"), x.add_argument("answers", nargs="?", help='JSON: {"1": "an option", "2": ["two", "options"], "more": "anything else"}, '
                                                                     "or @file; default: the video's answers.json, else asked here")
    x = sub.add_parser("run", help=f"run stages of a video: {', '.join(engine.ORDER)}, preview (default: all)")
    x.add_argument("slug"), x.add_argument("stages", nargs="*")
    x = sub.add_parser("check", help="validate a plan, estimate cost")
    x.add_argument("slug")
    x = sub.add_parser("revise", help="change a written plan by asking in words; only what changes is paid for again")
    x.add_argument("slug"), x.add_argument("change", nargs="+", help="what to change, e.g. \"make the opening line shorter\"")
    x = sub.add_parser("undo", help="back to the plan before the last change (free: its assets are still cached)")
    x.add_argument("slug")
    x = sub.add_parser("post", help="what to paste where when uploading a finished video (YouTube, TikTok, Instagram); uploads nothing")
    x.add_argument("slug")
    x = sub.add_parser("status", help="progress, spend and outputs of a video")
    x.add_argument("slug")
    sub.add_parser("list", help="videos in the workdir")
    x = sub.add_parser("universe", help="a universe: rules, a look and a cast that several videos (episodes) share")
    us = x.add_subparsers(dest="what", required=True)
    y = us.add_parser("list", help="the universes in the workdir")
    y = us.add_parser("new", help="start one (free)")
    y.add_argument("name"), y.add_argument("--rules", default="", help="what it is about, its tone, what always and what never happens; @file reads it from a text file")
    y.add_argument("--look", default="", help="the look of every picture in it (default: one is rolled, and stays)")
    y.add_argument("--story", default="alone", help="alone (every episode stands on its own) or continues (each carries on from the last)"), shape_args(y)
    y = us.add_parser("show", help="its rules, cast and episodes")
    y.add_argument("slug")
    y = us.add_parser("edit", help=f"change {', '.join(universe.FIELDS)}, or any setting, for the episodes to come (free)")
    y.add_argument("slug"), y.add_argument("changes", nargs="+", metavar="FIELD=VALUE")
    y = us.add_parser("character", help="draw a new character from words or a photo (the price of one picture)")
    y.add_argument("slug"), y.add_argument("look", nargs="?", default="", help="who they are and how they look, in words"), y.add_argument("--name", default="")
    y.add_argument("--photo", help="a portrait photo to make them from"), y.add_argument("--agreed", action="store_true", help="the photo shows you, someone who agreed to be in your videos, or no real person")
    y.add_argument("--as-is", action="store_true", help="the photo itself is the portrait, not a drawing of it in the universe's look")
    y = us.add_parser("redraw", help="draw a character again with one thing changed (until an episode is made with them)")
    y.add_argument("slug"), y.add_argument("id"), y.add_argument("change")
    y = us.add_parser("age", help="the same person at another age, as a new character")
    y.add_argument("slug"), y.add_argument("id"), y.add_argument("age", help="a number, or words: \"as a child\""), y.add_argument("--name", default="")
    y = us.add_parser("recast", help=f"change {', '.join(universe.OWN)}, go back to an earlier portrait, or remove a character (free, until an episode is made with them)")
    y.add_argument("slug"), y.add_argument("id"), y.add_argument("changes", nargs="*", metavar="FIELD=VALUE"), y.add_argument("--pick", type=int, help="the portrait's number, from 0"), y.add_argument("--remove", action="store_true")
    y = us.add_parser("pitch", help="three ideas for the next episode (a fraction of a cent to a cent or two)")
    y.add_argument("slug"), y.add_argument("--cast", help=WITH)
    x = sub.add_parser("find", help="search openly licensed footage (or --images)")
    x.add_argument("query", nargs="+"), x.add_argument("--images", action="store_true"), x.add_argument("-n", type=int, default=6)
    x = sub.add_parser("scout", help="shot list + licence of a YouTube video, to pick from/to")
    x.add_argument("src")
    sub.add_parser("mcp", help="run the MCP server (stdio) for AI coding tools")
    x = sub.add_parser("mcp-config", help="print the MCP config for an AI tool")
    x.add_argument("tool", nargs="?", choices=list(MCP_SNIPPETS))
    a = p.parse_args(argv)

    if a.cmd == "init":
        from . import setup
        setup.init(a.key, a.mode, a.format, a.type, a.workdir, a.deny, fal_key=a.fal_key)
        print("next: `ezv setup` (renderer), then `ezv make \"your idea\" --mode low`")
    elif a.cmd == "login":
        from . import setup
        setup.login(browser=not a.no_browser)
    elif a.cmd == "providers":
        from . import setup
        now = setup.providers(a.first, a.fallback, openrouter=a.openrouter, fal=a.fal)
        for who in config.KEYS:
            print(f"  {api.NAME[who]:11} {setup.says(who, now[who])}")
        print(f"  asked first: {api.NAME.get(now['use_first'], 'the cheaper one')} · when it cannot, " + ("the other makes it with the same model" if now["fallback"] else "the job stops"))
    elif a.cmd == "limits":
        s = spend.set_limits(month=a.month, universe=a.universe, video=a.video) if (a.month, a.universe, a.video) != (None,) * 3 else spend.summary()
        at = lambda k, none: f"${s['limits'][k]:.2f}" if s["limits"][k] else none
        print(f"  {s['month']}: ${s['spent']:.2f} spent" + (f" ({', '.join(f'{k} ${v:.2f}' for k, v in s['by'].items())})" if s["by"] else "")
              + (f", ${s['being_made']:.2f} being made" if s["being_made"] else ""))
        print(f"  at most: {at('month', 'no limit')} a month · {at('universe', 'no limit')} a universe · {at('video', 'by quality, $1 / $4 / $15,')} a video")
    elif a.cmd == "setup":
        from . import setup
        print("renderer ✓", setup.ensure_remotion())
    elif a.cmd == "doctor":
        from . import setup
        rep = setup.doctor()
        for k, v in rep.items():
            print(f"  {k:10} {v}")
        sys.exit(0 if rep.get("key") == "set" and all("missing (required" not in v and "error" not in v for v in rep.values()) else 1)
    elif a.cmd == "options":
        options(a.what)
    elif a.cmd == "guide":
        from .writer import GUIDE
        print(GUIDE)
    elif a.cmd == "roll":
        t = a.type or config.load()["type"]
        t = dice.FALLBACK if t == dice.AUTO else t  # no idea to read here
        s = presets.resolve(a.mode, a.format, overrides(a), kind=t)
        print(json.dumps({"settings": s, "dice": dice.roll(t, s, a.seed)}, indent=1, ensure_ascii=False))
    elif a.cmd == "new":
        from . import writer
        d, _ = writer.new(a.slug, a.type, a.format, a.mode, overrides(a), seed=a.seed, force=a.force)
        print(f"✓ {d / 'plan.json'}: fill in title, style, characters, scenes (ezv guide), then `ezv check {a.slug}`")
    elif a.cmd == "script":
        from . import writer
        d, ok = writer.script(idea_of(a.idea), a.type, a.format, a.mode, overrides(a), a.slug, a.seed, a.force, a.use, a.ask, of=a.universe, cast=ids(a.cast))
        if ok is None:
            sys.exit(0)  # questions wait for answers
        print(f"next: `ezv run {d.name}`" if ok else f"fix the ✗ lines in {d / 'plan.json'}, then `ezv check {d.name}`")
        sys.exit(0 if ok else 1)
    elif a.cmd == "answer":
        from . import writer
        d = config.video_dir(a.slug)
        if not (d / "ask.json").exists():
            sys.exit(f"{d.name} asked no questions (`ezv script \"idea\" --ask` asks them)")
        then = json.loads((d / "ask.json").read_text()).get("then", "script")
        src = a.answers or (f"@{d / 'answers.json'}" if (d / "answers.json").exists() else None)
        given = json.loads(idea_of(src)) if src else writer.prompt(json.loads((d / "ask.json").read_text())["questions"])
        d, ok = writer.answer(d, given)
        if not ok:
            sys.exit(f"the plan needs fixing first: {d / 'plan.json'} (then `ezv check {d.name}`)")
        if then == "script":
            print(f"next: `ezv run {d.name}`")
        else:
            engine.run(d, engine.load(d), [s for s in engine.ORDER if s not in ("render", "cutdowns")] + ["preview"] if then == "preview" else None)
            print(f"done: {d / 'out'}")
    elif a.cmd == "make":
        from . import writer
        if a.idea or a.universe:
            d, ok = writer.script(idea_of(a.idea or ""), a.type, a.format, a.mode, overrides(a), a.slug, a.seed, a.force, a.use, a.ask,
                                  "preview" if a.preview else "make", of=a.universe, cast=ids(a.cast))
            if ok is None:
                sys.exit(0)  # questions wait for answers: `ezv answer` makes the video then
            if not ok:
                sys.exit(f"the plan needs fixing first: {d / 'plan.json'} (then `ezv run {d.name}`)")
        elif a.slug:
            d = config.video_dir(a.slug)
        else:
            sys.exit("give an idea, or --slug of an existing plan")
        stages = [s for s in engine.ORDER if s not in ("render", "cutdowns")] + ["preview"] if a.preview else None
        engine.run(d, engine.load(d), stages)
        print(f"done: {d / 'out'}")
    elif a.cmd == "run":
        d = config.video_dir(a.slug)
        bad = [s for s in a.stages if s not in engine.STAGES and s != "sources"]
        if bad:
            sys.exit(f"unknown stage(s) {bad}: {', '.join(engine.ORDER)}, preview")
        engine.run(d, engine.load(d), a.stages or None)
    elif a.cmd == "check":
        d = config.video_dir(a.slug)
        sys.exit(0 if engine.check(d, engine.load(d)) else 1)
    elif a.cmd == "revise":
        from . import writer
        d = config.video_dir(a.slug)
        writer.revise(d, engine.load(d), " ".join(a.change))
    elif a.cmd == "undo":
        from . import writer
        d = config.video_dir(a.slug)
        writer.undo(d)
        print(f"undo ✓ {d / 'plan.json'} is the plan from before the last change (`ezv undo {d.name}` again brings the change back)")
        engine.check(d, engine.load(d), online=False)
    elif a.cmd == "post":
        d = config.video_dir(a.slug)
        p = engine.post(d, engine.load(d))
        print(f"the video: {p['video']}" + "".join(f"\nthumbnail: {x}" for x in p["thumbnails"]))
        for place in p["places"]:
            print(f"\n== {place['name']}: upload at {place['upload']}\n   AI label: {place['ai']}")
            for label, text in place["fields"]:
                print(f"-- {label}\n{text}")
    elif a.cmd == "status":
        d = config.video_dir(a.slug)
        print((d / "status.json").read_text() if (d / "status.json").exists() else f"no runs yet for {d}")
    elif a.cmd == "list":
        w = config.workdir()
        for f in sorted(w.glob("*/plan.json")) if w.exists() else []:
            pl = json.loads(f.read_text())
            st = json.loads((f.parent / "status.json").read_text()) if (f.parent / "status.json").exists() else {}
            print(f"  {f.parent.name:40} {pl.get('settings', {}).get('format', '?'):9} {st.get('stage', 'planned'):9} ${st.get('spent', 0):.2f}  {pl.get('title', '')[:50]}")
    elif a.cmd == "universe":
        universes(a)
    elif a.cmd == "find":
        from . import sources
        sources.show(" ".join(a.query), "image" if a.images else "video", a.n)
    elif a.cmd == "scout":
        from . import sources
        sources.scout(a.src)
    elif a.cmd == "mcp":
        from . import mcp_server
        mcp_server.main()
    elif a.cmd == "mcp-config":
        for k, (name, snip) in MCP_SNIPPETS.items():
            if a.tool in (None, k):
                print(f"# {name}\n{snip}\n")


def main(argv=None):
    try:
        run(argv)
    except api.Blocked as e:  # something to fix on a provider's side: what, and how to carry on; the error itself stays the last line
        b = api.blocked(str(e)) or {"title": "The provider said no", "fix": "", "url": None}
        print(f"\n{b['title']}. {b['fix']}{' ' + b['url'] if b['url'] else ''}\nNothing made so far is lost or paid for again: once it is fixed, "
              "run the same command again (`ezv run <slug>` when the script is already written).", flush=True)
        sys.exit(str(e))
    except RuntimeError as e:  # a budget stop, or a provider or a model saying no: one line, where the app and a person look, not a traceback
        sys.exit(str(e))


if __name__ == "__main__":
    main()
