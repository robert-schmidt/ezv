// The app, end to end, against the real CLI, without spending: node test/e2e.mjs <a finished video's folder>
// (default: the newest test video of this repo). Screenshots land in $EZV_APP_SHOTS or a temp folder.
import { spawn, spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const here = path.dirname(new URL(import.meta.url).pathname);
const video = path.resolve(process.argv[2] || path.join(here, '../../ezv-videos/test-2026-12-12-octopus'));
if (!fs.existsSync(path.join(video, 'out/video.mp4'))) { console.log(`skipped: no finished video at ${video}`); process.exit(0); }
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ezv-app-e2e-'));
const shots = process.env.EZV_APP_SHOTS || path.join(tmp, 'shots');
fs.mkdirSync(shots, { recursive: true });
fs.mkdirSync(path.join(tmp, 'data'));
fs.cpSync(video, path.join(tmp, 'videos', 'octopus'), { recursive: true, preserveTimestamps: true });  // a copy, as old as the original, which is never touched
fs.rmSync(path.join(tmp, 'videos', 'octopus', 'job.json'), { force: true });
const clip = fs.readdirSync(path.join(tmp, 'videos', 'octopus', 'clips')).find((f) => /^(t2v_)?[0-9a-f]+\.mp4$/.test(f));  // as if the look at this finished clip had found something
if (clip) fs.writeFileSync(path.join(tmp, 'videos', 'octopus', 'clips', clip.replace('.mp4', '.qa.json')), '["a ninth arm appears"]');
const wav = Buffer.alloc(44 + 16000);  // one second of silence, 8 kHz mono: a music track of the person's own
wav.write('RIFF', 0); wav.writeUInt32LE(36 + 16000, 4); wav.write('WAVEfmt ', 8); wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22);
wav.writeUInt32LE(8000, 24); wav.writeUInt32LE(16000, 28); wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34); wav.write('data', 36); wav.writeUInt32LE(16000, 40);
fs.writeFileSync(path.join(tmp, 'videos', 'octopus', 'song.wav'), wav);
fs.mkdirSync(path.join(tmp, 'videos', 'draft'));  // a second video with a script and nothing made yet: the state after "Write the script"
for (const f of ['plan.json', 'script.md']) fs.copyFileSync(path.join(video, f), path.join(tmp, 'videos', 'draft', f));
const asked = path.join(tmp, 'videos', 'asked'), was = JSON.parse(fs.readFileSync(path.join(video, 'plan.json')));  // a third: its first read asked questions
fs.mkdirSync(asked);
fs.writeFileSync(path.join(asked, 'plan.json'), JSON.stringify({ slug: 'asked', idea: 'Why octopuses have three hearts', type: was.type, settings: was.settings, dice: was.dice, title: '', scenes: [] }));
fs.writeFileSync(path.join(asked, 'status.json'), JSON.stringify({ stage: 'questions' }));
fs.writeFileSync(path.join(asked, 'ask.json'), JSON.stringify({ understood: 'A short explainer on why an octopus needs three hearts.', files: {}, kind: null, then: 'script', script_usd: 0.004,
  shape: { auto: false, format: was.settings.format, mode: was.settings.mode, overrides: null },
  questions: [{ ask: 'Who is it for?', options: [{ label: 'Curious adults' }, { label: 'Children' }], multi: false },
    { ask: 'Which of these should it show?', options: [{ label: 'The three hearts' }, { label: 'The blue blood' }, { label: 'Swimming' }], multi: true }] }));
fs.writeFileSync(path.join(tmp, 'data', 'settings.json'), JSON.stringify({ workdir: path.join(tmp, 'videos') }));
// the licence server is the test's own (licence_stand_in.mjs: 2 free videos, a key pair made for this run), never chronic.ro
const standIn = spawn(process.execPath, [path.join(here, 'licence_stand_in.mjs'), '2'], { stdio: ['pipe', 'pipe', 'inherit'] });
const stand = await new Promise((done) => { standIn.stdout.setEncoding('utf8'); standIn.stdout.once('data', (b) => done(JSON.parse(b.split('\n')[0]))); });
process.on('exit', () => standIn.kill());
const env = { ...process.env, EZV_APP_LICENCE: JSON.stringify({ server: stand.url, keys: [stand.key] }), EZV_APP_TEST_CODE: stand.code, EZV_APP_DATA: path.join(tmp, 'data'), EZV_HOME: path.join(tmp, 'home'), EZV_APP_DRIVE: path.join(here, 'drive.js'), EZV_APP_SHOTS: shots };
delete env.OPENROUTER_API_KEY;  // never a real key in this test
const r = spawnSync(createRequire(import.meta.url)('electron'), [path.join(here, '..')], { env, encoding: 'utf8', timeout: 900000 });
console.log((r.stdout || '').split('\n').filter((l) => l.startsWith('e2e')).join('\n'));
console.log(`screenshots: ${shots}`);
if (r.status !== 0) { console.log((r.stderr || '').split('\n').slice(-12).join('\n')); process.exit(1); }

// first run on a machine that has uv and nothing else; the CLI is installed into the temp folder, not into yours
const uv = (process.env.PATH || '').split(path.delimiter).map((d) => path.join(d, 'uv')).find((p) => fs.existsSync(p));
if (uv) {
  fs.mkdirSync(path.join(tmp, 'bin'));
  fs.symlinkSync(uv, path.join(tmp, 'bin', 'uv'));
  fs.mkdirSync(path.join(tmp, 'data2'));
  fs.writeFileSync(path.join(tmp, 'data2', 'settings.json'), JSON.stringify({ workdir: path.join(tmp, 'videos2') }));  // not your Movies folder
  const fresh = { ...env, EZV_APP_DATA: path.join(tmp, 'data2'), EZV_APP_SCENARIO: 'fresh', EZV_APP_PATH: [path.join(tmp, 'bin'), path.join(tmp, 'uvbin'), '/usr/bin', '/bin'].join(path.delimiter),
    UV_TOOL_DIR: path.join(tmp, 'uvtools'), UV_TOOL_BIN_DIR: path.join(tmp, 'uvbin') };
  const f = spawnSync(createRequire(import.meta.url)('electron'), [path.join(here, '..')], { env: fresh, encoding: 'utf8', timeout: 400000 });
  console.log((f.stdout || '').split('\n').filter((l) => l.startsWith('e2e')).join('\n'));
  if (f.status !== 0) { console.log((f.stderr || '').split('\n').slice(-12).join('\n')); process.exit(1); }
}
fs.rmSync(path.join(tmp, 'videos'), { recursive: true, force: true });
standIn.kill();
