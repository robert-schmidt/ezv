"""Real material: search, licence checks, and only as much as may be used.

Openly licensed sources (public domain, CC0, CC BY) are used whole and credited: Wikimedia Commons, the Internet Archive,
Creative Commons YouTube uploads, Openverse photos. A standard-licence YouTube video is excerpted for at most
config yt_max_secs seconds per source (default 5), always credited and linked, and only when settings.footage is
"auto+youtube" or the plan names it. ShareAlike, NonCommercial and NoDerivatives material is never used.
These are conservative defaults, not legal advice: you are responsible for what you publish."""
import json
import os
import re
import subprocess
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

from . import api, config, engine
from .api import h

OPEN = re.compile(r"public ?domain|^pd|pdm|cc0|cc[- ]?by(?![- ]?(sa|nc|nd))|creative commons attribution(?! ?-? ?(share|non|no))|no known copyright|"
                  r"publicdomain|licenses/by/", re.I)


def usable(licence: str) -> bool:
    return bool(licence) and bool(OPEN.search(licence)) and not re.search(r"\b(SA|NC|ND)\b|share ?alike|non-?commercial|no ?deriv", licence, re.I)


def get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": api.UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


# ---------- search ----------
def commons(q, n=8, kind="video"):
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrsearch": f"filetype:{'video' if kind == 'video' else 'bitmap'} {q}",
        "gsrlimit": n, "prop": "imageinfo", "iiprop": "url|size|extmetadata|mediatype"})
    out = []
    for p in sorted(get(url).get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0)):
        ii = p["imageinfo"][0]
        m = ii.get("extmetadata", {})
        lic = m.get("LicenseShortName", {}).get("value", "")
        who = re.sub(r"<[^>]+>|\s+", " ", m.get("Artist", {}).get("value", "?")).strip()
        out.append({"source": "commons", "title": p["title"][5:], "url": ii["url"].split("?")[0], "page": ii.get("descriptionurl"), "licence": lic,
                    "author": who[:60], "duration": round(float(ii.get("duration") or 0), 1), "height": ii.get("height"), "usable": usable(lic)})
    return out


def archive(q, n=8):
    query = f"({q}) AND mediatype:(movies) AND (licenseurl:*publicdomain* OR licenseurl:*creativecommons.org/licenses/by/*)"
    url = "https://archive.org/advancedsearch.php?" + urllib.parse.urlencode({"q": query, "fl[]": ["identifier", "title", "licenseurl", "creator"], "rows": n, "output": "json"}, doseq=True)
    out = []
    for doc in get(url).get("response", {}).get("docs", []):
        out.append({"source": "archive", "title": str(doc.get("title", ""))[:80], "id": doc["identifier"], "page": f"https://archive.org/details/{doc['identifier']}",
                    "licence": doc.get("licenseurl", ""), "author": str(doc.get("creator", "Internet Archive"))[:60], "usable": usable(doc.get("licenseurl", ""))})
    return out


def archive_file(ident):
    """(direct mp4 url, duration) of an Internet Archive item's first h.264 file."""
    md = get(f"https://archive.org/metadata/{ident}")
    files = [f for f in md.get("files", []) if f.get("name", "").endswith(".mp4")]
    if not files:
        return None, 0
    f = sorted(files, key=lambda f: ("h.264" not in f.get("format", "").lower(), -float(f.get("height") or 0)))[0]
    ln = str(f.get("length", "0"))
    dur = engine.sec(ln) if ":" in ln else float(ln or 0)
    return f"https://archive.org/download/{ident}/{urllib.parse.quote(f['name'])}", dur


def youtube(q, n=8, cc=True):
    src = ("https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": q, "sp": "EgIwAQ=="})) if cc else f"ytsearch{n}:{q}"
    r = subprocess.run(["yt-dlp", "--flat-playlist", "--playlist-end", str(n + 2), "--no-warnings", "--print", "%(id)s\t%(duration)s\t%(channel)s\t%(title)s", src],
                       capture_output=True, text=True, timeout=120)
    out = []
    for line in r.stdout.splitlines():
        vid, dur, ch, title = (line.split("\t") + ["", "", "", ""])[:4]
        if dur in ("NA", "None", ""):
            continue  # a channel or playlist, not a video
        out.append({"source": "youtube-cc" if cc else "youtube", "yt": vid, "title": title[:80], "author": ch, "duration": float(dur),
                    "licence": "CC BY (check with scout)" if cc else "", "usable": cc, "page": f"https://youtu.be/{vid}"})
    return out[:n]


def yt_licence(vid) -> str:
    r = subprocess.run(["yt-dlp", "--no-warnings", "--skip-download", "--print", "%(license)s", f"https://www.youtube.com/watch?v={vid}"],
                       capture_output=True, text=True, timeout=120)
    return r.stdout.strip()


def openverse(q, n=8):
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode({"q": q, "license": "cc0,pdm,by", "page_size": n, "mature": "false"})
    out = []
    for x in get(url).get("results", []):
        lic = f"{x.get('license', '')} {x.get('license_version', '')}".strip()
        out.append({"source": "openverse", "title": (x.get("title") or "")[:80], "url": x["url"], "page": x.get("foreign_landing_url"), "author": (x.get("creator") or "?")[:60],
                    "licence": "CC0" if lic.startswith("cc0") else "Public domain" if lic.startswith("pdm") else f"CC BY {x.get('license_version', '')}".strip(),
                    "width": x.get("width"), "height": x.get("height"), "usable": True})
    return out


def find(q, kind="video", n=8):
    """Candidates for a subject, safest licence first. kind: video | image."""
    res = []
    jobs = [lambda: commons(q, n, kind)] + ([lambda: archive(q, n), lambda: youtube(q, n, True), lambda: youtube(q, n, False)] if kind == "video" else [lambda: openverse(q, n)])
    for j in jobs:
        try:
            res += j()
        except Exception as e:
            res.append({"source": "error", "title": str(e)[:120], "usable": False})
    return res


def show(q, kind="video", n=8):
    yt_max = config.load()["yt_max_secs"]
    for c in find(q, kind, n):
        if c["source"] == "error":
            print(f"  ! {c['title']}")
            continue
        rule = "open licence, use freely, credit" if c["usable"] else (f"standard licence: ≤ {yt_max}s, credited" if c["source"] == "youtube" else "not usable")
        where = c.get("url") or c.get("yt") or c.get("id")
        print(f"[{c['source']}] {c.get('licence', '')[:22]:22} {c.get('duration', '') or '':>6}  {c['title'][:60]}  ({c.get('author', '')[:30]})\n    {where}   → {rule}")


# ---------- scout: shots of a video, to pick from/to inside one shot ----------
def scout(src):
    url = src if "/" in src else f"https://www.youtube.com/watch?v={src}"
    out = config.cache() / "scout" / h(url)
    out.mkdir(parents=True, exist_ok=True)
    print(subprocess.run(["yt-dlp", "--no-warnings", "--skip-download", "--print",
                          "%(channel)s | licence: %(license|standard licence: short excerpts only)s | %(duration)ss | %(height)sp | %(title)s", url],
                         capture_output=True, text=True).stdout.strip())
    f = next(out.glob("v.*"), None)
    if not f:
        subprocess.run(["yt-dlp", "-q", "--no-warnings", "-f", "bv*[height<=360]/b[height<=360]/b", "-o", str(out / "v.%(ext)s"), url], check=True)
        f = next(out.glob("v.*"))
    edges = [0.0] + [t for t in engine.shots(f) if t > 0.3] + [engine.probe(f)]
    rows = [(a, b) for a, b in zip(edges, edges[1:]) if b - a >= 0.5]
    tiles = [(k, t) for k, (a, b) in enumerate(rows) for t in ([(a + b) / 2] if b - a <= 4 else [a + 1.5 + 3 * i for i in range(int((b - a - 1) // 3) + 1)])]
    for old in out.glob("*.jpg"):
        old.unlink()
    engine.pmap(lambda it: engine.ff("-ss", f"{it[1][1]:.2f}", "-i", f, "-frames:v", "1", "-vf",
                                     "scale=320:180:force_original_aspect_ratio=decrease,pad=320:180:(ow-iw)/2:(oh-ih)/2", out / f"f{it[0]:03d}.jpg"), list(enumerate(tiles)))
    engine.ff("-i", out / "f%03d.jpg", "-vf", "tile=6x6", "-q:v", "3", out / "shots_%02d.jpg")
    lines = [f"  shot {k:3}  {a:7.2f} – {b:7.2f}s  ({b - a:4.1f}s)" for k, (a, b) in enumerate(rows)]
    print("\n".join(lines))
    print(f"sheets: {', '.join(str(p) for p in sorted(out.glob('shots_*.jpg')))}")
    return {"shots": rows, "sheets": [str(p) for p in sorted(out.glob("shots_*.jpg"))]}


# ---------- automatic sourcing for plan scenes with a 'query' / 'photo' ----------
def _persist(d, plan):
    f = d / "plan.json"
    disk = json.loads(f.read_text()) if f.exists() else plan
    for s_disk, s in zip(disk.get("scenes", []), plan["scenes"]):
        for k in ("show", "src", "file", "credit", "source_url", "prompt", "query", "photo"):
            if k in s:
                s_disk[k] = s[k]
            else:
                s_disk.pop(k, None)
    f.write_text(json.dumps(disk, indent=1, ensure_ascii=False))


def auto_footage(d, plan, s) -> bool:
    need = engine.est_secs(plan, s) + 0.5
    q, mode = s["query"], engine.S(plan).get("footage", "auto")
    try:
        for c in commons(q, 6):
            if c["usable"] and c["duration"] >= min(need, 3):
                a = max(0.0, c["duration"] / 2 - need / 2)
                s["src"] = {"url": c["url"], "from": round(a, 2), "to": round(min(c["duration"], a + need), 2), "licence": c["licence"]}
                s["credit"], s["source_url"] = f"{c['author']} / Wikimedia Commons, {c['licence']}", c["page"]
                return True
        for c in archive(q, 5):
            if not c["usable"]:
                continue
            url, dur = archive_file(c["id"])
            if url and dur >= min(need, 3):
                a = max(0.0, min(dur / 3, dur - need))
                s["src"] = {"url": url, "from": round(a, 2), "to": round(min(dur, a + need), 2), "licence": "Public domain" if "publicdomain" in c["licence"] else "CC BY"}
                s["credit"], s["source_url"] = f"{c['author']} / Internet Archive, {s['src']['licence']}", c["page"]
                return True
        for c in youtube(q, 5, cc=True):
            if c["duration"] >= need + 2 and "Creative Commons" in (lic := yt_licence(c["yt"])):
                a = max(0.0, min(c["duration"] / 3, c["duration"] - need))
                s["src"] = {"yt": c["yt"], "from": round(a, 2), "to": round(a + need, 2), "licence": "CC BY"}
                s["credit"], s["source_url"] = f"{c['author']} on YouTube, CC BY", c["page"]
                return True
        if mode == "auto+youtube":
            cap = config.load()["yt_max_secs"]
            for c in youtube(q, 5, cc=False):
                if c["duration"] > cap + 4:
                    a = round(c["duration"] / 3, 2)
                    s["src"] = {"yt": c["yt"], "from": a, "to": round(a + min(cap, need), 2)}
                    s["credit"], s["source_url"] = f"{c['author']} on YouTube (excerpt)", c["page"]
                    return True  # a line longer than the cap loops the excerpt (timeline marks it)
    except Exception as e:
        print(f"  ! footage search '{q}': {str(e)[:120]}")
    return False


def auto_photo(d, plan, s) -> bool:
    q = s["photo"]
    try:
        for c in commons(q, 6, "image") + openverse(q, 6):
            if not c["usable"] or not c.get("url") or (c.get("width") or 9999) < 800:
                continue
            ext = Path(urllib.parse.urlparse(c["url"]).path).suffix.lower()
            if ext not in (".jpg", ".jpeg", ".png", ".webp"):
                continue
            f = d / "photos" / f"{h(c['url'])}{ext}"
            if not f.exists():
                req = urllib.request.Request(c["url"], headers={"User-Agent": api.UA})
                with urllib.request.urlopen(req, timeout=60) as r:
                    api.save(f, r.read())
            s["file"], s["credit"], s["source_url"] = str(f.relative_to(d)), f"Photo: {c['author']}, {c['licence']}", c.get("page")
            _persist(d, plan)
            return True
    except Exception as e:
        print(f"  ! photo search '{q}': {str(e)[:120]}")
    if s.get("prompt"):
        print(f"  ! no open photo for '{q}': generating it instead")
        s.pop("photo", None)
        _persist(d, plan)
    return False


def resolve(d, plan):
    """Fill every footage scene that has a 'query' but no 'src' (and image scenes with a 'photo' query) from open sources.
    Nothing usable → the scene becomes a generated AI clip of the same subject, labelled. Written back to plan.json."""
    if engine.S(plan).get("footage") == "off":
        for s in plan["scenes"]:
            if s.get("show") == "footage" and not (s.get("src") or s.get("file")):
                s.update({"show": "t2v", "prompt": s.get("prompt") or s.get("query", ""), "credit": "AI illustration"})
        return _persist(d, plan)
    n = 0
    for i, s in enumerate(plan["scenes"]):
        if s.get("show") == "footage" and s.get("query") and not (s.get("src") or s.get("file")):
            if auto_footage(d, plan, s):
                n += 1
                print(f"  scene {i}: footage '{s['query']}' → {s['credit']}")
            else:
                print(f"  scene {i}: no open footage for '{s['query']}': an AI clip instead")
                s.update({"show": "t2v", "prompt": s.get("prompt") or s["query"], "credit": s.get("credit") or "AI illustration"})
        if s.get("photo") and not s.get("file") and s.get("show") in engine.DRAWN:
            n += auto_photo(d, plan, s)
    _persist(d, plan)
    print(f"sources ✓ {n} found")
