"""Every call to a model, at OpenRouter or at fal (fal.py says it in fal's words): whichever the person has switched on, the one they want
first, and the other when that one cannot (`through`). Calls retry on rate limits and outages; every paid call is made inside
spend.paying (the limits, checked first) and logged at what it cost."""
import base64
import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import config
from .spend import Blocked, BudgetError, guard, log_cost, paying, spent  # noqa: F401 (the rest of ezv has them from here)

API = "https://openrouter.ai/api/v1"
UA = "ezv/0.1 (+https://github.com/robert-schmidt/ezv)"
NAME = {"openrouter": "OpenRouter", "fal": "fal"}


class Redirect(urllib.request.HTTPRedirectHandler):
    """A key does not follow a redirect to another host (urllib would send it along)."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and urllib.parse.urlsplit(new.full_url).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            new.remove_header("Authorization")
        return new


urllib.request.install_opener(urllib.request.build_opener(Redirect))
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
    "fal credit": ("Your fal credit ran out", "Add credit on fal, then carry on.", "https://fal.ai/dashboard/billing"),
    "fal auth": ("fal did not accept the key", "It may have been deleted, or may not run this model. Put in another one (Settings in the app, or `ezv init --fal-key -`), "
                 "then carry on.", "https://fal.ai/dashboard/keys"),
    "fal locked": ("fal has locked your account", "Its answer says why (below). fal's support can lift it (support@fal.ai); then carry on.", "https://fal.ai/dashboard/billing"),
    "month": ("Your limit for this month is reached", "Raise it in Settings (or with `ezv limits --month`), or wait for the 1st, then carry on.", None),
    "universe": ("This universe reached its spending limit", "Raise it on the universe's page (or with `ezv universe edit`), then carry on.", None),
}


def said(text) -> tuple:
    """(who, HTTP code) of the first answer an error quotes: openrouter, fal, or None for anyone else."""
    m = re.search(r"HTTP (\d{3}) (\S*)", text)
    at = m[2] if m else ""
    return ("fal" if at.startswith(fal.HOSTS) else None if at.startswith("http") and not at.startswith(API) else "openrouter"), int(m[1]) if m else 0


def blocked(text) -> dict | None:
    """What a stopped job's error asks of the person ({why, who said it (None: their own limit), title, fix, url}), or None when it is not one of those (a model that
    failed, a plan to fix). Reads the message, so a job that stopped before this existed is read the same way."""
    t = str(text or "")
    (who, code), own = said(t), re.search(r"^credit: (OpenRouter|fal) has|(OpenRouter|\bfal) could not be reached", t)
    if own:
        who = (own[1] or own[2]).lower()
    why = ("month" if re.search(r"^limit: .* over your limit of \$[\d.,]+ a month", t) else "universe" if re.search(r"^limit: .* over its limit of \$", t)
           else ("credit" if own[1] else "offline") if own else None if not who
           else "auth" if code == 401 else "credit" if code == 402 else "busy" if code == 429 else None if code != 403
           else ("limit" if re.search(r"limit exceeded|limit_source", t, re.I) else None) if who == "openrouter"
           else "auth" if "locked" not in t.lower() else "credit" if re.search(r"exhausted|top.?up", t, re.I) else "locked")  # fal says no to a prompt with a 422
    if not why:
        return None
    title, fix, url = FIXES.get(f"{who} {why}") or [x and x.replace("OpenRouter", NAME[who or "openrouter"]) for x in FIXES[why]]
    if why == "limit":
        used, reset = re.search(r"\$[\d.]+ of \$[\d.]+ used", t), re.search(r"resets (\d{4}-\d\d-\d\d)", t)
        fix = fix.format(used=f" ({used[0]})" if used else "", reset=f" (or wait: it resets on {reset[1]})" if reset else "")
        url = (re.findall(r"https://openrouter\.ai/[\w./-]*\w", t) or [url])[0]  # the key's own page, when OpenRouter names it
        title = title if re.search(r"key limit", t, re.I) else "A spending limit on OpenRouter was reached"
    return {"why": why, "who": who if why not in ("month", "universe") else None, "title": title, "fix": fix, "url": url}


def h(*parts) -> str:
    return hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:12]


def key(who="openrouter") -> str:
    k = config.key(who)
    if not k:
        raise SystemExit("No fal key: make one at https://fal.ai/dashboard/keys and give it to `ezv init --fal-key -`" if who == "fal" else
                         "No OpenRouter API key: run `ezv login` to sign in with OpenRouter in the browser (or `ezv init` to paste a key, or set OPENROUTER_API_KEY)")
    return k


def call(path, body=None, raw=False, timeout=600, files=None, tries=5, heads=None):
    """heads: a dict that takes the answer's headers."""
    url = path if path.startswith("http") else API + path
    data, ctype = (json.dumps(body).encode() if body is not None else None), "application/json"
    if files:  # multipart: body = form fields, files = {field: Path}
        b = "ezv" + h(time.time())
        data = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in body.items())
        for k, f in files.items():
            data += f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{f.name}"\r\n\r\n'.encode() + f.read_bytes() + b"\r\n"
        data, ctype = data + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"
    headers = {"Content-Type": ctype, "User-Agent": UA}
    who = "openrouter" if url.startswith(API) else "fal" if url.startswith(fal.HOSTS) else None  # a key only ever goes to the provider it belongs to
    if who == "fal":
        headers |= {"Authorization": f"Key {key('fal')}"} | fal.PRIVATE
    elif who and (config.key(who) or not re.match(r"/(videos/)?models\b", path)):  # its list of models and prices is public
        headers |= {"Authorization": f"Bearer {key()}", "HTTP-Referer": "https://github.com/robert-schmidt/ezv",  # and the app attribution (openrouter.ai/docs/app-attribution)
                    "X-OpenRouter-Title": "ezv", "X-OpenRouter-Categories": "video-gen"}
    req = urllib.request.Request(url, data=data, headers=headers)
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                out = r.read()
                if heads is not None:
                    heads.update({k.lower(): v for k, v in r.headers.items()})
                return out if raw else json.loads(out)
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:400]
            busy = e.code == 402 and "in_flight" in msg  # credit reserved by our own running jobs: wait for them
            if (e.code in (408, 429, 500, 502, 503, 504) or busy) and attempt < tries - 1:
                time.sleep(int(e.headers.get("Retry-After") or 0) or min(60, (20 if busy else 5) * 2 ** attempt))
                continue
            err = f"HTTP {e.code} {path.split('?')[0]}: {msg}"
            raise (Blocked if who and blocked(err) else RuntimeError)(err) from None
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt < tries - 1:
                time.sleep(min(60, 5 * 2 ** attempt))
                continue
            if who:
                raise Blocked(f"{NAME[who]} could not be reached: {getattr(e, 'reason', e)}") from None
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
    tmp.replace(f)


def data_url(f, mime) -> str:
    return f"data:{mime};base64," + base64.b64encode(Path(f).read_bytes()).decode()


def balance():
    """OpenRouter's (credits left $, key cap left $ or None). Both run out mid-render: check before a big job. fal's: fal.balance."""
    c, k = call("/credits", timeout=20, tries=2)["data"], call("/key", timeout=20, tries=2)["data"]
    return c["total_credits"] - c["total_usage"], (k["limit_remaining"] if k.get("limit") is not None else None)


# ---------- who makes it ----------
RESTING = {}  # provider → until when it is asked last: it just said it cannot


def routes(kind: str, mid: str, body=None) -> list:
    """The providers that make this with this model, in the order to ask them. kind: video | image | speech | text | words (a transcript)"""
    cfg, on = config.load(), config.providers()
    if not on and not any(map(config.key, config.KEYS)):  # nothing set up yet: the call itself says how
        return ["openrouter"]
    on = [who for who in on if who == "openrouter" or fal.has(kind, mid, body)]
    if len(on) > 1:
        usd = {who: round(price(kind, mid, who), 4) for who in on} if cfg["use_first"] == "cheapest" else {who: who != cfg["use_first"] for who in on}
        on.sort(key=lambda who: (RESTING.get(who, 0) > time.time(), usd[who]))  # at one price OpenRouter, which has every model
    return on if cfg["fallback"] else on[:1]


def price(kind, mid, who) -> float:
    """$ of one of these at a provider, to compare it with the other's: a second at 720p, a still, a character. Writing costs the same at both."""
    if kind == "video":
        return video_usd_s(model(kind, mid, who), "720p") or 0.12
    return still_usd(mid, who=who) if kind == "image" else tts_usd_char(mid, who) if kind == "speech" else 0


def first(kind, mid) -> str:
    return next(iter(routes(kind, mid)), "openrouter")


def through(kind: str, mid: str, make, body=None):
    """make(who) at the provider asked first; when that one cannot (no credit, a limit of its key, a key it refuses, too busy, down, offline), at
    the other, with the same model. Not for anything else: a prompt one of them refuses is not taken to the other, and the person's own
    limits hold at both. make only asks: once a provider has taken a job it is not given to the other."""
    on, was = routes(kind, mid, body), None
    if not on:
        raise RuntimeError(f"{mid} is not to be had: " + ("fal does not have it for this. Switch OpenRouter on (Settings in the app, or `ezv providers --openrouter on`), or pick another model"
                                                          if config.providers() else "both providers are switched off (Settings in the app, or `ezv providers`)"))
    for n, who in enumerate(on):
        try:
            return make(who)
        except (Blocked, RuntimeError) as e:
            b = blocked(str(e))
            if was and isinstance(e, (Blocked, BudgetError)):  # neither can: what stands in the way at the one to ask first
                raise type(was)(f"{was} ({NAME[who]} was asked too: {b['title'] if b else e})") from None
            if n == len(on) - 1 or not (b["why"] not in ("month", "universe") if b else said(str(e))[0] and said(str(e))[1] >= 500):
                raise
            was, RESTING[who] = e, time.time() + 600
            print(f"  {NAME[who]} cannot do this now ({b['title'] if b else str(e)[:80]}): {NAME[on[n + 1]]} does, with the same model", flush=True)


# ---------- model catalogues (cached for a day) ----------
def catalog(kind: str) -> list:
    """kind: video | image | speech | text. Models OpenRouter lists, minus the user's deny_models, and those fal lacks when only fal is on."""
    f = config.cache() / f"catalog_{kind}.json"
    if not f.exists() or time.time() - f.stat().st_mtime > 86400:
        try:
            data = call("/videos/models" if kind == "video" else f"/models?output_modalities={kind}", timeout=30, tries=2)["data"]
            save(f, json.dumps(data).encode())
        except (Exception, SystemExit):  # offline, or no key yet (SystemExit): the built-in choices stand in
            if not f.exists():
                return []
    alone = config.providers() == ["fal"]
    return [m for m in json.loads(f.read_text()) if not config.denied(m["id"]) and (not alone or fal.has(kind, m["id"]))]


def model(kind: str, mid: str, who=None) -> dict:
    """A model's entry in that list, with the prices of who makes it (the one asked first)."""
    m = next((m for m in catalog(kind) if m["id"] == mid), {})
    return m | fal.card(kind, mid) if (who or first(kind, mid)) == "fal" else m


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


def pictures_usd(m: dict, n: int) -> float:
    """$ for the n pictures a clip starts from or is drawn after: some models bill them beside the seconds."""
    p = [(re.fullmatch(r"(cents_)?(per_image_input|reference_input_images|reference_images)", k), v) for k, v in (m.get("pricing_skus") or {}).items()]
    return n * sum(float(v) / (100 if x[1] else 1) for x, v in p if x)


def clip_usd(mid: str, res: str, secs: float, who, pictures=0, guess=0.12) -> float:
    """$ of one clip at a provider."""
    m = model("video", mid, who)
    return secs * (video_usd_s(m, video_res(m, res)) or guess) + pictures_usd(m, pictures)


PRICES = threading.Lock()


def still_usd(mid, paid=None, who=None) -> float:
    """$ per still: what this model last charged here (remembered in the cache), else what fal says it costs (the makers'
    prices are the same at both, so an unknown one does not decide who is cheaper), else a guess. paid: remember it."""
    f, who = config.cache() / "still_usd.json", who or first("image", mid)
    k = mid if who == "openrouter" else f"{who} {mid}"
    with PRICES:
        seen = json.loads(f.read_text()) if f.exists() else {}
        if paid:
            save(f, json.dumps(seen | {k: paid}).encode())
    return paid or seen.get(k) or (fal.image_usd(mid) if fal.has("image", mid) else 0.05 if "gpt" in mid else 0.03)


def tts_usd_char(mid: str, who=None) -> float:
    return float((model("speech", mid, who).get("pricing") or {}).get("prompt") or 0.0001)


def usd(est, who) -> float:  # an estimate: $, or how to get it for a provider
    return est(who) if callable(est) else est


def picture(d: Path, body: dict, f: Path, cap, what: str):
    """One still (an OpenRouter /images request) → f, as the model made it."""
    mid = body["model"]

    def make(who):
        with paying(d, cap, still_usd(mid, who=who), what):
            if who == "fal":
                url, cost = fal.image(body)
                log_cost(d, what, still_usd(mid, cost, who), who)
                return save(f, fal.fetch(url))
            try:
                r = call("/images", body, tries=3)
            except RuntimeError as e:  # "resolution: not supported. Accepted: 2K, 4K": ask again at what it takes
                ok = re.search(r"resolution[^.]*not supported\. Accepted: ([\w ,]+)", str(e))
                if not ok:
                    raise
                r = call("/images", body | {"resolution": ok[1].split(",")[0].strip()}, tries=3)
            log_cost(d, what, still_usd(mid, (r.get("usage") or {}).get("cost"), who), who)
            save(f, base64.b64decode(r["data"][0]["b64_json"]))
    through("image", mid, make)


def speech(d: Path, body: dict, f: Path, est, cap, what: str):
    """Sound from text (a voice, a sound effect) → f. OpenRouter's answer is the sound alone: what it cost is kept there under the id in
    its headers, there a moment later."""
    def make(who):
        with paying(d, cap, usd(est, who), what):
            if who == "fal":
                url, cost = fal.speech(body)
                log_cost(d, what, usd(est, who) if cost is None else cost, who)
                return save(f, fal.fetch(url))
            heads, cost = {}, None
            save(f, call("/audio/speech", body | {"response_format": "mp3"}, raw=True, heads=heads))
            for wait in (0.5, 1, 2, 4) if heads.get("x-generation-id") else ():
                time.sleep(wait)
                try:
                    cost = call(f"/generation?id={heads['x-generation-id']}", timeout=20, tries=1)["data"]["total_cost"]
                    break
                except (RuntimeError, Blocked, KeyError, OSError):  # not written up yet; without it the estimate stands
                    pass
            log_cost(d, what, usd(est, who) if cost is None else cost, who)
    through("speech", body["model"], make)


def video_job(d: Path, body: dict, f: Path, est, cap=None):
    """One clip (an OpenRouter /videos request: i2v, t2v, lip-sync…) → mp4 at f. Budget-checked, cost logged. est: $, or how to get it for a provider
    A job a provider took is written down next to f until its video is saved: a run that stops meanwhile (stopped, offline, a
    limit reached) fetches that job when it carries on, instead of paying for the clip again."""
    pend, what = f.with_name(f.name + ".job"), f"{body['model']} {f.name}"

    def order(who):
        with paying(d, cap, usd(est, who), what, job=pend):
            save(pend, json.dumps(fal.submit(body) if who == "fal" else call("/videos", body)).encode())
    if not pend.exists():
        through("video", body["model"], order, body)
    job = json.loads(pend.read_text())
    who = job.get("by", "openrouter")
    with paying(d, cap, usd(est, who), what, job=pend):
        t0 = time.time()
        try:
            while job.get("status") not in ("completed", "failed", "cancelled", "expired"):
                if time.time() - t0 > 5400:  # HappyWan can take over half an hour
                    raise RuntimeError(f"{body['model']}: no result after 90 min (job {job.get('id')}); run it again to go on waiting for the same clip")
                time.sleep(10)
                job = fal.look(job) if who == "fal" else call(job.get("polling_url") or f"/videos/{job['id']}")
            if job["status"] != "completed":
                pend.unlink(missing_ok=True)
                raise RuntimeError(f"{body['model']} {job['status']}: {job.get('error')}")
            if who == "fal":
                url, cost = fal.collect(job)
                save(f, fal.fetch(url))
            else:
                cost = (job.get("usage") or {}).get("cost")
                save(f, call((job.get("unsigned_urls") or [f"{API}/videos/{job['id']}/content?index=0"])[0], raw=True))
        except RuntimeError as e:
            code = said(str(e))[1] if pend.exists() else 0
            if code in (404, 410) or (who == "fal" and code in (400, 422, 500) and "/status" not in str(e)):  # the job is gone, or what fal has for it is a failure: the next try asks for a new one
                pend.unlink(missing_ok=True)
            if who == "fal" and code in (404, 410):
                log_cost(d, f"{what} (lost)", usd(est, who), who)
                raise RuntimeError(f"{what}: fal no longer has this clip. It keeps one for an hour, and nobody fetched it in time, so it counts as paid for; "
                                   "the next run makes it again") from None
            raise
        log_cost(d, what, usd(est, who) if cost is None else cost, who)
        pend.unlink(missing_ok=True)


def chat(d: Path, model_id: str, messages: list, cap=None, est=0.05, web=False, json_mode=False, what="llm", max_tokens=None, effort=None) -> str:
    """effort: how much a model that thinks before answering may think (low, medium, high). Left to itself it can spend all of
    max_tokens thinking and answer nothing, which is paid for all the same."""
    body = {"model": model_id, "messages": messages} | ({"reasoning": {"effort": effort}} if effort else {})
    if web:  # the model searches in its own words, a few times at most ($0.007 each); a provider's own search cost $0.15 a video in pages read
        body["tools"] = [{"type": "openrouter:web_search", "parameters": {"engine": "exa", "max_results": 5, "max_uses": 5}}]
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if max_tokens:
        body["max_tokens"] = max_tokens
    def make(who):
        to, ask = fal.CHAT if who == "fal" else "/chat/completions", dict(body)
        with paying(d, cap, est, what):
            try:
                r = call(to, ask, timeout=900)
            except RuntimeError as e:  # the search tool is in beta at OpenRouter: if it is refused, their older one, which searches once with the prompt
                if not web or not re.search(r"HTTP 4\d\d", str(e)):
                    raise
                print(f"  ! {what}: OpenRouter's search tool was refused ({str(e)[:90]}): using its older search")
                del ask["tools"]
                r = call(to, ask | {"plugins": [{"id": "web", "engine": "exa", "max_results": 8}]}, timeout=900)
            cost = (r.get("usage") or {}).get("cost")
            log_cost(d, f"{what} {model_id}", est if cost is None else cost, who)
        return r
    r = through("text", model_id, make)
    msg = r["choices"][0]["message"]
    if r["choices"][0].get("finish_reason") == "length":  # a model that thinks before it answers can spend the whole allowance thinking
        print(f"  ! {what}: {model_id} ran out of tokens ({max_tokens}) before it finished its answer")
    return msg.get("content") or ""


from . import fal  # noqa: E402 (it calls back into this module, so it comes once this one is whole)
