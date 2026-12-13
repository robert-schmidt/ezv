// ezv's edit: one composition ("Video") for every aspect. ezv writes <video>/props.json; the frame is props.width x props.height
// (short side 1080) and the render scales it to the asked resolution, so text stays vector-sharp. Sizes are in u = short side / 1080.
import React from 'react';
import {AbsoluteFill, Composition, Easing, Freeze, Html5Audio, Img, OffthreadVideo, Sequence, interpolate, registerRoot, staticFile,
  useCurrentFrame, useVideoConfig} from 'remotion';
import {Chart, ChartView} from './charts';
import {DEFAULT, MONO, Source, Th, Theme, ease, font, useU} from './theme';
const XF = 12; // transition frames

type Scene = {show: string; from: number; frames: number; audio?: string | null; img?: string; clip?: string; rate?: number; sound?: boolean;
  file?: string; start?: number; gain?: number; credit?: string; text?: string; bullets?: string[]; kicker?: string; value?: string; label?: string;
  source?: string; chart?: Chart; camera?: string; transition?: string; lower?: {name: string; role?: string}; chapter?: string; fx?: string[];
  fxAt?: number; sfxFile?: string};
type Word = [number, number, string, number?];
type Props = {width: number; height: number; fps: number; total: number; scenes: Scene[]; words: Word[]; music: string | null; theme?: Partial<Theme>;
  captions: string; fx: boolean; title?: string; endCard?: {frames: number; text: string; name: string} | null; watermark?: string | null};

const fill: React.CSSProperties = {position: 'absolute', top: 0, left: 0, width: '100%', height: '100%', objectFit: 'cover'};
const Vignette = () => <AbsoluteFill style={{background: 'radial-gradient(ellipse at center, transparent 55%, rgba(0,0,0,.5))', pointerEvents: 'none'}} />;

// ---- camera: a still moves the way the script directs ----
// [scale from, to, x% from, to, y% from, to, rotate from, to]
const MOVES: Record<string, number[]> = {
  'push-in': [1, 1.16, 0, 0, 0, 0, 0, 0], 'dolly-in': [1, 1.2, 0, 0, 0, 1, 0, 0], 'pull-out': [1.18, 1, 0, 0, 0, 0, 0, 0],
  'pan-left': [1.14, 1.14, 4, -4, 0, 0, 0, 0], 'pan-right': [1.14, 1.14, -4, 4, 0, 0, 0, 0], 'tilt-up': [1.14, 1.14, 0, 0, 4, -4, 0, 0],
  'tilt-down': [1.14, 1.14, 0, 0, -4, 4, 0, 0], 'drift': [1.06, 1.12, -1.5, 1.5, 0, -1, -0.4, 0.4], 'orbit': [1.12, 1.16, -3, 3, 0, 0, -1.5, 1.5],
  'crane-up': [1.1, 1.18, 0, 0, 5, -5, 0, 0], 'tracking': [1.12, 1.12, -5, 5, 0, 0, 0, 0], 'static': [1.02, 1.02, 0, 0, 0, 0, 0, 0],
  'close-up': [1.25, 1.32, 0, 0, 0, 0, 0, 0], 'wide': [1.0, 1.06, 0, 0, 0, 0, 0, 0], 'handheld': [1.08, 1.1, 0, 0, 0, 0, 0, 0],
};
const ROTATION = ['push-in', 'pan-right', 'pull-out', 'pan-left', 'drift', 'tilt-up'];
const Photo = ({src, camera, i, frames}: {src: string; camera?: string; i: number; frames: number}) => {
  const f = useCurrentFrame(), p = f / (frames + XF);
  const m = MOVES[camera ?? ''] ?? MOVES[ROTATION[i % ROTATION.length]];
  const lerp = (a: number, b: number) => a + (b - a) * Easing.inOut(Easing.sin)(p);
  let scale = lerp(m[0], m[1]);
  if (camera === 'crash-zoom') scale = interpolate(f, [0, 8], [1, 1.35], {extrapolateRight: 'clamp', easing: Easing.out(Easing.exp)});
  const shake = camera === 'handheld' ? `translate(${Math.sin(f * 0.37) * 6 + Math.sin(f * 1.3) * 2}px, ${Math.cos(f * 0.29) * 5}px)` : '';
  return (
    <AbsoluteFill style={{overflow: 'hidden'}}>
      <AbsoluteFill style={{transform: `${shake} scale(${scale}) translate(${lerp(m[2], m[3])}%, ${lerp(m[4], m[5])}%) rotate(${lerp(m[6], m[7])}deg)`}}>
        <Img src={staticFile(src)} style={fill} />
      </AbsoluteFill>
      <Vignette />
    </AbsoluteFill>
  );
};

const Clip = ({s}: {s: Scene}) => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill style={{overflow: 'hidden'}}>
      {s.img && <Img src={staticFile(s.img)} style={fill} />}
      <AbsoluteFill style={{transform: `scale(${interpolate(f, [0, s.frames], [1, 1.04])})`}}>
        <OffthreadVideo src={staticFile(s.clip!)} muted={!s.sound} volume={s.show === 'talk' ? 1 : 0.4} playbackRate={s.rate ?? 1} style={fill} />
      </AbsoluteFill>
      <Vignette />
    </AbsoluteFill>
  );
};

const Footage = ({s, fps}: {s: Scene; fps: number}) => (
  <AbsoluteFill style={{filter: `brightness(${s.gain ?? 1}) contrast(1.05) saturate(1.05)`}}>
    <OffthreadVideo src={staticFile(s.file!)} trimBefore={Math.round((s.start ?? 0) * fps)} muted={!s.sound} playbackRate={s.rate ?? 1} style={fill} />
    <Vignette />
  </AbsoluteFill>
);

// ---- graphics ----
const Card = ({s}: {s: Scene}) => {
  const f = useCurrentFrame(), th = React.useContext(Th), {u, tall} = useU();
  const text = s.text ?? '', big = s.show === 'title';
  const size = Math.min(big ? 170 : 130, (tall ? 2400 : 3600) / Math.max(10, text.length)) * u;
  const step = (s.frames * 0.6) / Math.max(s.bullets?.length ?? 1, 1);
  return (
    <AbsoluteFill style={{background: `radial-gradient(ellipse at 50% 40%, ${th.bg}, ${th.bg} 40%, #000 140%)`, justifyContent: 'center',
      alignItems: tall || big ? 'center' : 'flex-start', padding: `${(tall ? 260 : 80) * u}px ${(tall ? 80 : 160) * u}px ${(tall ? 600 : 80) * u}px`, textAlign: tall || big ? 'center' : 'left'}}>
      {s.kicker && <div style={{fontFamily: MONO, fontSize: 30 * u, letterSpacing: 6 * u, color: th.hi, marginBottom: 24 * u, opacity: ease(f, 0, 12)}}>{s.kicker.toUpperCase()}</div>}
      <div style={{...font(th.display), fontSize: size, lineHeight: 1.05, color: th.text, textTransform: th.caps ? 'uppercase' : 'none',
        opacity: ease(f, 2, 16), transform: `translateY(${(1 - ease(f, 2, 22)) * 40 * u}px) rotate(${th.tilt}deg)`}}>{text}</div>
      <div style={{height: 8 * u, background: th.accent, width: 220 * u * ease(f, 10, 34), margin: `${36 * u}px 0`}} />
      {s.bullets?.map((b, k) => {
        const at = 18 + k * step;
        return <div key={k} style={{...font(th.body), fontSize: 50 * u, color: th.text, margin: `${10 * u}px 0`, display: 'flex', gap: 24 * u,
          opacity: ease(f, at, at + 10), transform: `translateX(${(1 - ease(f, at, at + 16)) * -40 * u}px)`}}><span style={{color: th.accent}}>{String(k + 1).padStart(2, '0')}</span>{b}</div>;
      })}
    </AbsoluteFill>
  );
};

const Stat = ({s}: {s: Scene}) => {
  const f = useCurrentFrame(), th = React.useContext(Th), {u, tall} = useU();
  const v = s.value ?? '', m = v.match(/^([^\d-]*)(-?[\d,]*\.?\d+)(.*)$/);
  let shown = v;
  if (m) {
    const dec = (m[2].split('.')[1] || '').length, n = parseFloat(m[2].replace(/,/g, '')) * ease(f, 0, 40);
    shown = m[1] + n.toLocaleString('en-US', {minimumFractionDigits: dec, maximumFractionDigits: dec, useGrouping: m[2].includes(',')}) + m[3];
  }
  return (
    <AbsoluteFill style={{background: th.bg, justifyContent: 'center', alignItems: 'center', textAlign: 'center', padding: `0 ${80 * u}px ${tall ? 380 * u : 0}px`}}>
      <div style={{...font(th.display), fontSize: Math.min(260, 1400 / Math.max(3, v.length)) * u * (tall ? 1 : 1.1), color: th.accent, lineHeight: 1,
        fontVariantNumeric: 'tabular-nums', transform: `scale(${0.9 + 0.1 * ease(f, 0, 30)})`, opacity: ease(f, 0, 10)}}>{shown}</div>
      <div style={{...font(th.body), fontSize: 52 * u, color: th.text, marginTop: 36 * u, maxWidth: 1400 * u, opacity: ease(f, 16, 32),
        transform: `translateY(${(1 - ease(f, 16, 36)) * 30 * u}px)`}}>{s.label}</div>
      {s.source && <Source text={s.source} />}
    </AbsoluteFill>
  );
};

const Chip = ({text, at}: {text: string; at: 'top' | 'bottom'}) => {
  const th = React.useContext(Th), {u, tall} = useU(), f = useCurrentFrame();
  return <div style={{position: 'absolute', left: 48 * u, ...(at === 'top' ? {top: (tall ? 220 : 48) * u} : {bottom: (tall ? 330 : 48) * u}), opacity: ease(f, 6, 16)}}>
    <span style={{fontFamily: MONO, fontSize: 24 * u, letterSpacing: 2 * u, color: th.text, background: `${th.bg}CC`, padding: `${6 * u}px ${14 * u}px`, borderRadius: 6 * u}}>
      {text.toUpperCase()}</span></div>;
};

const Lower = ({name, role}: {name: string; role?: string}) => {
  const th = React.useContext(Th), {u, tall} = useU(), f = useCurrentFrame(), x = ease(f, 8, 22);
  return <div style={{position: 'absolute', left: 60 * u, bottom: (tall ? 760 : 120) * u, opacity: x, transform: `translateX(${(1 - x) * -60 * u}px)`}}>
    <div style={{...font(th.display), fontSize: 54 * u, color: th.text, background: `${th.bg}E6`, padding: `${10 * u}px ${22 * u}px`, borderLeft: `${8 * u}px solid ${th.accent}`,
      textTransform: th.caps ? 'uppercase' : 'none'}}>{name}</div>
    {role && <div style={{...font(th.body), fontSize: 30 * u, color: th.bg, background: th.accent, padding: `${6 * u}px ${22 * u}px`, display: 'inline-block'}}>{role}</div>}
  </div>;
};

// words set over a picture (`text` on a scene that shows one): a script's on-screen text, above the middle so the captions stay clear
const Over = ({text}: {text: string}) => {
  const th = React.useContext(Th), {u, tall} = useU(), f = useCurrentFrame(), x = ease(f, 6, 20);
  return <div style={{position: 'absolute', top: (tall ? 300 : 110) * u, left: 70 * u, right: 70 * u, display: 'flex', justifyContent: tall ? 'center' : 'flex-start',
    opacity: x, transform: `translateY(${(1 - x) * -30 * u}px)`}}>
    <div style={{...font(th.display), fontSize: Math.max(44, Math.min(72, 1700 / text.length)) * u, lineHeight: 1.1, color: th.text, background: `${th.bg}E0`,
      padding: `${14 * u}px ${26 * u}px`, borderLeft: `${8 * u}px solid ${th.accent}`, textAlign: tall ? 'center' : 'left', maxWidth: tall ? '100%' : '60%', textWrap: 'balance',
      textTransform: th.caps ? 'uppercase' : 'none'}}>{text}</div>
  </div>;
};

const ChapterTag = ({n, title}: {n: number; title: string}) => {
  const th = React.useContext(Th), {u} = useU(), f = useCurrentFrame(), o = ease(f, 6, 18) * (1 - ease(f, 110, 130));
  return <div style={{position: 'absolute', top: 60 * u, left: 80 * u, opacity: o, fontFamily: MONO, fontSize: 26 * u, letterSpacing: 5 * u, color: th.text}}>
    <span style={{color: th.accent}}>{String(n).padStart(2, '0')}</span> · {title.toUpperCase()}</div>;
};

// ---- captions: up to 3 words a chunk, broken after punctuation; modes karaoke · plain · punch · typewriter · none ----
const Captions = ({words, mode}: {words: Word[]; mode: string}) => {
  const th = React.useContext(Th), {u, tall} = useU(), {fps} = useVideoConfig();
  const t = useCurrentFrame() / fps, chunks: Word[][] = [], cap = (x: string) => /^[A-Z]/.test(x);
  if (mode === 'none') return null;
  for (const w of words) {
    const c = chunks[chunks.length - 1], last = c?.[c.length - 1][2] ?? '';
    if (c && !/[.,!?;:]$/.test(last) && (c.length < 3 || (c.length < 4 && cap(last) && cap(w[2])))) c.push(w); else chunks.push([w]);
  }
  const cur = chunks.find((c) => t >= c[0][0] && t < c[c.length - 1][1] + 0.25);
  if (!cur) return null;
  const size = th.size * u * (tall ? 1 : 0.8), lit = (w: Word) => [th.accent, th.hi, th.accent, th.hi][w[3] ?? 0];
  return <div style={{position: 'absolute', bottom: (tall ? 560 : 70) * u, left: 60 * u, right: 60 * u, textAlign: 'center', ...font(th.body), fontSize: size, lineHeight: 1.1,
    textTransform: th.caps ? 'uppercase' : 'none', textShadow: `0 ${4 * u}px ${24 * u}px ${th.bg}E6`,
    ...(th.stroke ? {WebkitTextStroke: `${10 * u}px ${th.bg}`, paintOrder: 'stroke fill'} : {})}}>
    {mode === 'punch' ? (() => { const w = [...cur].reverse().find((x) => t >= x[0]) ?? cur[0]; return <span style={{color: lit(w), fontSize: size * 1.5}}>{w[2]}</span>; })()
      : mode === 'typewriter' ? (() => { const all = cur.map((x) => x[2]).join(' '), p = (t - cur[0][0]) / Math.max(0.3, cur[cur.length - 1][1] - cur[0][0]);
        return <span style={{color: th.text}}>{all.slice(0, Math.ceil(all.length * Math.min(1, p)))}</span>; })()
      : cur.map((w, k) => <span key={k} style={{color: mode === 'plain' ? th.text : t >= w[0] ? lit(w) : th.text}}>{w[2]} </span>)}
  </div>;
};

// ---- transitions and per-scene effects ----
const Enter = ({kind, children}: {kind?: string; children: React.ReactNode}) => {
  const f = useCurrentFrame(), th = React.useContext(Th);
  if (!kind || kind === 'cut') return <AbsoluteFill>{children}</AbsoluteFill>;
  const p = ease(f, 0, kind === 'whip' ? 7 : XF);
  const style: React.CSSProperties =
    kind === 'slide' ? {opacity: p, transform: `translateX(${(1 - p) * 8}%)`}
    : kind === 'zoom' ? {opacity: p, transform: `scale(${1.14 - 0.14 * p})`, filter: p < 1 ? `blur(${(1 - p) * 14}px)` : undefined}
    : kind === 'blur' ? {opacity: p, filter: p < 1 ? `blur(${(1 - p) * 20}px)` : undefined}
    : kind === 'wipe' ? {clipPath: `inset(0 ${(1 - p) * 100}% 0 0)`}
    : kind === 'whip' ? {transform: `translateX(${(1 - p) * 100}%)`, filter: p < 1 ? `blur(${(1 - p) * 30}px)` : undefined}
    : kind === 'flash' ? {opacity: ease(f, 2, 6)}
    : {opacity: p};
  return (
    <AbsoluteFill>
      <AbsoluteFill style={style}>{children}</AbsoluteFill>
      {kind === 'flash' && <AbsoluteFill style={{pointerEvents: 'none', background: th.text, opacity: interpolate(f, [0, 3, 14], [0, 0.9, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}} />}
    </AbsoluteFill>
  );
};

const Effects = ({s, children}: {s: Scene; children: React.ReactNode}) => {
  const f = useCurrentFrame(), fx = s.fx ?? [], at = Math.round(s.frames * (s.fxAt ?? 0.55));
  if (!fx.length) return <>{children}</>;
  return (
    <AbsoluteFill style={{transform: [fx.includes('zoom-punch') && f >= at ? 'scale(1.25)' : '', fx.includes('shake') && f >= at && f < at + 15
      ? `translate(${Math.sin(f * 1.7) * 10}px, ${Math.cos(f * 2.3) * 8}px)` : ''].join(' ') || undefined,
      filter: fx.includes('vhs') ? 'saturate(1.6) contrast(1.15) hue-rotate(-12deg) blur(0.7px)' : fx.includes('freeze') && f >= at ? 'grayscale(.6) contrast(1.2)' : undefined}}>
      <Freeze frame={at} active={fx.includes('freeze') && f >= at}>{children}</Freeze>
      {fx.includes('vhs') && <AbsoluteFill style={{background: 'repeating-linear-gradient(rgba(0,0,0,.22) 0 2px, transparent 2px 5px)', mixBlendMode: 'multiply'}} />}
      {fx.includes('flash') && <AbsoluteFill style={{background: '#fff', opacity: interpolate(f, [at, at + 2, at + 10], [0, 0.8, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}} />}
    </AbsoluteFill>
  );
};

const NOISE = `url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='240' height='240'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='2' stitchTiles='stitch'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>")`;
const Grain = () => {
  const f = useCurrentFrame();
  return <AbsoluteFill style={{backgroundImage: NOISE, backgroundPosition: `${(f * 37) % 240}px ${(f * 91) % 240}px`, opacity: 0.06, mixBlendMode: 'overlay', pointerEvents: 'none'}} />;
};

const Visual = ({s, i, fps}: {s: Scene; i: number; fps: number}) => {
  if (s.show === 'footage') return <Footage s={s} fps={fps} />;
  if (s.clip) return <Clip s={s} />;
  if (s.img) return <Photo src={s.img} camera={s.camera} i={i} frames={s.frames} />;
  if (s.show === 'stat') return <Stat s={s} />;
  if (s.show === 'chart') return <ChartView chart={s.chart!} frames={s.frames} source={s.source} />;
  return <Card s={s} />;
};

const EndCard = ({text, name}: {text: string; name: string}) => {
  const th = React.useContext(Th), {u} = useU(), f = useCurrentFrame();
  return <AbsoluteFill style={{background: th.bg, justifyContent: 'center', alignItems: 'center', textAlign: 'center', opacity: ease(f, 0, 15)}}>
    {name && <div style={{...font(th.display), fontSize: 90 * u, color: th.text, textTransform: th.caps ? 'uppercase' : 'none'}}>{name}</div>}
    {text && <div style={{...font(th.body), fontSize: 40 * u, color: th.accent, marginTop: 24 * u}}>{text}</div>}
  </AbsoluteFill>;
};

const SFX: Record<string, string> = {whip: 'whoosh', wipe: 'whoosh', slide: 'whoosh', zoom: 'whoosh'};

const Video = ({scenes, words, music, total, theme, captions, fx, endCard, watermark, fps}: Props) => {
  const th = {...DEFAULT, ...theme} as Theme;
  const {u, tall} = useU();
  const last = scenes[scenes.length - 1], end = last ? last.from + last.frames : 0;
  const chapterNo = scenes.map((_, i) => scenes.slice(0, i + 1).filter((x) => x.chapter).length);
  const talking = (f: number) => scenes.some((s) => s.audio && f >= s.from && f < s.from + s.frames) || scenes.some((s) => s.sound && f >= s.from && f < s.from + s.frames);
  return (
    <Th.Provider value={th}>
      <AbsoluteFill style={{background: th.bg}}>
        {scenes.map((s, i) => (
          <Sequence key={i} from={s.from} durationInFrames={s.frames + XF} premountFor={fps * 2}>
            <Enter kind={s.transition}><Effects s={s}><Visual s={s} i={i} fps={fps} /></Effects></Enter>
            {s.credit && <Chip text={s.credit} at={tall ? 'top' : 'bottom'} />}
            {s.lower && <Lower name={s.lower.name} role={s.lower.role} />}
            {s.text && (s.img || s.clip || s.show === 'footage') && <Over text={s.text} />}
            {s.chapter && !tall && chapterNo[i] > 1 && <ChapterTag n={chapterNo[i] - 1} title={s.chapter} />}
          </Sequence>
        ))}
        {scenes.map((s, i) => s.audio && <Sequence key={`a${i}`} from={s.from} durationInFrames={s.frames}><Html5Audio src={staticFile(s.audio)} /></Sequence>)}
        {fx && scenes.map((s, i) => SFX[s.transition ?? ''] && i > 0 &&
          <Sequence key={`x${i}`} from={Math.max(0, s.from - 4)} durationInFrames={30}><Html5Audio src={staticFile(`sfx/${SFX[s.transition!]}.wav`)} volume={0.25} /></Sequence>)}
        {fx && scenes.map((s, i) => s.show === 'stat' && <Sequence key={`t${i}`} from={s.from + 38} durationInFrames={25}><Html5Audio src={staticFile('sfx/thud.wav')} volume={0.4} /></Sequence>)}
        {scenes.map((s, i) => s.sfxFile && <Sequence key={`g${i}`} from={s.from + Math.round(s.frames * 0.3)}><Html5Audio src={staticFile(s.sfxFile)} volume={0.6} /></Sequence>)}
        {tall && <AbsoluteFill style={{background: `linear-gradient(${th.bg}99, transparent 14%, transparent 55%, #00000099)`, pointerEvents: 'none'}} />}
        <Captions words={words} mode={captions} />
        {endCard && <Sequence from={end} durationInFrames={endCard.frames}><EndCard text={endCard.text} name={endCard.name} /></Sequence>}
        {watermark && <Img src={staticFile(watermark)} style={{position: 'absolute', right: 40 * u, top: 40 * u, width: 120 * u, opacity: 0.7}} />}
        <Grain />
        {music && <Html5Audio src={staticFile(music)} loop volume={(f) => (talking(f) ? 0.07 : 0.2)
          * interpolate(f, [0, 20, total - 45, total], [0, 1, 1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})} />}
      </AbsoluteFill>
    </Th.Provider>
  );
};

// A thumbnail built from a scene's still: the picture, darkened towards the left, and 2-4 words in the video's display type.
const Thumb = ({img, text, theme}: {img: string; text: string; theme?: Partial<Theme>}) => {
  const th = {...DEFAULT, ...theme} as Theme, words = text.trim().split(/\s+/);
  return (
    <AbsoluteFill style={{background: th.bg}}>
      {img && <Img src={staticFile(img)} style={{...fill, filter: 'contrast(1.08) saturate(1.15)'}} />}
      <AbsoluteFill style={{background: `linear-gradient(90deg, ${th.bg}F2, ${th.bg}B3 42%, transparent 72%)`}} />
      <div style={{position: 'absolute', left: 56, top: 0, bottom: 0, width: '64%', display: 'flex', alignItems: 'center', ...font(th.display),
        fontSize: Math.min(200, 60 + 1400 / Math.max(6, text.length)), lineHeight: 0.98, textTransform: 'uppercase', WebkitTextStroke: `12px ${th.bg}`, paintOrder: 'stroke fill'}}>
        <div>{words.map((w, k) => <span key={k} style={{color: k === words.length - 1 ? th.accent : th.text}}>{w} </span>)}</div>
      </div>
    </AbsoluteFill>
  );
};

registerRoot(() => (
  <>
    <Composition id="Video" component={Video} width={1920} height={1080} fps={30} durationInFrames={300}
      defaultProps={{width: 1920, height: 1080, fps: 30, total: 300, scenes: [], words: [], music: null, captions: 'karaoke', fx: true} as Props}
      calculateMetadata={({props}) => ({durationInFrames: Math.max(1, props.total), width: props.width, height: props.height, fps: props.fps})} />
    <Composition id="Thumb" component={Thumb} width={1280} height={720} fps={30} durationInFrames={1} defaultProps={{img: '', text: ''}} />
  </>
));
