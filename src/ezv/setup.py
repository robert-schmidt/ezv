"""First-run setup and the health check: config + key, the tools ezv calls (ffmpeg, Node, yt-dlp), the Remotion renderer."""
import filecmp
import getpass
import shutil
import subprocess
import sys
from pathlib import Path

from . import api, config

SRC = Path(__file__).parent / "remotion"


def ensure_remotion(install=True) -> Path:
    """The renderer lives in ~/.cache/ezv/remotion: the template is synced from the package on every run, its node_modules
    are installed once (npm, ~1 GB)."""
    dst = config.cache() / "remotion"
    for f in SRC.rglob("*"):
        if f.is_file() and "node_modules" not in f.parts:
            t = dst / f.relative_to(SRC)
            if not t.exists() or not filecmp.cmp(f, t, shallow=False):
                t.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(f, t)
    if not (dst / "node_modules" / "remotion").exists():
        if not install:
            return dst
        if not shutil.which("npm"):
            raise SystemExit("Rendering needs Node.js 18+ (npm): https://nodejs.org")
        print("installing the Remotion renderer into", dst, "(one time, a few minutes, ~1 GB)…", flush=True)
        subprocess.run(["npm", "install", "--no-audit", "--no-fund", "--loglevel=error"], cwd=dst, check=True)
    return dst


def init(key=None, mode=None, fmt=None, typ=None, workdir=None, deny=None, interactive=None):
    cfg = config.load()
    interactive = sys.stdin.isatty() if interactive is None else interactive
    if key == "-":  # from stdin: a command line is readable by every process of the user
        key = sys.stdin.readline().strip() or None
    if not key and interactive and not config.api_key():
        print("ezv uses OpenRouter for every model (one key, pay as you go): https://openrouter.ai/keys")
        key = getpass.getpass("OpenRouter API key (input hidden; Enter to use $OPENROUTER_API_KEY later): ").strip() or None
    if key:
        cfg["openrouter_api_key"] = key
    for k, v in (("mode", mode), ("format", fmt), ("type", typ), ("workdir", workdir)):
        if v:
            cfg[k] = v
    if deny is not None:
        cfg["deny_models"] = [x.strip() for x in deny.split(",") if x.strip()]
    f = config.save(cfg)
    print(f"config ✓ {f} (mode {cfg['mode']}, format {cfg['format']}, type {cfg['type']}, videos in {config.workdir()})")
    return f


def doctor(install=False) -> dict:
    """What works and what is missing. Never prints the key, only whether it is set."""
    rep = {"config": str(config.path()), "videos": str(config.workdir()), "key": "set" if config.api_key() else "missing (ezv init)"}
    for tool, need in (("ffmpeg", "required"), ("ffprobe", "required"), ("node", "required to render"), ("npx", "required to render"),
                       ("yt-dlp", "optional: YouTube footage and scout")):
        rep[tool] = "ok" if shutil.which(tool) else f"missing ({need})"
    d = ensure_remotion(install=install)
    rep["renderer"] = "ok" if (d / "node_modules" / "remotion").exists() else "not installed (ezv setup)"
    if config.api_key():
        try:
            left, cap = api.balance()
            rep["openrouter"] = f"ok, ${left:.2f} credit" + (f", key cap ${cap:.2f} left" if cap is not None else "")
        except Exception as e:
            rep["openrouter"] = f"error: {str(e)[:120]}"
    return rep
