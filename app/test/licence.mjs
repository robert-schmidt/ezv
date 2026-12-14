// The trial and the code (licence.js) against the stand-in server, in plain Node, free and offline: node test/licence.mjs
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const here = path.dirname(new URL(import.meta.url).pathname);
const licence = createRequire(import.meta.url)('../licence.js');
const stand = spawn(process.execPath, [path.join(here, 'licence_stand_in.mjs'), '2'], { stdio: ['pipe', 'pipe', 'inherit'] });
const heard = [];
let part = '';
stand.stdout.setEncoding('utf8');
stand.stdout.on('data', (b) => { const lines = (part + b).split('\n'); part = lines.pop(); for (const l of lines) heard.push(JSON.parse(l)); });
for (const t = Date.now(); !heard.length; await new Promise((r) => setTimeout(r, 50))) if (Date.now() - t > 10000) throw new Error('the stand-in did not start');
const { url, key, code, old } = heard[0];
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'ezv-licence-'));
const file = path.join(tmp, 'licence.json');
const make = (more = {}) => licence({ file, version: 'test', server: url, keys: [key], id: async () => 'TEST-MACHINE', ...more });
let failed = 0;
const ok = (cond, what) => { console.log(cond ? 'licence ✓' : 'licence FAILED:', what); if (!cond) failed++; };

try {
  const a = make();
  let s = await a.status();
  ok(s.state === 'trial' && s.left === 2 && s.total === 2 && s.message === 'Trial: 2 of 2 free videos left.', `a new computer has the whole trial: ${s.message}`);
  ok((await a.use()).ok && (await a.status()).left === 1, 'a new video takes one');
  s = await make().use();
  ok(s.ok && s.left === 0, 'the trial is counted by the server, not by the app: a fresh start has one left, and takes it');
  s = await a.use();
  ok(!s.ok && s.state === 'over' && /2 free videos of the trial are made/.test(s.message), `then a code is asked for: ${s.message}`);
  ok((await make({ id: async () => 'OTHER-MACHINE' }).status()).left === 2, 'another computer has its own trial');
  ok((await make({ id: async () => '00000000-0000-0000-0000-000000000000' }).use()).ok === false, 'a filler identifier counts as none: nothing is granted');

  const forged = make({ keys: ['00'.repeat(32)] }), n = heard.length;
  s = await forged.use();
  ok(!s.ok && s.state === 'offline' && heard.length === n + 1, 'an answer signed by another key counts as no answer');
  s = await make({ server: `${url}/down` }).use();
  ok(!s.ok && s.state === 'offline' && /needs the internet/.test(s.message), `no server, no video: ${s.message}`);

  ok((await a.activate('NOT-A-CODE')).message === 'That code is not known. Check it and try again.', 'a wrong code is refused');
  ok((await a.activate(old)).message === 'That code is no longer valid.', "a code past its end, by the server's signed time, is refused");
  ok(!fs.existsSync(file), 'and nothing is kept');
  ok((await a.activate(` ${code.toLowerCase().replace(/-/g, ' ')}\n`)).ok && (await a.use()).ok && (await a.status()).state === 'licensed', 'the code, typed loosely, unlocks this computer');
  const m = heard.length;
  s = await make().use();
  ok(s.ok && s.state === 'licensed' && heard.length === m, 'the next start is unlocked from the licence file, with no request');
  ok((await make({ id: async () => 'OTHER-MACHINE' }).status()).state === 'trial', 'the licence file does not unlock another computer');
  ok((await make({ keys: ['00'.repeat(32)] }).status()).state !== 'licensed', 'nor does a file the keys do not verify');
  try { make({ server: 'http://example.com' }); ok(false, 'plain http to another computer is refused'); } catch { ok(true, 'plain http to another computer is refused'); }

  const real = licence({ file, version: 'test', server: `${url}/down`, keys: [key] });
  ok(/needs the internet/.test((await real.status()).message), "this computer's own identifier can be read (else the message would say so)");
} finally {
  stand.kill();
  fs.rmSync(tmp, { recursive: true, force: true });
}
console.log(failed ? `licence: ${failed} FAILED` : 'licence ok');
process.exit(failed ? 1 : 0);
