// Charts that fit any frame: bar, line, donut. The line draws itself with a moving value; bars grow one by one; the donut fills slice by slice.
import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig} from 'remotion';
import {Source, Th, ease, font} from './theme';

export type Chart = {type?: 'line' | 'bar' | 'donut'; title?: string; labels: string[]; values: number[]; prefix?: string; suffix?: string;
  source?: string; highlight?: number | string};

const compact = (v: number) => (Math.abs(v) < 1e5 ? v.toLocaleString('en-US', {maximumFractionDigits: 2})
  : new Intl.NumberFormat('en-US', {notation: 'compact', maximumFractionDigits: 2}).format(v));
const niceStep = (raw: number) => {
  const p = 10 ** Math.floor(Math.log10(raw || 1)), f = raw / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
};

export const ChartView = ({chart, frames, source}: {chart: Chart; frames: number; source?: string}) => {
  const f = useCurrentFrame(), th = React.useContext(Th), {width, height} = useVideoConfig();
  const u = Math.min(width, height) / 1080, tall = height > width;
  const {labels, values, prefix = '', suffix = '', type = 'bar'} = chart, n = values.length;
  const hi = typeof chart.highlight === 'string' ? labels.indexOf(chart.highlight) : chart.highlight ?? (type === 'donut' ? values.indexOf(Math.max(...values)) : n - 1);
  const left = (tall ? 150 : 240) * u, W = width - left - (tall ? 70 : 160) * u, H = tall ? height * 0.36 : height * 0.5, top = tall ? height * 0.24 : height * 0.3;
  const label = (v: number) => prefix + compact(v) + suffix;
  const txt = {...font(th.body), fill: th.text, opacity: 0.65, fontSize: 26 * u} as const;
  const title = chart.title && <div style={{position: 'absolute', left: 80 * u, right: 80 * u, top: (tall ? 170 : 90) * u, textAlign: tall ? 'center' : 'left', ...font(th.display),
    fontSize: (tall ? 64 : 70) * u, color: th.text, opacity: ease(f, 0, 14), textTransform: th.caps ? 'uppercase' : 'none'}}>{chart.title}</div>;
  if (type === 'donut') {
    const total = values.reduce((a, b) => a + b, 0) || 1, R = Math.min(W, H) * 0.38, cx = width / 2, cy = top + H / 2;
    let acc = 0;
    return (
      <AbsoluteFill style={{background: th.bg}}>
        {title}
        <svg width={width} height={height} style={{position: 'absolute', left: 0, top: 0}}>
          {values.map((v, i) => {
            const g = ease(f, 8 + i * 8, 30 + i * 8), a0 = (acc / total) * 2 * Math.PI, a1 = ((acc + v * g) / total) * 2 * Math.PI;
            acc += v;
            const p = (a: number, r: number) => `${cx + r * Math.sin(a)},${cy - r * Math.cos(a)}`;
            const big = a1 - a0 > Math.PI ? 1 : 0, mid = (a0 + a1) / 2;
            return <g key={i}>
              <path d={`M${p(a0, R)} A${R},${R} 0 ${big} 1 ${p(a1, R)}`} fill="none" stroke={i === hi ? th.accent : i % 2 ? th.hi : th.text}
                strokeOpacity={i === hi ? 1 : 0.55} strokeWidth={R * 0.42} />
              <text x={cx + R * 1.45 * Math.sin(mid)} y={cy - R * 1.45 * Math.cos(mid)} textAnchor="middle" opacity={g} style={{...font(th.body), fill: th.text, fontSize: 30 * u}}>
                {labels[i]} {Math.round((v / total) * 100)}%</text>
            </g>;
          })}
        </svg>
        <Source text={source ?? chart.source ?? ''} />
      </AbsoluteFill>
    );
  }
  const max = Math.max(...values), min = Math.min(...values), pad = (max - min) * 0.12 || Math.abs(max) * 0.1 || 1;
  const lo0 = type === 'bar' ? Math.min(0, min) : min >= 0 ? Math.max(0, min - pad) : min - pad;
  const step = niceStep((max + pad - lo0) / 4), lo = Math.floor(lo0 / step) * step, top_ = Math.ceil((max + pad) / step) * step;
  const ticks = Array.from({length: Math.round((top_ - lo) / step) + 1}, (_, g) => lo + g * step);
  const y = (v: number) => H - ((v - lo) / (top_ - lo || 1)) * H;
  const x = (i: number) => (type === 'bar' ? ((i + 0.5) / n) * W : (i / Math.max(n - 1, 1)) * W);
  const p = ease(f, 10, Math.min(frames * 0.6, 90)), every = Math.ceil(n / (tall ? 4 : 7));
  const at = p * (n - 1), k = Math.min(Math.floor(at), Math.max(n - 2, 0)), t = at - k;
  const head = n > 1 ? {x: x(k) + (x(k + 1) - x(k)) * t, v: values[k] + (values[k + 1] - values[k]) * t} : {x: x(0), v: values[0]};
  const line = values.map((v, i) => `${i ? 'L' : 'M'}${x(i)},${y(v)}`).join(' ');
  return (
    <AbsoluteFill style={{background: th.bg}}>
      {title}
      <svg width={W} height={H} style={{position: 'absolute', left, top, overflow: 'visible'}}>
        <defs><linearGradient id="g" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={th.accent} stopOpacity={0.35} /><stop offset="1" stopColor={th.accent} stopOpacity={0} /></linearGradient></defs>
        {ticks.map((v, g) => <g key={g}><line x1={0} x2={W} y1={y(v)} y2={y(v)} stroke={th.text} strokeOpacity={0.1} />
          <text x={-16 * u} y={y(v) + 8 * u} textAnchor="end" {...txt}>{label(v)}</text></g>)}
        {labels.map((l, i) => (i % every === 0 || i === n - 1) && <text key={i} x={x(i)} y={H + 44 * u} textAnchor="middle" {...txt}>{l}</text>)}
        {type === 'line' ? <>
          <path d={line + ` L${x(n - 1)},${H} L0,${H} Z`} fill="url(#g)" style={{clipPath: `inset(0 ${(1 - p) * 100}% 0 0)`}} />
          <path d={line} pathLength={1} strokeDasharray="1" strokeDashoffset={1 - p} fill="none" stroke={th.accent} strokeWidth={6 * u} strokeLinejoin="round" strokeLinecap="round" />
          <circle cx={head.x} cy={y(head.v)} r={12 * u} fill={th.accent} />
          <text x={head.x} y={y(head.v) - 28 * u} textAnchor="middle" style={{...font(th.body), fontSize: 40 * u, fill: th.text}}>{label(head.v)}</text>
        </> : values.map((v, i) => {
          const g = ease(f, 10 + i * 5, 40 + i * 5), bw = (W / n) * 0.62, tp = y(Math.max(v, 0) * g + Math.min(v, 0) * g), base = y(0);
          return <g key={i}>
            <rect x={x(i) - bw / 2} y={Math.min(tp, base)} width={bw} height={Math.abs(base - tp)} rx={6 * u} fill={th.accent} fillOpacity={i === hi ? 1 : 0.45} />
            <text x={x(i)} y={Math.min(tp, base) - 16 * u} textAnchor="middle" opacity={g} style={{...font(th.body), fontSize: 34 * u, fill: th.text}}>{label(v)}</text>
          </g>;
        })}
      </svg>
      <Source text={source ?? chart.source ?? ''} />
    </AbsoluteFill>
  );
};
