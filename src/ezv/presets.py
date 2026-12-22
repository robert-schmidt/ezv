"""Modes (how much to spend), formats (where it plays) and every setting, with the order they apply in:
format < mode < the type's own "settings" < your config "settings" < flags on the command (or MCP arguments)."""
from . import api, config, dice

FORMATS = {
    "short":     {"aspect": "9:16", "length": 45, "max_length": 180, "captions": "karaoke", "chapters": False, "thumbs": False,
                  "about": "YouTube Shorts: vertical, up to 3 min, hook in the first 2 s, captions burned in"},
    "tiktok":    {"aspect": "9:16", "length": 45, "max_length": 600, "captions": "karaoke", "chapters": False, "thumbs": False,
                  "about": "TikTok: vertical, 15-60 s sweet spot (up to 10 min), captions burned in"},
    "reel":      {"aspect": "9:16", "length": 30, "max_length": 180, "captions": "karaoke", "chapters": False, "thumbs": False,
                  "about": "Instagram/Facebook Reels: vertical, 15-90 s"},
    "youtube":   {"aspect": "16:9", "length": 300, "max_length": 3600, "captions": "none", "chapters": True, "thumbs": True,
                  "about": "YouTube long-form: 16:9, chapters, thumbnails, captions as an .srt file"},
    "landscape": {"aspect": "16:9", "length": 60, "max_length": 600, "captions": "plain", "chapters": False, "thumbs": False,
                  "about": "a short 16:9 clip (X, LinkedIn, a website hero, a presentation)"},
    "square":    {"aspect": "1:1", "length": 30, "max_length": 600, "captions": "plain", "chapters": False, "thumbs": False,
                  "about": "square feed video (Instagram, Facebook, LinkedIn feed)"},
    "portrait":  {"aspect": "4:5", "length": 30, "max_length": 600, "captions": "plain", "chapters": False, "thumbs": False,
                  "about": "4:5 feed video (Instagram/Facebook feed, ads)"},
}

LOOKUP = "anthropic/claude-haiku-5.5"  # reads the web for the writer: a twentieth of a writer model's price for finding facts and their links

MODES = {  # models chosen on price and on the public rankings of 2026-12-21 (arena.ai, artificialanalysis.ai)
    "low": {"res": 720, "max_cost": 1.0, "moving": 0.25, "image_model": "meta/muse-image-2",
            "image_res": "1K", "llm": "deepseek/deepseek-v4.1-flash-1214", "effort": "low", "research": False, "edit": False, "talk": "still", "sfx": False, "polish": 0, "thumbs": 1,
            "video_res": "480p", "tts_model": "elevenlabs/eleven-flash-v2.5", "stretch": 1.25,
            "about": "drafts and volume: 720p, mostly animated stills, 480p clips bought short and slowed, cheapest models, about $0.15-1 a short"},
    "medium": {"res": 1080, "max_cost": 4.0, "moving": 0.5, "video_res": "720p", "image_model": "meta/muse-image-2",
               "image_res": "2K", "llm": "anthropic/claude-sonnet-5.6", "effort": "medium", "research": True, "edit": True, "talk": "lipsync", "sfx": True, "polish": 0, "thumbs": 2,
               "about": "the default: 1080p, half the scenes move, web research, lip-synced characters, about $1-4 a short"},
    "high": {"res": 1440, "max_cost": 15.0, "moving": 0.8, "video_res": "1080p", "image_model": "openai/gpt-image-2.5-sunburst",
             "image_res": "2K", "llm": "anthropic/claude-opus-5.6", "effort": "high", "research": True, "edit": True, "talk": "lipsync", "sfx": True, "polish": 1, "thumbs": 3,
             "about": "hero pieces: 1440p, most scenes are AI clips, best models, voice polish, up to $15"},
}
# first model in the list that OpenRouter lists (and you don't deny) wins; pin one with --video-model
VIDEO_PREFS = {
    "low": ["x-ai/grok-imagine-video-1.5-lite", "alibaba/wan-3.0", "bytedance/seedance-2.0-mini"],
    "medium": ["alibaba/happywan", "alibaba/wan-3.0", "x-ai/grok-imagine-video-1.5", "bytedance/seedance-2.5-flash", "x-ai/grok-imagine-video-1.5-lite"],
    "high": ["alibaba/happywan", "alibaba/wan-3.0", "bytedance/seedance-2.5", "runway/gen-4.5", "x-ai/grok-imagine-video-1.5"],  # the -prime models are the same ones, faster and 40% dearer
}
# avatar-6 and its turbo (half the price) lip-sync our own voice track; avatar-iv speaks in a HeyGen voice
TALK_PREFS = {"high": ["heygen/heygen-avatar-6", "heygen/heygen-avatar-6-turbo", "heygen/avatar-iv"]}
TALK_PREFS["low"] = TALK_PREFS["medium"] = ["heygen/heygen-avatar-6-turbo", "heygen/heygen-avatar-6", "heygen/avatar-iv"]

SETTINGS = {  # key: (type, help). Every one can be set with --set key=value (or its own flag) and in config "settings"
    "aspect": (str, "frame: 16:9, 9:16, 1:1, 4:5, 4:3, 21:9"),
    "res": (int, "output short side in px: 720, 1080, 1440, 2160"),
    "fps": (int, "frames per second: 24, 25, 30 or 60"),
    "length": (int, "target length in seconds"),
    "max_cost": (float, "hard budget in $ for this video: no paid call may take it past this"),
    "moving": (float, "share of scenes that are real motion (AI clips, footage, lip-sync) rather than animated stills, 0-1; 1: every scene moves"),
    "words": (str, "words in the video: auto (the type decides), none (only music: no voice, no captions, no words on screen), voice (a voice-over), text (words on screen, no voice)"),
    "image_model": (str, "image model, by its OpenRouter id (fal has the same ones)"),
    "image_res": (str, "image size asked of the model: 1K or 2K"),
    "video_model": (str, "video model, by its OpenRouter id (image-to-video and text-to-video)"),
    "video_res": (str, "AI clip resolution: 480p, 720p, 1080p (upscaled in the render)"),
    "talk_model": (str, "lip-sync model for talking characters"),
    "talk": (str, "talking characters: lipsync (an AI clip of each speaking its line), acted (a whole exchange filmed as one take, picture and speech "
                  "together, up to 45 s: the best acting, in the video model's own voices) or still (their portrait, animated)"),
    "tts_model": (str, "text-to-speech model, by its OpenRouter id"),
    "voice": (str, "narrator voice name (ezv options voices)"),
    "llm": (str, "the model that researches and writes the script, by its OpenRouter id"),
    "effort": (str, "how hard the writer model thinks before it answers: low, medium, high (more thought: a better script, slower, dearer)"),
    "research": (bool, "search the web for facts and sources before writing"),
    "edit": (bool, "an editor reads the script before anything is made: the argument, continuity, picture against line (one more LLM call)"),
    "gate": (bool, "look at each still before it is paid to move (one vision call on the writer model); a bad one is drawn again once"),
    "captions": (str, "burned-in captions: karaoke, plain, punch, typewriter, none"),
    "chapters": (bool, "YouTube chapters (long videos)"),
    "thumbs": (int, "how many thumbnails to make (YouTube)"),
    "music": (str, "auto (your music_dir, else composed), none, or a path to a track"),
    "sfx": (bool, "generate sound effects where the script asks for them"),
    "fx": (bool, "transitions, colour grade and whooshes; 0 keeps plain cuts"),
    "polish": (int, "voice polish (tighter pauses + a broadcast tone chain), 0 or 1"),
    "stretch": (float, "how far an AI clip may be slowed to cover its scene, so fewer seconds are bought: 1.1 = up to 10% (invisible), 1.25 = a fifth fewer "
                       "seconds (in-between frames made locally), 1 = never"),
    "footage": (str, "auto: openly licensed footage and photos; auto+youtube: also short credited standard-licence YouTube excerpts; off: everything is generated"),
    "language": (str, "spoken language of the script"),
}


def size(aspect: str) -> tuple[int, int]:
    """The composition frame for an aspect: short side 1080 (the render scales it to settings.res)."""
    a, b = (int(x) for x in aspect.split(":"))
    return (round(1080 * a / b / 2) * 2, 1080) if a >= b else (1080, round(1080 * b / a / 2) * 2)


def parse(key, value):
    typ = SETTINGS[key][0]
    if typ is bool:
        return str(value).lower() in ("1", "true", "yes", "on")
    return typ(value)


def pick_video_model(mode: str, aspect: str) -> str | None:
    cat = {m["id"]: m for m in api.catalog("video")}
    for mid in VIDEO_PREFS[mode]:
        m = cat.get(mid)
        if m and (not m.get("supported_aspect_ratios") or aspect in m["supported_aspect_ratios"] or aspect in ("4:5", "1:1")):
            return mid
    return next(iter(VIDEO_PREFS[mode]))


def pick_talk_model(mode: str) -> str:
    ids = {m["id"] for m in api.catalog("video")}
    return next((m for m in TALK_PREFS[mode] if m in ids), TALK_PREFS[mode][-1])


def resolve(mode=None, fmt=None, overrides=None, cfg=None, kind=None) -> dict:
    """format < mode < the type's own 'settings' (a template key) < your config "settings" < flags"""
    cfg = cfg or config.load()
    mode, fmt = mode or cfg["mode"], fmt or cfg["format"]
    if mode not in MODES:
        raise SystemExit(f"mode must be one of {', '.join(MODES)}")
    if fmt not in FORMATS:
        raise SystemExit(f"format must be one of {', '.join(FORMATS)}")
    f, m = FORMATS[fmt], MODES[mode]
    s = {"mode": mode, "format": fmt, "aspect": f["aspect"], "length": f["length"], "captions": f["captions"], "chapters": f["chapters"],
         "fps": 30, "tts_model": "elevenlabs/eleven-v3", "voice": None, "music": "auto", "fx": True, "footage": "auto", "language": cfg["language"],
         "stretch": 1.1, "gate": True}
    s |= {k: v for k, v in m.items() if k != "about"}
    s["thumbs"] = m["thumbs"] if f["thumbs"] else 0
    s |= dice.template(kind).get("settings", {}) if kind and kind != dice.AUTO else {}
    s |= {k: v for k, v in (cfg.get("settings") or {}).items() if k in SETTINGS}
    s |= {k: v for k, v in (overrides or {}).items() if v is not None}
    s.setdefault("video_model", None)
    s.setdefault("talk_model", None)
    s["video_model"] = s["video_model"] or pick_video_model(mode, s["aspect"])
    s["talk_model"] = s["talk_model"] or pick_talk_model(mode)
    if s["length"] > f["max_length"]:
        print(f"  ! {fmt} runs up to {f['max_length']} s; {s['length']} s asked")
    size(s["aspect"])  # validates
    return s
