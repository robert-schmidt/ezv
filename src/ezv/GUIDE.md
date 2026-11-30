# ezv director's guide

ezv turns a one-line idea into a finished video. You (an AI tool or a person) direct; ezv produces. Every model runs through
OpenRouter; the edit is rendered locally with Remotion. Each video is a folder: `<workdir>/<slug>/plan.json` is the source of truth.

## Workflow

1. **Pick the shape**: a *format* (where it plays), a *type* (what kind of video) and a *mode* (how much to spend).
   `ezv options` lists them. Defaults come from `ezv init`.
2. **Write the plan**, either way:
   - `ezv script "idea" --type podcast --format short --mode low`: an LLM researches (web search in medium/high) and writes
     `plan.json` + `script.md` (the screenplay) + `research.md`, following this guide and the rolled dice. Costs cents.
   - Or write `plan.json` yourself: `ezv new <slug> --type … --format … --mode …` creates the folder with resolved `settings`
     and `dice`; fill in `title`, `style`, `characters`, `scenes`.
3. **Check**: `ezv check <slug>`: validation, length, moving share, cost estimate vs budget, script lints. Fix every ✗.
4. **Make**: `ezv run <slug>` (or `ezv make "idea" …` = script + run in one go). Stages: sources → footage → voice → images
   → clips → music → sfx → thumbs → render → cutdowns. Each is cached; re-running only redoes what changed.
5. **Review before money is spent on motion**: `ezv run <slug> voice images` then look at `out/stills.jpg`; after clips,
   `out/clip_<n>.jpg`; after `ezv run <slug> preview`, `out/sheet_*.jpg`. Edit the plan, re-run.
6. **Deliver**: `out/video.mp4`, `captions.srt`, `description.txt` (with credits and AI disclosure), `metadata.json`,
   `thumb*.jpg` (YouTube), `cut*.mp4` (cut-downs).

## The plan (plan.json)

```json
{
  "title": "The Coffee Bean That Fooled Europe",
  "description": "…", "tags": ["coffee", "history"],
  "style": "35mm film still, warm practical light, shallow depth of field",
  "settings": {"mode": "low", "format": "short", "...": "resolved by ezv; override any key"},
  "dice": {"...": "rolled by ezv: structure, hand of angles/looks/hooks, cast, theme, music"},
  "narrator": {"voice": "george", "delivery": "warm storyteller"},
  "characters": {
    "maya": {"name": "Maya", "role": "Host", "look": "woman in her 30s, short black bob, round glasses, mustard cardigan",
             "voice": "lily", "delivery": "playful, curious"}
  },
  "pron": {"SQL": "sequel"},
  "scenes": [
    {"show": "t2v", "say": "In 1723, one stolen *seedling* crossed the Atlantic.", "prompt": "a sailing ship at night in a storm, lantern light",
     "action": "waves crash over the deck, lantern swings", "camera": "push-in", "chapter": "The theft"},
    {"show": "talk", "speaker": "maya", "say": "Wait. One plant? That's the whole industry?", "prompt": "Maya at a podcast microphone, laughing"},
    {"show": "image", "say": "…", "prompt": "…", "cast": ["maya"], "camera": "pan-left"},
    {"show": "footage", "say": "…", "query": "coffee plantation harvest"},
    {"show": "stat", "say": "…", "value": "2.25 billion", "label": "cups of coffee a day", "source": "ICO, 2024"},
    {"show": "card", "text": "Step 2 · Grind fresh", "bullets": ["…"], "secs": 2}
  ],
  "thumbnails": ["prompt for a YouTube thumbnail"],
  "cutdowns": [{"scenes": [0, 1, 2, 7], "aspect": "9:16", "title": "…"}],
  "outro": "one short line for the end card (a string, not a scene)"
}
```

`cutdowns` (long videos): each is a Short cut from the same assets, the listed scene numbers in that order.

### Scene kinds (`show`)

| show | what it is | needs | costs |
|---|---|---|---|
| `image` | a generated still, moved by the `camera` locally | `prompt` (or `file`, or `photo` = search an openly licensed photo) | ~$0.01-0.06 |
| `video` | the still animated by an AI video model (image-to-video) | `prompt`, `action` (what moves) | $/s of the video model |
| `t2v` | an AI clip from text alone | `prompt` (+ `action`) | $/s |
| `talk` | a character on screen speaking their line, lip-synced (mode medium/high) or their portrait animated (low) | `speaker` (a character), `say`, `prompt` (the shot) | lip-sync $/s |
| `footage` | real, licensed footage | `query` (ezv searches open sources) or `src` / `file` + `credit` | free |
| `card` / `title` | big text on the theme (a step, a quote, a title) | `text` (+ `bullets`, `kicker`) | free |
| `stat` | one number counting up | `value`, `label`, `source` | free |
| `chart` | bar / line / donut | `chart`: `{"type", "title", "labels", "values", "prefix", "suffix"}`, `source` | free |

Every scene has `say` (what is heard over it) or `secs` (a silent beat). Optional on any scene: `speaker` (`narrator` or a character
id: whose voice), `cast` (character ids shown in the picture: their reference portrait keeps them identical), `camera`, `chapter`
(starts a chapter: YouTube chapters, and a new voice take), `transition` (cut, fade, slide, zoom, blur, flash, wipe, whip),
`fx` (zoom-punch, shake, freeze, flash, vhs: at `fxAt` 0-1 of the scene), `credit` (a label chip, e.g. "AI reconstruction"),
`lower` (`{"name", "role"}` lower-third), `sfx` (a sound-effect prompt), `ref` (index of an earlier scene whose still to draw
this one after, for continuity), `sound` (true: keep the AI clip's own generated audio under the voice), `direction` (free notes
for humans; ignored by the pipeline), `secs` (hold the picture at least this long).

### Cameras
`push-in, pull-out, pan-left, pan-right, tilt-up, tilt-down, drift, orbit, dolly-in, tracking, crane-up, handheld, static, close-up,
wide, crash-zoom, over-the-shoulder, medium shot, medium two-shot, aerial`. On AI clips they go into the generation prompt; on
stills ezv performs the move itself.

### Voices and dialogue
- One take per paragraph: consecutive lines of one speaker are voiced together, then cut per scene on word timestamps, so
  keep each scene's `say` a complete phrase.
- ElevenLabs v3 (default): stress the one word that carries a sentence with `*word*`; sparing audio tags like `[whispers]`,
  `[laughs]`, `[sighs]` work. Write numbers as words when the exact reading matters. `pron` maps a spelling to how it is said.
- Voices: `ezv options voices`. Each character gets a fixed `voice`; the narrator too (or the dice pick one).
- ~2.5 words a second. A 30 s short ≈ 75 words; a 5 min video ≈ 700.

### Characters (consistency)
Define each recurring person in `characters` with a precise `look` (age, hair, face, clothing, one signature detail) or a `ref`
image (a path in the video folder). ezv draws one reference portrait per character and passes it with every scene that lists
them in `cast` (and to `talk` scenes of that speaker), so the face, hair and clothes stay the same. Keep wardrobe and setting words
identical across prompts. Never base a character on a real, identifiable person.

### Footage and photos (real material)
- `{"show": "footage", "query": "…"}`: ezv searches Wikimedia Commons, the Internet Archive and Creative Commons YouTube, takes a
  section as long as the line, credits it on screen and in the description. Nothing usable → an AI clip of the same subject,
  labelled "AI illustration".
- Or name it: `"src": {"yt": "<id>", "from": "1:02", "to": "1:06"}` (standard-licence YouTube: at most 5 s per source, credited),
  `{"url": "<direct file>", "from", "to", "licence": "CC BY 4.0"}`, or a list of these; `"file": "my-clip.mp4"`.
- `ezv find "subject"` lists candidates with their licences; `ezv scout <youtube id>` shows every shot so `from`/`to` sit inside one.
- Never ShareAlike, NonCommercial or NoDerivatives material.

## Writing rules (what makes it good)
- **Hook in the first 2 seconds**: open on motion (video, t2v, footage) and the most striking line: the payoff, a question, a
  number. No greetings, no "in this video".
- **One idea per scene**; change the picture every 2-4 s on vertical formats, 4-8 s on long ones. Vary the show kinds.
- **Concrete pictures**: every `prompt` names subject, setting, light and lens; every `action` says what moves; every `camera` is chosen.
- Respect the dice: structure, one of the angles, one of the looks (folded into `style`), one of the hooks, the ending, the scene
  count, the moving share and the cast. They exist so no two videos come out the same.
- **End** on the dice's ending; vertical videos loop, so the last line can lead back into the first.
- **Truth**: every number comes from the research and carries a `source`; fact, claim and speculation are labelled; AI pictures of
  real events are credited "AI reconstruction".
- **Never**: real people's likeness or voice, real brands' logos, content that could pass as real news footage, sexual or hateful
  content, content aimed at children. Disclose AI content where you publish (YouTube: "Altered or synthetic content").
- Avoid stock phrases: delve, tapestry, game-changer, buckle up, let's dive in, unlock, in today's video.
