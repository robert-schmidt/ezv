<p align="center"><img src="docs/social.png" alt="ezv: an AI video director for your coding agent" width="100%"></p>

<p align="center">
<a href="https://github.com/robert-schmidt/ezv/actions/workflows/test.yml"><img src="https://github.com/robert-schmidt/ezv/actions/workflows/test.yml/badge.svg" alt="tests"></a>
<img src="https://img.shields.io/badge/python-3.10%2B-blue" alt="Python 3.10+">
<img src="https://img.shields.io/badge/MCP-server-8A2BE2" alt="MCP server">
<img src="https://img.shields.io/badge/models-OpenRouter%20%C2%B7%20fal-orange" alt="OpenRouter and fal">
<a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT"></a>
<a href="https://github.com/robert-schmidt/ezv/tags"><img src="https://img.shields.io/github/v/tag/robert-schmidt/ezv?label=version&color=ffb547" alt="version"></a>
<a href="https://github.com/robert-schmidt/ezv/releases/latest"><img src="https://img.shields.io/github/v/release/robert-schmidt/ezv?label=desktop%20app&color=ffb547" alt="desktop app"></a>
</p>

# ezv

**An AI video director.** One line in, a finished video out: script (narration, dialogue, on-screen text, camera moves),
voices, consistent characters, lip-sync, AI clips, openly licensed real footage, music, captions, the render.
It runs as a CLI and as an MCP server, so it works from **Claude Code, GitHub Copilot, Cursor, opencode, Codex, Gemini CLI,
Windsurf** or a plain terminal. Every model goes through your own [OpenRouter](https://openrouter.ai) or [fal](https://fal.ai) account, or both, with a hard budget per video.

```bash
ezv make "why octopuses have three hearts" --format short --mode low
# → ezv-videos/why-octopuses-have-three-hearts/out/video.mp4  (38 s, 720x1280, $0.18, 2 min 17 s)
```

- **Any format:** YouTube Shorts, TikTok, Reels (9:16), YouTube long-form with chapters and thumbnails (16:9), square and 4:5 feed videos.
- **Any type:** explainer, documentary, podcast, interview, tutorial, story, ad, news, listicle, comedy, or your own template;
  `auto` (the default) picks one from your words, free, before anything is paid.
- **Your own photos and videos:** bring them to life, make the people in them older or younger, restyle them, set them to
  music (`transform`), or build any other kind of video on them. Your own video can keep its sound.
- **Different every time:** each video rolls its own structure, angle, look, cast, palette, fonts, caption style and music from the type's pools.
- **A script that argues:** the writer outlines first (the question, each step and why it follows, the answer), every scene has to serve a step, and an editor reads it before anything is paid for.
- **Consistent characters and places:** one reference picture per character and per location conditions every later image and clip, with a fixed voice and a lower-third.
- **Universes:** the rules, a look and a cast that many videos share. Draw the characters from words or from a photo, refine them,
  age them; then every episode has the same faces, voices and places, and knows what happened before ([more](#universes)).
- **Real footage, legally:** Commons, Internet Archive, Creative Commons YouTube and Openverse, with licence rules enforced and credits written for you.
- **Budget-safe:** a cost estimate before anything is paid, a hard cap per video (and, when you want them, per month and per universe), a cost log, and a cache, so an edit only pays for what changed.

## Made with ezv

<table>
<tr>
<td align="center" width="33%"><a href="docs/examples/lighthouse.mp4"><img src="docs/examples/lighthouse.webp" width="240" alt="The Cat Who Kept the Light: a watercolour story of a lighthouse keeper and her cat"></a></td>
<td align="center" width="33%"><a href="docs/examples/octopus.mp4"><img src="docs/examples/octopus.webp" width="240" alt="Why an Octopus's Biggest Heart Stops When It Swims: an anatomical explainer"></a></td>
<td align="center" width="33%"><a href="docs/examples/octopus-v0.1.mp4"><img src="docs/examples/octopus-v0.1.webp" width="240" alt="The same octopus idea as made by ezv 0.1"></a></td>
</tr>
<tr>
<td valign="top"><b>The Cat Who Kept the Light</b><br>A story with two characters in one room, two AI clips and one lip-synced line. Low mode, 36 s, $0.39.<br><a href="docs/examples/lighthouse.mp4">Full video (mp4, 1.8 MB)</a>, <a href="docs/examples/lighthouse.md">screenplay</a>, <a href="docs/examples/lighthouse.plan.json">plan.json</a></td>
<td valign="top"><b>Why an Octopus's Biggest Heart Stops When It Swims</b><br>An explainer from the one command above, nothing touched. Low mode, 38 s, $0.18.<br><a href="docs/examples/octopus.mp4">Full video (mp4, 2.1 MB)</a>, <a href="docs/examples/octopus.md">screenplay</a>, <a href="docs/examples/octopus.plan.json">plan.json</a></td>
<td valign="top"><b>The same line, on ezv 0.1</b><br>For comparison: label text baked into the pictures and a chart whose numbers nobody checked. 47 s, $0.46.<br><a href="docs/examples/octopus-v0.1.mp4">Full video (mp4, 2.2 MB)</a></td>
</tr>
</table>

The previews are silent loops. Each link downloads the full video with sound (GitHub does not play video files kept in a
repository). The story started as
`ezv script "A lighthouse keeper and her stubborn cat ride out a storm, and it is the cat who saves the lamp" -t story -m low`;
two lines of its plan were then changed by hand (one still became a clip, one line was lip-synced) before `ezv run`.

What changed between the two octopus videos: the second is written from an outline, so it says *why* an octopus needs three
hearts before it says how; pictures are told to carry no words; and with research off the writer stays away from numbers it
cannot source. It also costs 60% less, because clips are the bill and fewer, smaller seconds of them are bought.

Pictures, voices and clips are AI-generated and the music is composed by ezv. The real footage in the octopus videos is
from [Nautilus Live](https://youtu.be/fvOJy6mAcp0) and [Animal Orbis](https://youtu.be/FFWeiiCTlA8) on YouTube, CC BY.

## Contents

[Examples](#made-with-ezv) · [Install](#install) · [Desktop app](#the-desktop-app) · [Use it from your AI tool](#use-it-from-your-ai-tool) · [Modes, formats, types](#modes-formats-types) ·
[Settings](#every-setting) · [Commands](#commands) · [How a video is made](#how-a-video-is-made) · [The plan](#the-plan) · [Universes](#universes) ·
[Footage and licences](#footage-and-licences) · [Costs](#costs) · [Configuration](#configuration) ·
[Troubleshooting](#troubleshooting) · [Development](#development)

## Install

| ezv needs | For |
|---|---|
| An [OpenRouter](https://openrouter.ai) or a [fal](https://fal.ai) account | every model: the script, voices, pictures, clips, lip-sync. One is enough; [with both](#openrouter-fal-or-both) each thing is made where it is cheaper. You pay as you go, no subscription. Every amount ezv shows (credit, estimates, spend) is your own credit there; ezv takes none of it. The command line is free; the desktop app needs a code after 2 videos. |
| Python 3.10+ | ezv itself |
| [ffmpeg](https://ffmpeg.org) | cutting, mixing and encoding |
| [Node.js](https://nodejs.org) 18+ | the renderer ([Remotion](https://www.remotion.dev)) |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | optional: openly licensed footage from YouTube |

```bash
uv tool install git+https://github.com/robert-schmidt/ezv      # or: pipx install git+https://github.com/robert-schmidt/ezv
ezv login     # sign in with OpenRouter in the browser: it makes a key for ezv (stored 0600 in ~/.config/ezv), and you can cap what it may spend
ezv init      # default mode/format/type; or paste a key by hand here instead of `ezv login`. For fal: ezv init --fal-key -
ezv setup     # installs the renderer (Remotion, ~300 MB) once, in ~/.cache/ezv
ezv doctor    # checks tools, key, credit, renderer
```

Update with `uv tool upgrade ezv-video`. Remove with `uv tool uninstall ezv-video && rm -rf ~/.config/ezv ~/.cache/ezv`.
`OPENROUTER_API_KEY` in the environment works instead of signing in (`FAL_KEY` too, once `ezv providers --fal on`). `ezv init --deny google/` keeps a model family out of every choice.

## OpenRouter, fal or both

```bash
ezv providers                                    # which are on, what is left there, which is asked first
ezv providers --fal off                          # each can be switched off without losing its key
ezv providers --first cheapest --fallback on     # the defaults with both on; --first openrouter or fal asks that one first
```

- **The same models:** fal runs the ones ezv uses by default and most others it can use; one that only one of them has is made there.
  Two are not quite the same on fal: low mode's voice (ElevenLabs Turbo in place of Flash) and sound effects (ElevenLabs' own model).
  What is already made stays made when you switch.
- **The cheaper one first:** ezv reads both price lists (fal's are your own account's) and asks the cheaper one for each thing.
  In December 2026 clips on HappyWan cost half on fal ($0.05 a second in 720p, $0.10 on OpenRouter), voices a little less on OpenRouter.
- **If one can't, the other does,** with the same model: no credit, busy, or not to be reached. Never once a job was accepted, and never
  to get round a model that refuses a prompt.
- **Before a video starts,** `ezv check` says what each account would pay and stops when the credit does not cover it. An ordinary fal key
  may run models but not read its own balance: ezv then says it does not know. A key that may also read billing shows it.
- **Privacy:** each key goes only to its own service. ezv asks fal not to store requests and to delete results after an hour; pictures and
  photos travel inside the request and are not uploaded anywhere.

## The desktop app

For people who would rather not type commands: your videos on the left, one video's story on the right. Type the idea (one
line is enough; a long brief or a script you already wrote can be pasted or dropped in as a text file), read the script and
the price, press Make. Tick "Ask me questions first" and ezv reads your words and looks at your pictures and videos before it
writes, then asks about what is unclear: pick an option, or say it in your own words. Change it afterwards in plain words, or
scene by scene, and pay only for what changed.
There is no ezv account, and the key stays on your computer.

**Trial:** the app makes 2 new videos free on each computer; after that it asks for a code, which unlocks it on that computer for
good ([get a code](https://chronic.ro/apps?app=ezv)). One video is one new video started in the app (its script written, or the
whole video made); carrying on with a video you started (making it, changing it, answering its questions, carrying on after a
pause) is not counted, and a price question you refuse costs nothing. The command line and the AI-tool plugin are free and need
no code. The trial is counted by a licence server for the computer, so reinstalling the app does not start it again: the check
sends a scrambled identifier of the computer (a sha256 of the system's own id), the app's version and the system's name, nothing
else, and needs the internet until a code is entered. A code without an end date is then checked offline at each start.

**Download:** the [latest release](https://github.com/robert-schmidt/ezv/releases/latest) has a `.dmg` for Apple silicon and
for Intel Macs (signed and notarized) and a setup `.exe` for Windows (not code-signed, so SmartScreen asks once: More info → Run
anyway). The app keeps itself up to date from there.

<p align="center"><img src="docs/app-new.jpg" width="100%" alt="The ezv app: a field asking what the video should be about, with kind, shape, quality, length and a spending limit under it"></p>

<table>
<tr>
<td width="33%"><img src="docs/app-writing.jpg" alt="A video being made: seven steps shown as frames on a strip of film, the current one lit"></td>
<td width="33%"><img src="docs/app-script.jpg" alt="The script shown as a screenplay page: the argument, scene headings, action lines and each speaker's line"></td>
<td width="33%"><img src="docs/app-video.jpg" alt="A finished video's page: its title and what it cost, the script as a screenplay page, and every picture on one sheet"></td>
</tr>
</table>

<table>
<tr>
<td width="33%"><img src="docs/app-change.jpg" alt="Changing a finished video: a box to say what to change, and under it the price of making only what changed"></td>
<td width="33%"><img src="docs/app-scenes.jpg" alt="The scenes of a video, each with its picture, what it says and what it shows, ready to edit"></td>
<td width="33%"><img src="docs/app-post.jpg" alt="Post it: the title, description and tags for YouTube with a Copy button each, and TikTok and Instagram below"></td>
</tr>
</table>

The app holds no video logic of its own. Every button is a call to `ezv mcp`, the same server AI tools use, so the app and the
command line always agree and updating ezv (Settings → Update, or `uv tool upgrade ezv-video`) updates what the app can do.

- **Setup without a terminal:** Settings lists what ezv needs (the command line itself, ffmpeg, Node.js, the editor) and installs
  what it can: ezv through [uv](https://docs.astral.sh/uv/), the rest through Homebrew on a Mac or winget on Windows. Each button
  shows the command it runs.
- **Sign in with OpenRouter:** one button in Settings opens OpenRouter in your browser. You sign in there (or make an account),
  choose how much this computer may spend, and come back signed in. It is `ezv login` underneath: OpenRouter makes the key, ezv
  stores it (0600), and the app never sees it or your password. Pasting a key by hand still works.
- **Providers and spending:** Settings connects OpenRouter, fal or both, with a switch and the credit left for each, which one is used
  first, and whether the other steps in. Below it: this month's spending, and the most you want to spend a month, a universe and a video.
- **Your own videos and pictures:** drop them on the new video, or pick them. Each shows as what it is (a video with its length,
  a picture, tall or wide), the shape follows the first one unless you choose another, and each becomes a scene of the video, for
  free. A video plays without its own sound, under the narration. ezv does not look inside the files, so say in the text what
  each one shows. A dropped text file is read as the brief or the script.
- **Changing a video:** say what to change ("make the opening shorter", "scene 3 at night") or edit the scenes yourself: what
  each says and shows, with its picture beside it. Only what changed is made again; what that costs is shown first, and Undo
  takes the change back for free.
- **Universes:** next to New video. A universe opens in the list to its episodes; its page has the rules, the cast, the form for
  the next episode and everything made so far. Click faces to put them in, then write the idea, press Surprise me, or have three
  ideas pitched ([more](#universes)).
- **Posting:** a finished video comes with what to paste on YouTube, TikTok and Instagram (title, caption, tags, each with a Copy
  button), a button to the upload page, and on a Mac the share sheet to send the file to your phone. You upload it yourself,
  signed in as you; ezv touches no account. Uploading for you would need a developer app registered and reviewed by each
  platform, and for TikTok and Instagram a secret that an open-source program cannot keep.
- **Money:** nothing is paid for before its price is shown in a question you can refuse: the script, the video, a rewrite, the
  scenes you changed. Free steps say they are free. Every video has a spending limit; a running video can be stopped, and what
  was made is kept and never paid for twice. Stopping, deleting, replacing a key and leaving unsaved changes ask first too. It is all paid from your own credit on
  [OpenRouter](https://openrouter.ai) or [fal](https://fal.ai), and every question names the account that pays; the command line is free, the app after its trial needs a code.
- **Updates:** a new version of the app is downloaded in the background from this repository's releases and installed when you
  press Restart to update, or the next time you quit. Videos being made carry on. The command line is updated on its own, in Settings.

<p align="center"><img src="docs/app-universe.jpg" width="100%" alt="A universe in the ezv app: its rules, three characters as portraits with two of them picked, and under them the form for episode 3; on the left the universe is open to its episodes"></p>

```bash
cd app && npm install
npm start          # run it
npm test           # the trial against a stand-in licence server, then the real window against the real CLI: a universe with stand-in models, and a copy of a finished video; spends nothing
npm run dist       # installers in app/dist: a dmg and a zip for Apple and Intel Macs, a setup .exe for Windows (npm run dist -- --win)
```

On a Mac with a Developer ID certificate in the keychain the build is signed with it, and notarized when `APPLE_KEYCHAIN_PROFILE`
names a `notarytool` profile. The Windows installer is not code-signed. A release is everything the build wrote (installers, zips,
blockmaps, `latest-mac.yml`, `latest.yml`) on a GitHub release tagged `app-v<version>`: installed apps read the latest release.

## Use it from your AI tool

| Tool | Setup |
|---|---|
| **Claude Code** | `/plugin marketplace add robert-schmidt/ezv` then `/plugin install ezv@ezv` (MCP server + skill), or just `claude mcp add ezv -- ezv mcp` |
| **VS Code / GitHub Copilot** | `ezv mcp-config vscode` → `.vscode/mcp.json` |
| **Cursor** | `ezv mcp-config cursor` → `~/.cursor/mcp.json` |
| **opencode** | `ezv mcp-config opencode` → `opencode.json` |
| **Codex** | `ezv mcp-config codex` → `~/.codex/config.toml` |
| **Gemini CLI** | `ezv mcp-config gemini` → `~/.gemini/settings.json` |
| **Windsurf** | `ezv mcp-config windsurf` → `~/.codeium/windsurf/mcp_config.json` |
| **No MCP** | copy the first section of [AGENTS.md](AGENTS.md) into your project; the agent drives the `ezv` CLI |

Then ask in plain words:

> *Make a 30-second TikTok explaining compound interest, low mode.*
> *Script a 3-minute documentary on the 1907 bank panic, show me the script and cost before rendering.*
> *A two-host podcast short arguing whether cats or dogs make better roommates, square format, $2 max.*
> *Find public-domain footage of the Apollo 11 launch.*

The server's tools are `ezv_doctor`, `ezv_options`, `ezv_guide`, `ezv_roll`, `ezv_new`, `ezv_plan`, `ezv_check`, `ezv_script`,
`ezv_make`, `ezv_run`, `ezv_status`, `ezv_stop`, `ezv_list`, `ezv_find` and `ezv_scout`. Long work runs as a background job that the
agent follows with `ezv_status`, so no tool call hits a client timeout. The server never asks for or returns your key.

## Modes, formats, types

`ezv options` lists everything below, plus every setting, voice, framing and camera move.

| Mode | Output | Budget | What changes |
|---|---|---|---|
| `low` | 720p | $1 | cheapest image, clip, voice and writer models, 480p clips bought short and slowed to fit, ~25% moving scenes, portraits instead of lip-sync. ~$0.15-0.60 a short |
| `medium` | 1080p | $4 | web research, an editor's read of the script, half the scenes move, lip-synced characters, sound effects (the default) |
| `high` | 1440p | $15 | best models, 1080p clips, most scenes move, voice polish |

| Format | Frame | Default length | Notes |
|---|---|---|---|
| `short` | 9:16 | 45 s | YouTube Shorts: captions burned in |
| `tiktok` | 9:16 | 45 s | TikTok |
| `reel` | 9:16 | 30 s | Instagram/Facebook Reels |
| `youtube` | 16:9 | 5 min | long-form: chapters, thumbnails, .srt captions, Shorts cut-downs |
| `landscape` | 16:9 | 60 s | X, LinkedIn, a website hero |
| `square` | 1:1 | 30 s | feed video |
| `portrait` | 4:5 | 30 s | feed video, ads |

**Types:** `explainer`, `documentary`, `podcast`, `interview`, `tutorial`, `story`, `ad`, `news`, `listicle`, `comedy`,
`transform` (your own photos or videos, changed as you say), and `auto`, the default: the type whose cue words the idea uses
(`how to` → tutorial, `top 5` → listicle), `transform` when you add your own files and name no other kind, and otherwise the
writer model reads the idea and picks (a fraction of a cent).
Each is a JSON template of pools: structures, angles, looks, hooks, endings, cameras, palettes, fonts, caption styles,
music, how many speakers and on-screen characters, and type-specific writing rules. `ezv roll -t podcast` shows one roll
(free); `--seed` repeats a roll.

### Your own types

Put a JSON file in `~/.config/ezv/templates/` (all projects) or `./ezv-templates/` (this folder). A shipped name extends
that type: lists are added to its pools, and `"replace"` swaps a pool outright. A new name is a new type; `"extends"`
starts it from an existing one.

```json
{ "extends": "ad", "about": "an unboxing video", "replace": ["looks"],
  "looks": ["top-down walnut desk, soft window light"], "hooks": ["the box, unopened"],
  "rules": ["Never claim a product feature the user didn't state."] }
```

`brand` in the config (palette, fonts, watermark, outro) overrides the dice for every video, for a channel look.

### Every setting

The mode is the starting point. Any setting can be changed for one video (its flag, `--set key=value`, or `settings` in
MCP) or for good (`"settings"` in the config). Precedence: format < mode < config < command.

```bash
ezv make "a fable about a lazy river" -t story -f portrait -m medium \
  --length 40 --max-cost 2 --voice florence --captions punch --music none --set moving=0.7 --video-model alibaba/wan-3.0
```

| Setting | What it does |
|---|---|
| `aspect` | frame: 16:9, 9:16, 1:1, 4:5, 4:3, 21:9 |
| `res` | output short side in px: 720, 1080, 1440, 2160 |
| `fps` | 24, 25, 30 or 60 |
| `length` | target length in seconds |
| `max_cost` | hard budget in $ for this video |
| `moving` | share of scenes that are real motion (AI clips, footage, lip-sync), 0-1; 1: every scene moves (the check holds the script to it) |
| `words` | auto (the type decides), none (only music: no voice, no captions, no words on screen), voice (a voice-over), text (words on screen, no voice) |
| `image_model` / `image_res` | OpenRouter image model; 1K or 2K |
| `video_model` / `video_res` | OpenRouter video model for image-to-video and text-to-video; 480p, 720p, 1080p |
| `talk` / `talk_model` | `lipsync` (an AI clip of each character speaking), `acted` (a whole exchange filmed as one take of up to 45 s, picture and speech together, in the video model's own voices) or `still` (their portrait, animated); the lip-sync model |
| `tts_model` / `voice` | text-to-speech model; narrator voice (`ezv options voices`) |
| `llm` / `effort` / `research` | the model that researches and writes; how hard it thinks first (low, medium, high); web research on or off |
| `edit` | an editor reads the script before anything is made (the argument, continuity, picture against line) and rewrites only the scenes that fail |
| `gate` | each still is looked at before it is paid to move, and a bad one is drawn again, once; each finished clip is looked at too, and what is wrong with it is said |
| `stretch` | how far an AI clip may be slowed to cover its scene, so fewer seconds are bought: 1.1 (up to 10%), 1.25 in low mode (in-between frames made locally), 1 = never |
| `captions` | karaoke, plain, punch, typewriter, none |
| `chapters` / `thumbs` | YouTube chapters; number of thumbnails |
| `music` | auto (your `music_dir`, else a composed track), none, or a path (`--use song.mp3` sets it to your track) |
| `sfx` / `fx` / `polish` | sound effects; transitions, grade and whooshes; voice polish |
| `footage` | auto (openly licensed footage and photos), auto+youtube (also ≤ 5 s standard-licence YouTube excerpts), off (generate everything) |
| `language` | spoken language of the script |

## Commands

| Command | What it does | Cost |
|---|---|---|
| `ezv make "<idea>" [shape]` | script + every stage → finished video (`--preview` stops at a half-size preview). The idea is one line, a brief, or a whole script; `@brief.md` reads it from a file | budget |
| `ezv script "<idea>" [shape]` | research + plan.json + script.md, then a check | cents |
| `ezv script "<idea>" --ask` | first reads the idea and looks at your files, asks what is unclear (options, or your own words), then writes | a cent or two more |
| `ezv answer <slug> ['<json>']` | answers those questions when they were asked by a background job (the app, an agent); then writes (and makes, after `make --ask`) | as `script` |
| `ezv universe new "<name>" --rules "<what it is>" [--look …] [--story alone\|continues] [shape]` | start a universe; `list`, `show`, `edit <slug> field=value` go with it | free |
| `ezv universe character <slug> "<who, and how they look>" --name <name>` | draw a character, or `--photo <file> --agreed` to make one from a photo (`--as-is`: the photo is the portrait) | about a cent |
| `ezv universe redraw\|age <slug> <id> "<change>"\|<years>` | change one thing about them / the same person at another age, as a new character | about a cent |
| `ezv universe recast <slug> <id> [voice=… name=… role=…] [--pick N] [--remove]` | their voice, name, role, an earlier portrait, or out | free |
| `ezv universe pitch <slug> [--cast a,b]` | three ideas for the next episode | under a cent, in low |
| `ezv script ["<idea>"] --universe <slug> [--cast a,b]` | write an episode (`make` takes the same); with no idea ezv invents one | as `script` |
| `ezv new <slug> [shape]` | an empty plan with settings and dice, to write yourself | free |
| `ezv check <slug>` | validate the plan, estimate the cost and what is left to pay, show the balance | free |
| `ezv revise <slug> "<change>"` | change a written plan by asking in words; scenes it leaves alone stay cached | under a cent, usually |
| `ezv undo <slug>` | back to the plan before the last change (again: forward) | free |
| `ezv run <slug> [stages]` | run all or some stages: `sources footage voice images clips music sfx thumbs render cutdowns preview` | budget |
| `ezv status <slug>` / `ezv list` | progress, spend and outputs / every video in the workdir | free |
| `ezv post <slug>` | what to paste where when you upload it: title, caption, tags and the upload page for YouTube, TikTok, Instagram | free |
| `ezv find <query> [--images]` | search openly licensed footage or photos | free |
| `ezv scout <youtube-url>` | licence + shot list + contact sheets of a YouTube video | free |
| `ezv roll [shape]` | roll the dice and show the resolved settings | free |
| `ezv options [modes\|formats\|types\|settings\|voices\|cameras]` | what's available | free |
| `ezv guide` | the director's guide: workflow and the plan format | free |
| `ezv login` / `ezv init` | sign in with OpenRouter in the browser / defaults, or a key pasted by hand (`--fal-key -` for fal) | free |
| `ezv providers [--openrouter on\|off] [--fal on\|off] [--first …] [--fallback on\|off]` | [who makes things](#openrouter-fal-or-both), and what is left there | free |
| `ezv limits [--month $] [--universe $] [--video $]` | [what was spent this month, and at most how much may be](#costs) | free |
| `ezv setup` / `ezv doctor` | renderer / health check | free |
| `ezv mcp` / `ezv mcp-config [tool]` | run the MCP server / print its config for a tool | free |

`[shape]` is `-t <type> -f <format> -m <mode>` plus any setting flag (`ezv make --help`).

**A prompt that is already a script.** When the idea reads as a script or a detailed brief (scenes, timestamps, speakers, "On
screen:" and the like), ezv follows it instead of writing over it: the lines you gave are spoken word for word, your scenes
stay in your order, the length is the script's own, and the writer fills in only what you left open (pictures, camera, music).
On-screen text you give for a scene is set over that scene's picture.
`ezv script @my-script.md` reads it from a file.

**Your own material.** `ezv script "A day at the harbour: the clip is the boats leaving, the photo is the lighthouse" --use
boats.mov --use lighthouse.jpg` copies the files into the video's folder (`mine/`) and tells the writer what they are (a video
and how long, a picture, tall or wide). Shown as they are (a video with its own sound if you ask, a picture the camera moves
over) they cost nothing and need no credit; brought to life or changed (older, younger, restyled) they are paid like any clip or
picture. Say what each one shows, or add `--ask`: ezv then looks at them first and asks what is open, including two questions
of its own whose answers it holds the script to: whether anything is said or written (or only music), and how much of it moves.
A music file (`--use song.mp3`) plays under the whole video instead of composed music; ezv cannot fetch a published song itself.

## How a video is made

```mermaid
flowchart LR
  idea(["one line"]) --> dice["dice<br>the type's template"]
  subgraph write ["Write · cents"]
    dice --> research["web research"] --> outline["outline<br>question, beats, answer"] --> plan["plan.json<br>script.md"] --> check{"check<br>lints, cost"} --> editor["editor's read"]
  end
  subgraph make ["Make · paid once, then cached"]
    editor --> voice["voice takes"] --> stills["stills<br>characters, places"] --> look{"a look at<br>each still"} --> clips["AI clips<br>lip-sync"]
    editor --> footage["licensed<br>footage"]
  end
  subgraph cut ["Edit · on your machine, free"]
    clips --> render["Remotion render"]
    footage --> render
    music["music, sound cues"] --> render --> out(["video.mp4<br>captions, thumbnails"])
  end
```

<p align="center"><img src="docs/timeline.jpg" alt="The timeline of one 36-second video: nine scenes, of which two AI clips and one lip-synced line are paid by the second; the stills are moved by the edit at no cost" width="100%"></p>

- **Script:** the writer outlines first (`logic`: the question and its answer; `beats`: each step and how it follows from the
  one before), and every scene names the beat it shows; the check holds it to that. In medium and high an editor then reads
  the plan and rewrites only the scenes that fail.
- **Voice:** one take per paragraph and speaker, so the delivery flows, then cut per scene on word timestamps
  (ElevenLabs and Scribe through OpenRouter). A take the transcript doesn't match is read again, once. Pronunciations go in
  `pron`, stress in `*word*`.
- **Pictures:** a still per scene; scenes marked to move become image-to-video clips from that still, or text-to-video.
  Each recurring character and place is drawn once and passed with every scene it is in, so faces, rooms and light hold.
  Talk scenes are lip-synced to the character's own voice track (HeyGen Avatar 6, the Turbo version in low and medium).
- **Clip seconds are the bill:** a clip a little shorter than its scene is slowed to fit instead of buying another second,
  and a still is looked at before it is paid to move.

<p align="center"><img src="docs/storyboard.jpg" alt="One reference picture for each character and for the place, and five scenes drawn from them: the same woman, cat and lamp room in every one" width="100%"></p>

- **Edit:** camera moves on stills (push-in, pan, crane, crash-zoom, handheld…), transitions picked by scene type,
  karaoke/punch/typewriter captions, animated charts (bar, line, donut), count-up stats, chapter tags, lower-thirds, credit
  chips on real footage, music ducked under speech.
- **QA before you pay for the render:** `out/stills.jpg`, `out/clip_<n>.jpg`, `out/footage_<n>.jpg` contact sheets.
- **Outputs** in `ezv-videos/<slug>/out/`: `video.mp4`, `captions.srt`, `description.txt` (description, chapters, footage
  credits, AI disclosure), `metadata.json` (title, tags), thumbnails, and for long videos, Shorts cut-downs.

## The plan

`plan.json` is the source of truth; `script.md` is the same thing as a readable screenplay. Edit either the plan by hand or
ask your agent to, or say it in words (`ezv revise my-video "make the opening shorter"`), then `ezv check` and `ezv run`.
Everything is cached by content, so only what changed is paid for again: `ezv check` prints that as `left to pay`. A changed
line has its paragraph read again, a changed picture is drawn again and its clip with it, and a scene's `redo` makes its
picture once more from the same words. `ezv undo` takes the last change back.
The full format is in [`src/ezv/GUIDE.md`](src/ezv/GUIDE.md) (`ezv guide`). A taste:

```json
{
 "logic": {"question": "Why doesn't honey rot?", "answer": "It is too dry and too sealed for anything to live in it."},
 "beats": [{"point": "Honey from Egyptian tombs is still edible."},
           {"point": "It holds too little water for microbes.", "link": "because"},
           {"point": "So a sealed jar keeps for millennia.", "link": "therefore"}],
 "title": "Why Honey Never Spoils",
 "style": "macro food photography, warm amber backlight, shallow depth of field",
 "narrator": {"voice": "eldrin"},
 "characters": {"mira": {"name": "Mira", "look": "woman, early 30s, copper curls, olive corduroy blazer", "voice": "alicia"}},
 "places": {"studio": {"look": "small podcast studio, one microphone on a walnut desk, amber lamp"}},
 "scenes": [
  {"beat": 0, "show": "t2v", "say": "Archaeologists found honey in Egyptian tombs. Still *edible*.",
   "prompt": "golden honey pouring into an ancient clay pot", "action": "honey ribbons fold over themselves", "shot": "close-up", "camera": "push-in"},
  {"beat": 0, "show": "talk", "speaker": "mira", "cast": ["mira"], "place": "studio", "say": "So why doesn't it rot?", "prompt": "Mira at the microphone"},
  {"beat": 1, "show": "stat", "say": "Honey is only about seventeen percent water.", "value": "17%", "label": "water in honey", "source": "US National Honey Board"},
  {"beat": 2, "show": "footage", "say": "Bees seal every cell with wax.", "query": "honeybees capping honeycomb macro"},
  {"beat": 2, "show": "card", "say": "That jar will outlive you.", "text": "It will outlive you"}
 ]
}
```

Scene kinds: `image`, `video` (image-to-video), `t2v`, `talk`, `footage`, `card`, `title`, `stat`, `chart`.

## Universes

A universe is what a series has in common: its rules (what it is, its tone, what always and what never happens), one look for every
picture, a cast, and the defaults for its episodes. Each video made in it is an episode: an ordinary video, with its own price,
budget and folder, which starts from all of that instead of from the dice.

- **Characters** are drawn from words or from a photo, about a cent each. Change one thing at a time ("round glasses"): the rest of
  the portrait stays, and earlier portraits are a free click away. ezv looks at the finished portrait, writes down what it shows and
  gives them a voice.
- **Photos** need a yes: that it is you, or someone who agreed to be in your videos. They speak in one of ezv's own voices, never in a
  copy of theirs, and the description to post says the video is AI-made. The photo goes to the models that draw them, through
  OpenRouter or fal, and nowhere else.
- **Once an episode with them is made, they stay as they are**, so the series holds together. A script alone locks nobody. You can
  always add someone, or make the same person older or younger: that is a new character beside them.
- **Episodes** take exactly the people you pick, or whoever the story needs. Write the idea, let ezv invent one, or have three pitched.
  They stand alone, or tell one story: then each is told what happened before. A place drawn for one episode is the same picture in
  the next, free.
- **Changing the rules or the look** counts from the next episode. Deleting a universe leaves its episodes whole.

Tested with two characters and two episodes in low mode, up to their pictures: $0.24 in all, with the same faces and the same room in
both. With `--set talk=lipsync` each voice is the same in every episode; `talk=acted` has the better acting, but voices can differ.

## Footage and licences

`ezv find "apollo 11 launch"` searches Wikimedia Commons, the Internet Archive and Creative Commons YouTube, and with
`--images`, Commons and Openverse photos. Footage scenes with a `query` are sourced automatically:

- Used freely, credited: **CC BY, CC0, public domain**. Never used: NC, ND or SA licences.
- **Standard-licence YouTube** only as a short excerpt (≤ 5 s by default, `yt_max_secs`), credited, and only when you
  allow it (`"source": "auto+youtube"` on the scene).
- If nothing usable turns up, the scene is generated instead and labelled as an AI illustration.

Every source lands in `description.txt`. Licensing is still your responsibility: check before you publish, and declare
realistic AI visuals where the platform asks (YouTube's "altered or synthetic content").

## Costs

`ezv check <slug>` estimates a plan before anything is paid, and after an edit what is left to pay. Every paid call is checked against the video's `max_cost`
first and logged to `cost.log`. Test runs while building ezv (OpenRouter prices, November and December 2026):

| Video | Mode | Length | Cost |
|---|---|---|---|
| explainer short, written from one line (December: 480p clips bought short, flash voice) | low | 38 s | $0.18 |
| explainer short, written from one line (November: 720p clips, v3 voice) | low | 36 s | $0.37 |
| documentary 16:9, 2 CC footage clips found automatically | low | 46 s | $0.28 |
| two-host podcast short, 2 consistent characters, lip-sync | low + lipsync | 16 s | $0.61 |
| explainer short with web research, 1 Wan 3.0 clip, 2 CC clips | medium | 29 s | $0.80 |

**Limits of your own**, all in $: `ezv limits --month 30 --universe 20 --video 4` (0 takes one away; in the app, Settings). A month counts everything;
a universe its cast and all its episodes, and can have its own (`ezv universe edit <slug> limit=50`); a video, unless it says
otherwise, instead of $1, $4 or $15 by mode. The tightest one wins, and the message says which it was. Deleting a video does not give back
what it cost. AI tools connected through MCP can read the month's and the universes' limits, not change them.

Where the money goes: AI clips ($0.02-0.10 a second), lip-sync ($0.05-0.10 a second), web research (a few cents:
a small model searches, at most five times; in high the writer model does). Stills ($0.01; about $0.04 in high, from a dearer model), voice (~$0.02 a short) and the writer (cents) are small.

## Configuration

`~/.config/ezv/config.json` (written by `ezv init`, mode 0600):

| Key | Default | Meaning |
|---|---|---|
| `openrouter_api_key` / `fal_key` | | your keys (or `OPENROUTER_API_KEY`, `FAL_KEY`) |
| `providers` | OpenRouter on, fal off | which are used; adding a fal key switches it on |
| `use_first` / `fallback` | cheapest / true | who is asked first with both on, and whether the other steps in |
| `limits` | `{}` | the most to spend: `month`, `universe` (each video's is `max_cost` in `settings`) |
| `mode` / `format` / `type` | medium / short / auto | defaults for new videos |
| `workdir` | `ezv-videos` | where videos go, relative to the current folder |
| `language` | English | script language |
| `deny_models` | `[]` | model id prefixes never to use, e.g. `["google/"]` |
| `avoid_voices` | `[]` | voices never to cast |
| `yt_max_secs` | 5 | seconds per standard-licence YouTube excerpt |
| `music_dir` | | a folder of your own licensed `.mp3` tracks |
| `brand` | `{}` | `name`, `outro`, `palette` [bg, text, accent, highlight], `display`/`body` fonts, `watermark` |
| `settings` | `{}` | your defaults for any setting |

Environment: `OPENROUTER_API_KEY`, `FAL_KEY`, `EZV_HOME` (config folder), `EZV_CACHE` (renderer and model catalogue,
default `~/.cache/ezv`), `EZV_WORKDIR`.

## Troubleshooting

| Message | Fix |
|---|---|
| `No OpenRouter API key` | `ezv login` (or `ezv init` to paste one, or export `OPENROUTER_API_KEY`); or use fal instead: `ezv init --fal-key -` |
| `HTTP 403 … Key limit exceeded` | the OpenRouter key has a spending limit of its own (set when it was made): raise or remove it on the key's page, then run the same command again (`ezv run <slug>` once the script is written). `HTTP 402` is credit, `401` a refused key (`ezv login`), `429` a busy model. Nothing made so far is lost or paid twice |
| `HTTP 403 https://fal.run/… User is locked` | fal's way of saying the credit is used up (top up at [fal.ai/dashboard/billing](https://fal.ai/dashboard/billing)), or that the account is locked for the reason it gives |
| `limit: … over your limit of … a month` | raise it (`ezv limits --month`, or Settings in the app) or wait for the 1st; for a universe, `ezv universe edit <slug> limit=<$>`. Then run the same command again |
| `budget: … over max_cost` | raise `--max-cost`, pick a cheaper mode, or turn some clip scenes into stills. Nothing made so far is lost |
| `lip-sync refused by OpenRouter` | OpenRouter reserves a worst-case amount per avatar job; with low credit (under ~$15) it refuses, and the line plays as the animated portrait. Top up, or `--talk still` |
| `No provider … supports the requested parameter(s)` | the model doesn't take that size or aspect; ezv retries what it can, otherwise pick another `--image-model` / `--video-model` |
| `Rendering needs Node.js` | install Node 18+, then `ezv setup` |
| a scene found no footage | it is generated instead; or give it a better `query`, or a `src` URL you chose with `ezv find` |
| the writer returned invalid JSON | it retries twice; otherwise try another `--llm` |

`ezv-videos/<slug>/log.txt` has the full log of jobs started from MCP.

## Development

```bash
git clone https://github.com/robert-schmidt/ezv && cd ezv
uv venv && uv pip install -e ".[test]" && .venv/bin/pytest     # offline tests, no network, no spend
```

[OpenRouter](https://openrouter.ai) and [fal](https://fal.ai) for every model; Python stdlib + numpy (music) + the [MCP SDK](https://github.com/modelcontextprotocol/python-sdk); ffmpeg and yt-dlp;
[Remotion](https://www.remotion.dev) for the render (`src/ezv/remotion`). Layout and conventions: [AGENTS.md](AGENTS.md).

Remotion is free for individuals and companies of up to 3 people; larger companies need a
[Remotion company licence](https://www.remotion.dev/license).

## Licence

MIT. The command line and the AI-tool plugin are free; the desktop app is free for its trial of 2 videos, then a code unlocks
it ([get a code](https://chronic.ro/apps?app=ezv)). Videos you make are yours; the footage in them keeps its own licence (see `description.txt`).
