"""Offline checks: no network, no spend. `pytest` (or `python -m pytest`)."""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import threading
import time

import pytest

from ezv import api, config, dice, engine, presets, sources, spend, writer

CATALOG = api.catalog  # the real one: the fixture below stands in for it


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("EZV_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("EZV_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("EZV_WORKDIR", str(tmp_path / "videos"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(api, "catalog", lambda kind: [])  # offline: no model catalogue
    return tmp_path


def test_resolve_precedence():
    s = presets.resolve("low", "youtube", {"aspect": "1:1", "max_cost": 2.5})
    assert (s["aspect"], s["max_cost"], s["res"], s["chapters"]) == ("1:1", 2.5, 720, True)
    assert s["video_model"] == presets.VIDEO_PREFS["low"][0]
    config.save(config.load() | {"settings": {"fps": 24}})
    assert presets.resolve("high", "short")["fps"] == 24
    with pytest.raises(SystemExit):
        presets.resolve("ultra", "short")
    assert presets.size("9:16") == (1080, 1920) and presets.size("16:9") == (1920, 1080)
    assert presets.parse("research", "no") is False and presets.parse("moving", "0.3") == 0.3


def test_every_type_rolls_within_its_rules():
    for name in dice.names():
        t = dice.template(name)
        for fmt in presets.FORMATS:
            for i in range(10):
                s = presets.resolve("medium", fmt)
                d = dice.roll(name, s, seed=i)
                assert t["speakers"][0] <= d["speakers"] <= t["speakers"][1], name
                n = max(1, d["speakers"])  # a narrator's voice is kept ready when nobody speaks: words=voice can still ask for one
                assert len(d["cast"]) == n and len({c["voice"] for c in d["cast"]}) == n
                assert 3 <= d["scenes"] <= 90 and 0 <= d["moving"] <= 1
                assert d["hand"]["angle"] and d["hand"]["look"] and d["theme"]["display"]
    assert dice.roll("podcast", presets.resolve("low", "short"), seed=7) == dice.roll("podcast", presets.resolve("low", "short"), seed=7)


def test_user_template_extends_and_adds(home):
    d = home / "ezv-templates"
    d.mkdir()
    (d / "documentary.json").write_text(json.dumps({"angles": ["my angle"]}))
    (d / "unboxing.json").write_text(json.dumps({"extends": "ad", "about": "unboxing", "replace": ["looks"], "looks": ["top-down desk"]}))
    assert "my angle" in dice.template("documentary")["angles"]
    assert len(dice.template("documentary")["angles"]) > 1
    u = dice.template("unboxing")
    assert u["looks"] == ["top-down desk"] and u["structures"] == dice.template("ad")["structures"] and "unboxing" in dice.names()


def test_cuts_land_between_scenes():
    says = ["Honey never spoils.", "It is mostly sugar."]
    t, words = 0.0, []
    for w in "Honey never spoils . It is mostly sugar".split():
        if w == ".":
            t += 0.6
            continue
        words.append({"word": w, "start": t, "end": t + 0.3})
        t += 0.35
    cut, ratio = engine.cuts(says, words)
    assert ratio > 0.9 and len(cut) == 1 and words[2]["end"] <= cut[0] <= words[3]["start"]


def test_licences():
    for ok in ("CC BY 4.0", "Public domain", "CC0", "cc-by"):
        assert sources.usable(ok), ok
    for bad in ("CC BY-SA 4.0", "CC BY-NC 2.0", "CC BY-ND", "All rights reserved", ""):
        assert not sources.usable(bad), bad


def test_budget_guard(home):
    d = home / "v"
    api.log_cost(d, "x", 0.9)
    api.guard(d, 1.0, 0.1, "ok")
    with pytest.raises(api.BudgetError):
        api.guard(d, 1.0, 0.2, "too much")


def test_plan_checks(home, capsys):
    d, plan = writer.new("t", "explainer", "short", "low", seed=1)
    assert not engine.check(d, plan, online=False)
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "image", "say": "One two three four five.", "prompt": "a cat"},
                                                     {"show": "stat", "say": "Six.", "value": "6", "label": "six"},
                                                     {"show": "nope", "say": "x"}]}
    assert not engine.check(d, plan, online=False)
    assert "scene 2: show must be" in capsys.readouterr().out
    plan["scenes"].pop()
    assert engine.check(d, plan, online=False)
    plan["outro"] = {"show": "card", "text": "bye"}  # the writer once returned a scene here; the render crashed on it
    assert not engine.check(d, plan, online=False)
    plan["outro"] = "bye"
    assert engine.check(d, plan, online=False)
    assert engine.estimate(plan)["total"] > 0


def test_mcp_tools_and_unknown_settings():
    from ezv import mcp_server
    app = mcp_server.build()
    names = {t.name for t in asyncio.run(app.list_tools())}
    assert {"ezv_make", "ezv_status", "ezv_plan", "ezv_find", "ezv_check"} <= names
    with pytest.raises(Exception):
        mcp_server._shape("", "", "", {"api_key": "x"})


def test_key_never_leaves_openrouter(monkeypatch):
    seen = {}

    class R:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return b"{}"

    def fake(req, timeout):
        seen[req.full_url] = req.get_header("Authorization")
        return R()
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setattr(api.urllib.request, "urlopen", fake)
    api.call("/credits")
    api.call("https://example.com/file.mp4")
    assert seen[api.API + "/credits"] == "Bearer sk-test" and seen["https://example.com/file.mp4"] is None


def test_writer_chapters_are_replaced():
    d = "Toby keeps the light.\n\nChapters\n00:00 The fog\n00:17 The tower\n\nAI-generated."
    out = engine.WRITER_CHAPTERS.sub("", d).strip()
    assert "00:17" not in out and "Chapters" not in out and "Toby keeps the light." in out and "AI-generated." in out


def test_fewer_clip_seconds_are_bought(monkeypatch):
    low, hi = presets.resolve("low", "short"), presets.resolve("high", "short")
    assert (low["video_res"], low["stretch"], low["tts_model"]) == ("480p", 1.25, "elevenlabs/eleven-flash-v2.5") and hi["stretch"] == 1.1
    assert engine.stretch({"settings": low}) == 1.25 and engine.stretch({"settings": low}, {"sound": True}) == 1.0
    need = 5.57  # the first short made: 6 s were bought for a 5.3 s line
    assert min(x for x in range(1, 16) if x >= need) == 6 and min(x for x in range(1, 16) if x >= need / 1.25) == 5
    scene = {"show": "video", "say": " ".join(["word"] * 40), "prompt": "p", "action": "a"}
    plan = {"settings": low | {"video_model": "x", "talk_model": "y"}, "scenes": [scene]}
    skus = {"cents_per_video_output_second_480p": "2", "cents_per_image_input": "1"}  # Grok's list: a cent for the picture a clip starts from
    monkeypatch.setattr(api, "catalog", lambda kind: [{"id": "x", "supported_durations": list(range(1, 31)), "pricing_skus": skus}] if kind == "video" else [])
    slowed, whole = engine.estimate(plan)["clips"], engine.estimate(plan | {"settings": plan["settings"] | {"stretch": 1}})["clips"]
    assert (slowed, whole) == (0.31, 0.39)  # 15 s and 19 s, each with its picture: the lengths a run buys, not the exact need
    assert engine.still_usd("flux-x") == 0.03 and engine.still_usd("flux-x", 0.009) == 0.009 and engine.still_usd("flux-x") == 0.009  # learned


def test_shot_place_and_beats(home, capsys):
    d, plan = writer.new("p", "podcast", "short", "low", seed=1)
    plan |= {"title": "T", "style": "35mm film still", "characters": {"a": {"look": "woman, red scarf"}, "b": {"look": "man, grey beard"}},
             "places": {"studio": {"look": "small radio studio, two microphones, warm lamp"}},
             "beats": [{"point": "Honey never spoils"}, {"point": "It is too dry for microbes", "link": "because"}],
             "scenes": [{"show": "talk", "speaker": "a", "cast": ["a"], "place": "studio", "camera": "medium shot", "say": "Honey never spoils.", "prompt": "A at the mic", "beat": 0},
                        {"show": "talk", "speaker": "b", "cast": ["b"], "place": "studio", "shot": "close-up", "say": "Why not?", "prompt": "B at the mic", "beat": 0},
                        {"show": "talk", "speaker": "a", "cast": ["a"], "place": "studio", "shot": "close-up", "say": "It is too dry.", "prompt": "A leans in", "beat": 1},
                        {"show": "card", "text": "Too dry", "say": "Too dry for anything to live.", "camera": "push-in", "beat": 1}]}
    sc = engine.norm(plan)["scenes"]
    assert sc[0]["shot"] == "medium" and "camera" not in sc[0] and "camera" not in sc[3]  # a framing is not a move; a card has neither
    sc[0]["ref"] = 2
    assert engine.ref_of(plan, sc[2]) is None and engine.ref_of(plan, sc[0]) is None  # only the plan's own 'ref', and only to an earlier scene
    del sc[0]["ref"]
    sc[2]["ref"] = 0
    assert engine.ref_of(plan, sc[2]) is sc[0] and engine.img_path(d, plan, sc[2]) != engine.img_path(d, plan, sc[0])
    assert "empty-location reference" in engine.image_prompt(plan, sc[0]) and "earlier picture" in engine.image_prompt(plan, sc[2])
    assert engine.image_prompt(plan, sc[2]).startswith("Close-up, shallow depth of field: A leans in. The same person")  # the framing leads
    assert engine.check(d, plan, online=False)
    out = capsys.readouterr().out
    assert "no 'blocking'" in out and "no 'beats'" not in out
    plan["places"]["studio"]["blocking"] = "A frame-left facing right, B frame-right facing left"
    assert "frame-left" not in engine.image_prompt(plan, sc[0]) and "frame-left" in engine.image_prompt(plan, sc[0] | {"cast": ["a", "b"]})  # only when both are in it
    sc[1]["shot"] = "over-the-shoulder"
    assert any("scene 1: 'over-the-shoulder' shows two people" in w for w in engine.frame_lint(plan))
    sc[1]["shot"] = "close-up"
    plan["beats"].append({"point": "So it keeps for millennia", "link": "therefore"})
    sc[3]["beat"] = 5
    assert not engine.check(d, plan, online=False)
    out = capsys.readouterr().out
    assert "scene 3: needs 'beat'" in out and "beat 2 ('So it keeps" in out
    sc[3]["beat"], sc[1]["place"] = 2, "kitchen"
    assert not engine.check(d, plan, online=False) and "place 'kitchen' is not in plan.places" in capsys.readouterr().out
    sc[1]["place"] = "studio"
    assert engine.check(d, plan, online=False) and "no 'blocking'" not in capsys.readouterr().out


def test_frame_and_text_lints(home, capsys):
    d, plan = writer.new("l", "explainer", "short", "low", seed=1)
    plan |= {"title": "T", "style": "cutaway, labelled parts", "scenes": [
        {"show": "video", "say": "One.", "prompt": "a gill", "action": "blood flows in, then turns blue", "shot": "close-up"},
        {"show": "image", "say": "Two.", "prompt": "a gill", "shot": "close-up"}, {"show": "image", "say": "Three.", "prompt": "a gill", "shot": "close-up"},
        {"show": "stat", "say": "Four.", "value": "4", "label": "four", "source": "me"}]}
    assert engine.check(d, plan, online=False)
    out = capsys.readouterr().out
    for want in ("two actions in one clip ('then')", "style asks for words", "scenes 0-2: three in a row", "a number with no research", "no 'beats'"):
        assert want in out, want


def test_misheard_take_is_read_again_once(home, monkeypatch):
    w = lambda text: [{"word": x, "start": i, "end": i + 0.5} for i, x in enumerate(text.split())]
    assert engine.heard(["Ten bees made 2 jars."], w("10 bees made two jars")) == 1.0  # digits against words: the same sounds
    assert engine.heard(["Honey never spoils."], w("Money never boils")) < 0.85 and engine.heard(["Hi there."], []) == 0.0
    said = engine.respell(["And *Maren's* cat knocked it loose.", "Two point five times?"], w('And Merrin\'s cat knocked it loose. 2.5 times?"'))
    assert [x["word"] for x in said] == ["And", "Maren's", "cat", "knocked", "it", "loose.", "2.5", "times?"]  # the script's spelling; a number as heard
    d, plan = writer.new("v", "explainer", "short", "low", seed=1)
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "card", "text": "x", "say": "Honey never spoils."}]}
    readings = iter(["Money never boils", "Honey never spoils", "never called"])

    def tts(d, plan, take):  # stands in for the paid call: a take that isn't there is read (and what was heard in it written)
        mp3 = d / "audio" / f"{engine.take_id(plan, take)}.mp3"
        if not mp3.exists():
            api.save(mp3, b"x"), api.save(mp3.with_suffix(".json"), json.dumps(w(next(readings))).encode())
        return mp3, json.loads(mp3.with_suffix(".json").read_text())
    monkeypatch.setattr(engine, "tts", tts)
    monkeypatch.setattr(engine, "ff", lambda *a: api.save(a[-1], b"wav"))
    engine.voice(d, plan)
    tid = engine.take_id(plan, [plan["scenes"][0]])
    assert json.loads((d / "audio" / f"{tid}.json").read_text())[0]["word"] == "Honey" and (d / "audio" / f"{tid}.retake").exists()
    engine.voice(d, plan)  # the take is cut: nothing is read a third time
    assert next(readings) == "never called"


def test_a_bad_still_is_drawn_again_before_its_clip(home, monkeypatch):
    d, plan = writer.new("g", "explainer", "short", "low", seed=1)
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "video", "say": "One.", "prompt": "a jar", "action": "honey drips"},
                                                     {"show": "image", "say": "Two.", "prompt": "a comb"}]}
    img = engine.img_path(d, plan, plan["scenes"][0])
    api.save(img, b"first")
    looks, draws = [], []
    monkeypatch.setattr(engine.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": b"jpg"})())
    monkeypatch.setattr(api, "chat", lambda *a, **k: looks.append(1) or '{"problems": ["six fingers"]}')
    monkeypatch.setattr(engine, "draw", lambda d, plan, s, fix="": draws.append((s, fix)) or api.save(engine.img_path(d, plan, s), b"second"))
    monkeypatch.setattr(engine, "strip", lambda d, plan: None)
    engine.gate(d, plan, plan["scenes"])  # the image scene costs nothing to show: only the one that becomes a clip is looked at
    engine.gate(d, plan, plan["scenes"])
    assert (len(looks), len(draws), img.read_bytes()) == (1, 1, b"second") and json.loads(img.with_suffix(".qa.json").read_text()) == ["six fingers"]


def test_old_stills_are_kept_and_thumbnails_can_be_free(home, capsys):
    d, plan = writer.new("o", "explainer", "short", "low", seed=1)
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "image", "say": "One two.", "prompt": "a jar", "camera": "close-up"}]}
    old = engine.img_path(d, plan, plan["scenes"][0])  # as it was keyed before 'shot' existed
    engine.norm(plan)
    assert engine.img_path(d, plan, plan["scenes"][0]) != old
    api.save(old, b"paid for")
    assert engine.img_path(d, plan, plan["scenes"][0]) == old  # a still already made stays in use, and the clip made from it
    plan["thumbnails"] = [{"scene": 0, "text": "A jar"}, "a prompt for a generated one"]
    assert engine.check(d, plan, online=False) and engine.estimate(plan | {"settings": plan["settings"] | {"thumbs": 2}})["thumbs"] == 0.01
    plan["thumbnails"] = [{"scene": 4}]
    assert not engine.check(d, plan, online=False) and "thumbnail 1" in capsys.readouterr().out


def test_writer_outline_patch_and_editor(home, monkeypatch):
    d, plan = writer.new("w", "explainer", "short", "low", {"edit": True}, idea="honey", seed=1)
    full = {"logic": {"question": "q", "answer": "a"}, "beats": [{"point": "p0"}, {"point": "p1", "link": "because"}], "title": "T", "style": "s",
            "scenes": [{"show": "image", "say": "One two three.", "prompt": "a jar", "camera": "close-up", "beat": 0},
                       {"show": "image", "say": "Four five six.", "prompt": "a comb", "beat": 7}]}
    answers = [full, {"scenes": {"1": dict(full["scenes"][1], beat=1)}},  # the repair: only the scene that failed the check
               {"problems": ["scene 0: says nothing new"], "scenes": {"0": dict(full["scenes"][0], say="Honey never spoils.")}}]  # the editor
    asked = []
    monkeypatch.setattr(api, "chat", lambda d, model, messages, *a, **k: asked.append(messages[-1]["content"]) or json.dumps(answers[len(asked) - 1]))
    assert writer.write(d, plan, "honey")
    saved = json.loads((d / "plan.json").read_text())
    assert saved["scenes"][1]["beat"] == 1 and saved["scenes"][0]["say"] == "Honey never spoils." and saved["scenes"][0]["shot"] == "close-up"
    assert "logic, beats, title" in asked[0] and "RESEARCH: none" in asked[0] and "Return ONLY what changes" in asked[1] and "THE CHECKER" in asked[2]
    assert saved["review"] == ["scene 0: says nothing new"] and "## Argument" in (d / "script.md").read_text()
    answers[:] = [full | {"scenes": [dict(full["scenes"][0]), dict(full["scenes"][1], beat=1)]}, {"problems": ["x"], "scenes": {"0": {"show": "nope"}}}]
    asked.clear()
    assert writer.write(d, plan, "honey")  # an editor's fix that breaks the check is dropped: the writer's plan stands
    assert json.loads((d / "plan.json").read_text())["scenes"][0]["show"] == "image"


def test_an_answer_cut_off_mid_thought_is_asked_again_at_low_effort(home, monkeypatch):
    d, plan = writer.new("e", "explainer", "short", "high", seed=1)
    calls = []
    monkeypatch.setattr(api, "chat", lambda d, model, messages, *a, **k: calls.append((k["effort"], k["max_tokens"], len(messages))) or ("" if len(calls) == 1 else '{"a": 1}'))
    assert writer.ask(d, plan, [{"role": "user", "content": "q"}]) == {"a": 1} and calls == [("high", 32000, 1), ("low", 16000, 1)]


def test_a_job_can_be_stopped_and_the_key_comes_in_on_stdin(home, monkeypatch, capsys):
    import io, subprocess, sys
    from ezv import mcp_server, setup
    d = config.video_dir("v")
    d.mkdir(parents=True)
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
    mcp_server.JOBS[p.pid] = p
    (d / "job.json").write_text(json.dumps({"pid": p.pid}))
    assert mcp_server.status("v")["running"]
    st = mcp_server.stop("v")
    assert not st["running"] and st["error"] == "stopped" and p.poll() is not None
    assert mcp_server.stop("v")["error"] == "stopped"  # a second stop is not an error

    engine.status(d, stage="check", error=None)  # a job that died without recording why: the log's last line is the error
    (d / "log.txt").write_text("=== ezv run v\nNo OpenRouter API key: run `ezv init`\n\n")
    assert mcp_server.status("v")["error"].startswith("No OpenRouter API key")
    engine.status(d, stage="done")
    (d / "plan.json").write_text(json.dumps({"idea": "x", "settings": {}}))  # the writer got as far as the settings
    assert mcp_server.status("v")["error"].startswith("No OpenRouter API key")
    (d / "plan.json").write_text(json.dumps({"idea": "x", "settings": {}, "scenes": [{"show": "card", "text": "x"}]}))
    assert mcp_server.status("v")["error"] is None

    monkeypatch.setattr(sys, "stdin", io.StringIO("sk-test-123\n"))
    setup.init(key="-", interactive=False)
    assert config.load()["openrouter_api_key"] == "sk-test-123"
    assert "sk-test" not in capsys.readouterr().out


def test_no_key_and_no_catalogue_is_not_the_end(home, monkeypatch):
    from ezv import mcp_server

    def no_key(*a, **k):
        raise SystemExit("No OpenRouter API key")
    monkeypatch.setattr(api, "call", no_key)
    assert CATALOG("video") == []  # first run, nothing cached, no key: the built-in choices stand in
    app = mcp_server.build()
    assert asyncio.run(app.call_tool("ezv_list", {})) is not None
    monkeypatch.setattr(presets, "resolve", no_key)
    with pytest.raises(Exception, match="No OpenRouter API key"):  # a tool's error, not the server's exit
        asyncio.run(app.call_tool("ezv_roll", {}))


def test_the_key_and_the_attribution_go_to_openrouter_only(home, monkeypatch):
    seen = []

    class Reply:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b"{}"

    def urlopen(req, timeout=None):
        seen.append({k.lower(): v for k, v in req.header_items()})
        return Reply()
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-test")
    monkeypatch.setattr(api.urllib.request, "urlopen", urlopen)
    api.call("/key")
    api.call("https://example.org/file.json")
    ours, theirs = seen
    assert ours["authorization"] == "Bearer sk-or-v1-test" and ours["x-openrouter-title"] == "ezv" and ours["x-openrouter-categories"] == "video-gen"
    assert ours["http-referer"].endswith("/ezv")
    assert not {"authorization", "http-referer", "x-openrouter-title"} & set(theirs)


def test_an_edit_is_priced_and_the_rest_is_not(home, capsys):
    d, plan = writer.new("e", "explainer", "short", "low", seed=1)
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "image", "say": "One two three.", "prompt": "a jar", "chapter": "A"},
                                                     {"show": "image", "say": "Four five six.", "prompt": "a comb", "chapter": "B"}]}
    whole = engine.estimate(plan)
    assert engine.estimate(plan, d) == whole and [s["todo"] for s in engine.scenes(d, plan)] == [["voice", "picture"]] * 2
    for s in plan["scenes"]:  # the video is made: every still and voice take is in the cache
        api.save(engine.img_path(d, plan, s), b"jpg"), api.save(engine.audio_path(d, plan, s), b"wav")
    for t in engine.takes(plan):
        api.save(d / "audio" / f"{engine.take_id(plan, t)}.mp3", b"mp3")
    assert engine.estimate(plan, d)["total"] == 0 and engine.estimate(plan) == whole
    made = engine.scenes(d, plan)
    assert made[0]["still"].startswith("img/") and not made[0]["todo"] and not made[1]["todo"]
    plan["scenes"][1]["say"] = "Four five seven."  # one line changes: its take is read again, its picture stays
    left = engine.estimate(plan, d)
    assert 0 < left["voice"] == left["total"] < whole["voice"] and [s["todo"] for s in engine.scenes(d, plan)] == [[], ["voice"]]
    plan["scenes"][0]["prompt"] = "a bigger jar"
    assert engine.estimate(plan, d)["images"] == engine.still_usd(plan["settings"]["image_model"]) and engine.scenes(d, plan)[0]["todo"] == ["picture"]
    api.log_cost(d, "made", plan["settings"]["max_cost"] - 0.01)  # the budget counts what was spent: an edit that no longer fits is refused before it starts
    assert not engine.check(d, plan, online=False)
    out = capsys.readouterr().out
    assert "left to pay $" in out and "on top of $" in out


def test_the_narrator_in_the_plan_is_who_speaks(home, monkeypatch, capsys):
    d, plan = writer.new("n", "explainer", "short", "low", idea="honey", seed=1)
    who, rolled = lambda p: engine.voice_of(p, {})[1], plan["dice"]["cast"][0]["voice"]
    other = next(v for v in dice.VOICES if v not in (rolled, "wyatt"))
    assert who(plan) == rolled  # nobody named yet

    def written(narrator):
        plan["narrator"] = narrator
        writer.narrate(plan)
        return who(plan)
    assert [written(x) for x in ({"voice": other, "delivery": "calm"}, {"voice": "a calm woman"}, "eldrin", {"voice": "george"}, None)] == [other, rolled, rolled, rolled, rolled]
    plan["settings"]["voice"] = "wyatt"  # the author's own choice stands, whatever the writer makes of it
    assert written({"voice": other}) == "wyatt"
    plan["settings"]["voice"] = None

    # a plan from before 0.10.1, all of it voiced: the rolled narrator spoke, whatever the plan said
    plan |= {"title": "T", "style": "s", "narrator": {"voice": other, "delivery": "warm"}, "scenes": [{"show": "image", "say": "One two three.", "prompt": "a jar"}]}
    del plan["dice"]["narrator"]
    plan["dice"]["cast"][0]["voice"] = "george"
    writer.keep(d, plan, undo=False)
    paid = engine.audio_path(d, plan, plan["scenes"][0])
    api.save(paid, b"wav"), api.save(engine.img_path(d, plan, plan["scenes"][0]), b"jpg")
    assert who(plan) == "george" and engine.check(d, plan, online=False) and f"narrator is '{other}' and 'george' is who speaks" in capsys.readouterr().out
    asked, answers = [], []
    monkeypatch.setattr(api, "chat", lambda d, model, messages, *a, **k: asked.append(messages[-1]["content"]) or json.dumps(answers.pop(0)))

    def revised(words, **body):
        answers.append({"changes": ["x"]} | body)
        writer.revise(d, engine.load(d), words)
        p = engine.load(d)
        return who(p), engine.audio_path(d, p, p["scenes"][0]).exists()
    assert revised("a new title", set={"title": "U"}) == ("george", True)  # another change leaves the voice, and what was paid for it
    assert revised("warmer", set={"narrator": {"voice": "george", "delivery": "warmer"}}) == ("george", True)  # the engine is not told the delivery
    assert "eldrin (male, British" in asked[0] and '"narrator": {"voice": "george"' in asked[0].replace(", \"delivery\": \"warm\"", "")
    assert revised("a calmer voice", set={"narrator": {"voice": "wyatt"}}) == ("wyatt", False)
    p = engine.load(d)
    assert 0 < engine.estimate(p, d)["voice"] == engine.estimate(p, d)["total"]  # the voice is the whole price of it
    writer.undo(d)
    assert who(engine.load(d)) == "george"
    p = engine.load(d) | {"narrator": {"voice": other}}  # an AI tool hands in the plan with another narrator (ezv_plan)
    writer.heard(engine.load(d), p)
    assert who(p) == other

    p["characters"], p["scenes"] = {"ana": {"look": "red coat", "voice": "nobody"}}, p["scenes"] + [{"show": "image", "say": "Hello.", "speaker": "ana", "prompt": "a hat"}]
    capsys.readouterr()
    assert not engine.check(d, p, online=False) and "there is no voice 'nobody'" in capsys.readouterr().out
    p["characters"]["ana"]["voice"] = "Xb7hH8MSUJpSbSDYk0k2"  # any other voice of ElevenLabs, by its id
    assert engine.check(d, p, online=False)


def test_a_change_asked_for_in_words_touches_only_what_it_names(home, monkeypatch, capsys):
    from ezv import cli, mcp_server
    d, plan = writer.new("r", "explainer", "short", "low", idea="honey", seed=1)
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "image", "say": "One two three.", "prompt": "a jar", "chapter": "A"},
                                                     {"show": "image", "say": "Four five six.", "prompt": "a comb", "chapter": "B"}]}
    writer.keep(d, plan, undo=False)
    for s in plan["scenes"]:
        api.save(engine.img_path(d, plan, s), b"jpg")
    api.log_cost(d, "script some/model", 0.004)
    assert writer.revise_usd(d) == 0.004 and not (d / "plan.prev.json").exists()
    answers = [{"changes": ["scene 1: the comb is now golden"], "scenes": {"1": dict(plan["scenes"][1], prompt="a golden comb")}}]
    asked = []
    monkeypatch.setattr(api, "chat", lambda d, model, messages, cap, est, **k: asked.append((messages[-1]["content"], est)) or json.dumps(answers.pop(0)))
    cli.main(["revise", "r", "make", "the", "comb", "golden"])
    saved = engine.load(d)
    assert asked[0][1] == 0.004 and "THE CHANGE ASKED FOR:\nmake the comb golden" in asked[0][0]  # guarded by what writing cost here, not a guess
    assert saved["scenes"][0] == plan["scenes"][0] and saved["scenes"][1]["prompt"] == "a golden comb"
    assert saved["revision"] == {"asked": "make the comb golden", "changes": ["scene 1: the comb is now golden"], "scenes": [1]}
    assert "a golden comb" in (d / "script.md").read_text() and "revise ✓ 1 scene changed (1)" in capsys.readouterr().out
    assert [s["todo"] for s in engine.scenes(d, saved)] == [["voice"], ["voice", "picture"]]  # the first still is kept, the second is drawn again

    cli.main(["undo", "r"])  # one step back, and again to bring the change back
    assert engine.load(d)["scenes"][1]["prompt"] == "a comb" and "revision" not in engine.load(d) and "a golden comb" not in (d / "script.md").read_text()
    writer.undo(d)
    assert engine.load(d)["scenes"][1]["prompt"] == "a golden comb"

    answers[:] = [{"changes": ["x"], "scenes": {"0": {"show": "nope"}}}, {"scenes": {"0": {"show": "still nope"}}}]  # a change that breaks the plan
    with pytest.raises(SystemExit, match="dropped"):
        writer.revise(d, engine.load(d), "break it")
    assert engine.load(d)["scenes"][0]["show"] == "image" and len(asked) == 3
    answers[:] = [{"changes": []}]
    assert writer.revise(d, engine.load(d), "do nothing") == [] and "nothing changed" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        writer.revise(d, engine.load(d), "  ")

    # the finished video knows when its plan has moved on; a revise that failed is the job's error
    (d / "out").mkdir()
    (d / "out" / "video.mp4").write_bytes(b"mp4")
    (d / "out" / "metadata.json").write_text(json.dumps({"plan": engine.plan_key(d)}))
    assert not engine.stale(d)
    writer.undo(d)
    assert engine.stale(d)
    key, cap = engine.plan_key(d), json.loads((d / "plan.json").read_text())
    cap["settings"]["max_cost"] = 9
    (d / "plan.json").write_text(json.dumps(cap))
    assert engine.plan_key(d) == key  # a new spending limit is not a new video
    engine.status(d, stage="done", error=None)
    (d / "job.json").write_text(json.dumps({"pid": 1, "args": ["revise", "r", "x"]}))
    monkeypatch.setattr(mcp_server, "_alive", lambda pid: False)
    (d / "log.txt").write_text("=== ezv revise r x\n  - scene 1\nrevise ✓ 1 scene changed (1)\n")
    st = mcp_server.status("r")
    assert st["job"] == "revise" and st["error"] is None and mcp_server.status("r", 1)["error"] is None  # the list reads fewer lines
    (d / "log.txt").write_text("=== ezv revise r x\nrevise ✓ 1 scene changed\n=== ezv revise r y\nthe change broke the plan's check and was dropped: scene 0\n")
    assert mcp_server.status("r")["error"].startswith("the change broke")
    names = {t.name for t in asyncio.run(mcp_server.build().list_tools())}
    assert {"ezv_revise", "ezv_undo"} <= names


def test_a_picture_can_be_made_again_and_a_script_has_a_price_before_it_is_written(home, monkeypatch):
    d, plan = writer.new("p", "explainer", "short", "low", seed=1)
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "image", "say": "One two.", "prompt": "a jar"}, {"show": "t2v", "say": "Three.", "prompt": "a bee"}]}
    still, clip = engine.img_path(d, plan, plan["scenes"][0]), engine.clip_path(d, plan, plan["scenes"][1])
    plan["scenes"][0]["redo"] = plan["scenes"][1]["redo"] = 1
    assert engine.img_path(d, plan, plan["scenes"][0]) != still and engine.clip_path(d, plan, plan["scenes"][1]) != clip
    del plan["scenes"][0]["redo"]
    assert engine.img_path(d, plan, plan["scenes"][0]) == still and engine.check(d, plan, online=False)  # no 'redo', the same picture as ever
    st = plan["settings"]
    monkeypatch.setattr(api, "catalog", lambda kind: [{"id": st["llm"], "pricing": {"prompt": "0.0000001", "completion": "0.0000004"}}])
    cheap = writer.script_usd(st | {"edit": False, "research": False})
    assert 0.002 < cheap < 0.01 and writer.script_usd(st | {"edit": True, "research": True}) > 2 * cheap


def test_what_to_paste_where_when_posting(home, monkeypatch):
    d, plan = writer.new("po", "explainer", "short", "low", seed=1)
    plan |= {"title": "T" * 120, "description": "What it is about.\n\nMore.", "tags": ["octopus hearts", "#sea", "sea", "!!"], "style": "s",
             "scenes": [{"show": "card", "say": "One.", "text": "one"}]}
    with pytest.raises(SystemExit, match="no finished video"):
        engine.post(d, plan)
    api.save(d / "out" / "video.mp4", b"mp4"), api.save(d / "out" / "description.txt", b"What it is about.\n\nMade with AI.\n")
    monkeypatch.setattr(engine, "probe", lambda f: 40.0)
    p = engine.post(d, plan)
    yt, tt, ig = p["places"]
    assert yt["name"] == "YouTube Shorts" and dict(yt["fields"])["Title"] == "T" * 100 and "Made with AI." in dict(yt["fields"])["Description"]
    assert dict(yt["fields"])["Tags"] == "octopus hearts, sea, sea, !!" and dict(yt["fields"])["Description"].endswith("#octopushearts #sea")
    assert dict(tt["fields"])["Caption"] == "T" * 120 + "\n\nWhat it is about.\n\n#octopushearts #sea" and len(dict(ig["fields"])["Caption"]) <= 2200
    assert all(x["upload"].startswith("https://") and x["ai"] for x in p["places"]) and p["video"].endswith("out/video.mp4")


def test_signing_in_with_openrouter_stores_a_key_nobody_saw(home, monkeypatch, capsys):
    import base64, hashlib, http.client, io, threading, time, urllib.parse
    from ezv import setup
    sent = []

    def exchange(req, timeout=None):  # OpenRouter's side of the last step
        sent.append(req)
        return io.BytesIO(json.dumps({"key": "sk-or-v1-made-by-openrouter"}).encode())
    monkeypatch.setattr(api.urllib.request, "urlopen", exchange)
    t = threading.Thread(target=setup.login, kwargs={"browser": False, "wait": 20})
    t.start()
    said = ""
    while "sign in at: " not in said:
        time.sleep(0.05)
        said += capsys.readouterr().out
    url = urllib.parse.urlsplit(said.split("sign in at: ")[1].split()[0])
    q = dict(urllib.parse.parse_qsl(url.query))
    back = urllib.parse.urlsplit(q["callback_url"])
    assert url.netloc == "openrouter.ai" and url.path == "/auth" and q["code_challenge_method"] == "S256" and back.hostname == "localhost"

    def get(path):
        c = http.client.HTTPConnection("127.0.0.1", back.port, timeout=5)
        c.request("GET", path)
        return c.getresponse().status
    assert get("/callback?code=stolen&state=someone-elses") == 400 and get("/elsewhere?code=x&state=" + q["state"]) == 400 and t.is_alive()
    assert get(f"/callback?code=the-code&state={q['state']}") == 200
    t.join(10)
    assert config.load()["openrouter_api_key"] == "sk-or-v1-made-by-openrouter" and oct(config.path().stat().st_mode)[-3:] == "600"
    body = json.loads(sent[0].data)
    assert sent[0].full_url == "https://openrouter.ai/api/v1/auth/keys" and body["code"] == "the-code" and not sent[0].has_header("Authorization")
    assert base64.urlsafe_b64encode(hashlib.sha256(body["code_verifier"].encode()).digest()).rstrip(b"=").decode() == q["code_challenge"]
    assert "sk-or-v1" not in said + capsys.readouterr().out  # the key is stored, never shown


def test_a_script_that_is_already_written_is_followed_not_rewritten(home, monkeypatch):
    from ezv import mcp_server
    script = "Scene 1: a lighthouse at dusk, wide.\nNARRATOR: The lamp has not gone out in ninety years.\n[0:06] On screen: 1934\nScene 2: the keeper climbs.\nNARRATOR: Tonight it will."
    assert writer.directed(script) and writer.directed("1. Grind too fine\n2. Water too hot\n3. Pour too fast")
    for plain in ("Why the sea is salty", "A lighthouse keeper and her cat.\nThey ride out a storm.\nMake it warm and a little funny.", "See https://example.org/a: b\nand more"):
        assert not writer.directed(plain)
    d, plan = writer.new("own", "explainer", "short", "low", idea=script, seed=1)
    b = writer.brief(plan, script, "")
    assert b.startswith("THE AUTHOR'S SCRIPT:\n" + script) and "word for word" in b and "DICE (for what the author left open)" in b
    assert writer.brief(plan, "Why the sea is salty", "").startswith("IDEA: Why the sea is salty") and "DICE (respect them)" in writer.brief(plan, "Why the sea is salty", "")
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "image", "say": "The lamp has not gone out in ninety years.", "prompt": "a lighthouse"}]}
    asked = []
    monkeypatch.setattr(api, "chat", lambda d, model, messages, *a, **k: asked.append(messages[-1]["content"]) or json.dumps({"problems": []}))
    writer.edit(d, plan, "", "", "system")
    assert "THE AUTHOR GAVE THIS SCRIPT OR BRIEF THEMSELVES" in asked[0] and "Tonight it will." in asked[0]  # the editor is told whose lines they are
    long = "A very long brief. " * 900  # a long idea is one short line of the job's log, and whole in the plan
    monkeypatch.setattr(mcp_server.subprocess, "Popen", lambda *a, **k: type("P", (), {"pid": 1})())
    mcp_server._spawn("big", ["script", long + "\nwith a second line", "--slug", "big"])
    head = (config.video_dir("big") / "log.txt").read_text().strip().splitlines()
    assert len(head) == 1 and len(head[0]) < 300 and head[0].endswith("… --slug big")
    assert writer.script_usd(plan["settings"], long) > writer.script_usd(plan["settings"])
    from ezv import cli
    assert mcp_server._idea("big", "Why the sea is salty") == "Why the sea is salty"
    for text in (script, long, "- a list item first"):  # many lines, long, or opening like a flag: by file
        ref = mcp_server._idea("big", text)
        assert ref == f"@{config.video_dir('big') / 'idea.txt'}" and cli.idea_of(ref) == text.strip()
    assert cli.idea_of("@nobody's handle, explained") == "@nobody's handle, explained"
    plan["settings"]["length"], plan["scenes"] = 45, [{"show": "image", "say": "word " * 400, "prompt": "p"}]
    writer.fit(plan)
    assert plan["settings"]["length"] > 100  # the author's script sets the length, not the dice
    plan["scenes"] = [{"show": "image", "say": None}]
    writer.fit(plan)  # a broken plan is the check's to refuse


def test_your_own_videos_and_pictures_become_scenes(home, tmp_path, monkeypatch, capsys):
    from pathlib import Path
    from ezv import mcp_server
    for name in ("harbour trip.MOV", "boat.jpg"):
        (tmp_path / name).write_bytes(b"x")
    seen = {".mov": {"streams": [{"width": 1920, "height": 1080, "side_data_list": [{"rotation": -90}]}], "format": {"duration": "12.44"}},
            ".jpg": {"streams": [{"width": 4032, "height": 3024}], "format": {}}}
    monkeypatch.setattr(writer.subprocess, "run", lambda cmd, **k: type("R", (), {"stdout": json.dumps(seen[Path(cmd[-1]).suffix.lower()])})())
    d, plan = writer.new("mine", "explainer", "short", "low", idea="A day at the harbour", seed=1)
    plan["material"] = writer.bring(d, [tmp_path / "harbour trip.MOV", tmp_path / "boat.jpg", tmp_path / "boat.jpg"])
    assert plan["material"] == [{"file": "mine/harbour-trip.MOV", "kind": "video", "w": 1080, "h": 1920, "secs": 12.4},  # a phone held upright
                                {"file": "mine/boat.jpg", "kind": "picture", "w": 4032, "h": 3024}, {"file": "mine/boat-2.jpg", "kind": "picture", "w": 4032, "h": 3024}]
    assert all((d / m["file"]).is_file() for m in plan["material"])
    b = writer.brief(plan, "A day at the harbour", "")
    assert "- mine/harbour-trip.MOV: video, 12.4 s, 1080x1920 (tall)" in b and "- mine/boat.jpg: picture, 4032x3024 (wide)" in b and '"show": "footage"' in b
    assert "OWN MATERIAL" not in writer.brief(plan | {"material": []}, "A day at the harbour", "")
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "footage", "file": "mine/harbour-trip.MOV", "secs": 4, "beat": 0},
                                                    {"show": "image", "file": "mine/boat.jpg", "say": "The boat waits.", "beat": 0}]}
    (d / "plan.json").write_text(json.dumps(plan))
    monkeypatch.setattr(engine, "probe", lambda f: 12.4)
    engine.check(d, engine.load(d), online=False)
    out = capsys.readouterr().out
    assert "your file mine/boat-2.jpg is not in any scene" in out and "mine/boat.jpg is not" not in out
    assert "needs a 'credit'" not in out  # what you shot yourself needs nobody's licence
    assert engine.estimate(engine.load(d)).get("images", 0) == 0  # your own picture is not paid for
    with pytest.raises(SystemExit, match="builds on videos"):
        writer.look(tmp_path / "notes.pdf")
    with pytest.raises(SystemExit, match="no such file"):
        writer.bring(d, [tmp_path / "gone.mp4"])
    monkeypatch.setattr(mcp_server.subprocess, "Popen", lambda *a, **k: type("P", (), {"pid": 1})())
    assert mcp_server._use(["/a/b.mp4", "/c d.jpg"]) == ["--use", "/a/b.mp4", "--use", "/c d.jpg"] and mcp_server._use(None) == []


def test_what_a_real_writer_model_got_wrong_is_survived(home, monkeypatch, capsys):
    """Found by paid runs: a scene list that names kept scenes by number, an answer thought away, a budget stop shown as a traceback."""
    from ezv import cli
    d, plan = writer.new("w", "explainer", "short", "low", idea="honey", seed=1)
    a, b, c = ({"show": "image", "say": f"{w} two three.", "prompt": w} for w in ("One", "Four", "Seven"))
    plan |= {"title": "T", "style": "s", "scenes": [a, b, c]}
    new = {"show": "image", "say": "Ten.", "prompt": "a hive", "text": "Day 3: bubbles"}
    writer.patch(plan, {"set": {"scenes": [0, "2", new]}})  # a number is that scene as it was: nothing of it is paid again
    assert plan["scenes"] == [a, c, new] and writer.checked(d, plan)[0]
    assert "> _on screen: Day 3: bubbles_" in writer.screenplay(plan)  # words over a picture are shown as such
    writer.patch(plan, {"set": {"scenes": ["the first one", 9]}})  # not scenes: refused in words, for the model to repair
    ok, report = writer.checked(d, plan)
    assert not ok and "list of scenes" in report

    who = {"characters": {"peg": {"look": "a grey cat"}}}  # a portrait is paid for only when a picture still to be made shows the character
    assert engine.seen(who | {"scenes": [{"show": "image", "file": "mine/cat.jpg", "cast": ["peg"]}, {"show": "footage", "file": "mine/cat.mp4"}]}) == []
    assert engine.seen(who | {"scenes": [{"show": "image", "prompt": "the cat", "cast": "peg"}]}) == ["peg"]
    assert engine.seen(who | {"scenes": [{"show": "talk", "speaker": "peg", "say": "Hello."}]}) == ["peg"]

    efforts, answers = [], ["", "{\"a\": 1}"]
    monkeypatch.setattr(api, "model", lambda kind, mid, who=None: {"reasoning": {"supported_efforts": ["high", "low", "none"]}})
    monkeypatch.setattr(api, "chat", lambda d, model, messages, cap, effort=None, **k: efforts.append(effort) or answers.pop(0))
    plan["scenes"] = [a]
    assert writer.ask(d, plan, [{"role": "user", "content": "x"}]) == {"a": 1} and efforts == ["low", "none"]  # no thinking the second time

    def over(argv):
        raise api.BudgetError("budget: script (~$0.06) would take this video to $0.06, over max_cost $0.05.")
    monkeypatch.setattr(cli, "run", over)
    with pytest.raises(SystemExit, match="^budget: script"):  # one line, where the app and a person look for it
        cli.main(["script", "x"])
    monkeypatch.setattr(cli, "run", lambda argv: (_ for _ in ()).throw(RuntimeError('HTTP 401 /chat/completions: {"error": "User not found."}')))
    with pytest.raises(SystemExit, match="^HTTP 401"):  # OpenRouter saying no is one line too
        cli.main(["script", "x"])



def test_the_kind_is_picked_from_the_words_and_your_own_files(home, monkeypatch):
    """Found by a real run: a photo and "make us grow older together" became a made-up story about two strangers."""
    from ezv import mcp_server
    assert dice.pick("make us grow older together with a matching soundtrack", ["picture"])[0] == "transform"
    assert dice.pick("how to repot an orchid")[0] == "tutorial" and dice.pick("Why octopuses have three hearts") == ("explainer", "from “Why”")
    assert dice.pick("a story where my dog flies to Paris", ["picture"])[0] == "story"  # the words win over the files
    assert dice.pick("add music", ["video"]) == ("transform", "because you added your own video")
    assert dice.pick("make us grow older together") == (None, "")  # transform is for your own files only; nothing else tells
    assert list(dice.types())[0] == "auto" and "transform" in dice.types()
    assert presets.resolve("medium", "short", kind="transform")["research"] is False  # nothing to look up about your own photo
    assert presets.resolve("medium", "short", {"research": True}, kind="transform")["research"] is True  # a flag still wins
    roll = asyncio.run(mcp_server.build().call_tool("ezv_roll", {"type": "auto", "idea": "make us older", "files": ["/p/us.JPG"], "mode": "low"}))
    roll = json.loads(roll.content[0].text)  # what the app shows under the idea, free, before anything is paid
    assert (roll["kind"], roll["why"], roll["dice"]["type"]) == ("transform", "from “older”", "transform")

    monkeypatch.setattr(config, "providers", lambda: ["openrouter"])  # nothing in the words names a kind: the writer model reads the idea
    monkeypatch.setattr(api, "model", lambda kind, mid, who=None: {})
    monkeypatch.setattr(api, "chat", lambda d, m, msgs, cap, **k: "Story.")
    d, plan = writer.new("keeper", "auto", "short", "low", idea="A lighthouse keeper and her stubborn cat ride out a storm", seed=1)
    assert plan["type"] == plan["dice"]["type"] == "story"
    d, plan = writer.new("us", "auto", "short", "medium", idea="make us grow older together", seed=1, files=["picture"])
    assert plan["type"] == "transform" and plan["settings"]["research"] is False

    (d / "mine").mkdir()
    (d / "mine" / "us.jpg").write_bytes(b"x")
    plan |= {"title": "T", "style": "s", "material": [{"file": "mine/us.jpg", "kind": "picture", "w": 10, "h": 10}], "scenes": [
        {"show": "image", "file": "mine/us.jpg", "secs": 2},
        {"show": "video", "file": "mine/us.jpg", "action": "they smile", "secs": 3},  # brought to life
        {"show": "video", "ref": 0, "prompt": "the same two people, thirty years older", "action": "they turn to each other", "secs": 3}]}  # changed
    ok, report = writer.checked(d, plan)
    assert ok, report
    assert "Each person appears once" in engine.image_prompt(plan, plan["scenes"][2])
    aged = plan | {"characters": {"us": {"name": "Us", "look": "a young couple", "ref": "mine/us.jpg"}},
                   "scenes": [plan["scenes"][0], {"show": "image", "ref": 0, "cast": ["us"], "prompt": "the two of them at seventy", "secs": 3}]}
    said = engine.image_prompt(aged, aged["scenes"][1])
    assert "recognisably them" in said and "identical face" not in said and "a young couple" not in said  # a portrait does not keep them young
    assert [s["todo"] for s in engine.scenes(d, plan)] == [[], ["clip"], ["picture", "clip"]]  # your picture is not drawn again to move
    plan["characters"] = {"us": {"ref": "mine/us.jpg"}}
    plan["scenes"].append({"show": "talk", "speaker": "us", "say": "Happy birthday.", "prompt": "the two of them"})
    ok, report = writer.checked(d, plan)
    assert not ok and "does not make the people in it speak" in report  # nobody's own photo is lip-synced to words they never said

    config.path().parent.mkdir(parents=True, exist_ok=True)
    config.path().write_text(json.dumps({"type": "explainer"}))  # saved when explainer was everyone's default
    assert config.load()["type"] == "auto"
    config.save(config.load() | {"type": "explainer"})  # chosen since: kept
    assert config.load()["type"] == "explainer"


def test_questions_first_then_the_answers_shape_the_script(home, tmp_path, monkeypatch, capsys):
    """--ask: the writer model reads the idea and looks at the files, asks what is unclear, and the answers go into the plan."""
    from ezv import mcp_server
    (tmp_path / "us.jpg").write_bytes(b"x")
    monkeypatch.setattr(writer, "look", lambda f: {"kind": "picture", "w": 1600, "h": 981})
    monkeypatch.setattr(writer, "glance", lambda d, m: "data:image/jpeg;base64,eA==")
    monkeypatch.setattr(api, "model", lambda kind, mid, who=None: {"architecture": {"input_modalities": ["text", "image"]}})
    sent = []
    read = {"understood": "You two, growing older together, to music.", "files": {"mine/us.jpg": "a couple in their thirties on a beach at dusk"},
            "kind": "transform", "words": "none", "questions": [
                {"ask": "What should it be?", "options": [{"label": "You two growing older, set to music", "kind": "transform"},
                                                         {"label": "A short story starring you two", "kind": "story"}, {"label": "x", "kind": "nonsense"}]},
                {"ask": "How old at the end?", "options": ["Seventy", "Ninety"]}, {"no": "question"}]}
    monkeypatch.setattr(api, "chat", lambda d, m, msgs, cap, **k: sent.append(msgs) or json.dumps(read))
    monkeypatch.setattr(writer.sys.stdin, "isatty", lambda: False)
    d, ok = writer.script("make us grow older together", "auto", "short", "low", slug="us", use=[tmp_path / "us.jpg"], ask=True, then="make")
    assert ok is None and json.loads((d / "status.json").read_text())["stage"] == "questions"
    assert [c["type"] for c in sent[0][0]["content"]] == ["text", "image_url"]  # it looked at the picture
    a = json.loads((d / "ask.json").read_text())
    assert [len(q["options"]) for q in a["questions"]] == [3, 2, 3, 2] and "kind" not in a["questions"][0]["options"][2]  # a made-up kind is dropped
    words, motion = a["questions"][2:]  # ezv's own two, for a video made from the author's pictures: their answers are settings
    assert words["options"][0] == {"label": "No, only music", "set": {"words": "none", "captions": "none"}}  # what the request implies, first
    assert motion["options"][0]["set"] == {"moving": 1} and "$" in motion["options"][0]["label"]
    assert json.loads((d / "plan.json").read_text())["material"][0]["about"].startswith("a couple")
    st = mcp_server.status("us")
    assert st["error"] is None and st["questions"]["then"] == "make" and st["questions"]["understood"].startswith("You two")

    monkeypatch.setattr(writer, "write", lambda d, plan, idea, research_text="": "written")
    d, ok = writer.answer(d, {"1": "A short story starring you two", "2": "Ninety", "3": "No, only music", "4": motion["options"][0]["label"],
                              "more": "Our dog Pip is in it too."})
    plan = json.loads((d / "plan.json").read_text())
    assert ok == "written" and plan["type"] == plan["dice"]["type"] == "story"  # the answer settled the kind, before a word was written
    assert [plan["settings"][k] for k in ("words", "captions", "moving")] == ["none", "none", 1] and plan["dice"]["moving"] == 1
    assert plan["material"][0]["about"] and [x["answer"] for x in plan["answers"]][:3] + [plan["answers"][-1]["answer"]] == \
        ["A short story starring you two", "Ninety", "No, only music", "Our dog Pip is in it too."]
    b = writer.brief(plan, plan["idea"], "")
    assert "THE AUTHOR'S ANSWERS" in b and "How old at the end? Ninety" in b and "Seen: a couple in their thirties" in b
    assert "WORDS: none" in b and "never name or promise a published song" in b
    writer.keep(d, plan | {"outro": "Bye", "scenes": [{"show": "video", "ref": 0, "prompt": "p", "action": "a", "say": "one two three four five six seven eight", "text": "t"}]}, undo=False)
    kept = json.loads((d / "plan.json").read_text())
    assert kept["scenes"][0]["secs"] == 3 and not {"say", "text"} & set(kept["scenes"][0]) and "outro" not in kept  # held, even where a model forgot
    monkeypatch.setattr(engine, "estimate", lambda plan, d=None: {"total": 0})
    capsys.readouterr()
    engine.check(d, kept | {"scenes": [{"show": "image", "prompt": "p", "secs": 3}, {"show": "talk", "speaker": "narrator", "secs": 3}]}, online=False)
    out = capsys.readouterr().out
    assert "every scene moves in this video" in out and "nobody speaks in this video" in out
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "image", "file": "mine/us.jpg", "secs": 2}]}
    assert "## Your answers" in writer.screenplay(plan) and "**Ninety**" in writer.screenplay(plan)
    writer.keep(d, plan | {"type": "transform", "scenes": [{"show": "image", "file": "mine/us.jpg", "secs": 2, "chapter": "Then"}]}, undo=False)
    assert "chapter" not in json.loads((d / "plan.json").read_text())["scenes"][0]  # no chapters in music over your own pictures
    assert mcp_server.status("us")["questions"] is None  # answered: nothing waits any more
    assert writer.read_usd({"llm": "x"}, "an idea", 2) > writer.read_usd({"llm": "x"}, "an idea", 0)


def test_a_music_file_of_yours_is_the_soundtrack(home, tmp_path):
    """--use song.wav: the track plays under the whole video; it is not a scene, and it does not make the video a transform."""
    import wave
    with wave.open(str(tmp_path / "song.wav"), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(8000), w.writeframes(b"\0\0" * 8000)
    assert writer.look(tmp_path / "song.wav") == {"kind": "music", "secs": 1.0} and writer.kinds_of(["a.jpg", "song.wav"]) == ["picture"]
    d, plan = writer.new("song", "explainer", "short", "low", idea="the sea")
    got = writer.bring(d, [tmp_path / "song.wav"])
    plan["settings"]["music"] = got[0]["file"]
    engine.music(d, plan)
    assert engine.probe(d / "music.mp3") > 0.9  # any audio format, made into the mp3 the render plays
    assert "the author's own track plays" in writer.brief(plan, "the sea", "")


def test_a_stop_to_fix_on_openrouters_side_is_explained_and_carried_on(home, monkeypatch):
    from ezv import mcp_server
    said = ('HTTP 403 /videos: {"error":{"message":"Key limit exceeded (monthly limit). Manage it using https://openrouter.ai/workspaces/'
            'default/keys/50c9a7c $5.49 of $5.00 used; resets 2027-01-01T00:00:00.000Z. Limit: Per-API key limit.","code":403,'
            '"metadata":{"limit_source":"openrouter_key_limit","remedy_hint":"Raise or remove this API key\'s usage limit at https://openr')
    b = api.blocked(said)
    assert b["why"] == "limit" and b["url"] == "https://openrouter.ai/workspaces/default/keys/50c9a7c" and "($5.49 of $5.00 used)" in b["fix"]
    assert "2027-01-01" in b["fix"] and "key" in b["title"]
    assert [api.blocked(f"HTTP {c} /images: x")["why"] for c in (402, 401, 429)] == ["credit", "auth", "busy"]
    assert api.blocked('HTTP 403 /chat/completions: {"error":{"message":"Your input was flagged"}}') is None  # the prompt to change, not OpenRouter
    assert api.blocked("budget: clip (~$0.40) would take this video to $1.10") is None

    class Refused(api.urllib.error.HTTPError):
        def __init__(self, body): super().__init__("u", 403, "x", {}, None); self.body = body
        def read(self): return self.body.encode()
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-test")
    for url, body, kind in (("/videos", said[20:], api.Blocked), ("/videos", '{"error":{"message":"flagged"}}', RuntimeError),
                            ("https://example.org/f", said[20:], RuntimeError)):  # only OpenRouter's own answers stop a run like this
        monkeypatch.setattr(api.urllib.request, "urlopen", lambda req, timeout=None, b=body: (_ for _ in ()).throw(Refused(b)))
        with pytest.raises(kind) as e:
            api.call(url)
        assert type(e.value) is kind
    assert not issubclass(api.Blocked, RuntimeError)  # the fallbacks that catch RuntimeError cannot swallow it

    d = config.video_dir("v")
    d.mkdir(parents=True)
    (d / "job.json").write_text(json.dumps({"pid": 999999, "args": ["make", "an idea", "--slug", "v", "--preview"]}))
    (d / "plan.json").write_text(json.dumps({"idea": "x", "settings": {}}))
    engine.status(d, stage="script", error=None)
    (d / "log.txt").write_text(f"=== ezv make\n\nYour OpenRouter key reached its spending limit. …\n{said}\n")
    st = mcp_server.status("v")
    assert st["blocked"]["why"] == "limit" and st["blocked"]["through"]  # no script yet: carrying on writes it and makes the video
    assert mcp_server._resume(d)[0] == "make"
    (d / "plan.json").write_text(json.dumps({"idea": "x", "settings": {}, "scenes": [{"show": "card", "text": "x"}]}))
    engine.status(d, stage="clips")
    assert not mcp_server.status("v")["blocked"]["through"]
    assert mcp_server._resume(d) == ["run", "v", *[s for s in engine.ORDER if s not in ("render", "cutdowns")], "preview"]  # the stages, as a preview
    (d / "job.json").write_text(json.dumps({"pid": 999999, "args": ["revise", "v", "shorter"]}))
    assert mcp_server._resume(d) == ["revise", "v", "shorter"]
    (d / "job.json").write_text(json.dumps({"pid": 999999, "args": ["script", "x", "--slug", "v"]}))
    assert mcp_server._resume(d) == []


def test_a_clip_openrouter_took_is_fetched_not_bought_again(home, monkeypatch):
    d, f, bought = config.video_dir("v"), config.video_dir("v") / "clips" / "c.mp4", []

    def call(path, body=None, raw=False, **k):
        if path == "/videos":
            bought.append(1)
            return {"id": "j1", "status": "pending", "polling_url": "/videos/j1"}
        if raw:
            return b"mp4"
        if not call.up:
            raise api.Blocked("OpenRouter could not be reached: offline")
        return {"id": "j1", "status": "completed", "usage": {"cost": 0.3}}
    call.up = False
    monkeypatch.setattr(api, "call", call)
    monkeypatch.setattr(api.time, "sleep", lambda s: None)
    with pytest.raises(api.Blocked):
        api.video_job(d, {"model": "m"}, f, 0.3)
    assert f.with_name("c.mp4.job").exists() and not f.exists() and api.spent(d) == 0
    call.up = True
    api.video_job(d, {"model": "m"}, f, 0.3)
    assert bought == [1] and f.read_bytes() == b"mp4" and not f.with_name("c.mp4.job").exists() and api.spent(d) == 0.3


def test_every_price_name_and_the_nearest_resolution():
    usd = lambda skus, res="720p", **m: api.video_usd_s({"pricing_skus": skus} | m, res)
    assert usd({"duration_seconds_480p": "0.05", "duration_seconds_720p": "0.1", "input_video_seconds_720p": "9"}) == 0.1
    assert usd({"cents_per_video_output_second_720p": "3", "cents_per_image_input": "50"}) == 0.03
    assert usd({"cents_per_second_output": "12"}) == 0.12 and usd({"video_output_seconds_720p": "0.08"}) == 0.08
    assert usd({"cents_per_second_output_low_720p": "8", "cents_per_second_output_high_720p": "12"}) == 0.12  # the budget is guarded with the dearest tier
    assert usd({"video_tokens": "0.000001", "video_tokens_1080p": "0.000002"}, "1080p") == round(1920 * 1080 * 24 / 1024 * 2e-6, 4)
    assert usd({"something_new": "1"}) is None
    m = {"supported_resolutions": ["480p", "768p", "1080p"]}
    assert [api.video_res(m, r) for r in ("480p", "720p", "1080p")] == ["480p", "768p", "1080p"] and api.video_res({}, "720p") == "720p"
    ask = lambda model, **st: engine.image_size(model, "9:16", {"image_res": "2K", "mode": "medium"} | st)
    assert ask("meta/muse-image-2") == {"resolution": "2K", "aspect_ratio": "9:16"}
    assert ask("openai/gpt-5.4-image-2") == {"size": "1152x2048", "quality": "medium"}


def test_an_exchange_is_acted_in_one_take_and_its_clips_are_looked_at(home, monkeypatch, capsys):
    d, plan = writer.new("a", "comedy", "short", "medium", {"talk": "acted", "music": "none"}, seed=1)
    talk = lambda who, say, **k: {"show": "talk", "speaker": who, "cast": ["ana", "dan"], "place": "shop", "say": say, "prompt": f"{who} at the counter", "action": "brows up"} | k
    plan |= {"title": "T", "style": "film", "characters": {"ana": {"name": "Ana", "look": "red coat", "voice": "lily"}, "dan": {"name": "Dan", "look": "grey hat", "voice": "george"}},
             "places": {"shop": {"look": "a small shop", "blocking": "Ana left, Dan right"}},
             "scenes": [{"show": "video", "say": "A shop.", "prompt": "a shop", "action": "the door opens"},
                        talk("ana", "[sighs] One *coffee* please."), talk("dan", "We sell hats."), talk("ana", "Then one hat with milk."),
                        {"show": "image", "say": "The end.", "prompt": "a hat"}, talk("dan", "Next!")]}
    engine.norm(plan)
    assert [len(a) for a in engine.acts(plan)] == [3, 1] and len(engine.takes(plan)) == 1  # the narrator is still voiced; the actors speak for themselves
    text, refs = engine.act_brief(d, plan, engine.acts(plan)[0])
    assert len(refs) == 3 and '(sighs): "One coffee please."' in text and "@Image3 is the place" in text and "Ana left, Dan right" in text
    sent, looked = [], []

    def job(d_, body, f, est, cap):
        sent.append(body)
        f.parent.mkdir(exist_ok=True)
        three = "CAST" in body["prompt"] and body["duration"] > 4  # pictures that change at 2 s and 4 s
        cols = [("red", 2), ("blue", 2), ("green", 3)] if three else [("gray", body["duration"])]
        args = [x for c, s in cols for x in ("-f", "lavfi", "-i", f"color={c}:s=90x160:r=30:d={s}")]
        n = len(cols)
        engine.ff(*args, "-f", "lavfi", "-i", f"sine=d={sum(s for _, s in cols)}", "-filter_complex", "".join(f"[{i}:v]" for i in range(n)) + f"concat=n={n}[v]",
                  "-map", "[v]", "-map", f"{n}:a", "-pix_fmt", "yuv420p", f)
    says = [("One", .2), ("coffee", .6), ("please.", 1.2), ("We", 2.2), ("sell", 2.5), ("hats.", 3), ("Then", 4.3), ("one", 4.6), ("hat", 4.9), ("with", 5.2), ("milk.", 5.6)]
    monkeypatch.setattr(api, "video_job", job)
    monkeypatch.setattr(engine, "transcribe", lambda d_, f, what: [{"word": w, "start": t, "end": t + .25} for w, t in says] if engine.probe(f) > 5 else [])
    monkeypatch.setattr(api, "chat", lambda d_, m, msgs, cap, **k: looked.append(k["what"]) or json.dumps({"problems": ["the hat becomes a cup"] if k["what"] == "look 2" else []}))
    for s in plan["scenes"]:
        api.save(engine.img_path(d, plan, s), b"")
        engine.ff("-f", "lavfi", "-i", "color=gray:s=90x160:d=1", "-frames:v", "1", engine.img_path(d, plan, s))
    for r in refs:
        api.save(r, b"x")
    before = engine.estimate(plan, d)["lipsync"]
    assert before > 0.5
    engine.clips(d, plan)
    assert ["CAST" in b["prompt"] for b in sent].count(True) == 2 and engine.estimate(plan, d)["lipsync"] == 0
    a = [engine.clip_path(d, plan, plan["scenes"][i]) for i in (1, 2, 3)]
    assert [round(engine.probe(f), 1) for f in a] == [2.0, 2.0, 2.7]  # cut on the take's own cuts; the silence after the last word goes
    assert [w["word"] for w in json.loads(a[1].with_suffix(".json").read_text())] == ["We", "sell", "hats."]
    assert "look 2" in looked and "gate" in looked and "scene 2: the hat becomes a cup" in capsys.readouterr().out
    assert [s.get("problems") for s in engine.scenes(d, plan)][:3] == [None, None, ["the hat becomes a cup"]]
    engine.clips(d, plan)
    assert len(sent) == 3 and len(looked) == len(set(looked))  # nothing is filmed or looked at twice
    props, _, _ = engine.timeline(d, plan)
    sc = props["scenes"]
    assert sc[1]["sound"] and sc[2]["transition"] == sc[3]["transition"] == "cut" and sc[2]["from"] == sc[1]["from"] + 60 == sc[1]["from"] + sc[1]["frames"]
    assert {w[2]: w[3] for w in props["words"]}["We"] == 2  # Dan's captions are Dan's


def test_research_is_small_capped_and_never_unsourced(home, monkeypatch):
    d, plan = writer.new("r", "explainer", "short", "medium", seed=1)
    sent, refuse, says = [], [True], ["- Honey keeps. https://example.org/honey"]

    def call(path, body, **k):
        sent.append(json.loads(json.dumps(body)))
        if refuse and refuse.pop():
            raise RuntimeError("HTTP 400 /chat/completions: tools: not supported")
        return {"choices": [{"message": {"content": says[0]}}], "usage": {"cost": 0.02}}
    monkeypatch.setattr(api, "call", call)
    assert "Honey keeps" in writer.research(d, plan, "honey") and (d / "research.md").exists()
    assert sent[0]["model"] == presets.LOOKUP and sent[0]["max_tokens"] and sent[0]["tools"][0]["parameters"]["max_uses"] == 5
    assert "tools" not in sent[1] and sent[1]["plugins"][0]["engine"] == "exa"  # the beta tool refused: the older search
    says[0] = "Honey keeps for 3000 years, I believe."
    assert writer.research(d, plan, "honey") == "" and plan["settings"]["research"] is False
    assert writer.new("s", "story", "short", "medium", seed=1)[1]["settings"]["research"] is False  # made up: nothing to look up


def png(tmp_path, colour="red"):
    f = tmp_path / f"{colour}.png"
    engine.ff("-f", "lavfi", "-i", f"color={colour}:s=64x64", "-frames:v", "1", f)
    return f


@pytest.fixture
def studio(home, tmp_path, monkeypatch):
    """A stand-in for the paid models: every picture is one red square, every text what `say` holds. Keeps what was asked of them."""
    import base64
    from ezv import universe
    pic, seen, say = base64.b64encode(png(tmp_path).read_bytes()).decode(), {"images": [], "chat": []}, {}

    def call(path, body=None, **k):
        assert path == "/images", path
        seen["images"].append(body)
        return {"data": [{"b64_json": pic}], "usage": {"cost": 0.01}}

    def chat(d, model, messages, cap=None, what="llm", **k):
        seen["chat"].append((what, model, messages))
        api.log_cost(d, what, 0.002)
        got = say[what]
        return json.dumps(got.pop(0) if isinstance(got, list) else got)
    monkeypatch.setattr(api, "call", call)
    monkeypatch.setattr(api, "chat", chat)
    monkeypatch.setattr(universe, "eyes", lambda st: "a/seer")
    say["casting"] = {"look": "woman of 30, short black bob, mustard cardigan", "voice": "florence", "delivery": "dry, quick"}
    return seen, say


def test_a_universe_casts_refines_ages_and_locks(studio, tmp_path):
    from ezv import universe
    seen, say = studio
    u = universe.create("Night Shift", "A gas station where the customers are ghosts.", "claymation", mode="low")
    assert (u["slug"], u["type"], u["story"]) == ("night-shift", "story", "alone") and u["voice"] in dice.VOICES
    universe.edit("night-shift", {"voice": "adam"})  # the narrator is rolled, and could be the voice Maya gets below
    assert "then sawyer" in universe.voices()["adam"] and "george" not in universe.voices()  # an old voice is on offer only where it is in use
    assert universe.create("Night Shift")["slug"] == "night-shift-2" and universe.create("X")["look"]  # a look is rolled when none is given
    with pytest.raises(SystemExit):
        universe.create("  ")
    with pytest.raises(SystemExit):
        universe.edit("night-shift", {"story": "sometimes"})
    assert universe.edit("night-shift", {"talk": "acted", "length": "30"})["settings"] == {"talk": "acted", "length": 30} and universe.edit("night-shift", {"talk": "", "length": ""})["settings"] == {}
    with pytest.raises(SystemExit, match="not a number"):
        universe.edit("night-shift", {"length": "long"})
    maya = universe.character("night-shift", "Maya", "a tired cashier")
    c = universe.load("night-shift")["characters"][maya]
    assert maya == "maya" and c["voice"] == "florence" and c["look"].startswith("woman of 30") and (tmp_path / "videos/night-shift" / c["ref"]).exists()
    assert "claymation" in seen["images"][0]["prompt"] and not seen["images"][0].get("input_references")
    universe.character("night-shift", cid="maya", change="longer hair")
    assert "woman of 30" in seen["chat"][-1][2][0]["content"][0]["text"]  # whoever reads the new portrait is told what was known: a face does not show its age
    c2 = universe.load("night-shift")["characters"]["maya"]
    assert len(c2["tries"]) == 2 and c2["ref"] != c["ref"] and "longer hair" in seen["images"][1]["prompt"] and len(seen["images"][1]["input_references"]) == 1
    assert universe.recast("night-shift", "maya", pick=0)["characters"]["maya"]["ref"] == c["ref"]  # an earlier one is free
    universe.recast("night-shift", "maya", {"name": "Maya R.", "voice": "alice"})
    # a real face needs a yes; as it is, no picture is paid for
    with pytest.raises(SystemExit, match="yes"):
        universe.character("night-shift", "Otto", photo=png(tmp_path, "blue"))
    n = len(seen["images"])
    otto = universe.character("night-shift", "Otto", photo=png(tmp_path, "blue"), agreed=True, as_is=True)
    assert len(seen["images"]) == n and universe.load("night-shift")["characters"][otto]["photo"]
    # an episode that is only written follows a change; one with anything made locks the character, who can still be another age
    say["script"] = PLAN
    d, ok = writer.script("the coffee machine is haunted", of="night-shift", cast=["maya"], slug="ep1")
    assert ok and not universe.locked("night-shift")
    universe.character("night-shift", cid="maya", change="a red scarf")
    ref = universe.load("night-shift")["characters"]["maya"]["ref"]
    plan = json.loads((d / "plan.json").read_text())
    assert plan["characters"]["maya"]["ref"] == ref and (d / ref).exists()
    (d / "img").mkdir()
    (d / "img" / "x.jpg").write_bytes(b"x")
    for change in (lambda: universe.character("night-shift", cid="maya", change="bald"), lambda: universe.recast("night-shift", "maya", {"name": "Z"}),
                   lambda: universe.recast("night-shift", "maya", remove=True)):
        with pytest.raises(SystemExit, match="already made"):
            change()
    old = universe.character("night-shift", cid="maya", age="70")
    o = universe.load("night-shift")["characters"][old]
    assert (o["name"], o["of"], o["age"]) == ("Maya R. at 70", "maya", "70") and "70 years old" in seen["images"][-1]["prompt"]
    with pytest.raises(SystemExit, match="another age"):
        universe.character("night-shift", cid=old, age="90")  # never an age of an age: the face would drift
    v = universe.view("night-shift")
    assert v["characters"]["maya"]["locked"] and not v["characters"][otto]["locked"] and v["episodes"] == ["ep1"] and v["usd"]["draw"] > 0


PLAN = {"logic": {"question": "q", "answer": "a"}, "beats": [{"point": "The machine speaks."}, {"point": "Maya pays it.", "link": "therefore"}], "title": "Haunted Coffee", "description": "d",
        "style": "the model's own idea of a style", "characters": {"maya": {"name": "WRONG", "look": "a different woman"}, "ghost": {"name": "Ghost", "look": "a pale man", "voice": "bill"}},
        "places": {"shop": {"look": "a small shop, neon light"}},
        "scenes": [{"beat": 0, "show": "video", "say": "The machine speaks.", "prompt": "a coffee machine", "action": "steam rises", "place": "shop", "cast": ["maya"]},
                   {"beat": 1, "show": "talk", "speaker": "maya", "cast": ["maya", "ghost"], "say": "Fine. Two coins.", "prompt": "Maya at the till", "place": "shop"}]}


def test_an_episode_keeps_its_universes_cast_look_and_past(studio, tmp_path, capsys):
    import copy
    from ezv import universe
    seen, say = studio
    universe.create("Night Shift", "The dead always pay.", "claymation", story="continues", mode="low", type="comedy", overrides={"length": 20, "voice": "adam"})
    for n in ("Maya", "Otto"):
        universe.character("night-shift", n, "someone")
    say["script"] = [copy.deepcopy(PLAN)]
    d, ok = writer.script("haunted coffee", of="night-shift", cast=["maya"], slug="ep1")
    p = json.loads((d / "plan.json").read_text())
    assert ok and (p["type"], p["settings"]["length"], p["style"]) == ("comedy", 20, "claymation")
    assert p["characters"]["maya"]["name"] == "Maya" and p["characters"]["maya"]["look"].startswith("woman of 30") and p["characters"]["ghost"]["name"] == "Ghost" and "otto" not in p["characters"]
    asked = seen["chat"][-1][2][1]["content"]
    assert "The dead always pay." in asked and "every one of them is in it" in asked and "someone" not in asked
    assert "Episode 1 of Night Shift" in (d / "script.md").read_text()
    # her portrait is not paid for again, only the ghost's is
    assert engine.estimate(p, d)["images"] == pytest.approx(engine.still_usd(p["settings"]["image_model"]) * (2 + 1 + 1))
    # the second one: invented, told what happened, and the shop drawn for the first is its shop too
    shop = engine.place_path(d, p, "shop")
    shop.parent.mkdir()
    shutil.copy(png(tmp_path), shop)
    two = copy.deepcopy(PLAN)
    two["places"]["shop"]["look"] = "some other shop"
    say["script"] = [{**two, "scenes": two["scenes"][:1]}, two]  # the first answer leaves Otto out, whom the author chose
    two["scenes"][1]["cast"] = ["maya", "otto"]
    d2, ok = writer.script("", of="night-shift", cast=["maya", "otto"], slug="ep2")
    p2 = json.loads((d2 / "plan.json").read_text())
    assert ok and p2["idea"] == "Surprise me, with Maya and Otto" and p2["universe"]["episode"] == 2 and p2["universe"]["spark"]
    asked = seen["chat"][-2][2][1]["content"]
    assert "THE STORY SO FAR" in asked and "The machine speaks. Maya pays it." in asked and p2["universe"]["spark"][0] in asked
    assert "Otto ('otto') was chosen" in seen["chat"][-1][2][-1]["content"]
    assert engine.place_path(d2, p2, "shop").exists()  # the same picture, copied, not drawn
    # a guest who took the voice of someone in the cast, here or not, gets another: of the same kind, or any when that was the only one
    for mine, kind in (("bill", "male"), ("river", "")):
        p3 = copy.deepcopy(p2)
        p3["universe"]["cast"]["otto"]["voice"], p3["universe"]["voices"] = mine, ["lily", mine]
        p3["characters"]["ghost"] = {"name": "Ghost", "look": "pale", "voice": mine}
        other = universe.hold(p3)["characters"]["ghost"]["voice"]
        assert other not in ("lily", mine) and dice.VOICES[other].startswith(kind) and other not in dice.RETIRED and p3["characters"]["otto"]["voice"] == mine
    # a rewrite cannot change who they are
    say["revise"] = {"changes": ["Maya is blonde"], "set": {"characters": {"maya": {"name": "Maya", "look": "blonde"}}, "style": "oil painting"}, "scenes": {"0": {**p2["scenes"][0], "say": "It talks."}}}
    writer.revise(d2, engine.load(d2), "make Maya blonde")
    p2 = json.loads((d2 / "plan.json").read_text())
    assert p2["scenes"][0]["say"] == "It talks." and p2["characters"]["maya"]["look"].startswith("woman of 30") and p2["style"] == "claymation"
    # ideas for the next one
    say["pitch"] = {"pitches": [{"title": "Out of Milk", "idea": "Maya bets Otto he cannot find milk.", "cast": ["maya", "nobody"]}]}
    assert universe.pitch("night-shift")[0]["cast"] == ["maya"] and universe.view("night-shift")["pitches"][0]["title"] == "Out of Milk"
    with pytest.raises(SystemExit):
        writer.script("x", of="night-shift", cast=["nobody"], slug="ep3")
    with pytest.raises(SystemExit, match="idea"):
        writer.script(" ")
    # the universe gone, its episodes stay whole
    shutil.rmtree(tmp_path / "videos/night-shift")
    assert engine.check(d2, engine.load(d2), online=False) and not universe.every()


def test_universe_tools_over_mcp(studio, home):
    from ezv import mcp_server
    app = mcp_server.build()

    def tool(which, **a):
        r = asyncio.run(app.call_tool(which, a))
        assert not getattr(r, "is_error", getattr(r, "isError", False)), r
        return json.loads((r.content if hasattr(r, "content") else r[0] if isinstance(r, tuple) else r)[0].text)
    u = tool("ezv_universe", name="Night Shift", rules="r", mode="low")
    assert u["slug"] == "night-shift" and not u["running"] and u["error"] is None and u["usd"]["draw"] > 0
    assert tool("ezv_universe", slug="night-shift", change={"rules": "new"})["rules"] == "new"
    assert tool("ezv_universes")["episodes"] == 0
    for bad in (lambda: tool("ezv_universe", slug="nope"), lambda: tool("ezv_script", idea="x", universe="nope"), lambda: tool("ezv_script", idea="x", cast=["maya"]), lambda: tool("ezv_script")):
        with pytest.raises(Exception):
            bad()


def test_every_limit_holds_and_says_which_one_it_is(home, monkeypatch, capsys):
    from ezv import cli, mcp_server, universe
    w, month = config.workdir(), time.strftime("%Y-%m")
    old = w / "old"
    old.mkdir(parents=True)
    (old / "cost.log").write_text(f"{month}-01 10:00:00\timage a.jpg\t1.50000\n2020-01-01 10:00:00\timage b.jpg\t9.00000\n")  # from before spend.log
    cli.main(["limits", "--month", "3", "--universe", "2", "--video", "1.5"])
    assert "$1.50 spent (openrouter $1.50)" in (out := capsys.readouterr().out) and "$3.00 a month · $2.00 a universe · $1.50 a video" in out
    assert presets.resolve("high", "short")["max_cost"] == 1.5 and presets.resolve("high", "short", {"max_cost": 9})["max_cost"] == 9
    old.rename(w / "renamed")  # the same lines under another name are not spent again
    assert spend.summary()["spent"] == 1.5 and spend.summary()["months"] == {"2020-01": 9.0, month: 1.5}
    shutil.rmtree(w / "renamed")  # and a deleted video does not give its money back
    assert spend.summary()["spent"] == 1.5

    u = universe.create("Night Shift", type="story")
    a, b = w / "ep-a", w / "ep-b"
    for d in (a, b):
        d.mkdir()
        (d / "plan.json").write_text(json.dumps({"universe": {"slug": u["slug"]}}))
    api.log_cost(universe.folder(u["slug"]), "image face", 0.2), api.log_cost(a, "clip", 0.8, "fal")
    assert spend.summary()["by"] == {"openrouter": 1.7, "fal": 0.8}
    with pytest.raises(api.BudgetError, match="budget: clip .* this video to \\$1.80, over max_cost \\$1.50"):
        api.guard(a, 1.5, 1.0, "clip")
    with pytest.raises(api.Blocked, match="limit: clip .* take this month to \\$3.10, over your limit of \\$3.00 a month") as e:
        api.guard(w / "alone", 5, 0.6, "clip")
    assert api.blocked(str(e.value))["why"] == "month"
    shutil.rmtree(a)
    cli.main(["limits", "--month", "off"])
    with pytest.raises(api.Blocked, match="the universe “Night Shift” to \\$2.10, over its limit of \\$2.00") as e:  # the deleted episode counts
        api.guard(b, 5, 1.1, "clip")
    assert api.blocked(str(e.value))["why"] == "universe"
    universe.edit(u["slug"], {"limit": "2.5"})  # its own instead of the one for all
    api.guard(b, 5, 1.1, "clip")
    v = universe.view(u["slug"])
    assert (v["total_usd"], v["spent_usd"], v["limit"], v["own_limit"]) == (1.0, 0.2, 2.5, 2.5)
    universe.edit(u["slug"], {"limit": ""})
    assert universe.view(u["slug"])["limit"] == 2 and spend.room(b, 5) == 1.0
    shutil.rmtree(universe.folder(u["slug"])), time.sleep(1.1)
    assert universe.view(universe.create("Night Shift", type="story")["slug"])["total_usd"] == 0  # a new one of that name starts from nothing

    app = mcp_server.build()
    with pytest.raises(Exception, match="the person's to change"):
        asyncio.run(app.call_tool("ezv_universe", {"slug": u["slug"], "change": {"limit": 100}}))
    with pytest.raises(SystemExit, match="not an amount"):
        spend.set_limits(month="lots")


def test_a_run_past_a_limit_stops_before_it_pays_and_can_be_carried_on(home, monkeypatch, capsys):
    from ezv import mcp_server
    d, plan = writer.new("v", "explainer", "short", "low", seed=1)
    plan |= {"title": "T", "style": "s", "scenes": [{"show": "image", "say": "One two three four five.", "prompt": "a cat"}]}
    (d / "plan.json").write_text(json.dumps(plan))
    api.log_cost(d, "script", 0.5)
    spend.set_limits(month=0.5)
    monkeypatch.setattr(api, "call", lambda *a, **k: pytest.fail("paid"))
    monkeypatch.setattr(api, "balance", lambda: (10, None))
    with pytest.raises(api.Blocked, match="what is left to make") as e:
        engine.run(d, engine.load(d), ["images"])
    assert "this month $0.50 of $0.50" in capsys.readouterr().out
    (d / "job.json").write_text(json.dumps({"pid": 999999, "args": ["run", "v"]})), (d / "log.txt").write_text(f"…\n{e.value}\n")
    st = mcp_server.status("v")
    assert st["blocked"]["why"] == "month" and mcp_server._resume(d) == ["run", "v"] and mcp_server._limits(d) == [{"kind": "month", "name": time.strftime("%Y-%m"), "cap": 0.5, "used": 0.5}]
    assert "Budget: $0.20 for everything" in writer.brief(plan, "x", "", 0.2)  # the writer plans with what is really left


def test_calls_made_at_once_count_each_other(home, monkeypatch):
    d, real, paid = config.video_dir("v"), time.sleep, []
    monkeypatch.setattr(spend.time, "sleep", lambda s: real(min(s, 0.01)))

    def one(est, bill, cap):
        try:
            with api.paying(d, cap, est, "x"):
                real(0.05)
                api.log_cost(d, "x", bill)
                paid.append(bill)
        except api.BudgetError:
            pass

    def at_once(n, *a):
        ts = [threading.Thread(target=one, args=a) for _ in range(n)]
        [t.start() for t in ts], [t.join(20) for t in ts]
        assert not any(t.is_alive() for t in ts)
    at_once(8, 0.3, 0.3, 1.0)
    assert len(paid) == 3 and api.spent(d) == pytest.approx(0.9)  # before, all eight saw $0 spent and went ahead
    at_once(8, 0.3, 0.1, 2.0)  # estimates run high: the last ones wait for the real bills instead of giving up
    assert len(paid) == 11 and api.spent(d) == pytest.approx(1.7)
    with spend.locked():
        assert spend.holds() == {}


def test_another_process_counts_while_it_lives_and_a_clip_it_ordered_after_it(home, monkeypatch):
    d = config.video_dir("v")
    receipt = d / "clips" / "c.mp4.job"
    code = ("import sys, time\nfrom pathlib import Path\nfrom ezv import spend\nd, job = Path(sys.argv[1]), Path(sys.argv[2]) if sys.argv[2:] else None\n"
            "with spend.paying(d, None, 0.7, 'x', job=job):\n    job and (job.parent.mkdir(parents=True), job.write_text('{}'))\n    print('in', flush=True)\n    time.sleep(60)\n")
    used = lambda: [(round(x["used"], 2), round(x["held"], 2)) for x in spend.limits(d, 1.0)]
    for args, after in (([], (0, 0)), ([str(receipt)], (0.7, 0))):
        p = subprocess.Popen([sys.executable, "-c", code, str(d), *args], stdout=subprocess.PIPE, text=True, env=os.environ)
        assert p.stdout.readline() == "in\n"
        assert used() == [(0, 0.7)]
        p.kill(), p.wait()
        assert used() == [after]
    with pytest.raises(api.BudgetError, match="to \\$1.10"):
        api.guard(d, 1.0, 0.4, "y")
    receipt.unlink()  # fetched, or refused after all
    assert used() == [(0, 0)] and not spend.alive(0) and not spend.alive(-1) and spend.alive(os.getpid())


def test_a_voice_is_logged_at_its_bill(home, monkeypatch):
    d, asked = config.video_dir("v"), []

    def call(path, body=None, raw=False, heads=None, **k):
        if path == "/audio/speech":
            heads.update(call.heads)
            return b"mp3"
        asked.append(path)
        if len(asked) == 1:
            raise RuntimeError("HTTP 404 /generation: not found")
        return {"data": {"total_cost": 0.00123}}
    monkeypatch.setattr(api, "call", call), monkeypatch.setattr(api.time, "sleep", lambda s: None)
    call.heads = {"x-generation-id": "gen-1"}
    api.speech(d, {"model": "m", "input": "hi"}, d / "a.mp3", 0.02, 1.0, "tts a")
    assert asked == ["/generation?id=gen-1"] * 2 and spend.lines(d)[0][1:3] == ["tts a", 0.00123]
    call.heads = {}
    api.speech(d, {"model": "m", "input": "hi"}, d / "b.mp3", 0.02, 1.0, "tts b")
    assert spend.lines(d)[1][2] == 0.02 and len(asked) == 2  # nothing to ask by: the estimate
