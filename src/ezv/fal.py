"""fal.ai beside OpenRouter: the same models under fal's names. Requests come in OpenRouter's shape and leave in fal's, and models keep
OpenRouter's ids everywhere else in ezv: who made a file is not part of its name, so changing provider never makes anything again.

Pictures, voices and words are asked for and waited on (fal.run); clips go through fal's queue. fal is told to keep no copy of a request
and to delete what it made after an hour; the author's pictures travel inside the request, they are not uploaded first."""
import base64
import json
import re
import subprocess
import threading
import time

from . import api, config  # api imports this module at its end

RUN, QUEUE, PLATFORM = "https://fal.run/", "https://queue.fal.run/", "https://api.fal.ai/v1/"
HOSTS = (RUN, QUEUE, PLATFORM)  # where the fal key goes, and nowhere else
PRIVATE = {"X-Fal-Store-IO": "0", "X-Fal-Object-Lifecycle-Preference": '{"expiration_duration_seconds": 3600}'}
CHAT = RUN + "openrouter/router/openai/v1/chat/completions"  # OpenRouter's own models and format, on the fal account

# usd: list prices of 2026-12-22, $ a second by resolution, for when the account's own cannot be read (prices())
VIDEO = {
    "alibaba/happywan": {"to": "alibaba/happy-wan", "first": "start_image_url", "refs": "reference_image_urls", "sound": "audio", "usd": {"480p": 0.05, "720p": 0.1, "1080p": 0.2}},
    "alibaba/wan-3.0": {"to": "alibaba/wan-3.0", "first": "start_image_url", "refs": "reference_image_urls", "sound": "audio", "seed": True,
                        "ratios": ["16:9", "4:3", "1:1", "3:4", "9:16"], "usd": {"480p": 0.05, "720p": 0.1, "1080p": 0.2}},
    "x-ai/grok-imagine-video-1.5-lite": {"to": "xai/grok-imagine-video/v1.5/lite", "first": "image_url", "sound": "generate_audio", "picture": 0.01,
                                         "usd": {"480p": 0.02, "720p": 0.03, "1080p": 0.14}},
    "x-ai/grok-imagine-video-1.5": {"to": "xai/grok-imagine-video/v1.5", "first": "image_url", "refs": "reference_image_urls", "sound": "generate_audio", "picture": 0.01,
                                    "usd": {"480p": 0.08, "720p": 0.14, "1080p": 0.25}},
    "bytedance/seedance-2.5": {"to": "bytedance/seedance-2.5", "first": "image_url", "refs": "image_urls", "sound": "generate_audio", "text_secs": True, "words": False,  # not from words alone
                               "usd": {"480p": 0.21, "720p": 0.47, "1080p": 1.05}},
    "bytedance/seedance-2.5-flash": {"to": "bytedance/seedance-2.5/flash", "first": "image_url", "refs": "image_urls", "sound": "generate_audio", "text_secs": True,
                                     "usd": {"480p": 0.14, "720p": 0.31}},
    "heygen/heygen-avatar-6": {"to": "heygen/avatar-6", "usd": {"1080p": 0.1, "2k": 0.145}},  # a picture and a voice track in, as long as the track
    "heygen/heygen-avatar-6-turbo": {"to": "heygen/avatar-6/turbo", "usd": {"1080p": 0.05, "2k": 0.0875}},
}
IMAGE = {"meta/muse-image-2": ("meta/muse-image-2", "meta/muse-image-2/edit", 0.01),  # from words, from pictures too, $
         "openai/gpt-image-2.5-sunburst": ("openai/gpt-image-2.5/sunburst/text-to-image", "openai/gpt-image-2.5/sunburst/edit", 0.016)}
SPEECH = {"elevenlabs/eleven-v3": ("fal-ai/elevenlabs/tts/eleven-v3", 0.0001), "elevenlabs/eleven-v4": ("elevenlabs/tts/eleven-v4", 0.00008),  # $ a character
          "elevenlabs/eleven-turbo-v2.5": ("fal-ai/elevenlabs/tts/turbo-v2.5", 0.00005),
          "elevenlabs/eleven-flash-v2.5": ("fal-ai/elevenlabs/tts/turbo-v2.5", 0.00005),  # not on fal; Turbo is the same voice, a little slower (ElevenLabs: "functionally equivalent")
          "bytedance-seed/seed-audio-1-0": ("elevenlabs/sound-effects/v3", None)}  # sound effects: another model, and the one made for them
WORDS = "fal-ai/elevenlabs/speech-to-text/scribe-v2"
VOICE = {"bella": "hpp4J3VqNfWAUOO0d1Us", "harry": "SOYHLrjzK2X1ezoPC6cr"}  # fal knows the others by name
ANY = "https://storage.googleapis.com/falserverless/example_inputs/omnihuman.png"  # fal's own example picture, to ask a price with


def has(kind, mid, body=None) -> bool:
    """Whether fal makes this: a kind of thing with a model, and, given the request, this very one."""
    if kind == "video" and body and VIDEO.get(mid, {}).get("words") is False and not body.get("frame_images") and not body.get("input_references"):
        return False
    return kind in ("text", "words") or mid in {"video": VIDEO, "image": IMAGE, "speech": SPEECH}[kind]


# ---------- requests ----------
def urls(refs, kind="image") -> list:
    out = []
    for r in refs or []:
        if r["type"] == f"{kind}_url":
            out.append(r[f"{kind}_url"]["url"])
        elif kind == "audio" and r["type"] == "input_audio":
            out.append(f"data:audio/{r['input_audio']['format']};base64,{r['input_audio']['data']}")
    return out


def picture(body) -> tuple:
    """An /images request → (fal's model, its input). fal takes the size in pixels: a 2K picture is one of 2048 x 2048 in another shape."""
    words, edit, _ = IMAGE[body["model"]]
    refs = urls(body.get("input_references"))[:10]
    to = edit if refs else words
    if body.get("size"):
        w, h = (int(x) for x in body["size"].split("x"))
    else:
        a, b = (int(x) for x in body["aspect_ratio"].split(":"))
        side = 1024 if body.get("resolution", "1K") == "1K" else 2048
        w, h = (round(side * r ** 0.5 / 16) * 16 for r in (a / b, b / a))
    return to, {"prompt": body["prompt"], "image_size": {"width": w, "height": h}, "output_format": "png", "sync_mode": True} \
        | ({"quality": body.get("quality", "medium")} if "gpt" in to else {}) | ({"image_urls": refs} if refs else {})


def clip(body) -> tuple:
    """A /videos request → (fal's model, its input)."""
    v, first, refs, voice = VIDEO[body["model"]], urls(body.get("frame_images")), urls(body.get("input_references")), urls(body.get("input_references"), "audio")
    if "sound" not in v:
        return v["to"] + "/image-to-video", {"image_url": refs[0], "audio_url": voice[0], "resolution": body.get("resolution", "1080p").lower()}
    out = {"prompt": body["prompt"], "resolution": body["resolution"], "duration": str(body["duration"]) if v.get("text_secs") else int(body["duration"]),
           v["sound"]: bool(body.get("generate_audio"))}
    if first:
        return v["to"] + "/image-to-video", out | {v["first"]: first[0]} | ({"seed": body["seed"]} if v.get("seed") and "seed" in body else {})  # the picture sets the frame's shape
    out["aspect_ratio"] = body["aspect_ratio"]
    if not refs:
        return v["to"] + "/text-to-video", out
    if "refs" not in v:  # said the way OpenRouter says it: the words alone are tried next
        raise RuntimeError(f"HTTP 400 {v['to']}: input_references: this model takes no reference pictures")
    say = (lambda m: f"<IMAGE_{int(m[1]) - 1}>") if body["model"].startswith("x-ai/") else (lambda m: f"Image {m[1]}") if body["model"].startswith("alibaba/") else (lambda m: m[0])
    if body["model"].startswith("x-ai/"):  # up to 720p and 7 pictures when it draws after some
        out["resolution"], refs = {"1080p": "720p"}.get(out["resolution"], out["resolution"]), refs[:7]
    return v["to"] + "/reference-to-video", out | {"prompt": re.sub(r"@Image(\d+)", say, out["prompt"]), v["refs"]: refs}


def sound(body) -> tuple:
    to, usd = SPEECH[body["model"]]
    if usd is None:
        return to, {"text": body["input"][:450]}
    return to, {"text": body["input"], "voice": VOICE.get(body["voice"]) or (body["voice"].capitalize() if re.fullmatch(r"[a-z]{2,12}", body["voice"]) else body["voice"])}


# ---------- prices ----------
LOCK, MISSED = threading.Lock(), [0.0]  # MISSED: when the prices could last not be read
LOST = (RuntimeError, api.Blocked, KeyError, ValueError, TypeError, OSError)


def kept(name) -> dict:
    """What was read of the prices today."""
    f = config.cache() / name
    return json.loads(f.read_text()) if f.exists() and time.time() - f.stat().st_mtime < 86400 else {}


def prices() -> dict:
    """This account's own prices, from fal's free estimates, read once a day: {"sec": {model: {resolution: $ a second}}, "picture": {model: $ for
    the picture a clip starts from}, "image": {model: $}}. What fal does not say stays as listed above."""
    if "fal" not in config.providers():
        return {}
    with LOCK:
        if (got := kept("fal_prices.json")) or time.time() - MISSED[0] < 600:
            return got
        pic = [{"type": "image_url", "image_url": {"url": ANY}}]
        ask = {(mid, res, secs): clip({"model": mid, "prompt": "a", "resolution": res, "duration": secs, "frame_images": pic})
               for mid, v in VIDEO.items() if "sound" in v for res in v["usd"] for secs in (5, 10)}  # two lengths tell a second from what is paid once
        ask |= {(mid, None, None): picture({"model": mid, "prompt": "a", "size": "1152x2048", "input_references": pic}) for mid in IMAGE}
        keys, usd, out = list(ask), {}, {"sec": {}, "picture": {}, "image": {}}
        try:
            for n in range(0, len(keys), 20):
                r = api.call(PLATFORM + "models/pricing/estimate?expand=account_pricing", {"items": [{"endpoint_id": e, "input": i} for e, i in map(ask.get, keys[n:n + 20])]},
                             timeout=30, tries=2)
                usd |= {keys[n + x["index"]]: float(x["cost_total"]) for x in r["items"] if x["status"] == "complete" and x.get("cost_total") is not None}
        except LOST:
            MISSED[0] = time.time()
            return {}
        for (mid, res, secs), a in usd.items():
            if secs is None:
                out["image"][mid] = a
            elif secs == 5 and (b := usd.get((mid, res, 10))) is not None:
                out["sec"].setdefault(mid, {})[res] = round((b - a) / 5, 6)
                out["picture"][mid] = round(max(0.0, 2 * a - b), 6)
        api.save(config.cache() / "fal_prices.json", json.dumps(out).encode())
        return out


def unit(to) -> float | None:
    """$ for one unit of this model on this account, asked once a day. One model at a time: fal refuses a list that names one it does not know."""
    with LOCK:
        got = kept("fal_units.json")
        if to not in got:
            try:
                got[to] = float(api.call(f"{PLATFORM}models/pricing?endpoint_id={to}", timeout=20, tries=2)["prices"][0]["unit_price"])
            except (*LOST, IndexError):
                return None
            api.save(config.cache() / "fal_units.json", json.dumps(got).encode())
        return got[to]


def card(kind, mid) -> dict:
    """What differs from OpenRouter's entry in its list of models, in the same words: the price, and the frame shapes."""
    if kind == "video" and mid in VIDEO:
        v, p = VIDEO[mid], prices()
        skus = {f"duration_seconds_{r}": u for r, u in (v["usd"] | (p.get("sec") or {}).get(mid, {})).items()}
        if one := (p.get("picture") or {}).get(mid, v.get("picture")):
            skus["cents_per_image_input"] = one * 100
        return {"pricing_skus": skus} | ({"supported_aspect_ratios": v["ratios"]} if v.get("ratios") else {})
    return {"pricing": {"prompt": SPEECH[mid][1]}} if kind == "speech" and SPEECH.get(mid, (0, 0))[1] else {}


def image_usd(mid) -> float:
    return (prices().get("image") or {}).get(mid) or IMAGE[mid][2]


def bill(to, heads):
    """What a request cost: the units fal counted (a header of its answer) at this account's price of one. None: it did not say."""
    try:
        return float(heads["x-fal-billable-units"]) * unit(to)
    except (KeyError, ValueError, TypeError):
        return None


def balance() -> float | None:
    """$ left, or None when the key may not read it: fal's ordinary keys only run models."""
    try:
        return float(api.call(PLATFORM + "account/billing?expand=credits", timeout=20, tries=2)["credits"]["current_balance"])
    except api.Blocked as e:
        if "HTTP 403" in str(e) and api.blocked(str(e))["why"] == "auth":
            return None
        raise


# ---------- calls: → where what was made is (fetch), $ or None ----------
def fetch(url) -> bytes:
    return base64.b64decode(url.partition(",")[2]) if url.startswith("data:") else api.call(url, raw=True)


def image(body) -> tuple:
    to, ask = picture(body)
    r = api.call(RUN + to, ask, tries=3, heads=(heads := {}))
    return r["images"][0]["url"], bill(to, heads)


def speech(body) -> tuple:
    to, ask = sound(body)
    r = api.call(RUN + to, ask, heads=(heads := {}))
    return r["audio"]["url"], bill(to, heads)


def transcribe(f) -> tuple:
    """→ the words, $"""
    mp3 = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-vn", "-b:a", "128k", "-f", "mp3", "-"], capture_output=True, check=True).stdout  # a clip's sound alone
    r = api.call(RUN + WORDS, {"audio_url": "data:audio/mpeg;base64," + base64.b64encode(mp3).decode(), "tag_audio_events": False, "diarize": False}, heads=(heads := {}))
    return [{"word": w["text"], "start": w["start"], "end": w["end"]} for w in r["words"] if w.get("type", "word") == "word" and w.get("start") is not None], bill(WORDS, heads)


def submit(body) -> dict:
    to, ask = clip(body)
    r = api.call(QUEUE + to, ask)
    return {"by": "fal", "id": r["request_id"], "to": to, "status": "pending", "status_url": r["status_url"], "response_url": r["response_url"]}


def look(job) -> dict:
    r = api.call(job["status_url"])
    return job | {"status": "pending" if r["status"] != "COMPLETED" else "failed" if r.get("error") else "completed", "error": r.get("error")}


def collect(job) -> tuple:
    r = api.call(job["response_url"], heads=(heads := {}))
    return r["video"]["url"], bill(job["to"], heads)
