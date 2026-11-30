# ezv

**An AI video director.** One line in, a finished video out: script (narration, dialogue, on-screen text, camera moves),
voices, consistent characters, lip-sync, AI clips, openly licensed real footage, music, captions, the render.
It runs as a CLI and as an MCP server, so it works from Claude Code, GitHub Copilot, Cursor, opencode, Codex, Gemini CLI,
Windsurf or a plain terminal. Every model goes through [OpenRouter](https://openrouter.ai) with one key and a hard budget per video.

```bash
ezv make "why octopuses have three hearts" --format short --mode low
# → ezv-videos/why-octopuses-have-three-hearts/out/video.mp4  (36 s, 720x1280, $0.37)
```

## Install

Needs Python 3.10+, ffmpeg and Node.js 18+ (for the renderer). yt-dlp is optional (YouTube footage).

```bash
uv tool install git+https://github.com/robert-schmidt/ezv      # or: pipx install git+https://github.com/robert-schmidt/ezv
ezv init      # your OpenRouter key (hidden prompt, stored 0600 in ~/.config/ezv), default mode/format/type
ezv setup     # installs the renderer (Remotion) once, in ~/.cache/ezv
ezv doctor    # checks tools, key, credit, renderer
```

`OPENROUTER_API_KEY` in the environment works too. `ezv init --deny google/` keeps a model family out of every choice.

### In your AI tool

| Tool | Setup |
|---|---|
| Claude Code | `/plugin marketplace add robert-schmidt/ezv` then `/plugin install ezv@ezv` (MCP server + skill), or `claude mcp add ezv -- ezv mcp` |
| VS Code / Copilot, Cursor, opencode, Codex, Gemini CLI, Windsurf | `ezv mcp-config <vscode\|cursor\|opencode\|codex\|gemini\|windsurf>` prints the snippet for that tool's config |

Then ask: *"make a 30-second TikTok explaining compound interest, low mode"*. The agent calls `ezv_options`,
`ezv_make`, follows the job with `ezv_status` and gives you the file. For the careful route it writes the script first
(`ezv_script`), shows you the cost (`ezv_check`), lets you review stills, then renders.

## Modes, formats, types

```
ezv options            # everything below, plus every setting
```

| Mode | Output | Budget | What changes |
|---|---|---|---|
| `low` | 720p | $1 | cheapest image/clip/writer models, ~25% moving scenes, portraits instead of lip-sync. ~$0.20-0.60 a short |
| `medium` | 1080p | $4 | web research, half the scenes move, lip-synced characters, sound effects |
| `high` | 1440p | $15 | best models, 1080p clips, most scenes move, voice polish |

**Formats:** `short` / `tiktok` / `reel` (9:16, burned-in captions), `youtube` (16:9 long-form, chapters, thumbnails, .srt),
`landscape` (16:9 clip), `square` (1:1), `portrait` (4:5).

**Types** (templates): `explainer`, `documentary`, `podcast`, `interview`, `tutorial`, `story`, `ad`, `news`,
`listicle`, `comedy`. Each is a pool of structures, angles, looks, hooks, endings, cameras, palettes, fonts, caption
styles and music. Every video rolls its own dice from it, so two videos on the same idea come out different
(`--seed` repeats a roll). Add your own types, or extend a shipped one, in `~/.config/ezv/templates/<name>.json` or
`./ezv-templates/<name>.json`:

```json
{ "extends": "ad", "about": "an unboxing video", "replace": ["looks"], "looks": ["top-down walnut desk, soft window light"],
  "hooks": ["the box, unopened"] }
```

### Every setting

The mode is the starting point; any setting can be changed per video (flag or `--set key=value`; `settings` in MCP)
or for good (`"settings"` in `~/.config/ezv/config.json`). Precedence: format < mode < config < command.

```bash
ezv make "a fable about a lazy river" -t story -f portrait -m medium \
  --length 40 --max-cost 2 --voice lily --captions punch --music none --set moving=0.7 --video-model alibaba/wan-3.0
```

`aspect res fps length max_cost moving image_model image_res video_model video_res talk_model talk tts_model voice llm
research captions chapters thumbs music sfx fx polish footage language` (`ezv options settings` explains each one).

## How a video is made

```
idea ─► dice (template) ─► research (web) ─► plan.json + script.md ─► check (lint + cost estimate)
     ─► sources (licensed footage/photos) ─► voice (one take per speaker, cut per scene on word timings)
     ─► images (stills + character sheets) ─► clips (image-to-video, text-to-video, lip-sync)
     ─► music (yours or composed) ─► render (Remotion: camera moves, transitions, captions, charts, stats) ─► loudness -14 LUFS
```

- `plan.json` is the source of truth. Edit it and re-run: everything is cached by content, so only what changed is paid
  for again. `ezv run <slug> voice images` runs single stages; `ezv run <slug> preview` renders at half size.
- QA sheets land in `out/` (`stills.jpg`, `clip_<n>.jpg`, `footage_<n>.jpg`) before the render.
- `out/` holds `video.mp4`, `captions.srt`, `description.txt` (with footage credits and the AI disclosure), `metadata.json`,
  thumbnails and, for long videos, Shorts cut-downs.
- Characters get a reference portrait that every later image and clip of them is conditioned on, a fixed voice, and a
  lower-third the first time they speak.

## Footage and licences

`ezv find "apollo 11 launch"` searches Wikimedia Commons, the Internet Archive, Creative Commons YouTube and (with
`--images`) Openverse. ezv uses only CC BY, CC0 and public-domain material automatically (no NC, ND or SA), and a
standard-licence YouTube clip only as a short excerpt (≤ 5 s, `yt_max_secs` in config), always credited in
`description.txt`. `ezv scout <youtube-url>` lists a video's licence and shots. Licensing is your responsibility: check
before you publish, and say on the platform when realistic visuals are AI-made.

## Costs

`ezv check <slug>` estimates a plan before anything is paid. Every paid call is checked against the video's
`max_cost` first and logged to `cost.log`. Test runs while building ezv (OpenRouter prices, Nov 2026):

| Video | Mode | Length | Cost |
|---|---|---|---|
| explainer short, written from one line | low | 36 s | $0.37 |
| documentary, 16:9, 2 CC footage clips | low | 46 s | $0.28 |
| two-host podcast short, 2 characters, lip-sync | low + lipsync | 16 s | $0.61 |

Lip-sync (HeyGen Avatar 6 on OpenRouter) is the expensive part at ~$0.10 a second. OpenRouter reserves a worst-case
amount per avatar job, so it may refuse lip-sync when your credit is low; ezv then animates the speaker's portrait instead.

## Development

```bash
uv venv && uv pip install -e ".[test]" && .venv/bin/pytest     # offline tests, no spend
```

Python stdlib + numpy (music) + the MCP SDK; ffmpeg, yt-dlp; Remotion for rendering (`src/ezv/remotion`).
Remotion is free for individuals and companies of up to 3 people; larger companies need a
[Remotion company licence](https://www.remotion.dev/license).

MIT licence.
