"""Offline checks of the two providers: a stand-in for both answers every request, and holds each fal request against fal's own published
schema (fal_schemas.json, 2026-12-22). No network, no spend."""
import base64
import email.message
import io
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from ezv import api, cli, config, dice, engine, fal, mcp_server, presets, setup, spend, writer

SCHEMAS = json.loads((Path(__file__).parent / "fal_schemas.json").read_text())
PNG = "data:image/png;base64," + base64.b64encode(b"png").decode()
PIC = [{"type": "image_url", "image_url": {"url": PNG}}]
WAV = [{"type": "audio_url", "audio_url": {"url": "data:audio/wav;base64,AAAA"}}]


def fits(s, v, at):
    """v against a JSON schema, as far as these go; a field fal does not know is a mistake too."""
    if "anyOf" in s:
        bad = []
        for one in s["anyOf"]:
            try:
                return fits(one, v, at)
            except AssertionError as e:
                bad.append(str(e))
        raise AssertionError(f"{at}: {bad}")
    kinds = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict, "null": type(None)}
    assert isinstance(v, kinds[s["type"]]) and not (isinstance(v, bool) and s["type"] in ("integer", "number")), f"{at}: {v!r} is no {s['type']}"
    assert v in s.get("enum", [v]), f"{at}: {v!r} not in {s['enum']}"
    if s["type"] == "object":
        assert not set(v) - set(s["properties"]) and not set(s.get("required", [])) - set(v), f"{at}: {sorted(v)}"
        for k in v:
            fits(s["properties"][k], v[k], f"{at}.{k}")
    elif s["type"] == "array":
        assert len(v) <= s.get("maxItems", 1e9), f"{at}: {len(v)} items"
        for x in v:
            fits(s["items"], x, at)
    elif s["type"] in ("integer", "number"):
        assert s.get("minimum", v) <= v <= s.get("maximum", v), f"{at}: {v}"
    elif s["type"] == "string":
        assert s.get("minLength", 0) <= len(v) <= s.get("maxLength", 1e9), f"{at}: {len(v)} characters"


class World:
    """OpenRouter and fal. down: {provider: (HTTP code, body)}; log: what was asked, with the key it came with."""
    def __init__(self):
        self.log, self.down, self.jobs, self.off, self.balance = [], {}, {}, 0.5, None  # off: fal's discount; balance: None, the key may not read it

    def open(self, req, timeout=None):
        url, body = req.full_url, json.loads(req.data) if req.data and req.headers.get("Content-type") == "application/json" else None
        who = "openrouter" if url.startswith(api.API) else "fal" if url.startswith(fal.HOSTS) else "other"
        self.log.append((who, url, body, req.get_header("Authorization")))
        assert req.get_header("Authorization") == {"openrouter": "Bearer sk-or-1", "fal": "Key id:secret", "other": None}[who], url
        paid = who in self.down and not re.search(r"models|billing|requests/|/credits|/key$", url)
        if paid:
            return self.fail(url, *self.down[who])
        out = (self.fal if who == "fal" else self.openrouter if who == "openrouter" else lambda *a: b"file")(url, body)
        if isinstance(out, int):
            return self.fail(url, out, '{"detail": "not found"}')
        data, heads = out if isinstance(out, tuple) else (out, {})
        r = io.BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
        r.headers = heads
        return r

    def fail(self, url, code, body):
        raise urllib.error.HTTPError(url, code, "x", email.message.Message(), io.BytesIO(body.encode()))

    def openrouter(self, url, body):
        if "/models" in url:
            return {"data": [{"id": "alibaba/happywan", "supported_durations": list(range(2, 46)), "pricing_skus": {"duration_seconds_480p": "0.05", "duration_seconds_720p": "0.1", "duration_seconds_1080p": "0.2"}},
                             {"id": "runway/gen-4.5", "supported_durations": [5], "pricing_skus": {"cents_per_second_output": "12"}}] if "videos" in url else []}
        if url.endswith("/images"):
            return {"data": [{"b64_json": base64.b64encode(b"from openrouter").decode()}], "usage": {"cost": 0.01}}
        if url.endswith("/chat/completions"):
            return {"choices": [{"message": {"content": "openrouter"}}], "usage": {"cost": 0.002}}
        if url.endswith("/credits"):
            return {"data": {"total_credits": 5, "total_usage": 4}}
        if url.endswith("/key"):
            return {"data": {}}
        if url.endswith("/videos"):
            return {"id": "o1", "status": "completed", "usage": {"cost": 0.4}}
        return b"mp4 of openrouter"

    def fal(self, url, body):
        path = url.split("//", 1)[1].split("/", 1)[1]
        if "billing" in path:
            return {"credits": {"current_balance": self.balance}} if self.balance is not None else self.fail(url, 403, '{"error":{"type":"authorization_error","message":"This API key is not permitted to perform this action."}}')
        if "pricing/estimate" in path:
            items = []
            for n, x in enumerate(body["items"]):
                fits(SCHEMAS[x["endpoint_id"]], x["input"], x["endpoint_id"])
                v = next((v for v in fal.VIDEO.values() if x["endpoint_id"].startswith(v["to"] + "/image")), None)
                usd = v and v["usd"][x["input"]["resolution"]] * int(x["input"]["duration"]) * (self.off if "happy" in v["to"] else 1) + v.get("picture", 0)
                items.append({"index": n, "status": "complete", "cost_total": str(usd)} if v else {"index": n, "status": "unavailable", "cost_total": None})
            return {"items": items}
        if "models/pricing" in path:
            return {"prices": [{"unit_price": 0.025 if "happy" in url else 0.01 if "muse" in url else 0.1}]}
        if "/requests/" in path:
            job = self.jobs.get(path.split("/requests/")[1].split("/")[0])
            if not job:
                return 404
            return {"status": "COMPLETED"} if path.endswith("/status") else ({"video": {"url": "https://v3.fal.media/f.mp4"}}, {"X-Fal-Billable-Units": "16"})
        if path.startswith("openrouter/router"):
            return {"choices": [{"message": {"content": "fal"}}], "usage": {"cost": 0.003}}
        fits(SCHEMAS[path], body, path)
        if url.startswith(fal.QUEUE):
            self.jobs[k := f"r{len(self.jobs)}"] = body
            return {"request_id": k, "status_url": f"{fal.QUEUE}x/requests/{k}/status", "response_url": f"{fal.QUEUE}x/requests/{k}"}
        if "speech-to-text" in path:
            return {"text": "a b", "words": [{"text": "a", "start": 0, "end": .2, "type": "word"}, {"text": " ", "start": .2, "end": .3, "type": "spacing"}, {"text": "b", "start": .3, "end": .5, "type": "word"}]}, {"X-Fal-Billable-Units": "0.5"}
        return ({"audio": {"url": "https://v3.fal.media/a.mp3"}} if "elevenlabs" in path else {"images": [{"url": PNG}]}), {"X-Fal-Billable-Units": "1.5" if "elevenlabs" in path else "1"}

    def asked(self, *who):  # what cost money
        return [(w, u.split("//", 1)[1].split("/", 1)[1]) for w, u, *_ in self.log if (not who or w in who) and w != "other" and not re.search(r"models|billing|requests/|generation|/credits|/key$", u)]


@pytest.fixture
def world(tmp_path, monkeypatch):
    for k, v in {"EZV_HOME": "home", "EZV_CACHE": "cache", "EZV_WORKDIR": "videos"}.items():
        monkeypatch.setenv(k, str(tmp_path / v))
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-1"), monkeypatch.setenv("FAL_KEY", "id:secret")
    monkeypatch.chdir(tmp_path)
    w = World()
    monkeypatch.setattr(urllib.request, "urlopen", w.open), monkeypatch.setattr(api.time, "sleep", lambda s: None)
    monkeypatch.setattr(api, "RESTING", {}), monkeypatch.setattr(fal, "MISSED", [0.0])
    return w


def use(**k):
    config.save(config.load() | {"providers": {"openrouter": k.pop("openrouter", True), "fal": k.pop("fal", True)}} | k)


def test_every_request_is_one_fal_takes(world):
    use()
    for mid, v in fal.VIDEO.items():
        for res in v["usd"]:
            if "sound" not in v:
                to, ask = fal.clip({"model": mid, "resolution": res, "prompt": "x", "input_references": PIC + WAV})
                fits(SCHEMAS[to], ask, to)
                continue
            base = {"model": mid, "resolution": res, "duration": 5, "aspect_ratio": "9:16", "prompt": "@Image1 waves at @Image2", "generate_audio": True, "seed": 7}
            for more in ({"frame_images": PIC}, {"input_references": PIC * 9}, {}):
                if not fal.has("video", mid, base | more):
                    assert mid == "bytedance/seedance-2.5" and not more
                elif more.get("input_references") and "refs" not in v:
                    with pytest.raises(RuntimeError, match="HTTP 400 .*input_references"):  # what the engine reads to try the words alone
                        fal.clip(base | more)
                else:
                    to, ask = fal.clip(base | more)
                    fits(SCHEMAS[to], ask, to)
                    assert ("aspect_ratio" in ask) == ("frame_images" not in more)  # else the picture sets the frame's shape
    assert "<IMAGE_0> waves at <IMAGE_1>" in fal.clip(base | {"model": "x-ai/grok-imagine-video-1.5", "input_references": PIC})[1]["prompt"]
    assert "Image 1 waves at Image 2" in fal.clip(base | {"model": engine.ACTOR, "input_references": PIC})[1]["prompt"]
    for mid in fal.IMAGE:
        for st in ({"image_res": "1K"}, {"image_res": "2K"}):
            for aspect in engine.IMAGE_ASPECTS:
                for refs in ([], PIC * 3):
                    to, ask = fal.picture({"model": mid, "prompt": "x"} | engine.image_size(mid, aspect, st) | ({"input_references": refs} if refs else {}))
                    fits(SCHEMAS[to], ask, to)
                    w, h = ask["image_size"].values()
                    a, b = map(int, aspect.split(":"))
                    assert w % 16 == h % 16 == 0 and 262144 <= w * h <= 4608000 and abs(w / h / (a / b) - 1) < 0.03
    for mid in fal.SPEECH:
        to, ask = fal.sound({"model": mid, "input": "hi " * 300, "voice": "bella"})
        fits(SCHEMAS[to], ask, to)
    assert [fal.sound({"model": "elevenlabs/eleven-v3", "input": "x", "voice": v})[1]["voice"] for v in ("george", "bella", "Xb7hH8MSUJpSbSDYk0k2")] == ["George", "hpp4J3VqNfWAUOO0d1Us", "Xb7hH8MSUJpSbSDYk0k2"]
    # every model a quality uses by itself is there, or has a stand-in there
    used = {m for p in presets.MODES.values() for m in (p["image_model"], p.get("tts_model", "elevenlabs/eleven-v3"))} | {presets.VIDEO_PREFS[m][0] for m in presets.MODES} | {presets.TALK_PREFS[m][0] for m in presets.MODES}
    assert all(any(fal.has(k, m) for k in ("image", "speech", "video")) for m in used | {engine.ACTOR, engine.SFX_MODEL, engine.IMAGE_FALLBACK})


def test_who_is_asked_first(world):
    video, still = ("video", "alibaba/happywan"), ("image", "meta/muse-image-2")
    assert config.providers() == ["openrouter"] and api.routes(*video) == ["openrouter"]  # a FAL_KEY in the environment is not used until fal is switched on
    use()
    assert api.routes(*video) == ["fal", "openrouter"] and api.routes(*still) == ["openrouter", "fal"] and api.routes("text", "x") == ["openrouter", "fal"]  # half price; the same price
    assert engine.clip_usd_s({"video_model": video[1], "video_res": "720p"}) == 0.05  # the account's own discount, and the lengths from OpenRouter's list
    assert api.model(*video)["supported_durations"][-1] == 45 and api.clip_usd(video[1], "720p", 10, "openrouter") == 1
    assert api.routes("image", engine.IMAGE_FALLBACK)[0] == "openrouter"  # its price there is not known yet: no reason to move
    n = len(world.log)
    api.routes(*video), api.model(*video)
    assert len(world.log) == n  # prices are read once a day
    assert api.routes("video", "runway/gen-4.5") == ["openrouter"]
    use(use_first="fal")
    assert api.routes(*still) == ["fal", "openrouter"] and api.first("text", "x") == "fal"
    use(use_first="openrouter", fallback=False)
    assert api.routes(*video) == ["openrouter"]
    use(openrouter=False)
    assert api.routes(*video) == ["fal"] and [m["id"] for m in api.catalog("video")] == ["alibaba/happywan"] and api.routes("video", "runway/gen-4.5") == []
    with pytest.raises(RuntimeError, match="Switch OpenRouter on"):
        api.through("video", "runway/gen-4.5", lambda who: 1 / 0)
    use(openrouter=False, fal=False)
    with pytest.raises(RuntimeError, match="both providers are switched off"):
        api.through("text", "x", lambda who: 1 / 0)


def test_the_other_provider_takes_over_only_when_the_first_cannot(world, capsys):
    d, ask = config.video_dir("v"), {"model": "meta/muse-image-2", "prompt": "x", "resolution": "1K", "aspect_ratio": "9:16"}
    use()
    api.picture(d, ask, d / "a.png", 1, "image a")
    assert (d / "a.png").read_bytes() == b"from openrouter" and spend.lines(d)[-1][1:] == ["image a", 0.01, "openrouter"]
    world.down["openrouter"] = (402, '{"error":{"message":"Insufficient credits"}}')
    api.picture(d, ask, d / "b.png", 1, "image b")
    assert (d / "b.png").read_bytes() == b"png" and spend.lines(d)[-1][1:] == ["image b", 0.01, "fal"]
    assert "OpenRouter cannot do this now (Your OpenRouter credit ran out): fal does, with the same model" in capsys.readouterr().out
    n = len(world.asked("openrouter"))
    assert api.chat(d, "m", [], 1) == "fal" and len(world.asked("openrouter")) == n  # not asked again for ten minutes
    api.RESTING.clear()
    world.down["fal"] = (403, '{"detail": "User is locked. Reason: Exhausted balance. Top up your balance at fal.ai/dashboard/billing."}')
    with pytest.raises(api.Blocked) as e:  # neither: what to fix is at the one asked first, and the other is named
        api.picture(d, ask, d / "c.png", 1, "image c")
    assert api.blocked(str(e.value))["title"] == "Your OpenRouter credit ran out" and "fal was asked too: Your fal credit ran out" in str(e.value)

    api.RESTING.clear()
    del world.down["fal"]
    world.down["openrouter"] = (400, '{"error":{"message":"flagged"}}')
    n = len(world.asked("fal"))
    with pytest.raises(RuntimeError, match="flagged"):  # a refused prompt is not taken to the other one
        api.picture(d, ask, d / "c.png", 1, "image c")
    world.down["openrouter"] = (402, "no credit")
    use(fallback=False)
    with pytest.raises(api.Blocked):
        api.picture(d, ask, d / "c.png", 1, "image c")
    use()
    del world.down["openrouter"]
    spend.set_limits(month=spend.summary()["spent"] + 0.001)
    with pytest.raises(api.Blocked, match="^limit: .* a month"):  # nor is the person's own limit got around
        api.picture(d, ask, d / "c.png", 1, "image c")
    assert len(world.asked("fal")) == n and not api.RESTING
    with spend.locked():
        assert spend.holds() == {}


def test_a_clip_fal_took_is_fetched_from_fal_and_billed_by_its_units(world, monkeypatch):
    d, f = config.video_dir("v"), config.video_dir("v") / "clips/c.mp4"
    body, est = {"model": "alibaba/happywan", "resolution": "720p", "duration": 4, "prompt": "x", "aspect_ratio": "9:16", "frame_images": PIC}, lambda who: {"fal": 0.2, "openrouter": 0.4}[who]
    use()
    with monkeypatch.context() as m, pytest.raises(api.Blocked):
        m.setattr(fal, "look", lambda job: (_ for _ in ()).throw(api.Blocked("fal could not be reached: offline")))
        api.video_job(d, body, f, est, 1)
    assert f.with_name("c.mp4.job").exists() and spend.spent(d) == 0 and spend.room(d, 1) == 0.8  # taken, not fetched: owed
    use(use_first="openrouter")  # changed since: the job is still fal's
    api.video_job(d, body, f, est, 1)
    assert f.read_bytes() == b"file" and spend.lines(d)[-1][1:] == ["alibaba/happywan c.mp4", 0.4, "fal"]  # 16 units at $0.025
    assert world.asked() == [("fal", "alibaba/happy-wan/image-to-video")] and not f.with_name("c.mp4.job").exists()
    # one nobody fetched within the hour: counted as paid, and made again next time
    f.with_name("c.mp4.job").write_text(json.dumps({"by": "fal", "id": "gone", "to": "x", "status": "pending", "status_url": fal.QUEUE + "x/requests/gone/status", "response_url": fal.QUEUE + "x/requests/gone"}))
    with pytest.raises(RuntimeError, match="counts as paid"):
        api.video_job(d, body, f, est, 1)
    assert spend.lines(d)[-1][1:] == ["alibaba/happywan c.mp4 (lost)", 0.2, "fal"] and not f.with_name("c.mp4.job").exists()


def test_voices_and_transcripts_from_fal(world, monkeypatch):
    d = config.video_dir("v")
    use(use_first="fal")
    api.speech(d, {"model": "elevenlabs/eleven-v3", "input": "hello", "voice": "harry"}, d / "a.mp3", lambda who: 9, 10, "tts a")
    assert (d / "a.mp3").read_bytes() == b"file" and spend.lines(d)[-1][1:] == ["tts a", 0.15, "fal"]
    engine.ff("-f", "lavfi", "-i", "anullsrc", "-t", "1", d / "s.wav")
    assert engine.transcribe(d, d / "s.wav", "s") == [{"word": "a", "start": 0, "end": .2}, {"word": "b", "start": .3, "end": .5}]
    assert spend.lines(d)[-1][3] == "fal"


def test_an_old_voice_speaks_until_it_is_refused(world, monkeypatch, capsys):
    ids = {k: i for k, (i, _) in dice.ELEVEN.items()}
    assert len(set(ids.values())) == len(ids) == 19 and all(re.fullmatch(r"[A-Za-z0-9]{20}", i) for i in ids.values())
    assert all(after in ids and old not in ids for old, (after, _) in dice.RETIRED.items()) and dice.about("george") and not dice.about("nobody")
    assert fal.sound({"model": "elevenlabs/eleven-v3", "input": "x", "voice": ids["eldrin"]})[1]["voice"] == ids["eldrin"]
    d, plan = writer.new("a", "explainer", "short", "low", {}, seed=1)
    asked, no = [], {}

    def speech(d_, body, f, est, cap, what):
        asked.append(body["voice"])
        if body["voice"] in no:
            raise RuntimeError(no[body["voice"]])
        f.parent.mkdir(parents=True, exist_ok=True)
        engine.ff("-f", "lavfi", "-i", "sine", "-t", "0.3", f)
    monkeypatch.setattr(api, "speech", speech), monkeypatch.setattr(engine, "transcribe", lambda *a: []), monkeypatch.setattr(engine, "GONE", set())

    def say(voice, text):
        asked.clear()
        plan["dice"]["cast"][0]["voice"] = voice
        engine.tts(d, plan, [{"say": text}])
        return list(asked)
    assert say("eldrin", "one") == [ids["eldrin"]] and say("george", "one") == ["george"] and say("george", "one") == []  # while it is there, it speaks
    no["george"] = "HTTP 503 https://openrouter.ai/api/v1/audio/speech: overloaded"
    with pytest.raises(RuntimeError, match="503"):  # not the voice's fault
        say("george", "two")
    no |= {"george": "HTTP 400 /audio/speech: refused", ids["eldrin"]: "HTTP 400 /audio/speech: refused"}
    with pytest.raises(RuntimeError, match="refused"):  # nor when any voice is refused
        say("george", "two")
    assert "took the voice" not in capsys.readouterr().out and not engine.GONE
    del no[ids["eldrin"]]
    assert say("george", "two") == ["george", ids["eldrin"]] and "took the voice george away: eldrin speaks instead" in capsys.readouterr().out
    assert say("george", "three") == [ids["eldrin"]]  # not asked for again


def test_what_fal_says_when_it_stops_a_job():
    at = "HTTP {} https://fal.run/meta/muse-image-2: {}"
    why = lambda code, msg="": (api.blocked(at.format(code, msg)) or {}).get("why")
    assert [why(401), why(403, "not permitted"), why(429), why(403, '{"detail":"User is locked. Reason: Exhausted balance. Top up"}'), why(403, "User is locked. Reason: TOP_UP."),
            why(403, "User is locked. Reason: Admin lock. Please contact support@fal.ai.")] == ["auth", "auth", "busy", "credit", "credit", "locked"]
    assert why(422, "content_policy_violation") is None and why(500) is None
    assert "fal.ai" in api.blocked(at.format(403, "User is locked. Reason: Exhausted balance"))["url"] and "OpenRouter" not in str(api.blocked(at.format(429, "")))
    assert api.blocked("fal could not be reached: x")["title"] == "fal could not be reached"
    assert api.blocked("HTTP 429 https://upload.wikimedia.org/x.jpg: slow down") is None  # somebody else's server


def test_a_key_does_not_follow_a_redirect(tmp_path):
    r = urllib.request.Request(api.API + "/videos/1/content", headers={"Authorization": "Bearer k", "User-Agent": "x"})
    go = lambda to: api.Redirect().redirect_request(r, None, 302, "", email.message.Message(), to)
    assert go("https://cdn.example.org/x.mp4").get_header("Authorization") is None and go("https://openrouter.ai/other").get_header("Authorization") == "Bearer k"


def test_the_credit_is_checked_before_a_video_starts(world, capsys):
    use()
    d, plan = writer.new("v", "explainer", "short", "medium", seed=1)
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "video", "secs": 9.5, "prompt": "a cat", "action": "it walks"}]}
    (d / "plan.json").write_text(json.dumps(plan))
    left = engine.estimate(plan, d)
    assert engine.payers(plan, left) == {"openrouter": pytest.approx(left["images"] + left["thumbs"]), "fal": pytest.approx(0.45)}  # 9 s, slowed a little
    assert engine.check(d, plan) and "fal balance not readable with this key · pays about $0.45 of this" in capsys.readouterr().out
    world.balance = 0.2
    assert engine.check(d, plan) and "fal has $0.20 left and would be asked for about $0.45: OpenRouter makes the rest" in capsys.readouterr().out  # OpenRouter has $1
    use(fallback=False)
    with pytest.raises(api.Blocked, match="^credit: fal has \\$0.20 left") as e:
        engine.run(d, plan, ["images"])
    assert api.blocked(str(e.value))["url"] == "https://fal.ai/dashboard/billing" and not world.asked()
    use(openrouter=False)
    plan["settings"]["video_model"] = "runway/gen-4.5"
    assert not engine.check(d, plan) and "runway/gen-4.5 is not to be had at fal" in capsys.readouterr().out


def test_switching_providers_on_and_off(world, monkeypatch, capsys):
    monkeypatch.delenv("FAL_KEY"), monkeypatch.setattr("sys.stdin", io.StringIO("id:secret\n"))
    cli.main(["init", "--fal-key", "-"])
    assert config.providers() == ["openrouter", "fal"] and oct(config.path().stat().st_mode)[-3:] == "600"
    monkeypatch.setattr("sys.stdin", io.StringIO("sk-or-v1-wrong-one\n"))
    with pytest.raises(SystemExit, match="not a fal key"):
        cli.main(["init", "--fal-key", "-"])
    cli.main(["providers", "--first", "fal", "--fallback", "off"])
    out = capsys.readouterr().out
    assert "ok, $1.00 credit" in out and "its credit is not shown" in out and "asked first: fal · when it cannot, the job stops" in out
    cli.main(["providers", "--fal", "off"])
    assert config.providers() == ["openrouter"] and "off (there is a key" in capsys.readouterr().out
    cli.main(["providers", "--fal", "on", "--openrouter", "off"])
    assert config.providers() == ["fal"]
    cli.main(["init", "--key", "sk-or-v1-a-new-one"])  # a new key is there to be used
    assert config.providers() == ["openrouter", "fal"]
    world.balance = 8.1
    now = setup.providers()
    assert (now["fal"]["left"], now["openrouter"]["left"], now["use_first"], now["fallback"]) == (8.1, 1, "fal", False)
    import asyncio
    r = asyncio.run(mcp_server.build().call_tool("ezv_doctor", {}))
    got = (r.content if hasattr(r, "content") else r[0] if isinstance(r, tuple) else r)[0].text
    assert json.loads(got)["providers"] == now and "secret" not in got + capsys.readouterr().out
