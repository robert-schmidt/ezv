"""Offline checks: no network, no spend. `pytest` (or `python -m pytest`)."""
import asyncio
import json

import pytest

from ezv import api, config, dice, engine, presets, sources, writer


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
                assert len(d["cast"]) == d["speakers"] and len({c["voice"] for c in d["cast"]}) == d["speakers"]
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


def test_fewer_clip_seconds_are_bought():
    low, hi = presets.resolve("low", "short"), presets.resolve("high", "short")
    assert (low["video_res"], low["stretch"], low["tts_model"]) == ("480p", 1.25, "elevenlabs/eleven-flash-v2.5") and hi["stretch"] == 1.1
    assert engine.stretch({"settings": low}) == 1.25 and engine.stretch({"settings": low}, {"sound": True}) == 1.0
    need = 5.57  # the first short made: 6 s were bought for a 5.3 s line
    assert min(x for x in range(1, 16) if x >= need) == 6 and min(x for x in range(1, 16) if x >= need / 1.25) == 5
    scene = {"show": "video", "say": " ".join(["word"] * 40), "prompt": "p", "action": "a"}
    plan = {"settings": low | {"video_model": "x", "talk_model": "y"}, "scenes": [scene]}
    assert engine.estimate(plan)["clips"] < engine.estimate(plan | {"settings": plan["settings"] | {"stretch": 1}})["clips"]
    assert engine.still_usd("flux-x") == 0.03 and engine.still_usd("flux-x", 0.009) == 0.009 and engine.still_usd("flux-x") == 0.009  # learned
