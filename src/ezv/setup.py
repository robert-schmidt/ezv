"""First-run setup and the health check: config + keys, the tools ezv calls (ffmpeg, Node, yt-dlp), the Remotion renderer."""
import base64
import filecmp
import getpass
import hashlib
import http.server
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.parse
import webbrowser
from pathlib import Path

from . import api, config, fal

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


def keep_key(cfg, who, key):
    """A new key is there to be used: it also switches its provider on."""
    cfg |= {config.KEYS[who][1]: key, "providers": config.DEFAULTS["providers"] | (cfg["providers"] or {}) | {who: True}}


def init(key=None, mode=None, fmt=None, typ=None, workdir=None, deny=None, interactive=None, fal_key=None):
    cfg = config.load()
    interactive = sys.stdin.isatty() if interactive is None else interactive
    if key == "-":  # from stdin: a command line is readable by every process of the user
        key = sys.stdin.readline().strip() or None
    if fal_key == "-":
        fal_key = (getpass.getpass("fal API key (https://fal.ai/dashboard/keys; input hidden): ") if interactive else sys.stdin.readline()).strip() or None
    if not key and not fal_key and interactive and not config.providers():
        print("ezv uses OpenRouter for every model (one key, pay as you go): https://openrouter.ai/keys (or run `ezv login` to sign in in the browser instead; "
              "fal works too, beside it or alone: `ezv init --fal-key -`)")
        key = getpass.getpass("OpenRouter API key (input hidden; Enter to use $OPENROUTER_API_KEY later): ").strip() or None
    if key:
        keep_key(cfg, "openrouter", key)
    if fal_key:
        if not re.fullmatch(r"[\w.-]+:[\w.-]+", fal_key):
            raise SystemExit("that is not a fal key: it has two parts with a ':' between them (https://fal.ai/dashboard/keys)")
        keep_key(cfg, "fal", fal_key)
        for f in config.cache().glob("fal_*.json"):  # prices are the account's own
            f.unlink()
    for k, v in (("mode", mode), ("format", fmt), ("type", typ), ("workdir", workdir)):
        if v:
            cfg[k] = v
    if deny is not None:
        cfg["deny_models"] = [x.strip() for x in deny.split(",") if x.strip()]
    f = config.save(cfg)
    print(f"config ✓ {f} (mode {cfg['mode']}, format {cfg['format']}, type {cfg['type']}, videos in {config.workdir()})")
    return f


DONE = ("<!doctype html><meta charset=utf-8><title>ezv</title><body style='margin:0;display:grid;place-items:center;height:100vh;background:#0b0d12;"
        "color:#f2f2f2;font:18px system-ui'><p>{}</p>")


def login(browser=True, wait=600) -> Path:
    """Sign in with OpenRouter in the browser instead of pasting a key (OAuth PKCE: openrouter.ai/docs/guides/overview/auth/oauth).
    The browser opens OpenRouter's own page, where the person signs in and can cap what this key may spend. It comes back to an
    address on this computer only, with a one-time code that this process alone can turn into the key (it holds the verifier).
    The key is stored like a pasted one (config, 0600) and is never printed."""
    verifier, state, got = secrets.token_urlsafe(48), secrets.token_urlsafe(16), {}
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()

    class Back(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            u = urllib.parse.urlsplit(self.path)
            q = urllib.parse.parse_qs(u.query)
            ok = u.path == "/callback" and q.get("state") == [state] and bool(q.get("code"))  # only the answer to the question this process asked
            if ok:
                got["code"] = q["code"][0]
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(DONE.format("ezv is signed in. You can close this tab." if ok else "This is not the sign-in ezv is waiting for.").encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Back)
    srv.timeout = 1
    url = "https://openrouter.ai/auth?" + urllib.parse.urlencode({"callback_url": f"http://localhost:{srv.server_port}/callback", "code_challenge": challenge,
                                                                  "code_challenge_method": "S256", "key_label": "ezv", "state": state})
    print(f"sign in at: {url}", flush=True)
    print("waiting for you to approve it in the browser (Ctrl+C to give up)…", flush=True)
    if browser:
        webbrowser.open(url)
    t = time.time()
    try:
        while "code" not in got and time.time() - t < wait:
            srv.handle_request()
    finally:
        srv.server_close()
    if "code" not in got:
        raise SystemExit(f"no answer from the browser in {wait // 60} minutes: nothing was changed")
    cfg = config.load()
    keep_key(cfg, "openrouter", api.exchange(got["code"], verifier))
    f = config.save(cfg)
    print(f"signed in ✓ the key OpenRouter made for ezv is stored in {f}")
    if os.environ.get("OPENROUTER_API_KEY"):
        print("  ! OPENROUTER_API_KEY is set in this shell and is used before the stored key: unset it to use the one you just signed in with")
    return f


def providers(first=None, fallback=None, **on) -> dict:
    """Who makes things, and what is left there (`ezv providers`, the app's Settings): {who: {on, key, left $, cap $, error, why}, "use_first", "fallback"}.
    left is None when the key may not read it. Given a value, that is changed first."""
    cfg = config.load()
    if new := {k: v == "on" for k, v in on.items() if v is not None}:
        cfg["providers"] = config.DEFAULTS["providers"] | (cfg["providers"] or {}) | new
    cfg |= ({"use_first": first} if first else {}) | ({"fallback": fallback == "on"} if fallback else {})
    if new or first or fallback:
        config.save(cfg)
    out = {"use_first": cfg["use_first"], "fallback": cfg["fallback"]}
    for who in config.KEYS:
        out[who] = a = {"on": config.on(who), "key": bool(config.key(who)), "left": None, "cap": None, "error": None, "why": None}
        if a["on"] and a["key"]:
            try:
                a["left"], a["cap"] = api.balance() if who == "openrouter" else (fal.balance(), None)
            except Exception as e:
                b = api.blocked(str(e)) or {}
                a["error"], a["why"] = (f"{b['title']}: " if b else "") + str(e)[:120], b.get("why")
    return out


def says(who, a) -> str:
    """A provider's line, for people."""
    if not a["on"]:
        return "off" + (f" (there is a key: `ezv providers --{who} on`)" if a["key"] else "")
    if not a["key"]:
        return "no key (" + ("ezv login" if who == "openrouter" else "ezv init --fal-key -") + ")"
    if a["error"]:
        return f"error: {a['error']}"
    return "ok, " + (f"${a['left']:.2f} credit" if a["left"] is not None else "its credit is not shown: fal's ordinary keys may not read it (one with the billing:usage:read permission may)") \
        + (f", key cap ${a['cap']:.2f} left" if a["cap"] is not None else "")


def doctor(install=False, now=None) -> dict:
    """What works and what is missing. Never prints a key, only whether one is set."""
    rep = {"config": str(config.path()), "videos": str(config.workdir()), "key": "set" if config.providers() else "missing (ezv login)"}
    for tool, need in (("ffmpeg", "required"), ("ffprobe", "required"), ("node", "required to render"), ("npx", "required to render"),
                       ("yt-dlp", "optional: YouTube footage and scout")):
        rep[tool] = "ok" if shutil.which(tool) else f"missing ({need})"
    d = ensure_remotion(install=install)
    rep["renderer"] = "ok" if (d / "node_modules" / "remotion").exists() else "not installed (ezv setup)"
    now = now or providers()
    return rep | {who: says(who, now[who]) for who in config.KEYS if now[who]["key"]}
