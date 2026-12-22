"""Free stand-ins for the paid models, for the app's own test (test/e2e.mjs, the universe run). Python loads this at start because the
test puts the folder on PYTHONPATH: the real `ezv`, its jobs included, then draws flat colours and writes the same small script."""
import base64
import hashlib
import json
import re
import subprocess
import time

try:
    from ezv import api, dice, presets
except ImportError:  # some other Python started by the test
    api = None


def picture(prompt):
    hue = int(hashlib.sha1(prompt.encode()).hexdigest()[:4], 16) % 360
    out = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "gradients=s=256x256:c0=0xd0a080:c1=0x203050:x0=0:y0=0:x1=256:y1=256", "-vf", f"hue=h={hue}",
                          "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True, check=True).stdout
    return {"data": [{"b64_json": base64.b64encode(out).decode()}], "usage": {"cost": 0.01}}


def answer(messages):
    text = "\n".join(m["content"] if isinstance(m["content"], str) else m["content"][0]["text"] for m in messages)
    who = dict(re.findall(r"^- ([a-z0-9-]+): ([^,.\n]+)[,.]", text.split("THE CAST", 1)[1].split("They are fixed", 1)[0], re.M)) if "THE CAST" in text else {}
    if "reference portrait of" in text:
        return {"look": "a woman of 34, short black bob, mustard cardigan, a pen behind her ear", "voice": next(v for v in dice.VOICES if f"{v} (" in text), "delivery": "dry and quick"}
    if "head writer" in text:
        return {"pitches": [{"title": f"Idea {n}", "idea": f"{' and '.join(who.values()) or 'Someone'} find a {x} on the counter and nobody will say whose it is.", "cast": list(who)} for n, x in enumerate(("key", "letter", "cake"), 1)]}
    cast = list(who)[:3] or ["guest"]
    return {"logic": {"question": "Whose key is it?", "answer": "It was theirs all along."}, "beats": [{"point": "A key turns up on the counter."}, {"point": "It fits their own door.", "link": "therefore"}],
            "title": "The Key on the Counter", "description": "A key nobody owns.", "style": "whatever the model likes", "characters": {} if who else {"guest": {"name": "Guest", "look": "a man in a wet coat", "voice": "bill"}},
            "places": {"shop": {"look": "a small petrol station shop at night, green neon, one counter", "blocking": ""}},
            "scenes": [{"beat": 0, "show": "video", "say": "Every night, something is left behind.", "prompt": "a brass key on a counter", "action": "the key glints", "place": "shop", "cast": cast, "shot": "wide"},
                       {"beat": 1, "show": "talk", "speaker": cast[0], "cast": cast, "say": "That is my key.", "prompt": "at the counter, holding the key", "place": "shop", "shot": "medium"}]}


def call(path, body=None, **_):
    if path == "/images":
        time.sleep(1.5)  # long enough for the window to say it is drawing
        return picture(body["prompt"])
    if path.endswith("/chat/completions"):  # OpenRouter's, or fal's way to it
        return {"choices": [{"message": {"content": json.dumps(answer(body["messages"]))}, "finish_reason": "stop"}], "usage": {"cost": 0.001}}
    if path.startswith("https://fal.run/"):
        time.sleep(1.5)
        return {"images": [{"url": "data:image/png;base64," + picture(body["prompt"])["data"][0]["b64_json"]}]}
    if "account/billing" in path:
        return {"credits": {"current_balance": 8.1}}
    if "pricing/estimate" in path:
        return {"items": []}
    if path == "/credits":
        return {"data": {"total_credits": 10, "total_usage": 1}}
    if path == "/key":
        return {"data": {}}
    if path.endswith("modalities=text"):
        return {"data": [{"id": presets.LOOKUP, "architecture": {"input_modalities": ["text", "image"]}}]}
    if "models" in path:
        return {"data": []}
    raise RuntimeError(f"the stand-in does not make {path}")


if api:
    api.call = call
