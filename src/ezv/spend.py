"""What was spent, and the limits on it: a video (settings.max_cost), a universe (its cast and its episodes together) and the month.

Every paid call is made inside `paying`: refused when it would pass a limit, counted while it runs (also by other ezv processes), then
logged at what it cost. A video has its own cost.log; spend.log, beside the config, holds a copy of every line of it, so a deleted video
does not give its money back. Limits are the person's: the MCP tools read them and cannot raise the month's or a universe's."""
import contextlib
import json
import os
import time
import uuid
from collections import Counter
from pathlib import Path

from . import config


class BudgetError(RuntimeError):
    pass


class Blocked(Exception):
    """A stop only the person can lift: on a provider's side (a key's spending limit, no credit, a key it no longer takes, a model turning
    requests away, no connection) or their own limit for the month or a universe. Not a RuntimeError on purpose: the fallbacks that catch
    those (another image model, a second take, an unchecked still) cannot get round it, so the job stops at once. Everything made is kept,
    so carrying on once it is fixed pays for nothing twice. api.blocked() reads the message back into what to do."""


def alive(pid) -> bool:
    if not pid or pid < 0:  # to os.kill those are whole groups of processes
        return False
    if os.name == "nt":  # os.kill(pid, 0) is a Ctrl+C there
        import ctypes
        k, code = ctypes.windll.kernel32, ctypes.c_ulong()
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(h) and code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except OSError:
        return False
    return True


@contextlib.contextmanager
def locked():
    """One at a time, over every ezv process of this user. Not to be nested."""
    config.home().mkdir(parents=True, exist_ok=True)
    with open(config.home() / "spend.lock", "a+b") as fh:  # let go when the file closes, or its process dies
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX)
        yield


# ---------- the record ----------
def lines(d) -> list:
    """[time, what, $, provider] of every paid call in a video's cost.log (the provider came with 0.10: before, it was OpenRouter)."""
    f = Path(d) / "cost.log"
    rows = [l.split("\t") for l in f.read_text(encoding="utf-8").splitlines() if l.count("\t") >= 2] if f.exists() else []
    return [[r[0], r[1], round(float(r[2]), 5), r[3] if len(r) > 3 else "openrouter"] for r in rows]


def spent(d) -> float:
    return sum(r[2] for r in lines(d))


def log_cost(d, what: str, usd, by="openrouter"):
    if usd is None:
        return
    d.mkdir(parents=True, exist_ok=True)
    with locked():
        with open(d / "cost.log", "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%F %T')}\t{what}\t{float(usd):.5f}\t{by}\n")
        record([d])


def universe_of(d) -> dict | None:
    """The universe a folder belongs to: its own, or the one its video is an episode of."""
    try:
        f = d / "universe.json"
        if not f.exists():
            slug = (json.loads((d / "plan.json").read_text(encoding="utf-8")).get("universe") or {}).get("slug")
            f = slug and d.parent / slug / "universe.json"
        return json.loads(f.read_text(encoding="utf-8")) if f else None
    except (OSError, ValueError, AttributeError):  # no plan yet, a plan half written, a universe that was deleted
        return None


def name_of(u) -> str:  # a universe deleted and started again under the same name starts from nothing
    return f"{u['slug']} {u.get('created', '')}" if u else ""


def record(dirs) -> list:
    """Copy the lines of these videos that spend.log does not have yet (also those from before it existed). → every line of it:
    [time, $, provider, universe, video, what]. Within `locked`. ponytail: reads every cost.log each time, fine for hundreds of videos."""
    f = config.home() / "spend.log"
    rows = [l.split("\t") for l in f.read_text(encoding="utf-8").splitlines() if l.count("\t") == 5] if f.exists() else []
    rows = [[r[0], float(r[1]), *r[2:]] for r in rows]
    have, new = Counter((r[0], r[5], r[1]) for r in rows), []
    for d in dirs:
        left, u = have.copy(), None
        for at, what, usd, by in lines(d):
            if left[at, what, usd] > 0:  # there, also when the folder was moved, renamed or copied
                left[at, what, usd] -= 1
                continue
            u = name_of(universe_of(d)) if u is None else u
            new.append([at, usd, by, u, d.name, what])
            have[at, what, usd] += 1
    if new:
        with open(f, "a", encoding="utf-8") as fh:
            fh.writelines("\t".join([r[0], f"{r[1]:.5f}", *r[2:]]) + "\n" for r in new)
    return rows + new


# ---------- calls being made ----------
def holds(change=None) -> dict:
    """What is being paid for right now, by any ezv process: {id: {usd, pid, video, universe, job}}. Within `locked`. A clip a provider has
    taken (`job`, the file kept beside it until it is fetched) is still to be billed when its process is gone; anything else of a dead
    process is dropped. change: {id: a hold, or None to let go}"""
    f = config.home() / "held.json"
    try:
        was = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        was = {}
    now = {k: v for k, v in (was | (change or {})).items() if v and (alive(v["pid"]) or (v.get("job") and Path(v["job"]).exists()))}
    if now != was:
        tmp = f.with_name("held.json.part")
        tmp.write_text(json.dumps(now), encoding="utf-8")
        tmp.replace(f)
    return now


# ---------- limits ----------
OVER = {  # which limit → (what it would take there, whose limit, how to lift it)
    "video": ("this video", "over max_cost ${cap:.2f}", "Raise it (--max-cost) or pick a cheaper mode/model; everything made so far is cached."),
    "universe": ("the universe “{name}”", "over its limit of ${cap:.2f} for its cast and episodes together", "Raise it on the universe's page in the app, or with "
                 "`ezv universe edit {slug} limit=<$>`."),
    "month": ("this month", "over your limit of ${cap:.2f} a month", "Raise it in the app's Settings, or with `ezv limits --month <$>`; or wait for the 1st.")}


def limits(d=None, cap=None) -> list:
    """The limits a video (or a universe's cast) is under: [{kind, name, cap, used, held}], $. used: spent, and clips taken by a provider
    that nobody is waiting for; held: calls being made right now. Within `locked`."""
    d = Path(d).resolve() if d else None
    root, own = d.parent if d else config.workdir(), config.load().get("limits") or {}
    rows, now, u, month = record(f.parent for f in root.glob("*/cost.log")), holds().values(), universe_of(d) if d else None, time.strftime("%Y-%m")
    out = []
    for kind, name, top, was, mine in (
            ("video", d and d.name, cap, spent(d) if d else 0, lambda h: h["video"] == str(d)),
            ("universe", u and u["name"], u and (u.get("limit") or own.get("universe")), sum(r[1] for r in rows if u and r[3] == name_of(u)), lambda h: h["universe"] == name_of(u)),
            ("month", month, own.get("month"), sum(r[1] for r in rows if r[0].startswith(month)), lambda h: True)):
        if top or (kind == "video" and top is not None):
            left = [h for h in now if mine(h) and not alive(h["pid"])]
            out.append({"kind": kind, "name": name, "slug": u and u["slug"], "cap": float(top), "used": was + sum(h["usd"] for h in left),
                        "held": sum(h["usd"] for h in now if mine(h)) - sum(h["usd"] for h in left)})
    return out


def over(at, est, what) -> str:
    where, whose, fix = (x.format(**at) for x in OVER[at["kind"]])
    return f"{'budget' if at['kind'] == 'video' else 'limit'}: {what} (~${est:.2f}) would take {where} to ${at['used'] + est:.2f}, {whose}. {fix}"


def guard(d, cap, est: float, what: str, hold=None, job=None):
    """Refuse a paid call that would pass a limit: the video's own (BudgetError), its universe's or the month's (Blocked). hold: count it
    under this id from now on. When it only fits once the calls being made have come in below their estimates, it waits for them."""
    d, said = Path(d).resolve(), False
    while True:
        with locked():
            at = limits(d, cap)
            for x in at:
                if x["used"] + est > x["cap"] + 1e-9:
                    raise (BudgetError if x["kind"] == "video" else Blocked)(over(x, est, what))
            if all(x["used"] + x["held"] + est <= x["cap"] + 1e-9 for x in at):
                if hold:
                    holds({hold: {"usd": est, "pid": os.getpid(), "video": str(d), "universe": name_of(universe_of(d)), "job": job}})
                return
        if not said:
            said = print(f"  {what} waits: with what is being made right now it could pass a spending limit", flush=True) or True
        time.sleep(2)


@contextlib.contextmanager
def paying(d, cap, est: float, what: str, job=None):
    """Around one paid call and its log_cost. job: where the provider's receipt for a clip is kept until the clip is fetched; one that is
    already there was let through before, and is only counted."""
    k = str(job) if job else uuid.uuid4().hex
    if job and job.exists():
        with locked():
            holds({k: {"usd": est, "pid": os.getpid(), "video": str(Path(d).resolve()), "universe": name_of(universe_of(d)), "job": k}})
    else:
        guard(d, cap, est, what, k, job and k)
    try:
        yield
    finally:
        with locked():
            kept = job and job.exists() and holds().get(k)  # taken and not fetched: owed, whoever fetches it
            holds({k: kept | {"pid": 0} if kept else None})


def room(d, cap) -> float:
    """$ left before the tightest limit of a video."""
    with locked():
        return min((x["cap"] - x["used"] - x["held"] for x in limits(d, cap)), default=float("inf"))


def summary() -> dict:
    """The month and the limits, for `ezv limits` and the app's Settings."""
    cfg, month = config.load(), time.strftime("%Y-%m")
    with locked():
        rows, now = record(f.parent for f in config.workdir().glob("*/cost.log")), holds()
    by, months = Counter(), Counter()
    for at, usd, who, *_ in rows:
        months[at[:7]] += usd
        if at.startswith(month):
            by[who] += usd
    own = cfg.get("limits") or {}
    return {"month": month, "spent": round(months[month], 4), "being_made": round(sum(h["usd"] for h in now.values()), 4), "by": {k: round(v, 4) for k, v in by.items()},
            "months": {k: round(v, 4) for k, v in sorted(months.items())[-6:]},
            "limits": {"month": own.get("month"), "universe": own.get("universe"), "video": (cfg.get("settings") or {}).get("max_cost")}}


def set_limits(**to) -> dict:
    """month, universe (each of them, unless it has its own) and video (each, unless it says otherwise): $, or 0 for none."""
    cfg = config.load()
    for k, v in to.items():
        if v is None:
            continue
        try:
            v = 0.0 if str(v).strip().lower() in ("", "0", "off", "none") else float(v)
        except ValueError:
            raise SystemExit(f"{k}: '{v}' is not an amount") from None
        if not 0 <= v < 1e6:
            raise SystemExit(f"{k}: an amount in $, or 0 for no limit")
        box, name = ("settings", "max_cost") if k == "video" else ("limits", k)
        cfg[box] = {a: b for a, b in (cfg.get(box) or {}).items() if a != name} | ({name: v} if v else {})
    config.save(cfg)
    return summary()
