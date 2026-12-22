# ezv director's guide

ezv turns a one-line idea into a finished video. You (an AI tool or a person) direct; ezv produces. Every model runs on the
user's OpenRouter or fal account; the edit is rendered locally with Remotion. Each video is a folder: `<workdir>/<slug>/plan.json` is the source of truth.

## Workflow

1. **Pick the shape**: a *format* (where it plays), a *type* (what kind of video) and a *mode* (how much to spend).
   `ezv options` lists them. Defaults come from `ezv init`. Type `auto` (the default) picks the type from the idea's words and
   the author's own files: `transform` when they bring pictures or videos and name no other kind.
2. **Write the plan**, either way:
   - `ezv script "idea" --type podcast --format short --mode low`: an LLM researches (web search in medium/high) and writes
     `plan.json` + `script.md` (the screenplay) + `research.md`, following this guide and the rolled dice. Costs cents.
   - `--ask` first: the writer model reads the idea, looks at the author's files, and asks what it would otherwise guess (at most
     four questions with options). In a terminal it asks there; a background job stops and `ezv answer <slug>` continues. The
     answers land in the plan's `answers`, which settle what the idea left open. With the author's pictures or videos, ezv also
     asks whether anything is said or written and how much moves; those answers are settings (`words`, `moving`, `captions`).
   - `words` none: nobody speaks and nothing is written (no `say`, talk, `text`, `chapter`, card, title or `outro`; every scene
     has `secs`); text: words on screen, nobody speaks; voice: a voice-over. `moving` 1: every scene moves (no `image` scene).
     `ezv check` fails a plan that breaks them.
   - Or write `plan.json` yourself: `ezv new <slug> --type … --format … --mode …` creates the folder with resolved `settings`
     and `dice`; fill in `logic`, `beats`, `title`, `style`, `characters`, `places`, `scenes`, then read it as the editor would (below).
3. **Check**: `ezv check <slug>`: validation, the outline, length, moving share, cost estimate vs budget, script and frame lints. Fix every ✗.
4. **Make**: `ezv run <slug>` (or `ezv make "idea" …` = script + run in one go). Stages: sources → footage → voice → images
   → clips → music → sfx → thumbs → render → cutdowns. Each is cached; re-running only redoes what changed.
5. **Review before money is spent on motion**: `ezv run <slug> voice images` then look at `out/stills.jpg`; after clips,
   `out/clip_<n>.jpg`; after `ezv run <slug> preview`, `out/sheet_*.jpg`. Edit the plan, re-run. ezv also looks at each still
   itself before paying to animate it (`settings.gate`) and draws a bad one again, once. It looks at each finished clip too and
   says what is wrong with it (in the log, and as `problems` of that scene in `ezv_check`), but never pays for a second one by
   itself: raise the scene's `redo`, or change its words, if it matters.
6. **Deliver**: `out/video.mp4`, `captions.srt`, `description.txt` (with credits and AI disclosure), `metadata.json`,
   `thumb*.jpg` (YouTube), `cut*.mp4` (cut-downs).

## The plan (plan.json)

```json
{
  "logic": {"question": "How did one seedling end up stocking a whole colony?",
            "answer": "It was the only plant to survive the crossing, so every tree after it was its cutting."},
  "beats": [
    {"point": "In 1723 one coffee seedling was carried across the Atlantic."},
    {"point": "The crossing nearly killed it: storms, and water so short it was rationed.", "link": "but"},
    {"point": "It lived, and its cuttings were the only stock the colony had.", "link": "therefore"}
  ],
  "title": "The Coffee Bean That Fooled Europe",
  "description": "…", "tags": ["coffee", "history"],
  "style": "35mm film still, warm practical light, shallow depth of field",
  "settings": {"mode": "low", "format": "short", "...": "resolved by ezv; override any key"},
  "dice": {"...": "rolled by ezv: structure, hand of angles/looks/hooks, cast, theme, music"},
  "narrator": {"voice": "eldrin", "delivery": "warm storyteller"},
  "characters": {
    "maya": {"name": "Maya", "role": "Host", "look": "woman in her 30s, short black bob, round glasses, mustard cardigan",
             "voice": "florence", "delivery": "playful, curious"}
  },
  "places": {
    "studio": {"look": "small podcast studio, two microphones on a walnut desk, amber lamp, grey acoustic panels",
               "blocking": "Maya sits frame-left facing right; her guest frame-right facing left"}
  },
  "pron": {"SQL": "sequel"},
  "scenes": [
    {"beat": 0, "show": "t2v", "say": "In 1723, one stolen *seedling* crossed the Atlantic.", "prompt": "a sailing ship at night in a storm, lantern light",
     "action": "waves crash over the deck", "shot": "wide", "camera": "push-in", "chapter": "The theft"},
    {"beat": 1, "show": "talk", "speaker": "maya", "cast": ["maya"], "place": "studio", "shot": "medium",
     "say": "Wait. One plant? That's the whole industry?", "prompt": "Maya at her microphone, laughing"},
    {"beat": 1, "show": "image", "say": "…", "prompt": "…", "shot": "close-up", "camera": "pan-left"},
    {"beat": 2, "show": "footage", "say": "…", "query": "coffee plantation harvest"},
    {"beat": 2, "show": "stat", "say": "…", "value": "2.25 billion", "label": "cups of coffee a day", "source": "ICO, 2024"},
    {"beat": 2, "show": "card", "text": "Step 2 · Grind fresh", "bullets": ["…"], "secs": 2}
  ],
  "thumbnails": [{"scene": 2, "text": "ONE PLANT"}, "or a prompt for a generated YouTube thumbnail"],
  "cutdowns": [{"scenes": [0, 1, 2, 5], "aspect": "9:16", "title": "…"}],
  "outro": "one short line for the end card (a string, not a scene)"
}
```

`cutdowns` (long videos): each is a Short cut from the same assets, the listed scene numbers in that order. `thumbnails`: each is
a prompt for a generated image, or `{"scene": n, "text": "2-4 words"}`, built free from that scene's still (an `image`, `video` or
`talk` scene).

### The outline (`logic` and `beats`): write it before any scene
- `logic.question`: what the hook makes the viewer want to know. `logic.answer`: the one sentence they leave with.
- `beats`: the 3-8 steps from the question to the answer, one idea each, in the order they are told. Every beat after the first has
  a `link`, how it follows from the one before: `because`, `but` or `therefore` (`then` only for a tutorial's steps or a list's
  items). If two beats could swap places, or one could go and nothing after it would change, it does not belong.
- Every scene names its `beat` (the beat's number). A beat with no scene, or a scene with no beat, fails the check.

### Scene kinds (`show`)

| show | what it is | needs | costs |
|---|---|---|---|
| `image` | a generated still, moved by the `camera` locally | `prompt` (or `file`, or `photo` = search an openly licensed photo) | ~$0.01-0.06 |
| `video` | the still animated by an AI video model (image-to-video) | `prompt` (or `file`: your own picture is the first frame), `action` (what moves) | $/s of the video model |
| `t2v` | an AI clip from text alone | `prompt` (+ `action`) | $/s |
| `talk` | a character on screen speaking their line, lip-synced (mode medium/high) or their portrait animated (low), or acted (`settings.talk` = `acted`, below) | `speaker` (a character), `say`, `prompt` (the shot) | $/s of speech |
| `footage` | real, licensed footage | `query` (ezv searches open sources) or `src` / `file` + `credit` | free |
| `card` / `title` | big text on the theme (a step, a quote, a title) | `text` (+ `bullets`, `kicker`) | free |
| `stat` | one number counting up | `value`, `label`, `source` | free |
| `chart` | bar / line / donut | `chart`: `{"type", "title", "labels", "values", "prefix", "suffix"}`, `source` | free |

Every scene has `say` (what is heard over it) or `secs` (a silent beat), and its `beat`. Optional on any scene: `speaker`
(`narrator` or a character id: whose voice), `cast` (character ids shown in the picture: their reference portrait keeps them
identical), `place` (a place id: where it is set), `shot`, `camera`, `chapter` (starts a chapter: YouTube chapters, and a new voice
take), `transition` (cut, fade, slide, zoom, blur, flash, wipe, whip), `fx` (zoom-punch, shake, freeze, flash, vhs: at `fxAt` 0-1
of the scene), `credit` (a label chip, e.g. "AI reconstruction"), `lower` (`{"name", "role"}` lower-third), `text` on a scene that shows a
picture (image, video, t2v, talk, footage: a few words set over it, such as the on-screen text a script asks for), `sfx` (a sound-effect
prompt), `ref` (the number of an earlier scene whose still to draw this one after: for a recurring subject that is not a character,
an animal, a machine, an organ; or a scene showing your own picture, to draw the same people or things again with only what the
prompt changes: older, elsewhere, another style), `sound` (true: keep the AI clip's own generated audio under the voice, or your
own video's sound), `direction` (free notes for humans;
ignored by the pipeline), `secs` (hold the picture at least this long), `redo` (a number: raise it to have this scene's picture, and
the clip made from it, made once more from the same words; the earlier one stays in the cache).

### Shots and cameras (pictures only: cards, stats and charts take neither)
- `shot`, the framing: `wide, medium, close-up, extreme close-up, two-shot, over-the-shoulder, aerial, top-down`.
- `camera`, the move: `push-in, pull-out, pan-left, pan-right, tilt-up, tilt-down, drift, orbit, dolly-in, tracking, crane-up,
  handheld, static, crash-zoom`. On AI clips it goes into the generation prompt; on stills ezv performs the move itself.
- One move per scene, chosen because it serves the line: push in on the thing the line names, pull out to reveal, static when the
  line needs no help. Open a place wide, then go closer. Never three scenes in a row framed the same way.
- An AI clip's `action` is ONE thing happening (no "then", no "while"): a video model does one well and two badly.

### Voices and dialogue
- One take per paragraph: consecutive lines of one speaker are voiced together, then cut per scene on word timestamps, so
  keep each scene's `say` a complete phrase.
- ElevenLabs v3 (default): stress the one word that carries a sentence with `*word*`; sparing audio tags like `[whispers]`,
  `[laughs]`, `[sighs]` work. Write numbers as words when the exact reading matters. `pron` maps a spelling to how it is said.
- Voices: `ezv options voices`. Each character gets a fixed `voice`; the narrator too (or the dice pick one). Any other ElevenLabs voice works by its id.
  Names from before 0.10.1 (george, lily…) are ElevenLabs' old voices: they speak until ElevenLabs takes them away, then the one it suggests does.
- ~2.5 words a second. A 30 s short ≈ 75 words; a 5 min video ≈ 700.

### Acted dialogue (`settings.talk` = `acted`)
For sketches, stories and any scene where people talk to each other. The `talk` scenes that follow each other in one `place` are
filmed as ONE take of up to 45 s, picture and speech together: each scene is a shot of it, the listener is there and reacts, and
faces, voices and light hold. The voices are the video model's own (a character's `voice` and `delivery` describe them).
- One line a shot, at most 12 words. Two to six shots in a row. `cast` lists everyone present, not only who speaks.
- `prompt` says who is in frame, on which side, and what each hand holds; `action` is the acting, as something to see.
- The place's `blocking` fixes the sides and the props once: "Ana frame-left behind the counter, one cup in her right hand".
- Changing one line films its whole take again, so read the exchange aloud before you run it.

### Acting and objects (every picture and clip)
- Show a feeling as a face or a gesture, never by its name: not "she is nervous" but "she bites her lip, eyes on the door".
- Give every object that matters a number and a place ("one red kettle on the stove, right of the sink"), the same words each time.
- Say what is there, not what is missing: "an empty street", not "no people"; naming a thing invites it into the picture.
- Check that it can be filmed: where the camera stands, who faces whom and which hand is free must agree.

### Characters (consistency)
Define each recurring person in `characters` with a precise `look` (age, hair, face, clothing, one signature detail) or a `ref`
image (a path in the video folder). ezv draws one reference portrait per character and passes it with every scene that lists
them in `cast` (and to `talk` scenes of that speaker), so the face, hair and clothes stay the same. Keep wardrobe words identical
across prompts. Never base a character on a real, identifiable person; the one exception is a universe's character made from a photo
by someone who said it is them, or a person who agreed (below).

### Universes (episodes that share rules, a look and a cast)
A universe is a folder with `universe.json` and its characters' portraits; a video made in it is an episode, and its plan has
`universe`: the rules, the look, the cast, the places and what happened in the episodes before, copied in when it was started.
- `ezv universe new "Night Shift" --rules "what it is, what always and never happens" [--look … --story alone|continues]`, then its people: `ezv universe
  character <slug> "who they are and how they look" --name Maya`, or `--photo me.jpg --agreed` (only for the author or someone who
  agreed; ask, never assume). `redraw` changes one thing about them, `age` makes the same person older or younger as a new
  character, `recast` sets name, role, voice and delivery or goes back to an earlier portrait.
- `ezv script "an idea" --universe <slug> [--cast maya,otto]` writes an episode. With no idea ezv invents one; `ezv universe pitch
  <slug>` offers three to pick from. `--cast` puts exactly these people in it, and `ezv check` fails when one of them is in no scene.
- The universe's cast, look and known places are put back after every answer and edit of the plan, so write what they do and say,
  never how they look. A character of the episode alone goes in `characters` as usual.
- Once an episode with a character has pictures, voice or clips, that character stays as they are: make another age, or someone new.
- `talk` lipsync keeps each voice the same in every episode; `acted` acts better, with voices that can differ between takes.

### Places (continuity)
Define every location that appears more than once (a studio, a kitchen, the inside of a gill) in `places` with a `look`: what is
there, what it is made of, the light, written once. Give its scenes `place`. ezv draws the place empty, once, and passes that
picture with every scene set there, so walls, furniture and light hold. A scene's `prompt` then says only who does what there,
never the room again, and names only who and what is in THIS picture. When two or more people share a place, give it `blocking`:
who is frame-left and who frame-right, facing where. It goes into every picture with two or more of them in it, so nobody swaps
sides between shots. A recurring animal or object that matters (the cat, the machine) is a character too: give it a `look`, and
list it in `cast`.

### Footage and photos (real material)
- `{"show": "footage", "query": "…"}`: ezv searches Wikimedia Commons, the Internet Archive and Creative Commons YouTube, takes a
  section as long as the line, credits it on screen and in the description. Nothing usable → an AI clip of the same subject,
  labelled "AI illustration".
- Or name it: `"src": {"yt": "<id>", "from": "1:02", "to": "1:06"}` (standard-licence YouTube: at most 5 s per source, credited),
  `{"url": "<direct file>", "from", "to", "licence": "CC BY 4.0"}`, or a list of these; `"file": "my-clip.mp4"`.
- The author's own files: `ezv script "…" --use clip.mov --use photo.jpg` copies them into `mine/` and lists them in the plan's
  `material`. A video is `{"show": "footage", "file": "mine/clip.mov", "start": 3}` (`start` = seconds into it; muted unless
  `"sound": true`), a picture `{"show": "image", "file": "mine/photo.jpg"}` with a `camera` move. Both are free and need no
  `credit`. A picture can also be brought to life, `{"show": "video", "file": "mine/photo.jpg", "action": "…"}` (an AI clip
  from it), or drawn again changed, `{"show": "image", "ref": <its scene>, "prompt": "the same two people, thirty years older"}`.
  Draw every change from the picture itself, not from the last change, so faces do not drift, and say exactly who is in a
  changed picture, how many, and each one's age: each person appears once. The people in your own pictures never get a talk
  scene: ezv does not make them speak. A music file (`--use song.mp3`) is the soundtrack (`settings.music`), not a scene.
- `ezv find "subject"` lists candidates with their licences; `ezv scout <youtube id>` shows every shot so `from`/`to` sit inside one.
- Never ShareAlike, NonCommercial or NoDerivatives material.

## Writing rules (what makes it good)
- **Hook in the first 2 seconds**: open on motion (video, t2v, footage) and the most striking line: the payoff, a question, a
  number. No greetings, no "in this video".
- **Because, not "and then"**: every line makes sense to someone who has heard only the lines before it, and says why a thing
  happens, not just that it does. A fact the ending does not use is a detour: cut it.
- **One idea per scene**; change the picture every 2-4 s on vertical formats, 4-8 s on long ones. Vary the show kinds.
- **Concrete pictures**: every `prompt` names subject, setting and light; every `action` says the one thing that moves. Each picture
  shows what its line says, and something the picture before did not.
- **No words inside generated pictures** (no "labelled", no "a sign saying"): image models garble them. Words go on a `card`, a
  `kicker` or a `lower`.
- Respect the dice: structure, one of the angles, one of the looks (folded into `style`), one of the hooks, the ending, the scene
  count, the moving share and the cast. They exist so no two videos come out the same.
- **End** on the dice's ending; vertical videos loop, so the last line can lead back into the first.
- **Truth**: every number comes from the research and carries a `source`; with no research, no `stat` or `chart` and no invented
  source. Fact, claim and speculation are labelled; AI pictures of real events are credited "AI reconstruction".
- **Never**: real people's likeness or voice, real brands' logos, content that could pass as real news footage, sexual or hateful
  content, content aimed at children. Disclose AI content where you publish (YouTube: "Altered or synthetic content").
- Avoid stock phrases: delve, tapestry, game-changer, buckle up, let's dive in, unlock, in today's video.

## Before you run: read it as the editor
`settings.edit` (on in medium and high) has an LLM do this once and rewrite only the scenes that fail; its notes are in
`script.md`. Writing the plan yourself, do it yourself, in this order:
1. The argument: does the video answer `logic.question` with `logic.answer`, each beat following from the one before? Is there a
   step a viewer needs that no line says?
2. Each line: does it make sense where it stands, to someone who has heard only the lines before it?
3. Picture and line: does each scene show what its line says, and something the scene before did not?
4. Continuity: the same place and people keep the same `place`, `cast` and wardrobe words; nobody changes side of the frame.
5. Truth: is every number, date and name in the research?
6. Every `!` from `ezv check`.
