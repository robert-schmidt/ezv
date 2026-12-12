"""OpenRouter: every model ezv uses goes through it. Calls retry on rate limits and outages; every paid call is logged to
<video>/cost.log and checked against the video's budget (settings.max_cost) before it is made."""
import base64
import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config

API = "https://openrouter.ai/api/v1"
UA = "ezv/0.1 (+https://github.com/robert-schmidt/ezv)"


class BudgetError(RuntimeError):
    pass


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
            raise RuntimeError(f"HTTP {e.code} {path.split('?')[0]}: {msg}") from None
        except (urllib.error.URLError, TimeoutError):
            if attempt < tries - 1:
                time.sleep(min(60, 5 * 2 ** attempt))
                continue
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


def video_usd_s(m: dict, res: str) -> float | None:
    """$ per output second at res, from OpenRouter's published price SKUs (None when the model prices otherwise)."""
    p = m.get("pricing_skus") or {}
    if f"duration_seconds_{res}" in p:
        return float(p[f"duration_seconds_{res}"])
    if f"cents_per_video_output_second_{res}" in p:
        return float(p[f"cents_per_video_output_second_{res}"]) / 100
    if "video_tokens" in p:  # ponytail: Seedance-style token pricing, estimated as w*h*24fps/1024 tokens a second
        w, hh = {"480p": (854, 480), "720p": (1280, 720), "1080p": (1920, 1080)}.get(res, (1280, 720))
        return round(w * hh * 24 / 1024 * float(p["video_tokens"]), 4)
    secs = [float(v) for k, v in p.items() if k.startswith("duration_seconds")]
    return min(secs) if secs else None


def tts_usd_char(mid: str) -> float:
    return float((model("speech", mid).get("pricing") or {}).get("prompt") or 0.0001)


def video_job(d: Path, body: dict, f: Path, est: float, cap=None) -> dict:
    """One OpenRouter /videos job (i2v, t2v, lip-sync…) → mp4 at f. Budget-checked, cost logged. → usage"""
    guard(d, cap, est, f"{body['model']} {f.name}")
    job = call("/videos", body)
    t0 = time.time()
    while job.get("status") not in ("completed", "failed", "cancelled", "expired"):
        if time.time() - t0 > 1800:
            raise RuntimeError(f"{body['model']}: no result after 30 min (job {job.get('id')})")
        time.sleep(10)
        job = call(job.get("polling_url") or f"/videos/{job['id']}")
    if job["status"] != "completed":
        raise RuntimeError(f"{body['model']} {job['status']}: {job.get('error')}")
    u = job.get("usage") or {}
    log_cost(d, f"{body['model']} {f.name}", u.get("cost", est))
    save(f, call((job.get("unsigned_urls") or [f"{API}/videos/{job['id']}/content?index=0"])[0], raw=True))
    return u


def chat(d: Path | None, model_id: str, messages: list, cap=None, est=0.05, web=False, json_mode=False, what="llm", max_tokens=None, effort=None) -> str:
    """effort: how much a model that thinks before answering may think (low, medium, high). Left to itself it can spend all of
    max_tokens thinking and answer nothing, which is paid for all the same."""
    body = {"model": model_id, "messages": messages} | ({"reasoning": {"effort": effort}} if effort else {})
    if web:
        body["plugins"] = [{"id": "web", "max_results": 6}]
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if max_tokens:
        body["max_tokens"] = max_tokens
    if d is not None:
        guard(d, cap, est, what)
    r = call("/chat/completions", body, timeout=900)
    if d is not None:
        log_cost(d, f"{what} {model_id}", (r.get("usage") or {}).get("cost", est))
    msg = r["choices"][0]["message"]
    if r["choices"][0].get("finish_reason") == "length":  # a model that thinks before it answers can spend the whole allowance thinking
        print(f"  ! {what}: {model_id} ran out of tokens ({max_tokens}) before it finished its answer")
    return msg.get("content") or ""
