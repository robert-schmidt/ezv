"""Where ezv keeps things, and the user's config.

config: $EZV_HOME or ~/.config/ezv/config.json (0600; holds the OpenRouter key unless it comes from the environment)
cache:  $EZV_CACHE or ~/.cache/ezv (the Remotion install, model catalogues, scout downloads)
videos: $EZV_WORKDIR, else config "workdir" (relative paths resolve from the current folder), one folder per video
"""
import json
import os
from pathlib import Path

DEFAULTS = {
    "mode": "medium",           # low | medium | high
    "format": "short",          # short | tiktok | reel | youtube | landscape | square | portrait
    "type": "auto",             # a template name (ezv options types), or auto: picked from the idea's words and your files
    "workdir": "ezv-videos",
    "language": "English",
    "deny_models": [],          # model id prefixes never to use, e.g. ["google/"]
    "avoid_voices": [],         # voice names never to cast (e.g. one reserved for another channel)
    "yt_max_secs": 5,           # seconds per standard-licence YouTube excerpt (credited); openly licensed sources have no cap
    "music_dir": None,          # a folder of your own licensed tracks; otherwise ezv composes one
    "brand": {},                # optional: {"name", "outro", "palette": [bg, text, accent, hi], "display", "body", "watermark"}
    "settings": {},             # your defaults for any setting (ezv options settings), applied on top of mode and format
}


def home() -> Path:
    return Path(os.environ.get("EZV_HOME") or Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "ezv")


def cache() -> Path:
    return Path(os.environ.get("EZV_CACHE") or Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "ezv")


def path() -> Path:
    return home() / "config.json"


def load() -> dict:
    f = path()
    user = json.loads(f.read_text()) if f.is_file() else {}
    if user.get("type") == "explainer" and "v" not in user:  # saved before 0.5, when every save wrote the then default: now auto
        user["type"] = "auto"
    return DEFAULTS | user


def save(cfg: dict) -> Path:
    f = path()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name("config.json.part")
    tmp.touch(mode=0o600)
    tmp.write_text(json.dumps(cfg | {"v": 2}, indent=2))
    tmp.chmod(0o600)
    tmp.rename(f)
    return f


def api_key() -> str | None:
    return os.environ.get("OPENROUTER_API_KEY") or load().get("openrouter_api_key") or None


def workdir() -> Path:
    return Path(os.environ.get("EZV_WORKDIR") or load()["workdir"]).expanduser().resolve()


def video_dir(slug: str) -> Path:
    if "/" in slug or slug.startswith("."):  # a path to a video folder
        return Path(slug).expanduser().resolve()
    return workdir() / slug


def denied(model: str | None) -> bool:
    return bool(model) and any(model.startswith(p) for p in load()["deny_models"])
