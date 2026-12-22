// Universes in the real window, against the real CLI, without spending: node test/universe.mjs
// The paid models are stand-ins (stand_in/sitecustomize.py, loaded through PYTHONPATH). Screenshots land in $EZV_APP_SHOTS or a temp folder.
import { spawn, spawnSync } from 'node:child_process';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const here = path.dirname(new URL(import.meta.url).pathname);
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ezv-app-universe-'));
const shots = process.env.EZV_APP_SHOTS || path.join(tmp, 'shots');
for (const d of [shots, path.join(tmp, 'data'), path.join(tmp, 'videos')]) fs.mkdirSync(d, { recursive: true });
fs.writeFileSync(path.join(tmp, 'data', 'settings.json'), JSON.stringify({ workdir: path.join(tmp, 'videos') }));
fs.mkdirSync(path.join(tmp, 'cache'));  // its own: the stand-ins must not fill the real one with their prices. Only the installed editor is shared
const editor = path.join(process.env.EZV_CACHE || path.join(process.env.XDG_CACHE_HOME || path.join(os.homedir(), '.cache'), 'ezv'), 'remotion');
if (!fs.existsSync(editor)) { console.log('skipped: the renderer is not installed (ezv setup)'); process.exit(0); }
fs.symlinkSync(editor, path.join(tmp, 'cache', 'remotion'), 'junction');
const standIn = spawn(process.execPath, [path.join(here, 'licence_stand_in.mjs'), '9'], { stdio: ['pipe', 'pipe', 'inherit'] });
const stand = await new Promise((done) => { standIn.stdout.setEncoding('utf8'); standIn.stdout.once('data', (b) => done(JSON.parse(b.split('\n')[0]))); });
process.on('exit', () => standIn.kill());
const r = spawnSync(createRequire(import.meta.url)('electron'), [path.join(here, '..')], { encoding: 'utf8', timeout: 400000, env: { ...process.env,
  EZV_APP_LICENCE: JSON.stringify({ server: stand.url, keys: [stand.key] }), EZV_APP_DATA: path.join(tmp, 'data'), EZV_HOME: path.join(tmp, 'home'), EZV_CACHE: path.join(tmp, 'cache'),
  EZV_APP_DRIVE: path.join(here, 'drive_universe.js'), EZV_APP_SHOTS: shots, PYTHONPATH: path.join(here, 'stand_in'), OPENROUTER_API_KEY: 'not-a-key-only-a-stand-in' } });  // never a real key
console.log((r.stdout || '').split('\n').filter((l) => l.startsWith('e2e')).join('\n'));
console.log(`screenshots: ${shots}`);
if (r.status !== 0) { console.log((r.stderr || '').split('\n').slice(-12).join('\n')); process.exit(1); }
fs.rmSync(path.join(tmp, 'videos'), { recursive: true, force: true });
standIn.kill();
