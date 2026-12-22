"""The pipeline: a plan.json (the script, scene by scene) → voices, stills, AI clips, footage, music → a Remotion render.

Ported from the channel pipelines it grew out of (stdlib Python + ffmpeg + Remotion). Every asset is cached under the
video folder by a hash of its inputs, so editing one scene and re-running only remakes that scene, and a failed run
resumes where it stopped. Every paid call is checked against settings.max_cost first.

videos/<slug>/plan.json   the source of truth (ezv guide documents it)
  audio/ img/ clips/ footage/ sfx/   cached assets      cost.log   every $ spent      status.json   progress
  out/  video.mp4, captions.srt, description.txt, metadata.json, thumb*.jpg, cut*.mp4, QA sheets
"""
import base64
import difflib
import itertools
import json
import math
import random
import re
import shutil
import subprocess
import time
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import api, config, dice, fal, presets, spend
from .api import h, save, still_usd  # noqa: F401 (the writer and the universes have still_usd from here)

ACTOR = "alibaba/happywan"  # talk=acted: films a whole exchange, picture and speech together, 2 to 45 s in one take
TALK_AUDIO = ("heygen/heygen-avatar-6", "heygen/heygen-avatar-6-turbo")  # lip-sync models that take our own voice track
SCRIBE = "elevenlabs/scribe-v2"
SFX_MODEL = "bytedance-seed/seed-audio-1-0"
IMAGE_FALLBACK = "openai/gpt-image-2.5-sunburst"
NO_TEXT = " No text, captions, letters, logos or watermarks."
GAP, CHAPTER_GAP = 0.3, 0.9  # seconds of air after a take, and before a chapter
WRITER_CHAPTERS = re.compile(r"\n*^chapters:?\s*$|^\s*\(?\d{1,2}:\d{2}(?::\d{2})?\)?\s.*$", re.M | re.I)
SHOWS = {"image": [], "video": ["action"], "t2v": ["prompt"], "talk": ["say"], "footage": [], "card": ["text"], "title": ["text"],
         "stat": ["value", "label"], "chart": ["chart"]}
MOVING = ("video", "t2v", "talk", "footage")
DRAWN = ("image", "video", "talk")  # scenes that need a still (generated from 'prompt', or a 'file' / 'photo')
CAMERAS = {  # the move. name: words for an AI clip's prompt (stills get the same move locally, in Remotion)
    "push-in": "slow push in", "pull-out": "slow pull back", "pan-left": "slow pan left", "pan-right": "slow pan right", "tilt-up": "slow tilt up",
    "tilt-down": "slow tilt down", "drift": "gentle floating camera drift", "orbit": "slow orbit around the subject", "dolly-in": "smooth dolly in",
    "tracking": "tracking shot following the subject", "crane-up": "crane shot rising up", "handheld": "handheld camera, subtle shake",
    "static": "locked-off static camera", "crash-zoom": "fast crash zoom in"}
SHOTS = {  # the framing. name: words for the image or clip prompt
    "wide": "wide establishing shot", "medium": "medium shot", "close-up": "close-up, shallow depth of field", "extreme close-up": "extreme close-up, macro detail",
    "two-shot": "medium two-shot", "over-the-shoulder": "over-the-shoulder shot", "aerial": "aerial drone shot", "top-down": "top-down overhead shot"}
OLD_SHOTS = {"medium shot": "medium", "medium two-shot": "two-shot"}  # 'camera' held framings too, before 'shot'
GRAPHIC = ("card", "title", "stat", "chart")
TEXTY = re.compile(r"\blabell?(ed|ing|s)?\b|\bcaption(ed|s)?\b|\bannotat\w*|\b(text|sign|words?|banner|headline) (reading|that says|saying)\b", re.I)
TWO_ACTIONS = re.compile(r"\b(then|while|after which)\b", re.I)
POLISH_V = 1
PAUSE = {".": 0.50, "!": 0.50, "?": 0.50, ":": 0.40, ";": 0.40, ",": 0.20}
TONE = ("highpass=f=70,equalizer=f=250:t=q:w=1:g=-1.5,equalizer=f=3200:t=q:w=0.9:g=2,deesser=i=0.4:m=0.5:f=0.5:s=o,"
        "acompressor=threshold=-24dB:ratio=2.2:attack=15:release=180:makeup=3:knee=6,alimiter=limit=0.85:level=disabled")
BANNED = ("delve", "tapestry", "game[- ]?changer", "buckle up", "let's dive in", "in today's video", "it's important to note", "unlock",
          "navigate the landscape", "revolutioni[sz]e", "smash that like", "welcome back", "in this video")


def pmap(fn, items, workers=4):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(fn, items))


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def probe(f) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def spoken(text) -> str:  # strip [audio tags] and *stress* marks, for captions and word counts
    return re.sub(r"\s+", " ", re.sub(r"\[[^\]]*\]", "", str(text or "")).replace("*", "")).strip()


tok = lambda w: re.sub(r"[^a-z0-9']", "", w.lower())


# ---------- plan helpers ----------
def S(plan) -> dict:
    return plan["settings"]


def fps(plan) -> int:
    return int(S(plan).get("fps", 30))


def frame(plan) -> tuple[int, int]:  # the composition (short side 1080)
    return presets.size(S(plan)["aspect"])


def out_size(plan) -> tuple[int, int]:  # the delivered pixels
    w, hh = frame(plan)
    k = S(plan)["res"] / 1080
    return round(w * k / 2) * 2, round(hh * k / 2) * 2


def characters(plan) -> dict:
    return plan.get("characters") or {}


def cast_of(s) -> list:
    c = s.get("cast") or []
    return [c] if isinstance(c, str) else list(c)


def seen(plan) -> list:
    """The characters some picture still to be made shows (in its cast, or speaking on screen): only they need a portrait. One who is
    only heard, or only in the author's own files, costs nothing."""
    made = [s for s in plan["scenes"] if s.get("show") in DRAWN + ("t2v",) and not s.get("file") and not s.get("photo")]
    who = {c for s in made for c in cast_of(s) + [s.get("speaker") if s["show"] == "talk" else None]}
    return [c for c in characters(plan) if c in who]


def voice_of(plan, s) -> tuple[str, str, str]:
    """(tts model, voice, delivery) for a scene's speaker: a character's own voice, else the narrator's."""
    sp, chars = s.get("speaker") or "narrator", characters(plan)
    dice_cast = {c["id"]: c for c in (plan.get("dice") or {}).get("cast", [])}
    own = plan.get("narrator") if (plan.get("dice") or {}).get("narrator") == "plan" else None  # see writer.new
    if isinstance(own, dict) and own.get("voice") and sp not in chars and (sp == "narrator" or sp not in dice_cast):
        model = own.get("model") or S(plan)["tts_model"]
        return model, own["voice"], "" if "eleven" in model else own.get("delivery", "")  # ElevenLabs is not told it: no reason to voice again
    who = chars.get(sp) or dice_cast.get(sp) or plan.get("narrator") or dice_cast.get("narrator") or {}
    return who.get("model") or S(plan)["tts_model"], who.get("voice") or S(plan).get("voice") or "george", who.get("delivery", "")


def talk_own_voice(plan) -> bool:
    return S(plan).get("talk") == "lipsync" and S(plan)["talk_model"] in TALK_AUDIO


def is_lipsync(plan, s) -> bool:
    return s.get("show") == "talk" and S(plan).get("talk") in ("lipsync", "acted")


def acting(plan) -> bool:
    return S(plan).get("talk") == "acted"


def act_secs(plan, s) -> float:  # half seconds, with room to breathe: a line squeezed into its shot loses words
    return max(2.0, math.ceil(est_secs(plan, s) * 2 + 0.8) / 2)


def acts(plan) -> list:
    """talk=acted: the talk scenes that follow each other in one place are the shots of one take of up to 45 s, so the faces, the voices
    and the light hold from line to line, and the one who listens is there too."""
    out, last = [], None
    for s in plan["scenes"]:
        if s.get("show") == "talk":
            if not last or s.get("chapter") or s.get("place") != last.get("place") or sum(act_secs(plan, x) for x in [*out[-1], s]) > 45:
                out.append([])
            out[-1].append(s)
        last = s if s.get("show") == "talk" else None
    return out


def act_brief(d, plan, act) -> tuple[str, list]:
    """What the video model is told for one take, and the pictures it is shown: who is who and where things stand, said once; then every
    shot with its time, framing, acting and line, word for word. The form comes from 1-minute sketches made this way: a face, a side or
    an object that is not fixed at the top changes between shots."""
    chars, p, lang = characters(plan), place_of(plan, act[0]), S(plan).get("language") or "English"
    who = [c for c in dict.fromkeys(c for s in act for c in [s.get("speaker"), *cast_of(s)]) if c in chars]
    name = lambda c: chars[c].get("name") or c
    accent = "" if lang == "English" else "American|British|Australian|transatlantic"  # the voices are described for English speech
    timbre = lambda c: re.sub(rf"\b(?:{accent}),? ?", "", dice.about(chars[c].get("voice"))).strip(", ") if accent else dice.about(chars[c].get("voice"))
    out = ["CAST"] + [f"{name(c)} is the person in @Image{n}, with the same face, hair and clothes in every shot: {chars[c].get('look', '')}."
                      + (f" Voice: {v}." if (v := ", ".join(x for x in (timbre(c), chars[c].get("delivery")) if x)) else "") for n, c in enumerate(who, 1)]
    if p:
        out += ["SET", f"@Image{len(who) + 1} is the place, empty: {p['look']}. " + (f"{p['blocking']}. " if p.get("blocking") else "")
                + "Everyone keeps their side of the frame and every object stays where it is, in every shot."]
    out, t = out + ["SHOTS"], 0.0
    for s in act:
        a, t = t, t + act_secs(plan, s)
        how = ", ".join([*re.findall(r"\[([^\]]+)\]", s["say"]), *([s["delivery"]] if s.get("delivery") else [])])
        cam = CAMERAS.get(s.get("camera", ""), s.get("camera", ""))
        out.append(f"[{a:g}-{t:g} s] " + " ".join(x.rstrip(". ") + "." for x in (SHOTS.get(s.get("shot"), s.get("shot")) or "", s.get("prompt") or "", s.get("action") or "", cam and f"Camera: {cam}") if x)
                   + f' {name(s["speaker"])}, seen three-quarters with the lips in view, says in {lang}' + (f" ({how})" if how else "") + f': "{spoken(s["say"])}"')
    said = " ".join(s["say"] for s in act)
    pron = "; ".join(f'"{k}" sounds like "{v}"' for k, v in (plan.get("pron") or {}).items() if re.search(_pron_re(k), said))
    out += [f"SOUND: native {lang} speech at an unhurried pace. Every line is said once, whole, in this order, by the person named, while the others listen. "
            "Under it only the natural sound of the place. The last shot holds on the face for a moment after the last word." + (f" Say: {pron}." if pron else ""),
            f"LOOK: {style(plan)}. Plain, unlettered surroundings."]
    return "\n".join(out), [char_path(d, plan, c) for c in who] + ([place_path(d, plan, act[0]["place"])] if p else [])


def act_path(d, plan, act):
    text, refs = act_brief(d, plan, act)
    return d / "clips" / f"act_{h(text, *[r.name for r in refs], ACTOR, S(plan)['video_res'], S(plan)['aspect'], *[x for s in act for x in again(s)])}.mp4"

def voiced(plan, s) -> bool:  # narrated by our TTS (a HeyGen-voiced talk clip speaks for itself)
    return bool(s.get("say")) and not (is_lipsync(plan, s) and not talk_own_voice(plan))


def takes(plan) -> list:
    """Narration is voiced one take per paragraph (a chapter, or a run of one speaker) so the prosody is natural, then cut
    into per-scene clips on word timestamps."""
    out = []
    for s in plan["scenes"]:
        v = voiced(plan, s)
        if s.get("chapter") or not out or (v and out[-1] and voice_of(plan, out[-1][-1]) != voice_of(plan, s)):
            out.append([])
        if v:
            out[-1].append(s)
    return [t for t in out if t]


def _pron_re(k):
    return rf"(?<!\w){re.escape(k)}(?!\w)"


def apply_pron(plan, text):  # plan "pron": {"CUDA": "Cooda"}: the spoken form, for the TTS only
    for k, v in (plan.get("pron") or {}).items():
        text = re.sub(_pron_re(k), lambda m, v=v: v, text)
    return text


def unpron(plan, words):  # Scribe heard the spoken form: put the script's spelling back for the captions
    pron = {k: re.sub(r"[^a-z0-9' ]", "", v.lower()).split() for k, v in (plan.get("pron") or {}).items()}
    if pron:
        words = [w for w in words if w.get("type", "word") == "word" and w["word"].strip()]
    for k, v in pron.items():
        i, out = 0, []
        while i < len(words):
            seg = words[i:i + len(v)]
            if v and len(seg) == len(v) and all(tok(w["word"]) == t for w, t in zip(seg, v)):
                tail = re.search(r"[^\w]*$", seg[-1]["word"].strip())[0]
                out.append(seg[0] | {"word": k + tail, "end": seg[-1]["end"]})
                i += len(v)
            else:
                out.append(words[i])
                i += 1
        words = out
    return words


def polish(plan) -> int:
    return int(S(plan).get("polish") or 0)


def take_id(plan, take):
    say = " ".join(s["say"] for s in take)
    return h(*voice_of(plan, take[0]), *(s["say"] for s in take), *[f"{k}={v}" for k, v in sorted((plan.get("pron") or {}).items()) if re.search(_pron_re(k), say)])


def audio_path(d, plan, s):  # None for a scene without our narration
    for take in takes(plan):
        for k, x in enumerate(take):
            if x is s:
                return d / "audio" / f"{take_id(plan, take)}_{k:02d}{f'.v{POLISH_V}' if polish(plan) else ''}.wav"


def style(plan) -> str:
    return plan.get("style", "")


def places(plan) -> dict:
    return plan.get("places") or {}


def place_of(plan, s) -> dict:  # {} for a scene without a place
    p = places(plan).get(s.get("place"))
    return p if isinstance(p, dict) else {}


def place_path(d, plan, pid):  # the place, empty: drawn once and passed with every scene set there
    return d / "img" / f"place_{pid}_{h(places(plan)[pid].get('look', ''), style(plan), S(plan)['aspect'])}.jpg"


def ref_of(plan, s):
    """The earlier scene whose still this one is drawn after (the plan's 'ref', a scene number): for a recurring subject that is not a
    character. ponytail: not derived for scenes sharing a place and cast; the place picture and the portraits already hold those, and
    a third reference made near-copies of the first still (tested 2026-12-12)."""
    sc = plan["scenes"]
    me = next((i for i, x in enumerate(sc) if x is s), len(sc))
    return sc[s["ref"]] if isinstance(s.get("ref"), int) and 0 <= s["ref"] < me else None


def blocking(plan, s) -> str:
    """Who stands where in the scene's place: said only when two or more of the cast are in the picture, or the absent ones get drawn."""
    return place_of(plan, s).get("blocking", "") if len([c for c in cast_of(s) if c in characters(plan)]) > 1 else ""


def norm(plan) -> dict:
    """Mechanical fixes, so no LLM round is spent on them: a framing written in 'camera' moves to 'shot'; graphics have neither."""
    for s in plan.get("scenes") or []:
        if not isinstance(s, dict):
            continue
        for k in ("camera", "shot"):
            if isinstance(s.get(k), str):
                s[k] = OLD_SHOTS.get(s[k], s[k])
        if s.get("camera") in SHOTS:
            s.setdefault("shot", s.pop("camera"))
            s.pop("camera", None)
        if s.get("show") in GRAPHIC:
            s.pop("camera", None), s.pop("shot", None)
    return plan


def char_path(d, plan, cid):
    c = characters(plan)[cid]
    if c.get("ref"):
        return (d / c["ref"]) if not Path(c["ref"]).is_absolute() else Path(c["ref"])
    return d / "img" / f"char_{cid}_{h(c.get('look', ''), style(plan))}.png"


def again(s) -> list:  # 'redo': a number to raise when a picture should be made once more from the same words
    return [f"redo {s['redo']}"] if s.get("redo") else []


def img_path(d, plan, s):
    if s.get("file"):
        return d / s["file"]
    refs = [char_path(d, plan, c).name for c in cast_of(s) if c in characters(plan)]
    r = ref_of(plan, s)
    key = lambda *more: d / "img" / f"{h(s.get('prompt', ''), style(plan), S(plan)['aspect'], S(plan)['image_model'], *refs, *more)}.jpg"
    tail = ([img_path(d, plan, r).name] if r else []) + again(s)
    f = key(*([s["shot"]] if s.get("shot") else []), *([place_path(d, plan, s["place"]).name, blocking(plan, s)] if place_of(plan, s) else []), *tail)
    old = key(*tail)  # a still from before the framing was part of the key stays in use (and so does the clip paid for from it)
    return old if old.exists() and not f.exists() else f


def clip_path(d, plan, s):
    vm, vr = S(plan)["video_model"], S(plan)["video_res"]
    cam = s.get("camera", "")
    if s["show"] == "t2v":
        more = ([s["shot"]] if s.get("shot") else []) + ([place_of(plan, s).get("look", "")] if place_of(plan, s) else []) + again(s)
        return d / "clips" / f"t2v_{h(s['prompt'], s.get('action', ''), cam, style(plan), vm, vr, S(plan)['aspect'], *more)}.mp4"
    if s["show"] == "talk" and acting(plan):  # its shot of the take
        act = next(a for a in acts(plan) if any(x is s for x in a))
        return (f := act_path(d, plan, act)).with_name(f"{f.stem}_{next(k for k, x in enumerate(act) if x is s):02d}.mp4")
    if s["show"] == "talk":
        return d / "clips" / f"talk_{h(img_path(d, plan, s).name, s['say'], S(plan)['talk_model'], *voice_of(plan, s))}.mp4"
    return d / "clips" / f"{h(img_path(d, plan, s).name, s.get('action', ''), cam, vm, vr)}.mp4"


# ---------- footage (real, licensed): see sources.py for search; this cuts what the plan names ----------
def sec(t) -> float:
    return sum(float(x) * 60 ** i for i, x in enumerate(reversed(str(t).split(":"))))


def parts(spec):
    return spec if isinstance(spec, list) else [spec]


def shots(f, thresh=0.3):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(f), "-vf", f"select='gt(scene,{thresh})',showinfo", "-an", "-f", "null", "-"],
                       capture_output=True, text=True)
    return [float(t) for t in re.findall(r"pts_time:([\d.]+)", r.stderr)]


def footage(d, plan, spec, x=0.5):
    """A footage spec → a clip cropped to the plan's frame (x: where to crop a wide source for a tall frame, 0-1), muted unless it is
    a file in the video folder (the author's own: a scene's "sound" plays it). A string is such a file; a dict {"yt": id|URL | "url": direct file, "from", "to", "licence"?, "crop"?} or a
    list of them is fetched section by section (yt-dlp / ffmpeg over HTTP) and cached in footage/."""
    W, H = frame(plan)
    if isinstance(spec, str):
        src = d / spec
        f = d / "footage" / f"file_{h(spec, W, H, x, src.stat().st_mtime if src.exists() else 0, 'sound')}.mp4"
        if not f.exists():
            f.parent.mkdir(exist_ok=True)
            ff("-i", src, "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}:(iw-{W})*{x}:(ih-{H})/2,fps={fps(plan)},setsar=1",
               "-c:a", "aac", "-b:a", "160k", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", f)
        return f
    f = d / "footage" / f"src_{h(json.dumps(spec, sort_keys=True), W, H, x)}.mp4"
    if f.exists():
        return f
    f.parent.mkdir(exist_ok=True)
    vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}:(iw-{W})*{x}:(ih-{H})/2,fps={fps(plan)},setsar=1"
    done = []
    for k, c in enumerate(parts(spec)):
        a, b, part = sec(c.get("from", 0)), sec(c["to"]), f.with_name(f"{f.stem}_{k}n.mp4")
        enc = ["-vf", "scale=iw*sar:ih,setsar=1," + (f"crop={c['crop']}," if c.get("crop") else "") + vf,
               "-an", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", str(part)]
        if c.get("url"):  # a direct file (Commons, archive.org): ffmpeg reads only the section over HTTP
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-user_agent", api.UA, "-ss", str(a), "-to", str(b), "-i", c["url"], *enc], check=True)
        else:
            for old in f.parent.glob(f"{f.stem}_{k}.*"):
                old.unlink()
            url = c["yt"] if "/" in c["yt"] else f"https://www.youtube.com/watch?v={c['yt']}"
            for attempt in range(3):
                if subprocess.run(["yt-dlp", "-q", "--no-warnings", "-f", "bv*[height<=1080]/b[height<=1080]/b", "--force-keyframes-at-cuts",
                                   "--download-sections", f"*{a}-{b}", "-o", str(f.parent / f"{f.stem}_{k}.%(ext)s"), url]).returncode == 0:
                    break
                time.sleep(5 * (attempt + 1))
            else:
                raise SystemExit(f"yt-dlp couldn't fetch {url} {a}-{b}s")
            raw = next(f.parent.glob(f"{f.stem}_{k}.*"))
            ff("-i", raw, *enc)
            raw.unlink()
        for t in (t for t in shots(part) if t < 0.4 or t > b - a - 0.4):
            print(f"  ! {c.get('yt') or c['url'][-40:]} {a}-{b}s: shot change {t:.2f}s in; move '{'from' if t < 0.4 else 'to'}' past it")
        done.append(part)
    lst = f.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.name}'\n" for p in done))
    tmp = f.with_name("tmp_" + f.name)
    ff("-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", tmp)
    for p in [lst, *done]:
        p.unlink()
    tmp.replace(f)
    return f


def spec_errs(d, where, spec, yt_max):
    if not spec:
        return [f"{where}: needs 'src' (yt/url clips), 'file' or a 'query' to search"]
    if isinstance(spec, str):
        return [] if (d / spec).is_file() else [f"{where}: {spec} not found in the video folder"]
    errs = []
    for c in parts(spec):
        lic, dur = c.get("licence", ""), sec(c.get("to", 0)) - sec(c.get("from", 0))
        if not (c.get("yt") or c.get("url")) or dur <= 0:
            errs.append(f"{where}: each clip needs 'yt' or 'url' and from < to")
        elif c.get("url") and not lic:
            errs.append(f"{where}: {c['url'][:60]} needs its 'licence' (Public domain, CC0, CC BY …)")
        elif re.search(r"\b(NC|ND)\b", lic):
            errs.append(f"{where}: licence '{lic}' not usable (NonCommercial / NoDerivatives)")
        elif c.get("yt") and not lic and dur > yt_max:
            errs.append(f"{where}: {dur:.1f}s of a standard-licence YouTube video: max {yt_max}s (credited), or use an openly licensed source")
    return errs


def spec_len(d, spec):
    if isinstance(spec, str):
        return probe(d / spec) if (d / spec).is_file() else 0
    return sum(sec(c.get("to", 0)) - sec(c.get("from", 0)) for c in parts(spec))


def fetch(d, plan):
    """Download every footage clip the plan names and tile a frame of each into out/footage_*.jpg."""
    todo = [(s.get("src") or s.get("file"), s.get("x", 0.5)) for s in plan["scenes"] if s.get("show") == "footage"]
    todo = list({json.dumps(t, sort_keys=True): t for t in todo}.values())
    if not todo:
        return
    files = pmap(lambda t: footage(d, plan, *t), todo, workers=3)
    out, tmp = d / "out", d / "out" / "fframes"
    tmp.mkdir(parents=True, exist_ok=True)
    for old in tmp.glob("*.jpg"):
        old.unlink()
    for i, f in enumerate(files):
        ff("-ss", f"{probe(f) / 2:.2f}", "-i", f, "-frames:v", "1", "-vf", "scale=320:320:force_original_aspect_ratio=decrease", tmp / f"{i:03d}.jpg")
    ff("-i", tmp / "%03d.jpg", "-vf", f"tile=4x{min(4, -(-len(files) // 4))}", "-q:v", "3", out / "footage_%02d.jpg")
    print(f"footage ✓ {len(files)} clips, {sum(map(probe, files)):.0f}s → out/footage_*.jpg")


# ---------- estimates and checks ----------
def wpm(plan) -> float:
    return 150 if "eleven" in S(plan)["tts_model"] else 160


def est_secs(plan, s) -> float:
    return s.get("secs") or len(spoken(s.get("say", "")).split()) / wpm(plan) * 60 * 1.1 + 0.3


def stretch(plan, s=None) -> float:
    """How far an AI clip may be slowed to cover its scene (settings.stretch); a clip that keeps its own sound is never slowed."""
    return 1.0 if s and s.get("sound") else max(1.0, float(S(plan).get("stretch") or 1))


def buys(plan, s, secs) -> float:
    """The seconds of AI clip bought for a scene of secs: the model sells whole lengths, and one a little short is slowed to fit."""
    durs = [x for x in (api.model("video", S(plan)["video_model"]).get("supported_durations") or [5]) if x > 0] or [5]
    return min([x for x in durs if x >= (secs + GAP) / stretch(plan, s)] or [max(durs)])


def act_buys(plan, a) -> int:
    return min(45, math.ceil(sum(act_secs(plan, s) for s in a)))


def t2v_refs(d, plan, s) -> list:
    """What keeps a recurring face and place in a clip made from words."""
    return [char_path(d, plan, c) for c in cast_of(s) if c in characters(plan)] + ([place_path(d, plan, s["place"])] if place_of(plan, s) else [])


def clip_usd_s(st) -> float:
    """$ per second of AI clip with these settings, at the model's own resolution nearest to settings.video_res."""
    m = api.model("video", st["video_model"])
    return api.video_usd_s(m, api.video_res(m, st["video_res"])) or 0.12


def talk_usd_s(st) -> float:
    """$ per second of a character talking on screen (settings.talk: acted, else lip-sync)."""
    m = api.model("video", ACTOR if st.get("talk") == "acted" else st["talk_model"])
    return api.video_usd_s(m, api.video_res(m, st["video_res"]) if st.get("talk") == "acted" else "1080p") or 0.1


def estimate(plan, d=None) -> dict:
    """$ by kind, before anything is spent (actuals land in cost.log). With the video's folder d, only what is not made yet:
    after an edit that is the price of the edit, because everything left alone is in the cache."""
    st, sc, root = S(plan), plan["scenes"], d or Path(".")
    need = (lambda f: True) if d is None else (lambda f: not f.exists())
    vm, am = api.model("video", st["video_model"]), api.model("video", ACTOR)
    usd_s = clip_usd_s(st)
    talk_s = talk_usd_s(st)
    pic = {f.name for s in sc if s.get("show") in DRAWN and not s.get("file") and not s.get("photo") and need(f := img_path(root, plan, s))}
    sets = [p for p in places(plan) if any(s.get("place") == p and s.get("show") in DRAWN + ("t2v",) for s in sc) and need(place_path(root, plan, p))]
    faces = [c for c in seen(plan) if not characters(plan)[c].get("ref") and need(char_path(root, plan, c))]  # one with a picture of its own is not drawn
    img_usd = still_usd(st["image_model"])
    clips = sum(buys(plan, s, est_secs(plan, s)) * usd_s + api.pictures_usd(vm, 1 if s["show"] == "video" else len(t2v_refs(root, plan, s)))
                for s in sc if s.get("show") in ("video", "t2v") and need(clip_path(root, plan, s)))
    talk = (sum(act_buys(plan, a) * talk_s + api.pictures_usd(am, len(act_brief(root, plan, a)[1])) for a in acts(plan) if need(act_path(root, plan, a))) if acting(plan) else
            talk_s * sum(math.ceil(max(2, est_secs(plan, s))) for s in sc if is_lipsync(plan, s) and need(clip_path(root, plan, s))))
    said = [t for t in takes(plan) if need(root / "audio" / f"{take_id(plan, t)}.mp3")]  # a take is paid for whole: one changed line reads its paragraph again
    cues = {s["sfx"] for s in sc if s.get("sfx") and need(root / "sfx" / f"{h(s['sfx'])}.mp3")} if st.get("sfx") else ()
    out = {"images": (len(pic) + len(faces) + len(sets)) * img_usd, "clips": clips, "lipsync": talk,
           "voice": sum(len(s["say"]) for t in said for s in t) * api.tts_usd_char(st["tts_model"]) + 0.01 * len(said),
           "sfx": 0.02 * len(cues),
           "thumbs": img_usd * sum(isinstance(t, str) and need(root / "out" / f"thumb{i + 1}.full.jpg") for i, t in enumerate((plan.get("thumbnails") or [])[:st.get("thumbs", 0)]))}
    out["total"] = sum(out.values())
    return {k: round(v, 4) for k, v in out.items()}


def models(plan) -> dict:
    """{kind of cost in an estimate: (kind of model, the model)}"""
    st = S(plan)
    return {"images": ("image", st["image_model"]), "thumbs": ("image", st["image_model"]), "clips": ("video", st["video_model"]),
            "lipsync": ("video", ACTOR if st.get("talk") == "acted" else st["talk_model"]), "voice": ("speech", st["tts_model"]), "sfx": ("speech", SFX_MODEL)}


def payers(plan, est) -> dict:
    """{provider: $} of an estimate, by who is asked first for each part of it."""
    out = {}
    for k, of in models(plan).items():
        if est.get(k):
            out[api.first(*of)] = round(out.get(api.first(*of), 0) + est[k], 4)
    return out


def scenes(d, plan) -> list:
    """Scene by scene, what is made (paths inside the video folder) and what a run would still make: what an editor shows beside each
    scene, and how it says what an edit will cost before it is paid for."""
    rel = lambda f: f.relative_to(d).as_posix() if f and f.exists() and f.is_relative_to(d) else None
    out = []
    for i, s in enumerate(plan["scenes"]):
        still = img_path(d, plan, s) if s.get("show") in DRAWN else None
        clip = clip_path(d, plan, s) if s.get("show") in ("video", "t2v") or is_lipsync(plan, s) else None
        made = {"voice": audio_path(d, plan, s) if voiced(plan, s) else None, "picture": None if s.get("file") or s.get("photo") else still, "clip": clip}
        out.append({"n": i, "still": rel(still), "clip": rel(clip), "todo": [k for k, f in made.items() if f and not f.exists()]})
        if clip and clip.exists() and (qa := clip.with_suffix(".qa.json")).exists() and (bad := json.loads(qa.read_text())):
            out[-1]["problems"] = bad  # what the look at the finished clip found (clips())
    return out


def check(d, plan, online=True, stops=None) -> bool:
    """Validate the plan; print the mix, length, cost estimate and lint warnings. Errors make it fail. stops: a list that takes what only
    the person can lift (their limits), when nothing is wrong with the plan itself."""
    errs, warns, st, sc = [], [], S(plan), plan["scenes"]
    cfg, pl, beats = config.load(), places(plan), plan.get("beats") or []
    mine = {m.get("file") for m in plan.get("material") or [] if isinstance(m, dict)}  # the author's own files (`--use`)
    unsourced = not st.get("research") and not (d / "research.md").exists()
    if not sc:
        errs.append("plan has no scenes")
    for i, s in enumerate(sc):
        show = s.get("show")
        E = lambda m, i=i: errs.append(f"scene {i}: {m}")
        if show not in SHOWS:
            E(f"show must be one of {', '.join(SHOWS)}")
            continue
        errs += [f"scene {i}: {show} needs '{k}'" for k in SHOWS[show] if not s.get(k)]
        if not s.get("say") and not s.get("secs"):
            E("needs 'say' (narration or dialogue) or 'secs' (a silent beat)")
        if st.get("words") in ("none", "text") and (show == "talk" or s.get("say")):  # the author chose: nobody speaks
            E(f"nobody speaks in this video (words: {st['words']}): " + ("show them without a talk scene" if show == "talk" else "no 'say', give 'secs'"))
        if st.get("words") == "none" and (s.get("text") or s.get("chapter") or show in ("card", "title")):
            E("no words on screen in this video (words: none): no 'text', 'chapter', card or title")
        if st.get("moving", 0) >= 1 and show == "image":
            E("every scene moves in this video (moving 1): make it a video ('file' + 'action' brings the author's picture to life; "
              "'ref' + 'prompt' + 'action' moves a change drawn from it)")
        if show in DRAWN and not (s.get("prompt") or s.get("file") or s.get("photo")):
            E(f"{show} needs 'prompt' (or 'file' / 'photo')")
        if s.get("file") and not (d / s["file"]).is_file():
            E(f"file {s['file']} not found in the video folder")
        if show == "footage" and not (s.get("src") or s.get("file") or s.get("query")):
            E("footage needs 'src', 'file' or 'query'")
        if show == "footage" and (s.get("src") or s.get("file")):
            errs += spec_errs(d, f"scene {i}", s.get("src") or s.get("file"), cfg["yt_max_secs"])
        if show == "footage" and not s.get("credit") and not s.get("query") and s.get("file") not in mine:  # the author's own needs none
            E("footage needs a 'credit' (who made it, and the licence)")
        sp = s.get("speaker")
        if sp and sp != "narrator" and sp not in characters(plan) and sp not in {c["id"] for c in (plan.get("dice") or {}).get("cast", [])}:
            E(f"speaker '{sp}' is not 'narrator' or a character")
        for c in cast_of(s):
            if c not in characters(plan):
                E(f"cast '{c}' is not in plan.characters")
        if show == "talk" and not (sp and sp in characters(plan)):
            E("talk needs 'speaker' = a character id (who is on screen talking)")
        if s.get("camera") and s["camera"] not in CAMERAS:
            warns.append(f"scene {i}: camera '{s['camera']}' unknown (one of {', '.join(CAMERAS)}): used as written in the clip prompt")
        if s.get("shot") and s["shot"] not in SHOTS:
            warns.append(f"scene {i}: shot '{s['shot']}' unknown (one of {', '.join(SHOTS)}): used as written in the prompt")
        r = sc[s["ref"]] if isinstance(s.get("ref"), int) and 0 <= s["ref"] < i else None
        if isinstance(s.get("ref"), int) and not (r and r.get("show") in DRAWN and (r.get("prompt") or r.get("file"))):
            E("'ref' must be the number of an earlier scene with a still (generated, or your own picture)")
        if show == "talk" and ({s.get("file")} | {characters(plan).get(c, {}).get("ref") for c in [sp, *cast_of(s)]}) & mine:
            E("a talk scene cannot show your own picture: ezv does not make the people in it speak")
        if s.get("place") and s["place"] not in pl:
            E(f"place '{s['place']}' is not in plan.places")
        if show in ("video", "t2v") and (m := TWO_ACTIONS.search(s.get("action", ""))):
            warns.append(f"scene {i}: two actions in one clip ('{m[0]}'): a video model does one well, so split the scene or drop one")
        if show in DRAWN + ("t2v",) and (m := TEXTY.search(s.get("prompt", ""))):
            warns.append(f"scene {i}: the prompt asks for words in the picture ('{m[0]}'): image models garble them, put them on a card, 'kicker' or 'lower'")
        if show in ("stat", "chart") and unsourced:
            warns.append(f"scene {i}: a number with no research behind it (research is off): check it yourself or drop the scene")
        if show == "chart":
            c = s["chart"]
            if len(c.get("labels", [])) != len(c.get("values", [])) or not c.get("values"):
                E("chart needs labels and values of the same length")
            if not (s.get("source") or c.get("source")):
                warns.append(f"scene {i}: chart without a 'source'")
        if show == "talk" and acting(plan) and (n := len(spoken(s.get("say", "")).split())) > 15:
            warns.append(f"scene {i}: {n} words in one acted shot: over ~12 the actor hurries or drops some, so split the line over two shots")
        if show == "stat" and not s.get("source"):
            warns.append(f"scene {i}: stat without a 'source'")
        n = len(spoken(s.get("say", "")).split())
        if show in ("video", "t2v") and n > 40:
            warns.append(f"scene {i}: {n} words over one AI clip (~{n / wpm(plan) * 60:.0f} s): split it so the picture changes")
    if acting(plan) and config.denied(ACTOR):
        errs.append(f"talk=acted films with {ACTOR}, which your config does not allow (deny_models): set talk to lipsync or still")
    for cid, c in characters(plan).items():
        if not (c.get("look") or c.get("ref")):
            errs.append(f"character '{cid}' needs a 'look' (or a 'ref' image)")
    if (plan.get("universe") or {}).get("chosen") and sc:  # the author picked who is in this episode
        there = {c for s in sc for c in [*cast_of(s), s.get("speaker")]}
        errs += [f"{c.get('name', cid)} ('{cid}') was chosen for this episode, and no scene has them: put them in a scene's 'cast'" for cid, c in plan["universe"]["cast"].items() if cid not in there]
    for k in ("title", "style"):
        if not plan.get(k):
            errs.append(f"plan missing '{k}'")
    errs += [f"place '{pid}' needs a 'look' (the set: what is there, and the light)" for pid, p in pl.items() if not (isinstance(p, dict) and p.get("look"))]
    if beats and not all(isinstance(b, dict) and b.get("point") for b in beats):
        errs.append("beats: each is {\"point\": one sentence, \"link\": because | but | therefore | then}")
    elif beats:  # the outline holds only if the scenes are made to follow it
        ok = lambda b: isinstance(b, int) and not isinstance(b, bool) and 0 <= b < len(beats)
        if bad := [str(i) for i, s in enumerate(sc) if not ok(s.get("beat"))]:
            errs.append(f"scene {', '.join(bad)}: needs 'beat' (0-{len(beats) - 1}): the beat it shows")
        errs += [f"beat {n} ('{str(b['point'])[:40]}') has no scene: show it or cut the beat" for n, b in enumerate(beats) if n not in {s.get("beat") for s in sc}]
        loose = [str(n) for n, b in enumerate(beats) if n and b.get("link") not in ("because", "but", "therefore")]
        if len(loose) > len(beats) / 2 and plan.get("type") not in ("tutorial", "listicle"):
            warns.append(f"beats {', '.join(loose)} only follow the one before ('then'): link them with because / but / therefore, or cut them")
        if not (isinstance(plan.get("logic"), dict) and plan["logic"].get("answer")):
            warns.append("no logic.answer: the one sentence the video leaves the viewer with")
    elif sc:
        warns.append("no 'beats': outline the argument before the scenes (ezv guide), so each scene follows from the one before")
    for n, c in enumerate(plan.get("cutdowns") or [], 1):
        if not (isinstance(c, dict) and c.get("scenes") and all(isinstance(i, int) and 0 <= i < len(sc) for i in c["scenes"])):
            errs.append(f"cutdown {n}: 'scenes' must list scene numbers 0-{len(sc) - 1}")
    for n, t in enumerate(plan.get("thumbnails") or [], 1):
        if not isinstance(t, str) and not (isinstance(t, dict) and isinstance(t.get("scene"), int) and 0 <= t["scene"] < len(sc) and sc[t["scene"]].get("show") in DRAWN):
            errs.append(f"thumbnail {n}: a prompt, or {{\"scene\": the number of a scene with a still (image, video, talk), \"text\": 2-4 words}}")
    for k in ("title", "description", "style", "outro"):  # text fields the render prints as-is
        if plan.get(k) is not None and not isinstance(plan[k], str):
            errs.append(f"'{k}' must be a string (a scene goes in 'scenes')")
    if st.get("chapters") and sc and not sc[0].get("chapter"):
        warns.append("long video: scene 0 should start a chapter (YouTube needs chapter 0:00)")
    warns += [f"your file {m} is not in any scene" for m in sorted(mine - {s.get("file") for s in sc})]  # each is there to be seen
    # length, mix, rhythm
    secs = sum(est_secs(plan, s) for s in sc)
    lo, hi = st["length"] * 0.75, st["length"] * 1.3
    if not lo <= secs <= hi:
        warns.append(f"~{secs:.0f} s of video for a {st['length']} s target: {'add' if secs < lo else 'cut'} narration")
    moving = sum(1 for s in sc if s.get("show") in MOVING) / max(len(sc), 1)
    avg = secs / max(len(sc), 1)
    if avg > (6 if st["aspect"] in ("9:16", "4:5") else 9):
        warns.append(f"scenes average {avg:.1f} s: cut more often so the picture keeps changing")
    if sc and sc[0].get("show") not in MOVING + ("card", "title") and not sc[0].get("file"):  # the author's own picture may open it
        warns.append("scene 0 is a still: open on motion (video, t2v, footage) so the first second moves")
    # script lints
    meta = json.dumps({k: v for k, v in plan.items() if k not in ("scenes", "dice", "settings", "revision")})
    for pat in BANNED:
        hits = [i for i, s in enumerate(sc) if re.search(rf"\b{pat}", s.get("say", ""), re.I)]
        if hits or re.search(rf"\b{pat}", meta, re.I):
            warns.append(f"cliché '{pat}'" + (f" in scene {', '.join(map(str, hits))}" if hits else " in the title/description"))
    if not errs:
        said = {voice_of(plan, s)[1]: s for s in sc if voiced(plan, s) and "eleven" in voice_of(plan, s)[0] and not audio_path(d, plan, s).exists()}
        errs += [f"there is no voice '{v}' (`ezv options voices`; ezv_options): {s.get('speaker') or 'the narrator'} needs another" for v, s in said.items() if not dice.known(v)]
        n, speaks = plan.get("narrator"), voice_of(plan, {})[1]
        if isinstance(n, dict) and n.get("voice") not in (None, speaks) and "narrator" not in characters(plan):
            warns.append(f"the plan's narrator is '{n['voice']}' and '{speaks}' is who speaks (the plan is from before 0.10.1): `ezv revise` with the voice you want")
    warns += speech_lint(plan) + (frame_lint(plan) if not errs else [])
    est, left, spent = estimate(plan), estimate(plan, d), api.spent(d)
    kinds = lambda e: ", ".join(f"{k} ${v:.2f}" for k, v in e.items() if k != "total" and v)
    print(f"{plan.get('title', '?')}  [{st['format']} {st['aspect']} {st['res']}p · {st['mode']}]")
    print(f"  {len(sc)} scenes · ~{secs:.0f} s · moving {moving:.0%} (aim {st['moving']:.0%}) · avg {avg:.1f} s/scene · "
          f"{len(takes(plan))} voice takes · {len(characters(plan))} characters")
    print(f"  est. cost ${est['total']:.2f} ({kinds(est)}) · budget ${st['max_cost']:.2f} · spent so far ${spent:.2f}")
    if left["total"] < est["total"]:  # some of it is made: what a run costs from here
        print(f"  left to pay ${left['total']:.2f}" + (f" ({kinds(left)})" if kinds(left) else "") + ": the rest is already made and is not paid for again")
    if spent + left["total"] > st["max_cost"] + 0.005:
        errs.append(f"${left['total']:.2f} to pay" + (f" on top of ${spent:.2f} spent" if spent >= 0.005 else "") + f" > max_cost ${st['max_cost']:.2f}: "
                    "turn some video/t2v/talk scenes into images, shorten, or raise --max-cost")
    with spend.locked():
        wide = spend.limits(d)  # the universe's and the month's
    if wide:
        print("  limits: " + " · ".join(f"{'“' + x['name'] + '”' if x['kind'] == 'universe' else 'this month'} ${x['used'] + x['held']:.2f} of ${x['cap']:.2f}" for x in wide))
    mine_ = [spend.over(x | {"used": x["used"] + x["held"]}, left["total"], "what is left to make") for x in wide
             if left["total"] and x["used"] + x["held"] + left["total"] > x["cap"] + 0.005]
    errs += [f"{mid} is not to be had at fal, and OpenRouter is off: pick another model, or switch OpenRouter on" for k, (kind, mid) in models(plan).items()
             if left.get(k) and config.providers() and not api.routes(kind, mid)]
    if online and left["total"]:
        owed, have = payers(plan, left), {}
        for who in config.providers() or ["openrouter"]:
            try:
                have[who], cap = api.balance() if who == "openrouter" else (fal.balance(), None)
            except Exception as e:
                print(f"  ! couldn't read the {api.NAME[who]} balance: {str(e)[:120]}")
                continue
            print(f"  {api.NAME[who]} balance " + (f"${have[who]:.2f}" if have[who] is not None else "not readable with this key") + (f" · key cap ${cap:.2f} left" if cap is not None else "")
                  + (f" · pays about ${owed[who]:.2f} of this" if len(config.providers()) > 1 and owed.get(who) else ""))
            if cap is not None and cap < owed.get(who, 0):  # ponytail: a warning, the estimate runs high; past the limit OpenRouter stops the run (api.Blocked)
                warns.append(f"the OpenRouter key's own spending limit has ${max(cap, 0):.2f} left, less than this needs: it stops midway unless "
                             "you raise it at openrouter.ai/settings/keys (what is made by then is kept)")
        for who, usd in owed.items():
            if (lacks := usd - have[who] if have.get(who) is not None else 0) > 0:
                other = next((x for x in have if x != who and config.load()["fallback"]), None)  # ponytail: counted at this one's prices, the other's may differ
                if other and (have[other] is None or have[other] - owed.get(other, 0) >= lacks):
                    warns.append(f"{api.NAME[who]} has ${have[who]:.2f} left and would be asked for about ${usd:.2f}: {api.NAME[other]} makes the rest")
                else:
                    mine_.append(f"credit: {api.NAME[who]} has ${have[who]:.2f} left and this takes about ${usd:.2f} there. Add credit"
                                 + (f" (or on {api.NAME[other]}, which makes what {api.NAME[who]} cannot)" if other else ""))
        credit = have.get("openrouter")
        if left.get("lipsync") and not acting(plan) and credit is not None and credit < 15 and api.first("video", st["talk_model"]) == "openrouter":  # ponytail: observed threshold (refused at $11.7), OpenRouter doesn't publish it
            warns.append(f"lip-sync: OpenRouter reserves a worst-case amount per avatar job and may refuse it at ${credit:.2f} credit "
                         "(those lines then play as animated portraits); ~$15+ credit avoids it")
    if stops is not None and not errs:
        stops += mine_
    errs += mine_
    for w in warns:
        print("  !", w)
    for e in errs:
        print("  ✗", e)
    return not errs


def frame_lint(plan) -> list:
    """Continuity of the frames (warnings): a style that asks for words, a place with people and no seating plan, a place opened on a
    close-up, a two-person framing with one person in the cast, three scenes in a row framed the same."""
    out, sc = [], plan["scenes"]
    if m := TEXTY.search(style(plan)):
        out.append(f"the style asks for words in the picture ('{m[0]}'): every still is told 'no text', so the model garbles them")
    for pid, p in places(plan).items():
        mine = [(i, s) for i, s in enumerate(sc) if s.get("place") == pid]
        people = {c for _, s in mine for c in cast_of(s) + ([s["speaker"]] if s.get("show") == "talk" and s.get("speaker") else [])}
        if len(people) > 1 and not p.get("blocking"):
            out.append(f"place '{pid}' holds {len(people)} people and has no 'blocking' (who is frame-left, who frame-right, facing where): "
                       "they will swap sides between shots")
        if len(mine) > 1 and mine[0][1].get("shot") in ("close-up", "extreme close-up"):
            out.append(f"scene {mine[0][0]}: place '{pid}' opens on a {mine[0][1]['shot']}: show it wide first, so the viewer knows where the close-ups are")
    for i, s in enumerate(sc):  # found by the editor pass on a real podcast plan: the second person's look was left to chance
        if s.get("shot") in ("two-shot", "over-the-shoulder") and len(characters(plan)) > 1 and len(cast_of(s)) < 2 and s.get("show") in DRAWN:
            out.append(f"scene {i}: '{s['shot']}' shows two people: list both in 'cast', or the second one's look is made up")
    key = lambda s: (s["shot"], s.get("place"), tuple(cast_of(s))) if s.get("shot") and s.get("show") in PIC else None
    for i in range(2, len(sc)):
        if key(sc[i]) and key(sc[i]) == key(sc[i - 1]) == key(sc[i - 2]) and not (i > 2 and key(sc[i - 3]) == key(sc[i])):
            out.append(f"scenes {i - 2}-{i}: three in a row in the same {sc[i]['shot']} of the same subject: change the framing or cut away")
    return out


def speech_lint(plan) -> list:
    """TTS hazards in the script (warnings): long sentences, stress discipline, bare acronyms, symbols, oversized takes."""
    out, pron, v3 = [], plan.get("pron") or {}, "eleven" in S(plan)["tts_model"]
    for n, take in enumerate(takes(plan), 1):
        raw = " ".join(s["say"] for s in take)
        where = f"speech: take {n} ('{spoken(raw)[:28]}…')"
        sents = [x for x in re.split(r"(?<=[.!?])\s+", re.sub(r"\.\.\.|…", ",", raw).strip()) if x]
        out += [f"{where}: {len(spoken(x).split())}-word sentence, split it" for x in sents if len(spoken(x).split()) > 28]
        if v3:
            out += [f"{where}: {len(re.findall(r'[*]([^*]+)[*]', x))} *stress* marks in one sentence, keep one" for x in sents if len(re.findall(r"\*([^*]+)\*", x)) > 1]
        bare = re.sub(r"\*[^*]+\*|\[[^\]]*\]", "", raw)
        acr = sorted(a for a in set(re.findall(r"\b[A-Z]{2,}\b", bare)) if a not in pron and len(a) <= 5)
        if acr:
            out.append(f"{where}: acronyms {', '.join(acr)}: add plan 'pron' (e.g. {{\"{acr[0]}\": \"{' '.join(acr[0])}\"}}) if they're read letter by letter")
        bad = sorted(set(re.findall(r"\b(?:vs|etc)\.|[&/@#]", bare)))
        if bad:
            out.append(f"{where}: {bad} read badly aloud: write them out")
        if len(raw) > 3000:
            out.append(f"{where}: {len(raw)} characters: long takes drift, start a new chapter")
    return out


# ---------- voice ----------
def cuts(says, words, fps_=30):
    """Scene boundaries (s, on the frame grid) inside one take: each cut lands in the pause before the scene's first word."""
    script = [(k, t) for k, s in enumerate(says) for t in map(tok, spoken(s).split()) if t]
    words = [w for w in words if tok(w["word"])]
    if len(says) < 2 or not words:
        return [], 1.0
    sm = difflib.SequenceMatcher(None, [t for _, t in script], [tok(w["word"]) for w in words], autojunk=False)
    pos = {a + i: b + i for a, b, n in sm.get_matching_blocks() for i in range(n)}
    out, j0 = [], 0
    for k in range(1, len(says)):
        first = next((i for i, (kk, _) in enumerate(script) if kk == k), len(script))
        m = min((i for i in pos if i >= first), default=None)
        j = max(j0 + 1, min(len(words) - 1, pos[m] - (m - first) if m is not None else len(words) - 1))
        j = min(j, len(words) - 1)
        a, b = words[j - 1]["end"], words[j]["start"]
        t = round((a + b) / 2 * fps_) / fps_
        if b - a >= 1 / fps_:
            t = min(max(t, a), b)
        out.append(max(t, (out[-1] if out else 0) + 1 / fps_))
        j0 = j
    return out, sm.ratio()


NUMBER = re.compile(r"\d|^(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|fifty|sixty|seventy|eighty|"
                    r"ninety|hundred|thousand|million|billion|and|point|percent)$")


def heard(says, words) -> float:
    """How much of the script the transcript holds, 0-1. Numbers are left out when the transcript wrote digits ('ten' and '10' are one
    sound). ponytail: English number words only; another language's spelled-out numbers can cost one needless retake."""
    a, b = [t for s in says for t in map(tok, spoken(s).split()) if t], [tok(w["word"]) for w in words if tok(w["word"])]
    if any(c.isdigit() for t in b for c in t):
        a, b = [t for t in a if not NUMBER.search(t)], [t for t in b if not NUMBER.search(t)]
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() if a else 1.0


def transcribe(d, f, what):
    def make(who):
        est = math.ceil(probe(f) / 60) * 0.008 if who == "fal" else probe(f) / 3600 * 0.4  # fal counts a started minute whole
        with api.paying(d, None, est, f"scribe {what}"):  # a fraction of a cent for something already paid for: the video's own budget does not stop it
            if who == "fal":
                words, usd = fal.transcribe(f)
            else:
                r = api.call("/audio/transcriptions", {"model": SCRIBE, "response_format": "verbose_json", "timestamp_granularities[]": "word"}, files={"file": f})
                words, usd = r.get("words", []), (r.get("usage") or {}).get("cost")
            api.log_cost(d, f"scribe {what}", est if usd is None else usd, who)
        return words
    return api.through("words", SCRIBE, make)


GONE = set()  # old ElevenLabs voices found refused in this run


def tts(d, plan, take):
    """One TTS take + its word timestamps, cached → (mp3, words)."""
    model, name, delivery = voice_of(plan, take[0])
    tid = take_id(plan, take)
    mp3, js = d / "audio" / f"{tid}.mp3", d / "audio" / f"{tid}.json"
    if not mp3.exists():
        text = apply_pron(plan, " ".join(s["say"] for s in take))
        text = re.sub(r"\*([^*]+)\*", (lambda m: m[1].upper()) if "eleven-v" in model else (lambda m: m[1]), text)  # *stress*: v3 leans on capitals
        if not re.search(r"eleven-v[34]|fish-audio", model):  # only these perform [audio tags]; the rest would read them out
            text = re.sub(r"\s*\[[^\]]*\]\s*", " ", text).strip()
        ours = dice.ELEVEN if "eleven" in model else {}
        name = name.lower() if ours and dice.about(name.lower()) else name
        body = {"model": model, "input": text, "voice": ours[name][0] if name in ours else name}
        if delivery and "eleven" not in model:
            body["instructions"] = f"Deliver it {delivery}."
        say = lambda: api.speech(d, body, mp3, lambda who: len(text) * api.tts_usd_char(model, who), S(plan)["max_cost"], f"tts {tid}")
        after = dice.RETIRED[name][0] if ours and name in dice.RETIRED else None
        if name in GONE:
            body["voice"] = ours[after][0]
        try:
            say()
        except RuntimeError as e:  # a refused request costs nothing
            if not after or name in GONE or isinstance(e, api.BudgetError) or not re.search(r"HTTP 4(00|04|10|22)\b", str(e)):
                raise
            body["voice"] = ours[after][0]
            say()  # refused as well: it was not about the voice, and its own error stands
            if name not in GONE:
                print(f"  ! ElevenLabs took the voice {name} away: {after} speaks instead ({dice.VOICES[after]})", flush=True)
            GONE.add(name)
        tmp = mp3.with_name("tmp_" + mp3.name)  # engines differ by ~7 dB: every take leaves at one loudness
        ff("-i", mp3, "-af", "loudnorm=I=-20:TP=-2", "-ar", "44100", "-b:a", "192k", tmp)
        tmp.replace(mp3)
    if not js.exists():
        save(js, json.dumps(transcribe(d, mp3, tid)).encode())
    return mp3, unpron(plan, json.loads(js.read_text()))


def silences(f):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(f), "-af", "silencedetect=noise=-38dB:d=0.12", "-f", "null", "-"], capture_output=True, text=True)
    a, b = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", r.stderr)], [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    return [(max(0.0, x), b[i] if i < len(b) else probe(f)) for i, x in enumerate(a)]


def shape(mp3, words, tid):
    """Voice polish: each pause after punctuation cut down to PAUSE (from the middle of its measured silence), head and tail
    trimmed. → (pieces to keep, words remapped onto the shaped audio)."""
    dur, sil = probe(mp3), silences(mp3)
    ws = [w for w in words if w.get("type", "word") == "word" and w["word"].strip()]
    if not ws:
        return [(0.0, dur)], words
    head = max(0.0, min(ws[0]["start"] - 0.08, next((y for x, y in sil if x < 0.05), 0.0) - 0.02))
    last = ws[-1]["end"]
    tail = min(dur, max(last, next((x for x, y in sil if x >= last - 0.15), dur)) + 0.25)
    cut = [(0.0, head)]
    for a, b in zip(ws, ws[1:]):
        wa = a["word"].strip().rstrip("\"')]").replace("—", ",")
        if not wa or wa[-1] not in PAUSE:
            continue
        lo, hi = a["end"] - 0.15, b["start"] + 0.15
        s0, s1 = max(((max(x, lo), min(y, hi)) for x, y in sil if x < hi and y > lo), key=lambda z: z[1] - z[0], default=(0, 0))
        target = PAUSE[wa[-1]] + (int(h(tid, wa, a["start"]), 16) / 16 ** 12 - 0.5) * 0.16
        if s1 - s0 - target > 0.08 and s0 >= cut[-1][1]:
            m, half = (s0 + s1) / 2, (s1 - s0 - target) / 2
            cut.append((m - half, m + half))
    keep = [(e, s) for (_, e), (s, _) in zip(cut, cut[1:] + [(tail, 0)]) if s > e]
    gone = lambda t: sum(min(e, t) - s for s, e in cut if t > s)
    return keep, [w | {"start": round(w["start"] - gone(w["start"]), 3), "end": round(w["end"] - gone(w["end"]), 3)} for w in words]


def polish_take(mp3, keep, out):
    n = len(keep)
    g = f"[0:a]asplit={n}" + "".join(f"[s{i}]" for i in range(n)) + ";" \
        + "".join(f"[s{i}]atrim={a:.4f}:{b:.4f},asetpts=PTS-STARTPTS[a{i}];" for i, (a, b) in enumerate(keep)) \
        + "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,aresample=44100,{TONE}"
    ff("-i", mp3, "-filter_complex", g, "-ac", "1", "-c:a", "pcm_s16le", out)


def respell(says, words):
    """Captions show the script's spelling, not the transcript's: a heard word that lines up one-to-one with a script word takes its
    letters and punctuation ('Merrin's' → 'Maren's'). Runs of different length (a number read out in words) stay as heard."""
    script = [w for s in says for w in spoken(s).split() if tok(w)]
    idx = [i for i, w in enumerate(words) if w.get("type", "word") == "word" and tok(w["word"])]
    out = list(words)
    for tag, a0, a1, b0, b1 in difflib.SequenceMatcher(None, [tok(w) for w in script], [tok(words[i]["word"]) for i in idx], autojunk=False).get_opcodes():
        if tag in ("equal", "replace") and a1 - a0 == b1 - b0:
            for a, b in zip(range(a0, a1), range(b0, b1)):
                out[idx[b]] = words[idx[b]] | {"word": script[a]}
    return out


def take_words(d, plan, take):
    tid = take_id(plan, take)
    f = d / "audio" / (f"{tid}.v{POLISH_V}.json" if polish(plan) else f"{tid}.json")
    return respell([s["say"] for s in take], unpron(plan, json.loads(f.read_text()))) if f.exists() else None


def voice(d, plan):
    def one(take):
        tid, says = take_id(plan, take), [s["say"] for s in take]
        mp3, words = tts(d, plan, take)
        mark, js = d / "audio" / f"{tid}.retake", mp3.with_suffix(".json")
        if (r := heard(says, words)) < 0.85 and not mark.exists() and not all(audio_path(d, plan, s).exists() for s in take):
            old = mp3.read_bytes(), js.read_bytes()  # misheard is mostly one bad reading: one more take, ever, and the better one stays
            mp3.unlink(), js.unlink(), mark.touch()
            try:
                again = tts(d, plan, take)[1]
            except RuntimeError as e:  # no budget for it, or the engine is down: the first take stands
                again = print(f"  ! no second take of {tid}: {str(e)[:80]}")
            if again is None or heard(says, again) <= r:
                save(mp3, old[0]), save(js, old[1])
            else:
                words, r = again, heard(says, again)
        src = mp3
        if polish(plan):
            wj, wav = d / "audio" / f"{tid}.v{POLISH_V}.json", d / "audio" / f"{tid}.v{POLISH_V}.wav"
            if not wj.exists() or not all(audio_path(d, plan, s).exists() for s in take):
                keep, words = shape(mp3, json.loads((d / "audio" / f"{tid}.json").read_text()), tid)
                polish_take(mp3, keep, wav)
                save(wj, json.dumps(words).encode())
                words = unpron(plan, words)
            src = wav
        bounds = cuts(says, words, fps(plan))[0]
        if r < 0.85:
            print(f"  ! take {tid} ('{take[0]['say'][:40]}…'): transcript matches the script only {r:.0%} after a second take, listen to it")
        for k, (a, b) in enumerate(zip([0.0] + bounds, bounds + [None])):
            f = audio_path(d, plan, take[k])
            if not f.exists():
                ff("-i", src, "-ss", f"{a:.4f}", *(["-to", f"{b:.4f}"] if b else []), "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", f)
        if src != mp3:
            src.unlink(missing_ok=True)
    ts = takes(plan)
    pmap(one, ts)
    print(f"voice ✓ {len(ts)} takes, {sum(map(len, ts))} lines")


# ---------- pictures ----------
IMAGE_ASPECTS = ("16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3", "21:9")


def near_aspect(aspect):
    a, b = (int(x) for x in aspect.split(":"))
    return min(IMAGE_ASPECTS, key=lambda x: abs(int(x.split(":")[0]) / int(x.split(":")[1]) - a / b))


def ref_image(f) -> dict:
    return {"type": "image_url", "image_url": {"url": api.data_url(f, "image/png" if Path(f).suffix == ".png" else "image/jpeg")}}


def image_size(model, aspect, st) -> dict:
    """What asks a model for a picture's size. OpenAI's ignore 'resolution' (a "2K" still came back 1536 px long) and take pixels, and
    left to choose their own quality charged $0.004 to $0.14 for the same kind of still: it is always said."""
    res = st.get("image_res", "2K")
    if not model.startswith("openai/"):
        return {"resolution": res, "aspect_ratio": aspect}
    a, b = (int(x) for x in aspect.split(":"))
    big = {"size": "x".join(str(round(2048 * x / max(a, b) / 16) * 16) for x in (a, b))} if res != "1K" else {"aspect_ratio": aspect}
    return big | {"quality": "medium"}  # high costs about four times as much


def gen(d, plan, prompt, f, model=None, aspect=None, refs=(), vf=None):
    """One still → f (cached; the raw download is kept until converted, so a failed conversion never bills twice)."""
    if f.exists():
        return
    st = S(plan)
    model, aspect = model or st["image_model"], aspect or near_aspect(st["aspect"])
    raw = d / "img" / (f.name + ".raw")
    if not raw.exists():
        body = {"model": model, "prompt": prompt} | image_size(model, aspect, st)
        if refs:
            body["input_references"] = [ref_image(r) for r in refs]
        try:
            api.picture(d, body, raw, st["max_cost"], f"image {f.name}")
        except RuntimeError as e:
            if model == IMAGE_FALLBACK or config.denied(IMAGE_FALLBACK) or isinstance(e, api.BudgetError):
                raise
            print(f"  {model} failed ({str(e)[:80]}), falling back to {IMAGE_FALLBACK}")
            return gen(d, plan, prompt, f, IMAGE_FALLBACK, aspect, refs, vf)
    W, H = out_size(plan)
    tmp = f.with_name("tmp_" + f.name)
    ff("-i", raw, "-vf", vf or f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}", *(["-q:v", "2"] if f.suffix == ".jpg" else []), tmp)
    tmp.replace(f)
    raw.unlink()


def image_prompt(plan, s):
    """The framing first (the first words weigh most), then the picture, then what each reference image is for: who and where,
    never how to frame it. A model handed a wide picture of the place otherwise draws that wide picture again."""
    who = [characters(plan)[c] for c in cast_of(s) if c in characters(plan)]
    p, shot = place_of(plan, s), SHOTS.get(s.get("shot"), s.get("shot") or "")
    frame_words = {"9:16": "Vertical 9:16 frame.", "4:5": "Vertical 4:5 frame.", "1:1": "Square frame."}.get(S(plan)["aspect"], "Cinematic wide frame.")
    use = [("The same " + ("people" if len(who) > 1 else "person") + " as in the reference portrait" + ("s" if len(who) > 1 else "")
            + (": the same faces, recognisably them, with the age, hair and clothes this description gives" if ref_of(plan, s)  # a change: older, elsewhere
               else ": identical face, hair, clothing and build (" + "; ".join(f"{c.get('name', '')}: {c.get('look', '')}" for c in who) + ")")) if who else "",
           f"Set in the location of the empty-location reference image ({p.get('look', '')}): the same objects, materials and light" if p else "",
           blocking(plan, s),
           "The reference image is an earlier picture of the same subject: keep who and what it is, the faces recognisably the same, but show "
           "what this description says differently (age, clothes, place, moment) exactly as described. Each person appears once, as described, "
           "never also as they look in the reference unless the description says so" if ref_of(plan, s) else ""]
    use = [x.rstrip(".") + "." for x in use if x]
    if p or ref_of(plan, s):
        use.append("The reference images show who and where, not the framing: compose this picture new, exactly as described.")
    return f"{shot[:1].upper() + shot[1:] + ': ' if shot else ''}{s['prompt'].rstrip('.')}. {' '.join(use)} {style(plan)}. {frame_words}{NO_TEXT}".replace(".  ", ". ")


def draw(d, plan, s, fix=""):
    """A scene's still, with the pictures that keep it consistent: its cast's portraits, its place, the still it follows. fix: what was
    wrong with the last draw (the gate's verdict), said so the next one avoids it."""
    r = ref_of(plan, s)
    gen(d, plan, image_prompt(plan, s) + (f" An earlier attempt got this wrong, avoid it: {fix}." if fix else ""), img_path(d, plan, s), refs=[char_path(d, plan, c) for c in cast_of(s) if c in characters(plan)]
        + ([place_path(d, plan, s["place"])] if place_of(plan, s) else []) + ([img_path(d, plan, r)] if r else []))


def strip(d, plan):
    """out/stills.jpg: every still in scene order, then the characters and places, to look over before any clip money is spent."""
    f = [img_path(d, plan, s) for s in plan["scenes"] if s.get("show") in DRAWN] + [char_path(d, plan, c) for c in characters(plan)] \
        + [place_path(d, plan, p) for p in places(plan)]
    f = [x for x in dict.fromkeys(f) if x.exists()][:24]
    if f:
        (d / "out").mkdir(exist_ok=True)
        ff(*sum((["-i", x] for x in f), []), "-filter_complex",
           "".join(f"[{i}]scale=-2:270,setsar=1[v{i}];" for i in range(len(f))) + "".join(f"[v{i}]" for i in range(len(f))) + f"hstack={len(f)}"
           if len(f) > 1 else "[0]scale=-2:270", d / "out" / "stills.jpg")


GATE = ("This still is about to be animated by an AI video model, which costs many times what the still did. It was drawn from this brief:\n{brief}\n\n"
        "List only defects a viewer would notice at a glance: the wrong subject or a missing one, malformed faces, hands or limbs, garbled or unasked-for "
        "text or logos, a composition that cannot be read, the same person shown twice (say both young and old), someone clearly younger or "
        "older than the brief says{talk}. Style and taste are not defects. "
        'Return only JSON: {{"problems": ["short and concrete"]}}, with an empty list if it is fine.')


CLIP_LOOK = ("These are 4 frames of one {secs:.0f} s shot made by an AI video model, first to last (left to right, then down). It was asked for:\n{brief}\n\n"
             "List only defects a viewer would notice as it plays: a face, clothes, an object or a person that changes, doubles, melts or vanishes between "
             "the frames, malformed hands or limbs, garbled text or logos, the wrong people, the thing asked to happen missing or backwards. Style, taste "
             "and what frames cannot show (speed, sound) are not defects, nor is something the framing leaves outside a close shot, nor a speaker's moving mouth. "
             'Return only JSON: {{"problems": ["short and concrete"]}}, with an empty list if it is fine.')


def flaws(d, st, ask, jpg, what) -> list | None:
    """What the writer model finds wrong in a picture. None: not looked at (a model that takes no pictures, no budget left)."""
    try:
        text = api.chat(d, st["llm"], [{"role": "user", "content": [{"type": "text", "text": ask}, {"type": "image_url", "image_url": {
            "url": "data:image/jpeg;base64," + base64.b64encode(jpg).decode()}}]}], st["max_cost"], est=0.01, what=what, max_tokens=12000, effort="low")  # room to think: at 4000 the cheap writer ran out on 5 clips of 12
        return [str(x) for x in json.loads(text[text.find("{"):text.rfind("}") + 1]).get("problems") or []]
    except (RuntimeError, ValueError, AttributeError) as e:
        print(f"  ! {what}: not looked at ({str(e)[:90]})")


def gate(d, plan, todo):
    """Before a still is paid to move (image-to-video, lip-sync), and when it changes the author's own picture, the writer model looks at it
    against its brief (settings.gate). One with defects is drawn again, once, with what was wrong said in the prompt. The verdict is
    kept beside the still, so nothing is looked at twice. A model that takes no pictures, or no budget, skips the look."""
    st, redrawn = S(plan), []

    def one(s):
        img = img_path(d, plan, s)
        qa = img.with_suffix(".qa.json")
        if s.get("file") or qa.exists() or not img.exists():
            return
        small = subprocess.run(["ffmpeg", "-v", "error", "-i", str(img), "-vf", "scale=768:768:force_original_aspect_ratio=decrease", "-q:v", "4", "-f", "mjpeg", "-"],
                               capture_output=True, check=True).stdout
        ask = GATE.format(brief=image_prompt(plan, s), talk=", a face hidden, turned away or too small to lip-sync" if s["show"] == "talk" else "")
        problems = flaws(d, st, ask, small, "gate")
        if problems is None:
            return
        if problems:
            print(f"  scene {next(i for i, x in enumerate(plan['scenes']) if x is s)}: still drawn again ({'; '.join(problems)[:140]})")
            old = img.replace(img.with_suffix(".old"))
            try:
                draw(d, plan, s, "; ".join(problems))
                old.unlink()
                redrawn.append(s)
            except RuntimeError as e:  # no second draw: the first one stands
                old.replace(img)
                print(f"  ! not drawn again: {str(e)[:90]}")
        save(qa, json.dumps(problems).encode())
    pmap(one, list({img_path(d, plan, s): s for s in todo if s["show"] in ("video", "talk") or ref_of(plan, s)}.values()))
    if redrawn:
        strip(d, plan)


def images(d, plan):
    from . import sources
    for s in plan["scenes"]:  # 'photo': a real, openly licensed photo found by search instead of a generated still
        if s.get("photo") and not s.get("file") and s.get("show") in DRAWN:
            sources.auto_photo(d, plan, s)
    chars = characters(plan)
    W, H = out_size(plan)
    todo_c = [c for c in seen(plan) if not chars[c].get("ref")]
    pmap(lambda c: gen(d, plan, f"Character reference portrait: {chars[c]['look']}. Head and shoulders, facing the camera, neutral expression, even soft light, "
                                f"plain mid-grey background. {style(plan)}.{NO_TEXT}", char_path(d, plan, c), aspect="1:1", vf="scale=1024:1024"), todo_c)
    pl = places(plan)
    sets = [p for p in pl if any(s.get("place") == p and s.get("show") in DRAWN + ("t2v",) for s in plan["scenes"])]
    pmap(lambda p: gen(d, plan, f"The location, empty, nobody in it: {pl[p]['look']}. Wide view, the whole place visible. {style(plan)}.{NO_TEXT}", place_path(d, plan, p)), sets)
    stills = list({img_path(d, plan, s): s for s in plan["scenes"] if s.get("show") in DRAWN and not s.get("file")}.values())
    todo = stills
    while todo:  # a still is drawn after the one it follows, so the subject stays the same
        ready = [s for s in todo if not (r := ref_of(plan, s)) or img_path(d, plan, r).exists()] or todo
        pmap(lambda s: draw(d, plan, s), ready)
        todo = [s for s in todo if not any(s is x for x in ready)]
    if S(plan).get("gate"):  # a change drawn from an earlier picture (the author's own, made older…) is looked at even when it stays a still
        gate(d, plan, [s for s in plan["scenes"] if s.get("show") == "image" and ref_of(plan, s)])
    strip(d, plan)
    print(f"images ✓ {len(stills)} stills, {len(chars)} characters, {len(sets)} places → out/stills.jpg")


def scene_secs(d, plan, s):
    a = audio_path(d, plan, s)
    return max(probe(a), s.get("secs", 0)) if a and a.exists() else s.get("secs") or est_secs(plan, s)


def lipsync(d, plan, s, f):
    """A talking character: its still lip-synced. With an audio-driven model (HeyGen Avatar 6) it mouths our own voice track;
    otherwise (Avatar IV) it speaks the line in a HeyGen voice."""
    st = S(plan)
    m, img = st["talk_model"], img_path(d, plan, s)
    aspect = "9:16" if st["aspect"] in ("9:16", "4:5") else "1:1" if st["aspect"] == "1:1" else "16:9"
    price = lambda secs: lambda who: api.clip_usd(m, "1080p", secs, who, guess=0.1)
    if m in TALK_AUDIO:
        wav = audio_path(d, plan, s)
        est = price(math.ceil(max(2, probe(wav))))  # a started second is paid whole (seen on fal)
        ref = {"type": "image_url", "image_url": {"url": api.data_url(img, "image/jpeg")}}
        ok = config.cache() / "talk_audio_format.txt"  # which audio reference shape the endpoint took last time
        shapes = {"audio_url": {"type": "audio_url", "audio_url": {"url": api.data_url(wav, "audio/wav")}},
                  "input_audio": {"type": "input_audio", "input_audio": {"data": base64.b64encode(wav.read_bytes()).decode(), "format": "wav"}}}
        order = sorted(shapes, key=lambda k: k != (ok.read_text().strip() if ok.exists() else "audio_url"))
        last = None
        for k in order:
            try:
                api.video_job(d, {"model": m, "resolution": "1080p", "prompt": spoken(s["say"]), "input_references": [ref, shapes[k]]}, f, est, st["max_cost"])
                ok.parent.mkdir(parents=True, exist_ok=True)
                ok.write_text(k)
                return
            except RuntimeError as e:
                last = e
                if "HTTP 400" not in str(e):
                    raise
        raise last
    est = price(est_secs(plan, s))
    c = characters(plan).get(s.get("speaker"), {})
    voices = {"male": "6be73833ef9a4eb0aeee399b8fe9d62b"}
    api.video_job(d, {"model": m, "aspect_ratio": aspect, "resolution": "720p", "prompt": spoken(s["say"]),
                      "input_references": [{"type": "image_url", "image_url": {"url": api.data_url(img, "image/jpeg")}}],
                      "provider": {"options": {"heygen": {"voice_id": c.get("heygen_voice") or voices["male"]}}}}, f, est, st["max_cost"])
    save(f.with_suffix(".json"), json.dumps(transcribe(d, f, f.stem)).encode())


def act(d, plan, shots_):
    """One take of an exchange (talk=acted) → a clip and its caption words for each of its scenes. It is cut where the lines change,
    on the take's own picture cut when there is one near."""
    st, f, (text, refs) = S(plan), act_path(d, plan, shots_), act_brief(d, plan, shots_)
    if not f.exists():
        m, secs = api.model("video", ACTOR), act_buys(plan, shots_)
        fits = m.get("supported_aspect_ratios") or [st["aspect"]]
        api.video_job(d, {"model": ACTOR, "resolution": api.video_res(m, st["video_res"]), "duration": secs, "prompt": text, "generate_audio": True,
                          "aspect_ratio": st["aspect"] if st["aspect"] in fits else near_aspect(st["aspect"]),
                          "seed": int(h(d.name)[:7], 16),  # one seed a video: voices and looks closer from take to take
                          "input_references": [ref_image(r) for r in refs]}, f, lambda who: api.clip_usd(ACTOR, st["video_res"], secs, who, len(refs), 0.1), st["max_cost"])
    js, says, at = f.with_suffix(".json"), [s["say"] for s in shots_], [0.0]
    if not js.exists():
        save(js, json.dumps(transcribe(d, f, f.stem)).encode())
    words = [w for w in respell(says, unpron(plan, json.loads(js.read_text()))) if w.get("type", "word") == "word"]
    if (r := heard(says, words)) < 0.8:
        print(f"  ! '{says[0][:40]}…': only {r:.0%} of the lines came out as written: listen to it before you post, and raise the scene's 'redo' to film it again")
    end, planned = min(probe(f), words[-1]["end"] + 0.8 if words else 1e9), list(itertools.accumulate(act_secs(plan, s) for s in shots_))
    seen_, lines = shots(f), cuts(says, words, fps(plan))[0]
    for t in lines if len(lines) == len(says) - 1 else [x * end / planned[-1] for x in planned[:-1]]:
        t = min((c for c in seen_ if abs(c - t) < 0.7), key=lambda c: abs(c - t), default=t)
        at.append(max(t, at[-1] + 0.5))
    at.append(max(end, at[-1] + 0.5))
    even = f.with_name(f"tmp_{f.stem}.mp4")  # as loud as the narration
    ff("-i", f, "-c:v", "copy", "-af", "loudnorm=I=-20:TP=-2", "-ar", "48000", "-c:a", "aac", "-b:a", "256k", even)
    for s, a, b in reversed(list(zip(shots_, at, at[1:]))):  # the first last: its clip there means they all are
        out = clip_path(d, plan, s)
        save(out.with_suffix(".json"), json.dumps([w | {"start": round(w["start"] - a, 3), "end": round(w["end"] - a, 3)} for w in words if a <= w["start"] < b]).encode())
        ff("-ss", f"{a:.3f}", "-i", even, "-t", f"{b - a:.3f}", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", tmp := out.with_name("tmp_" + out.name))
        tmp.replace(out)
    even.unlink()


def clips(d, plan):
    st, film = S(plan), {id(a[0]): a for a in acts(plan)} if acting(plan) else {}
    todo = [s for s in plan["scenes"] if s.get("show") in ("video", "t2v") or is_lipsync(plan, s)]
    if not todo:
        return
    if film:  # ponytail: an acted scene's still is not used by its take, only by the sheet to review, the thumbnails and the app (a cent each)
        todo = [s for s in todo if s["show"] != "talk" or id(s) in film]
    if st.get("gate"):
        gate(d, plan, [s for s in todo if id(s) not in film and not clip_path(d, plan, s).exists()])
    todo = list({clip_path(d, plan, s): s for s in sorted(todo, key=lambda s: scene_secs(d, plan, s))}.values())
    caps = api.model("video", st["video_model"])
    res = api.video_res(caps, st["video_res"])
    aspect = st["aspect"] if st["aspect"] in (caps.get("supported_aspect_ratios") or [st["aspect"]]) else near_aspect(st["aspect"])
    if aspect not in (caps.get("supported_aspect_ratios") or [aspect]):
        aspect = "9:16" if st["aspect"] in ("9:16", "4:5", "3:4") else "16:9"

    def one(s):
        f = clip_path(d, plan, s)
        if f.exists():
            return
        if id(s) in film:
            return act(d, plan, film[id(s)])
        if s["show"] == "talk":
            try:
                return lipsync(d, plan, s, f)
            except (RuntimeError, api.Blocked) as e:  # OpenRouter reserves a worst-case cost per avatar job; below it, the portrait speaks instead (a 402, perhaps)
                if "weight_exceeds_budget" not in str(e) or not talk_own_voice(plan):
                    raise
                print(f"  ! lip-sync refused by OpenRouter (it reserves its maximum cost up front; add credit to use it): "
                      f"'{s['say'][:30]}…' plays as the animated portrait")
                return
        dur = buys(plan, s, scene_secs(d, plan, s))
        cam, t2v, p = CAMERAS.get(s.get("camera", ""), s.get("camera", "")), s["show"] == "t2v", place_of(plan, s)
        # a still already holds the framing and the place: its clip is told only what moves (the video models' own guides)
        prompt = ". ".join(x for x in (t2v and s["prompt"], s.get("action", ""), t2v and SHOTS.get(s.get("shot"), s.get("shot")), cam and f"Camera: {cam}",
                                        t2v and p.get("look") and f"Place: {p['look']}", style(plan)) if x)
        body = {"model": st["video_model"], "resolution": res, "aspect_ratio": aspect, "duration": dur, "prompt": prompt}
        if caps.get("generate_audio") is not None:
            body["generate_audio"] = bool(s.get("sound"))
        if s["show"] == "video":
            W, H = frame(plan)
            img = subprocess.run(["ffmpeg", "-v", "error", "-i", str(img_path(d, plan, s)), "-vf", f"scale={min(W, 1920)}:-2", "-q:v", "3", "-f", "mjpeg", "-"],
                                 capture_output=True, check=True).stdout
            body["frame_images"] = [{"type": "image_url", "frame_type": "first_frame", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(img).decode()}}]
        elif refs := t2v_refs(d, plan, s):
            body["input_references"] = [ref_image(r) for r in refs]
        price = lambda b: lambda who: api.clip_usd(b["model"], res, dur, who, len(b.get("frame_images") or b.get("input_references") or []))
        try:
            api.video_job(d, body, f, price(body), st["max_cost"])
        except RuntimeError as e:  # a model that takes no reference images: the words alone
            if "HTTP 400" not in str(e) or "input_references" not in body:
                raise
            body = {k: v for k, v in body.items() if k != "input_references"}
            api.video_job(d, body, f, price(body), st["max_cost"])
    pmap(one, todo, workers=2)  # OpenRouter reserves credit per in-flight video job, and a new fal account runs two at a time
    (d / "out").mkdir(exist_ok=True)
    grid = "scale=300:-2,tile=4x1" if frame(plan)[0] <= frame(plan)[1] else "scale=480:-2,tile=2x2"

    def look(i):
        """4 frames of a clip, the first and the last among them (what goes wrong is mostly there by the end), looked at once (settings.gate)
        against what was asked for. A flaw is said, never paid away: a clip costs many times a still."""
        s = plan["scenes"][i]
        f = clip_path(d, plan, s) if s.get("show") in ("video", "t2v", "talk") else None
        if not (f and f.exists()):
            return
        sheet, qa, secs = d / "out" / f"clip_{i:02d}.jpg", f.with_suffix(".qa.json"), probe(f)
        ff("-i", f, "-vf", f"select='isnan(prev_selected_t)+gte(t-prev_selected_t\\,{max(secs - 0.15, 0.2) / 3:.3f})',{grid}", "-fps_mode", "vfr", "-frames:v", "1", sheet)
        if st.get("gate") and not qa.exists() and (s["show"] != "talk" or film):
            who = [f"{c.get('name', k)}: {c.get('look', '')}" for k, c in characters(plan).items() if k in cast_of(s)]
            says = s["show"] == "talk" and f"{characters(plan).get(s['speaker'], {}).get('name', s['speaker'])} says: \"{spoken(s['say'])}\""
            brief = ". ".join(x for x in (SHOTS.get(s.get("shot"), s.get("shot")), s.get("prompt"), s.get("action"), says, *who) if x)
            if (bad := flaws(d, st, CLIP_LOOK.format(secs=secs, brief=brief), sheet.read_bytes(), f"look {i}")) is not None:
                save(qa, json.dumps(bad).encode())
        if qa.exists() and (bad := json.loads(qa.read_text())):
            print(f"  ! scene {i}: {'; '.join(bad)[:200]} (see out/{sheet.name}; raise its 'redo' to make it again)")
    pmap(look, range(len(plan["scenes"])))
    print(f"clips ✓ {len(todo)} → out/clip_<scene>.jpg")


# ---------- sound ----------
SYNTH = {  # name: (lavfi source, filters): transition cues made locally, no API
    "whoosh": ("anoisesrc=d=0.6:c=pink:r=44100:a=0.8", "highpass=f=400,lowpass=f=6000,afade=t=in:d=0.22:curve=qsin,afade=t=out:st=0.22:d=0.38:curve=exp,aecho=0.6:0.5:40:0.25,volume=17dB,alimiter=limit=0.7"),
    "thud": ("aevalsrc='0.9*sin(2*PI*(62*t-40*t*t))*exp(-t*7)+0.25*sin(2*PI*124*t)*exp(-t*12)':d=0.7:s=44100", "lowpass=f=300,afade=t=in:d=0.004,volume=-3dB"),
    "riser": ("aevalsrc='0.5*sin(2*PI*(160*t+300*t*t))*(t/0.9)^2':d=0.9:s=44100", "afade=t=out:st=0.84:d=0.06,volume=4dB"),
}


def sfx(d, plan):
    """Synthetic transition cues always (fx on); generated effects for scenes with an 'sfx' prompt when settings.sfx is on."""
    (d / "sfx").mkdir(parents=True, exist_ok=True)
    for name, (src, af) in SYNTH.items():
        f = d / "sfx" / f"{name}.wav"
        if not f.exists():
            ff("-f", "lavfi", "-i", src, "-af", af, "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", f)
    if not S(plan).get("sfx"):
        return
    todo = [s["sfx"] for s in plan["scenes"] if s.get("sfx") and not (d / "sfx" / f"{h(s['sfx'])}.mp3").exists()]

    def one(p):
        api.speech(d, {"model": SFX_MODEL, "input": p + " No voices, no music."}, d / "sfx" / f"{h(p)}.mp3", 0.02, S(plan)["max_cost"], f"sfx {h(p)}")
    pmap(one, list(dict.fromkeys(todo)))
    print(f"sfx ✓ {len(todo)} new")


MODES = {"major": [0, 2, 4, 5, 7, 9, 11], "minor": [0, 2, 3, 5, 7, 8, 10], "harmonic minor": [0, 2, 3, 5, 7, 8, 11], "dorian": [0, 2, 3, 5, 7, 9, 10],
         "phrygian": [0, 1, 3, 5, 7, 8, 10], "lydian": [0, 2, 4, 6, 7, 9, 11], "mixolydian": [0, 2, 4, 5, 7, 9, 10]}
INSTRUMENTS = {"harpsichord": (0.996, 0, 0.35, 7500), "harp": (0.998, 0, 0, 3800), "music box": (0.993, 2, 0, 9000),
               "pizzicato": (0.982, 0, 0.15, 5000), "banjo": (0.99, 1, 0.5, 9000), "bass": (0.997, -1, 0, 2200), "pad": (0.9995, 0, 0.5, 2600)}
ROOMS = {"hall": "aecho=0.8:0.5:45|80:0.22|0.14", "cathedral": "aecho=0.8:0.7:140|290|430:0.45|0.3|0.2", "small room": "aecho=0.8:0.3:12:0.3", "dry": None}


def tune(f, secs, seed, m=None):
    """A piece composed on the spot (no API, no licence): Karplus-Strong plucks over a random 8-bar progression with a wandering
    melody and a cadence every 8 bars, seeded by the video. m (the dice's music) sets instrument, mode, metre, tempo, tuning, room."""
    import numpy as np
    m = {"instrument": "pizzicato", "mode": "minor", "beats": 4, "bpm": 84, "detune": 0, "room": "hall"} | (m or {})
    sr, rng = 44100, np.random.default_rng(int(seed, 16))
    decay, octave, four, lowpass = INSTRUMENTS.get(m["instrument"], INSTRUMENTS["pizzicato"])
    scale, beats, eighth = MODES.get(m["mode"], MODES["minor"]), m["beats"], 30 / m["bpm"]
    tonic = 60 + 12 * octave + int(rng.choice([0, 2, 5, 7, -3]))
    prog = [0, *rng.choice([1, 2, 3, 5], 5), 4, 0]
    midi = lambda deg, o=0: tonic + 12 * (o + deg // 7) + scale[deg % 7]
    out, plucks = np.zeros(int((secs + 3) * sr)), {}

    def ks(p_midi, n):
        p = max(2, round(sr / (440 * 2 ** ((p_midi - 69) / 12))))
        y = np.empty(n + p + 1)
        y[:p + 1] = rng.uniform(-1, 1, p + 1)
        for k in range(p + 1, n + p + 1, p):
            m_ = min(p, n + p + 1 - k)
            y[k:k + m_] = decay * 0.5 * (y[k - p:k - p + m_] + y[k - p - 1:k - p - 1 + m_])
        return y[1:n + 1]

    def play(note, t, dur, gain):
        if note not in plucks:
            off = rng.normal(0, m["detune"]) if m["detune"] else 0
            plucks[note] = ks(note + off, int(2.5 * sr)) + (four * ks(note + 12 + off, int(2.5 * sr)) if four else 0)
        x, a, r = plucks[note], int((t + rng.normal(0, 0.006)) * sr), int(dur * sr)
        n = min(len(x), r + int(0.25 * sr), len(out) - max(a, 0))
        if n <= 0:
            return
        env = np.ones(n)
        env[min(r, n):] = np.exp(-np.arange(n - min(r, n)) / (0.04 * sr))
        out[max(a, 0):max(a, 0) + n] += gain * rng.uniform(0.9, 1.1) * x[:n] * env

    def rhythm(n):
        ps = []
        while n:
            ps.append(min(n, int(rng.choice([1, 1, 2, 2, 3]))))
            n -= ps[-1]
        return ps

    deg, t, bar, per = 7, 0.0, 0, 2 * beats
    while t < secs:
        c = prog[bar % 8]
        tones = {c % 7, (c + 2) % 7, (c + 4) % 7}
        play(midi(c, -2), t, per * eighth, 0.5)
        for b in range(1, beats):
            for tone in sorted(tones - {c % 7}):
                play(midi(tone, -1), t + 2 * b * eighth, 1.8 * eighth, 0.18)
        at = t
        for length in ([per] if bar % 8 == 7 else rhythm(per)):
            if bar % 8 == 7:
                deg = 7
            elif at == t or length > 1:
                aim = deg + rng.integers(-2, 3)
                deg = min((x for x in range(4, 15) if x % 7 in tones), key=lambda x: abs(x - aim))
            else:
                deg = int(np.clip(deg + rng.choice([-1, 1]), 4, 14))
            play(midi(deg), at, length * eighth * 0.95, 0.42)
            at += length * eighth
        t, bar = t + per * eighth, bar + 1
    wav = f.with_name(f.stem + ".wav")
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((out / max(np.abs(out).max(), 1e-9) * 0.9 * 32767).astype("<i2").tobytes())
    af = ",".join(x for x in (ROOMS.get(m["room"]), f"lowpass=f={lowpass}", "loudnorm=I=-16:TP=-1.5") if x)
    ff("-i", wav, "-af", af, "-ar", "44100", "-b:a", "192k", f)
    wav.unlink()


def music(d, plan):
    f = d / "music.mp3"
    if f.exists():
        return
    want, cfg = S(plan).get("music", "auto"), config.load()
    if want == "none":
        return print("music ✓ none")
    if want not in ("auto", None):  # a track of the author's: in the video folder (mine/) or anywhere, any audio format
        ff("-i", d / want if (d / want).is_file() else Path(want).expanduser(), "-vn", "-c:a", "libmp3lame", "-q:a", "2", f)
        return print(f"music ✓ {Path(want).name}")
    lib = sorted(Path(cfg["music_dir"]).expanduser().glob("*.mp3")) if cfg.get("music_dir") else []
    if lib:
        src = lib[int(h(d.name), 16) % len(lib)]
        shutil.copy(src, f)
        return print(f"music ✓ {src.name} (your library)")
    dm = (plan.get("dice") or {}).get("music", "unset")
    if dm is None:
        return print("music ✓ none (the dice said silence)")
    secs = sum(est_secs(plan, s) for s in plan["scenes"]) + 25
    tune(f, secs, h(d.name), dm if isinstance(dm, dict) else None)
    print(f"music ✓ composed ({probe(f):.0f}s)")


def thumbs(d, plan):
    n = min(S(plan).get("thumbs", 0), len(plan.get("thumbnails", [])))
    if not n:
        return
    out = d / "out"
    out.mkdir(exist_ok=True)

    def one(i):
        full = out / f"thumb{i + 1}.full.jpg"
        gen(d, plan, plan["thumbnails"][i] + " YouTube thumbnail, bold, high contrast, readable at small size.", full, aspect="16:9", vf="scale=1920:1080")
        ff("-i", full, "-vf", "scale=1280:720", "-q:v", "2", out / f"thumb{i + 1}.jpg")
    pmap(one, [i for i in range(n) if isinstance(plan["thumbnails"][i], str)])
    for i in range(n):  # {"scene", "text"}: built here from that scene's still and the video's own type, no model
        t = plan["thumbnails"][i]
        if isinstance(t, dict):
            pf = d / "thumb.json"
            pf.write_text(json.dumps({"img": str(img_path(d, plan, plan["scenes"][t["scene"]]).relative_to(d)), "text": str(t.get("text", "")),
                                      "theme": (plan.get("dice") or {}).get("theme") or {}}))
            subprocess.run(["npx", "remotion", "still", "src/index.tsx", "Thumb", str(out / f"thumb{i + 1}.jpg"), f"--props={pf}", f"--public-dir={d}",
                            "--image-format=jpeg", "--jpeg-quality=92", "--log=error"], cwd=remotion_dir(), check=True)
            pf.unlink()
    print(f"thumbs ✓ {n}")


# ---------- edit ----------
PIC = ("footage", "image", "video", "t2v", "talk")


def tx_kinds(scenes, enter="fade"):
    """The transition into each scene: the scene's own wins; a chapter opener wipes; picture → picture inside a take cuts
    (a whip after 3 cuts in a row); anything touching a graphic takes the theme's entrance."""
    out, run = [], 0
    for i, s in enumerate(scenes):
        prev, own = scenes[i - 1] if i else {}, s.get("transition")
        k = "cut" if not i else own or ("wipe" if s.get("chapter") else "cut" if s.get("show") in PIC and prev.get("show") in PIC else enter)
        if k == "cut" and i and not own and run == 3:
            k = "whip"
        run = run + 1 if k == "cut" else 0
        out.append(k)
    return out


def gain(f, start, dur):
    """Brightness factor pulling each footage clip towards one luma, so cuts between sources don't jump."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", f"{dur:.2f}", "-i", str(f), "-an", "-vf",
                        "fps=2,signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-"], capture_output=True, text=True)
    y = [float(v) for v in re.findall(r"YAVG=([\d.]+)", r.stdout)]
    return round(max(0.88, min(1.25, (105 / max(sum(y) / len(y), 1)) ** 0.5)), 3) if y else 1.0


def spoken_words(d, plan, scenes_props, idx):
    """Every narrated word on the timeline as [start s, end s, word, speaker #] for the captions."""
    at = {i: sc for i, sc in zip(idx, scenes_props)}
    order = ["narrator"] + list(characters(plan))
    out, F = [], fps(plan)
    for take in takes(plan):
        words = take_words(d, plan, take)
        if not words:
            continue
        sp = take[0].get("speaker") or "narrator"
        who = order.index(sp) if sp in order else 0
        starts = [0.0] + cuts([s["say"] for s in take], words, F)[0]
        for w in words:
            if w.get("type", "word") != "word" or not w["word"].strip():
                continue
            k = max(i for i, b in enumerate(starts) if b <= w["start"] + 1e-6)
            i = next((j for j, s in enumerate(plan["scenes"]) if s is take[k]), None)
            if i not in at:
                continue
            sc = at[i]
            shift = sc["from"] / F - starts[k]
            if w["end"] + shift <= (sc["from"] + sc["frames"]) / F + 0.05:
                out.append([round(w["start"] + shift, 3), round(w["end"] + shift, 3), w["word"].strip(), min(who, 3)])
    for i in idx:  # HeyGen-voiced talk clips caption themselves
        s = plan["scenes"][i]
        f = clip_path(d, plan, s).with_suffix(".json") if is_lipsync(plan, s) and not talk_own_voice(plan) else None
        if f and f.exists():
            sc = at[i]
            who = min(order.index(s["speaker"]), 3) if s.get("speaker") in order else 1
            out += [[round(w["start"] + sc["from"] / F, 3), round(w["end"] + sc["from"] / F, 3), w["word"].strip(), who]
                    for w in json.loads(f.read_text()) if w.get("type", "word") == "word" and w["word"].strip()]
    return sorted(out)


def timeline(d, plan, only=None, aspect=None):
    """→ (Remotion props, chapters, srt rows). only: scene indexes (a cut-down); aspect: render this aspect instead."""
    F, st = fps(plan), S(plan)
    idx = list(only if only is not None else range(len(plan["scenes"])))
    view = dict(plan, settings=st | ({"aspect": aspect} if aspect else {}))
    W, H = frame(view)
    rel = lambda f: str(Path(f).relative_to(d))
    t, scenes, chapters, srt = 0.0, [], [], []
    chars = characters(plan)
    for n, i in enumerate(idx):
        s = plan["scenes"][i]
        ap = audio_path(d, plan, s)
        has_audio = ap is not None and ap.exists()
        if has_audio:
            dur = max(probe(ap), s.get("secs", 0))
        elif s["show"] == "talk" and is_lipsync(plan, s) and clip_path(d, plan, s).exists():
            dur = probe(clip_path(d, plan, s))
        else:
            dur = s.get("secs") or (est_secs(plan, s) if s.get("say") else 3)
        nxt = plan["scenes"][idx[n + 1]] if n + 1 < len(idx) else {}
        end_of_take = not nxt or nxt.get("chapter") or (voiced(plan, nxt) and voiced(plan, s) and voice_of(plan, nxt) != voice_of(plan, s)) or not voiced(plan, s)
        film = acting(plan) and s["show"] == "talk"  # the take has its own air, and its shots run on
        slot = dur + (CHAPTER_GAP if nxt.get("chapter") else GAP if end_of_take and not film else 0)
        sc = {k: v for k, v in s.items() if k not in ("prompt", "action", "src", "query", "photo", "direction", "say", "cast", "sfx", "shot", "place", "beat", "ref")}
        sc |= {"audio": rel(ap) if has_audio else None, "from": round(t * F), "frames": round(slot * F)}
        if film and n and any(x is s for a in acts(plan) for x in a[1:]):
            sc.setdefault("transition", "cut")
        if s.get("speaker") in chars and s["show"] == "talk" and not s.get("lower"):
            first = next(j for j, x in enumerate(plan["scenes"]) if x.get("speaker") == s["speaker"] and x["show"] == "talk")
            if first == i:  # name the speaker the first time they appear
                c = chars[s["speaker"]]
                sc["lower"] = {"name": c.get("name", s["speaker"]), "role": c.get("role", "")}
        if s["show"] in DRAWN:
            sc["img"] = rel(img_path(d, plan, s))
        lip = is_lipsync(plan, s) and clip_path(d, plan, s).exists()
        if s["show"] in ("video", "t2v") or lip:
            f = clip_path(d, plan, s)
            sc["clip"] = rel(f)
            sc["rate"] = 1.0 if s["show"] == "talk" else max(0.5, min(1.0, probe(f) / slot))
            sc["sound"] = bool(s.get("sound")) or (s["show"] == "talk" and not talk_own_voice(plan))
            if sc["rate"] < 0.9 and not sc["sound"]:  # a real slow-down: in-between frames are made here, so it doesn't stutter
                slow = f.with_name(f"{f.stem}_x{round(sc['rate'] * 100)}.mp4")
                if not slow.exists():
                    ff("-i", f, "-an", "-vf", f"setpts=PTS/{sc['rate']:.4f},minterpolate=fps={F}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1",
                       "-c:v", "libx264", "-crf", "17", "-pix_fmt", "yuv420p", slow)
                sc["clip"], sc["rate"] = rel(slow), 1.0
        if s["show"] == "footage":
            f = footage(d, view, s.get("src") or s["file"], s.get("x", 0.5))
            sc["file"], sc["rate"] = rel(f), min(1.0, (probe(f) - s.get("start", 0)) / slot)
            if sc["rate"] < 0.7:  # too short for its line: loop it rather than crawl
                looped = f.with_name(f"{f.stem}_loop{round(slot * 10)}.mp4")
                if not looped.exists():
                    ff("-stream_loop", "-1", "-i", f, "-t", f"{slot + s.get('start', 0) + 0.5:.2f}", "-c", "copy", looped)
                f = looped
                sc["file"], sc["rate"] = rel(f), 1.0
            if st.get("fx", True):
                sc["gain"] = gain(f, s.get("start", 0), min(slot, probe(f)))
        if s["show"] == "talk" and not lip:
            sc["show"] = "image"  # talk = still: the portrait, animated, under the line
            sc.setdefault("camera", "push-in")
        if s.get("chapter"):
            chapters.append(f"{int(t // 60)}:{int(t % 60):02d} {s['chapter']}")
        if s.get("sfx") and st.get("sfx") and (d / "sfx" / f"{h(s['sfx'])}.mp3").exists():
            sc["sfxFile"] = f"sfx/{h(s['sfx'])}.mp3"
        say = spoken(s.get("say", ""))
        sentences = re.findall(r"[^.!?]+[.!?]*", say) or ([say] if say else [])
        total, a = sum(map(len, sentences)) or 1, t
        for sent in sentences:
            b = a + dur * len(sent) / total
            srt.append((a, b, sent.strip()))
            a = b
        scenes.append(sc)
        t += slot
    dice = plan.get("dice") or {}
    theme = dict(dice.get("theme") or {})
    brand = config.load().get("brand") or {}
    words = brand.get("outro") or plan.get("outro") or brand.get("name")  # an end card with nothing to say is not shown
    end = 0 if st["aspect"] in ("9:16", "4:5") or only is not None or not words else (4 if st.get("chapters") else 2.5)
    total = round((t + end) * F)
    if st.get("fx", True):
        for sc, k in zip(scenes, tx_kinds(scenes, theme.get("enter", "fade"))):
            sc["transition"] = k
    props = {"width": W, "height": H, "fps": F, "total": total, "scenes": scenes, "music": "music.mp3" if (d / "music.mp3").exists() else None,
             "theme": theme, "captions": dice.get("captions", st.get("captions", "karaoke")) if st.get("captions") != "none" else "none",
             "fx": bool(st.get("fx", True)), "fxList": dice.get("fx", []), "title": plan.get("title", ""),
             "endCard": {"frames": round(end * F), "text": brand.get("outro") or plan.get("outro") or "", "name": brand.get("name", "")} if end else None,
             "watermark": brand.get("watermark")}
    props["words"] = spoken_words(d, plan, scenes, idx)
    return props, chapters, srt


def remotion_dir() -> Path:
    from . import setup
    return setup.ensure_remotion()


def remotion(d, props, out, scale, quality="final"):
    pf = d / "props.json"
    pf.write_text(json.dumps(props))
    cmd = ["npx", "remotion", "render", "src/index.tsx", "Video", str(out), f"--props={pf}", f"--public-dir={d}", f"--scale={scale}",
           "--codec=h264", "--audio-codec=aac", "--audio-bitrate=320k", "--log=error", "--concurrency=50%"]
    cmd += ["--crf=16"] if quality == "final" else ["--crf=26"]
    subprocess.run(cmd, cwd=remotion_dir(), check=True)


def sheets(out, props, src):
    tmp = out / "frames"
    tmp.mkdir(exist_ok=True)
    for old in [*out.glob("sheet_*.jpg"), *tmp.glob("*.jpg")]:
        old.unlink()
    F = props["fps"]
    pmap(lambda isc: ff("-ss", f"{(isc[1]['from'] + isc[1]['frames'] / 2) / F:.2f}", "-i", src, "-frames:v", "1", "-vf", "scale=-2:360", tmp / f"{isc[0]:03d}.jpg"),
         list(enumerate(props["scenes"])))
    grid = "6x2" if props["height"] > props["width"] else "4x4"
    ff("-i", tmp / "%03d.jpg", "-vf", f"tile={grid}", "-q:v", "3", out / "sheet_%02d.jpg")


def preview(d, plan):
    props = timeline(d, plan)[0]
    out = d / "out"
    out.mkdir(exist_ok=True)
    remotion(d, props, out / "preview.mp4", 0.5, "draft")
    sheets(out, props, out / "preview.mp4")
    print(f"preview ✓ {out / 'preview.mp4'} + contact sheets out/sheet_*.jpg")


def finish(raw, dst):
    """Loudness to -14 LUFS (where YouTube, TikTok and Instagram normalise), web-friendly mp4."""
    ff("-i", raw, "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart", dst)
    raw.unlink()


def plan_key(d) -> str:
    """The plan on disk as one key, without its notes and its budget. The render leaves it in metadata.json. It is the file as
    written, not as loaded: a later ezv with one more default setting must not make every finished video look out of date."""
    p = json.loads((d / "plan.json").read_text())
    p["settings"] = {k: v for k, v in (p.get("settings") or {}).items() if k != "max_cost"}
    return h(json.dumps({k: v for k, v in p.items() if k not in ("revision", "review")}, sort_keys=True))


def stale(d) -> bool:
    """The finished video shows an earlier plan: something changed since it was rendered. False when there is no video yet."""
    video, meta = d / "out" / "video.mp4", d / "out" / "metadata.json"
    if not video.exists():
        return False
    key = json.loads(meta.read_text()).get("plan") if meta.exists() else None
    return key != plan_key(d) if key else (d / "plan.json").stat().st_mtime > video.stat().st_mtime  # a video from before the key: by date


def credits(plan) -> list:
    out = []
    for s in plan["scenes"]:
        if s.get("credit") and s.get("show") in ("footage", "image") and (s.get("src") or s.get("file") or s.get("photo")):
            src = s.get("src")
            link = next((c.get("url") or (f"https://youtu.be/{c['yt']}" if "/" not in c.get("yt", "/") else c.get("yt")) for c in parts(src) if isinstance(c, dict)), None) if src else s.get("source_url")
            out.append(f"{s['credit']}" + (f" — {link}" if link else ""))
    return list(dict.fromkeys(out))


def render(d, plan):
    props, chapters, srt = timeline(d, plan)
    out, raw = d / "out", d / "out" / "raw.mp4"
    out.mkdir(exist_ok=True)
    remotion(d, props, raw, S(plan)["res"] / 1080)
    finish(raw, out / "video.mp4")
    ts = lambda x: f"{int(x // 3600):02d}:{int(x % 3600 // 60):02d}:{int(x % 60):02d},{int(x % 1 * 1000):03d}"
    (out / "captions.srt").write_text("\n".join(f"{i + 1}\n{ts(a)} --> {ts(b)}\n{txt}\n" for i, (a, b, txt) in enumerate(srt)))
    cr = credits(plan)
    desc = plan.get("description", "").strip()
    if chapters:  # only the render knows real timestamps: drop any chapter list the writer made up
        desc = re.sub(r"\n{3,}", "\n\n", WRITER_CHAPTERS.sub("", desc)).strip()
    if chapters and S(plan).get("chapters"):
        desc += "\n\nChapters\n" + "\n".join(chapters)
    if cr:
        desc += "\n\nFootage and photos\n" + "\n".join(cr)
    desc += "\n\nMade with AI: narration, images and clips are AI-generated" + (" (real footage credited above)." if cr else ".")
    (out / "description.txt").write_text(desc + "\n")
    spent = api.spent(d)
    (out / "metadata.json").write_text(json.dumps({"title": plan.get("title"), "tags": plan.get("tags", []), "format": S(plan)["format"],
                                                   "aspect": S(plan)["aspect"], "resolution": out_size(plan), "seconds": round(probe(out / "video.mp4"), 1),
                                                   "cost_usd": round(spent, 2), "synthetic_content": True, "plan": plan_key(d)}, indent=2))
    size = (out / "video.mp4").stat().st_size / 2 ** 20
    print(f"render ✓ {out / 'video.mp4'} ({probe(out / 'video.mp4'):.0f} s, {size:.1f} MB, {'x'.join(map(str, out_size(plan)))}) | spent ${spent:.2f}")


PLACES = (  # id, name, its upload page, how many hashtags sit well there, where its AI label is
    ("youtube", "YouTube", "https://www.youtube.com/upload", 3, "In the upload's details, under “Altered content”, answer Yes."),
    ("tiktok", "TikTok", "https://www.tiktok.com/tiktokstudio/upload", 5, "Switch on “AI-generated content” before you post."),
    ("instagram", "Instagram", "https://www.instagram.com/", 5, "Add the AI label before you share."))


def post(d, plan) -> dict:
    """What to paste where when the finished video is uploaded by hand (`ezv post`): for each place its upload page, the title and
    caption cut to what it takes, and where its AI label is. Nothing is uploaded from here and no account is touched: every
    platform's upload API wants a registered, reviewed app of ezv's own, and two of them a secret no open program can keep."""
    out = d / "out"
    if not (out / "video.mp4").exists():
        raise SystemExit(f"{d.name} has no finished video yet: `ezv run {d.name}`")
    title, about = str(plan.get("title", "")).strip(), str(plan.get("description", "")).strip()
    desc = (out / "description.txt").read_text().strip() if (out / "description.txt").exists() else about
    words = [str(x).strip().lstrip("#") for x in plan.get("tags") or [] if str(x).strip()]
    tags = list(dict.fromkeys(t for t in (re.sub(r"\W", "", w) for w in words) if t))
    hashed = lambda n: " ".join("#" + t for t in tags[:n])
    short = S(plan)["aspect"] in ("9:16", "4:5", "1:1") and probe(out / "video.mp4") <= 180  # what YouTube takes as a Short
    places = []
    for pid, name, url, n, ai in PLACES:
        if pid == "youtube":
            fields = [["Title", title[:100]], ["Description", "\n\n".join(x for x in (desc, hashed(n)) if x)[:5000]], ["Tags", ", ".join(words)[:500]]]
        else:
            fields = [["Caption", "\n\n".join(x for x in (title, about.split("\n\n")[0], hashed(n)) if x)[:2200]]]
        places.append({"id": pid, "name": name + (" Shorts" if pid == "youtube" and short else ""), "upload": url, "fields": fields, "ai": ai})
    return {"video": str(out / "video.mp4"), "thumbnails": sorted(str(p) for p in out.glob("thumb[0-9].jpg")), "places": places}


def cutdowns(d, plan):
    """plan "cutdowns": [{"scenes": [0, 1, 2, 7], "aspect": "9:16", "title": "..."}] → out/cut<N>.mp4 from the same assets
    (e.g. a vertical Short cut from a YouTube video): the scenes listed, in that order."""
    for n, c in enumerate(plan.get("cutdowns") or [], 1):
        props = timeline(d, plan, only=c["scenes"], aspect=c.get("aspect", "9:16"))[0]
        if c.get("aspect", "9:16") in ("9:16", "4:5") and props["captions"] == "none":
            props["captions"] = "karaoke"
        raw = d / "out" / f"cut{n}.raw.mp4"
        remotion(d, props, raw, S(plan)["res"] / 1080)  # res is the short side, whatever the aspect
        finish(raw, d / "out" / f"cut{n}.mp4")
        print(f"cut{n} ✓ {c.get('title', '')} ({props['total'] / props['fps']:.0f} s, {c.get('aspect', '9:16')})")


STAGES = {"footage": fetch, "voice": voice, "images": images, "clips": clips, "music": music, "sfx": sfx, "thumbs": thumbs,
          "preview": preview, "render": render, "cutdowns": cutdowns}
ORDER = ("sources", "footage", "voice", "images", "clips", "music", "sfx", "thumbs", "render", "cutdowns")


def status(d, **kw):
    f = d / "status.json"
    cur = json.loads(f.read_text()) if f.exists() else {}
    cur |= kw | {"updated": time.strftime("%F %T"), "spent": round(api.spent(d), 4)}
    f.write_text(json.dumps(cur, indent=1))


def load(d) -> dict:
    f = d / "plan.json"
    if not f.exists():
        raise SystemExit(f"no plan at {f}: write one with `ezv script \"idea\"` (or by hand, see `ezv guide`)")
    plan = json.loads(f.read_text())
    plan.setdefault("settings", {})
    plan["settings"] = presets.resolve(plan["settings"].get("mode"), plan["settings"].get("format"), plan["settings"])
    return norm(plan)


def run(d, plan, stages=None):
    """Run stages in order (default: everything). Footage queries are resolved first; the plan is checked before any spend."""
    from . import sources, universe
    stages = list(stages or ORDER)
    universe.sets(d, plan)
    status(d, stage="check", error=None, started=time.strftime("%F %T"))
    if "sources" in stages:
        sources.resolve(d, plan)
        stages.remove("sources")
    stops = []
    if any(s in stages for s in ("voice", "images", "clips", "render")) and not check(d, plan, stops=stops):
        if stops:
            raise api.Blocked(stops[0])
        status(d, stage="check", error="plan check failed")
        raise SystemExit("fix plan.json first (see the ✗ lines)")
    for name in stages:
        status(d, stage=name)
        STAGES[name](d, plan)
    outs = sorted(str(p.relative_to(d)) for p in (d / "out").glob("*") if p.suffix in (".mp4", ".jpg", ".srt", ".txt", ".json")) if (d / "out").exists() else []
    status(d, stage="done", outputs=outs)
