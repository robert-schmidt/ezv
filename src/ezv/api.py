"""OpenRouter: every model ezv uses goes through it. Calls retry on rate limits and outages; every paid call is logged to
<video>/cost.log and checked against the video's budget (settings.max_cost) before it is made."""
import base64
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config

API = "https://openrouter.ai/api/v1"
UA = "ezv/0.1 (+https://github.com/robert-schmidt/ezv)"


class BudgetError(RuntimeError):
    pass


class Blocked(Exception):
    """OpenRouter says no for a reason only the person can fix, on its side: a key's spending limit, no credit, a key it no longer
    takes, a model turning requests away, no connection. Not a RuntimeError on purpose: the fallbacks that catch those (another
    image model, a second take, an unchecked still) cannot get round it, so the job stops at once. Everything made is kept, so
    carrying on once it is fixed pays for nothing twice. blocked() reads the message back into what to do."""


FIXES = {  # why → (what happened, what to do, where): the person reads these, in the app and in a terminal
    "limit": ("Your OpenRouter key reached its spending limit",
              "This is not your credit running out: the key ezv uses has a limit of its own{used}. Raise or remove that limit on "
              "OpenRouter{reset}, then carry on.", "https://openrouter.ai/settings/keys"),
    "credit": ("Your OpenRouter credit ran out", "Add credit on OpenRouter, then carry on.", "https://openrouter.ai/settings/credits"),
    "auth": ("OpenRouter did not accept the key", "It may have been deleted or disabled. Sign in again (Settings in the app, or "
             "`ezv login`), then carry on.", None),
    "busy": ("The model is turning requests away for now", "Its provider limits how much can be made at a time (some, like Veo, "
             "also by the day). Wait a few minutes, or longer, then carry on; or pick another model.", None),
    "offline": ("OpenRouter could not be reached", "Check the internet connection, then carry on.", None),
}


def blocked(text) -> dict | None:
    """What a stopped job's error asks of the person ({why, title, fix, url}), or None when it is not one of those (a model that
    failed, a plan to fix). Reads the message, so a job that stopped before this existed is read the same way."""
    t = str(text or "")
    why = ("limit" if re.search(r"HTTP 403\b", t) and re.search(r"limit exceeded|limit_source", t, re.I) else "credit" if "HTTP 402" in t
           else "auth" if "HTTP 401" in t else "busy" if "HTTP 429" in t else "offline" if "OpenRouter could not be reached" in t else None)
    if not why:
        return None
    title, fix, url = FIXES[why]
    if why == "limit":
        used, reset = re.search(r"\$[\d.]+ of \$[\d.]+ used", t), re.search(r"resets (\d{4}-\d\d-\d\d)", t)
        fix = fix.format(used=f" ({used[0]})" if used else "", reset=f" (or wait: it resets on {reset[1]})" if reset else "")
        url = (re.findall(r"https://openrouter\.ai/[\w./-]*\w", t) or [url])[0]  # the key's own page, when OpenRouter names it
        title = title if re.search(r"key limit", t, re.I) else "A spending limit on OpenRouter was reached"
    return {"why": why, "title": title, "fix": fix, "url": url}


def h(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:12]


def key() -> str:
    k = config.api_key()
    if not k:
        raise SystemExit("No OpenRouter API key: run `ezv login` to sign in with OpenRouter in the browser (or `ezv init` to paste a key, or set OPENROUTER_API_KEY)")
    return k


def call(path, body=None, raw=False, timeout=600, files=None, tries=5):
    url = path if path.startswith("http") else API + path
    data, ctype = (json.dumps(body).encode() if body is not None else None), "application/json"
    if files:  # multipart: body = form fields, files = {field: Path}
        b = "ezv" + h(time.time())
        data = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in body.items())
        for k, f in files.items():
            data += f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{f.name}"\r\n\r\n'.encode() + f.read_bytes() + b"\r\n"
        data, ctype = data + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"
    headers = {"Content-Type": ctype, "User-Agent": UA}
    if url.startswith(API):  # the key only ever goes to openrouter.ai, and so does the app attribution (openrouter.ai/docs/app-attribution)
        headers |= {"Authorization": f"Bearer {key()}", "HTTP-Referer": "https://github.com/robert-schmidt/ezv",
                    "X-OpenRouter-Title": "ezv", "X-OpenRouter-Categories": "video-gen"}
    req = urllib.request.Request(url, data=data, headers=headers)
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = r.read()
                return out if raw else json.loads(out)
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:400]
            busy = e.code == 402 and "in_flight" in msg  # credit reserved by our own running jobs: wait for them
            if (e.code in (408, 429, 500, 502, 503, 504) or busy) and attempt < tries - 1:
                time.sleep(int(e.headers.get("Retry-After") or 0) or min(60, (20 if busy else 5) * 2 ** attempt))
                continue
            said = f"HTTP {e.code} {path.split('?')[0]}: {msg}"
            raise (Blocked if url.startswith(API) and blocked(said) else RuntimeError)(said) from None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < tries - 1:
                time.sleep(min(60, 5 * 2 ** attempt))
                continue
            if url.startswith(API):
                raise Blocked(f"OpenRouter could not be reached: {getattr(e, 'reason', e)}") from None
            raise


def exchange(code: str, verifier: str) -> str:
    """The last step of signing in with OpenRouter (OAuth PKCE): the one-time code the browser came back with becomes a key.
    Only the process that made the verifier can do this. No key is sent with it: there is none yet."""
    req = urllib.request.Request(API + "/auth/keys", data=json.dumps({"code": code, "code_verifier": verifier, "code_challenge_method": "S256"}).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())["key"]
    except urllib.error.HTTPError as e:
        raise SystemExit(f"OpenRouter did not accept the sign-in (HTTP {e.code}): {e.read().decode(errors='replace')[:200]}") from None
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
        raise SystemExit(f"the sign-in could not be finished with OpenRouter: {str(e)[:200]}") from None


def save(f: Path, data: bytes):
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".part")
    tmp.write_bytes(data)
    tmp.rename(f)


def data_url(f, mime) -> str:
    return f"data:{mime};base64," + base64.b64encode(Path(f).read_bytes()).decode()


# ---------- budget ----------
def spent(d: Path) -> float:
    f = d / "cost.log"
    return sum(float(l.split("\t")[2]) for l in f.read_text().splitlines() if l.count("\t") >= 2) if f.exists() else 0.0


def log_cost(d: Path, what: str, usd):
    if usd is None:
        return
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "cost.log", "a") as fh:
        fh.write(f"{time.strftime('%F %T')}\t{what}\t{float(usd):.5f}\n")


def guard(d: Path, cap, est: float, what: str):
    """Refuse a paid call that would take the video past its budget (settings.max_cost, $)."""
    if cap is None:
        return
    s = spent(d)
    if s + est > cap + 1e-9:
        raise BudgetError(f"budget: {what} (~${est:.2f}) would take this video to ${s + est:.2f}, over max_cost ${cap:.2f}. "
                          f"Raise it (--max-cost) or pick a cheaper mode/model; everything made so far is cached.")


def balance():
    """(credits left $, key cap left $ or None). Both run out mid-render: check before a big job."""
    c, k = call("/credits", timeout=20, tries=2)["data"], call("/key", timeout=20, tries=2)["data"]
    return c["total_credits"] - c["total_usage"], (k["limit_remaining"] if k.get("limit") is not None else None)


# ---------- model catalogues (cached for a day) ----------
def catalog(kind: str) -> list:
    """kind: video | image | speech | text. Models OpenRouter lists, minus the user's deny_models."""
    f = config.cache() / f"catalog_{kind}.json"
    if not f.exists() or time.time() - f.stat().st_mtime > 86400:
        try:
            data = call("/videos/models" if kind == "video" else f"/models?output_modalities={kind}", timeout=30, tries=2)["data"]
            save(f, json.dumps(data).encode())
        except (Exception, SystemExit):  # offline, or no key yet (SystemExit): the built-in choices stand in
            if not f.exists():
                return []
    return [m for m in json.loads(f.read_text()) if not config.denied(m["id"])]


def model(kind: str, mid: str) -> dict:
    return next((m for m in catalog(kind) if m["id"] == mid), {})


def video_res(m: dict, res: str) -> str:
    """The model's own resolution nearest to the one asked for: some have 768p and no 720p."""
    px = lambda r: {"2k": 1440, "4k": 2160}.get(r.lower()) or int(re.sub(r"\D", "", r) or 720)
    have = m.get("supported_resolutions") or [res]
    return res if res in have else min(have, key=lambda r: abs(px(r) - px(res)))


# the names OpenRouter's price list has for a second of output: cents or dollars, a quality or sound tier, a resolution
OUTPUT_S = re.compile(r"(cents_)?(?:per_video_output_second|per_second_output|duration_seconds|video_output_seconds)(?:_(?:low|high|with_audio|without_audio))?(?:_(\d+p|[24]k))?", re.I)


def video_usd_s(m: dict, res: str) -> float | None:
    """$ per output second at res, from OpenRouter's published price SKUs (None when the model prices otherwise). Of several tiers the
    dearest: this is what the budget is guarded with."""
    p, by = m.get("pricing_skus") or {}, {}
    if tok := p.get(f"video_tokens_{res}") or p.get("video_tokens"):  # ponytail: Seedance-style token pricing, estimated as w*h*24fps/1024 tokens a second
        w, hh = {"480p": (854, 480), "720p": (1280, 720), "1080p": (1920, 1080)}.get(res, (1280, 720))
        return round(w * hh * 24 / 1024 * float(tok), 4)
    for k, v in p.items():
        if x := OUTPUT_S.fullmatch(k):
            by.setdefault((x[2] or "").lower(), []).append(float(v) / (100 if x[1] else 1))
    at = by.get(res.lower()) or by.get("") or sum(by.values(), [])
    return max(at) if at else None


def tts_usd_char(mid: str) -> float:
    return float((model("speech", mid).get("pricing") or {}).get("prompt") or 0.0001)


def video_job(d: Path, body: dict, f: Path, est: float, cap=None) -> dict:
    """One OpenRouter /videos job (i2v, t2v, lip-sync…) → mp4 at f. Budget-checked, cost logged. → usage
    A job OpenRouter took is written down next to f until its video is saved: a run that stops meanwhile (stopped, offline, a
    limit reached) fetches that job when it carries on, instead of paying for the clip again."""
    pend = f.with_name(f.name + ".job")
    if pend.exists():
        job = json.loads(pend.read_text())
    else:
        guard(d, cap, est, f"{body['model']} {f.name}")
        job = call("/videos", body)
        save(pend, json.dumps(job).encode())
    t0 = time.time()
    try:
        while job.get("status") not in ("completed", "failed", "cancelled", "expired"):
            if time.time() - t0 > 5400:  # HappyWan can take over half an hour
                raise RuntimeError(f"{body['model']}: no result after 90 min (job {job.get('id')}); run it again to go on waiting for the same clip")
            time.sleep(10)
            job = call(job.get("polling_url") or f"/videos/{job['id']}")
    except RuntimeError as e:
        if "HTTP 404" in str(e):  # OpenRouter no longer knows the job: the next try asks for a new one
            pend.unlink(missing_ok=True)
        raise
    if job["status"] != "completed":
        pend.unlink(missing_ok=True)
        raise RuntimeError(f"{body['model']} {job['status']}: {job.get('error')}")
    u = job.get("usage") or {}
    save(f, call((job.get("unsigned_urls") or [f"{API}/videos/{job['id']}/content?index=0"])[0], raw=True))
    log_cost(d, f"{body['model']} {f.name}", u.get("cost", est))
    pend.unlink(missing_ok=True)
    return u


def chat(d: Path | None, model_id: str, messages: list, cap=None, est=0.05, web=False, json_mode=False, what="llm", max_tokens=None, effort=None) -> str:
    """effort: how much a model that thinks before answering may think (low, medium, high). Left to itself it can spend all of
    max_tokens thinking and answer nothing, which is paid for all the same."""
    body = {"model": model_id, "messages": messages} | ({"reasoning": {"effort": effort}} if effort else {})
    if web:  # the model searches in its own words, a few times at most ($0.007 each); a provider's own search cost $0.15 a video in pages read
        body["tools"] = [{"type": "openrouter:web_search", "parameters": {"engine": "exa", "max_results": 5, "max_uses": 5}}]
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if max_tokens:
        body["max_tokens"] = max_tokens
    if d is not None:
        guard(d, cap, est, what)
    try:
        r = call("/chat/completions", body, timeout=900)
    except RuntimeError as e:  # the search tool is in beta at OpenRouter: if it is refused, their older one, which searches once with the prompt
        if not web or not re.search(r"HTTP 4\d\d", str(e)):
            raise
        print(f"  ! {what}: OpenRouter's search tool was refused ({str(e)[:90]}): using its older search")
        del body["tools"]
        r = call("/chat/completions", body | {"plugins": [{"id": "web", "engine": "exa", "max_results": 8}]}, timeout=900)
    if d is not None:
        log_cost(d, f"{what} {model_id}", (r.get("usage") or {}).get("cost", est))
    msg = r["choices"][0]["message"]
    if r["choices"][0].get("finish_reason") == "length":  # a model that thinks before it answers can spend the whole allowance thinking
        print(f"  ! {what}: {model_id} ran out of tokens ({max_tokens}) before it finished its answer")
    return msg.get("content") or ""
