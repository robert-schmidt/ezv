// Shared by index.tsx and charts.tsx: fonts, the theme context, easing, units, the source line.
import React from 'react';
import {Easing, interpolate, useVideoConfig} from 'remotion';
import * as Inter from '@remotion/google-fonts/Inter';
import * as Oswald from '@remotion/google-fonts/Oswald';
import * as Anton from '@remotion/google-fonts/Anton';
import * as BebasNeue from '@remotion/google-fonts/BebasNeue';
import * as PlayfairDisplay from '@remotion/google-fonts/PlayfairDisplay';
import * as Montserrat from '@remotion/google-fonts/Montserrat';
import * as ArchivoBlack from '@remotion/google-fonts/ArchivoBlack';
import * as DMSerifDisplay from '@remotion/google-fonts/DMSerifDisplay';
import * as SpecialElite from '@remotion/google-fonts/SpecialElite';
import * as JetBrainsMono from '@remotion/google-fonts/JetBrainsMono';
import * as Bangers from '@remotion/google-fonts/Bangers';
import * as PermanentMarker from '@remotion/google-fonts/PermanentMarker';
import * as Caveat from '@remotion/google-fonts/Caveat';
import * as Righteous from '@remotion/google-fonts/Righteous';
import * as Lora from '@remotion/google-fonts/Lora';
import * as Poppins from '@remotion/google-fonts/Poppins';

const MODS: Record<string, {loadFont: (s: string, o: object) => {fontFamily: string}}> = {Inter, Oswald, Anton, BebasNeue, PlayfairDisplay, Montserrat,
  ArchivoBlack, DMSerifDisplay, SpecialElite, JetBrainsMono, Bangers, PermanentMarker, Caveat, Righteous, Lora, Poppins} as never;
const HEAVY: Record<string, string> = {Inter: '800', Oswald: '700', PlayfairDisplay: '800', Montserrat: '800', JetBrainsMono: '600', Lora: '700', Poppins: '800'};
const FONT: Record<string, string> = Object.fromEntries(Object.entries(MODS).map(([k, m]) => [k,
  m.loadFont('normal', {weights: [HEAVY[k] ?? '400', ...(k === 'Inter' ? ['400', '600'] : [])], subsets: ['latin']}).fontFamily]));
export const font = (k?: string) => ({fontFamily: FONT[k ?? 'Inter'] ?? FONT.Inter, fontWeight: Number(HEAVY[k ?? 'Inter'] ?? 400)});
export const MONO = FONT.JetBrainsMono;

export type Theme = {bg: string; text: string; accent: string; hi: string; display: string; body: string; caps: boolean; size: number;
  enter: string; stroke: boolean; tilt: number};
export const DEFAULT: Theme = {bg: '#0B0C0E', text: '#F4EFE3', accent: '#D9B45A', hi: '#5CC8FF', display: 'Oswald', body: 'Inter', caps: true, size: 72,
  enter: 'fade', stroke: true, tilt: 0};
export const Th = React.createContext<Theme>(DEFAULT);
export const useU = () => { const {width, height} = useVideoConfig(); return {u: Math.min(width, height) / 1080, tall: height > width, W: width, H: height}; };
export const ease = (f: number, a: number, b: number) =>
  interpolate(f, [a, b], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic)});
export const Source = ({text}: {text: string}) => {
  const th = React.useContext(Th), {u, tall} = useU();
  return <div style={{position: 'absolute', left: 60 * u, right: 60 * u, bottom: (tall ? 300 : 40) * u, fontFamily: MONO, fontSize: 22 * u, color: th.text, opacity: 0.6,
    textAlign: tall ? 'center' : 'left'}}>SOURCE: {text}</div>;
};

