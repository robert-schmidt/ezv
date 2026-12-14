// The desktop app's trial and licence: 2 new videos free on each computer, then a code. The ezv command line stays free.
// The approach is faceswapper's modules/licence.py (same server, same wire format, same public key):
// - the trial is counted by the server per computer (a sha256 of the system's own identifier), so reinstalling the app or
//   deleting its folder does not give it back;
// - every answer is signed with Ed25519 by a key only the server holds; one that does not verify, for this product, this
//   computer and the question just asked (its nonce), counts as no answer: it never unlocks and never ends the trial;
// - a code's signed answer is kept as licence.json and checked at each start with no request; a code with an end date is
//   compared with the server's signed time at each start, never with this computer's clock.
// One generation is one new video started in the app; carrying on with a video that exists (making it, changing it,
// answering its questions) does not count. The server's fields say "_s" (seconds); for ezv the unit is videos.
// Someone who edits these files can remove the lock; that is accepted (the app is MIT). Nothing here reads anything the user
// could set from outside to unlock or reset it: the stand-in server for tests is passed in by main.js, in development only.
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const { execFile } = require('node:child_process');

const SERVER = 'https://chronic.ro/api/licence';
const PRODUCT = 'ezv';
const BUY = 'https://chronic.ro/apps?app=ezv';
const KEYS = ['49d97d806693090a466d01970fad15345c09a3754c5122853750d3de19ffc45f'];  // chronic.ro's, as faceswapper's KEYS
const TOTAL = 2;  // shown before the server has answered
const OS = { darwin: 'mac', win32: 'win' }[process.platform] || 'linux';
const SPKI = Buffer.from('302a300506032b6570032100', 'hex');  // DER head of a raw 32-byte Ed25519 public key
const FILLERS = ['00000000-0000-0000-0000-000000000000', 'FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF', '03000200-0400-0500-0006-000700080009'];

const videos = (n) => `${n} free video${n === 1 ? '' : 's'}`;
const SAY = {
  licensed: 'Unlocked on this computer.',
  checking: 'Checking the trial…',
  over: (total) => `The ${videos(total)} of the trial are made. Enter a code to keep making new videos in the app.`,
  offline: 'ezv could not reach its licence server. The trial needs the internet: check the connection and try again.',
  timed: 'This code has an end date and is checked with the licence server at each start. ezv could not reach it: check the connection and try again.',
  device: "ezv could not read this computer's identifier, so the trial cannot be counted here. Quit and open it again; if that does not help, report a problem on GitHub.",
  unlocked: 'Unlocked. Thank you.',
  unreached: 'The licence server could not be reached. Check the connection and try again.',
  refused: {
    unknown_code: 'That code is not known. Check it and try again.',
    code_off: 'That code is no longer valid.',
    too_many_computers: 'That code is already in use on as many computers as it allows.',
    too_many_tries: 'Too many tries. Wait an hour and try again.',
    too_many_new_computers: 'Too many computers started a trial from this network today. Try again tomorrow, or enter a code.',
    bad_request: 'The licence server did not understand this version of ezv. Update the app and try again.',
  },
};

const num = Number.isInteger;
const goodKey = (hex, message, sig) => {
  try { return /^[0-9a-f]{64}$/.test(hex) && crypto.verify(null, message, { key: Buffer.concat([SPKI, Buffer.from(hex, 'hex')]), format: 'der', type: 'spki' }, sig); } catch { return false; }
};

// The system's identifier, as faceswapper reads it (macOS: IOPlatformUUID; Windows: MachineGuid; Linux: machine-id).
function raw() {
  return new Promise((done) => {
    const out = (cmd, args, re) => execFile(cmd, args, { timeout: 5000, windowsHide: true, encoding: 'utf8' }, (_e, text) => done((re.exec(text || '') || [])[1] || ''));
    if (process.platform === 'darwin') out('/usr/sbin/ioreg', ['-rd1', '-c', 'IOPlatformExpertDevice'], /"IOPlatformUUID" = "([0-9A-Fa-f-]{36})"/);
    else if (process.platform === 'win32') out('reg', ['query', 'HKLM\\SOFTWARE\\Microsoft\\Cryptography', '/v', 'MachineGuid', '/reg:64'], /MachineGuid\s+REG_SZ\s+(\S+)/);
    else fs.readFile('/etc/machine-id', 'ascii', (_e, t) => done(/^[0-9a-f]{32}$/.test((t || '').trim()) ? t.trim() : ''));
  });
}

// file: where the licence is kept; server, keys, id: for tests only (main.js passes them in development)
module.exports = function licence({ file, version, server = SERVER, keys = KEYS, id = raw }) {
  if (!/^(https:\/\/|http:\/\/127\.0\.0\.1[:/])/.test(server)) throw new Error('only https, or http to this computer');
  let dev = null, licensed = null, left = null, total = TOTAL, failed = '';  // licensed null: the file is not read yet

  async function device() {
    if (!dev) {
      const r = String(await id().catch(() => '')).trim();
      dev = r && r.length <= 200 && !FILLERS.includes(r.toUpperCase()) ? crypto.createHash('sha256').update(`ezv/1|${r}`).digest('hex') : '';
    }
    return dev;
  }
  function verified(answer, d) {  // the payload of {payload, sig}, signature first, or throws
    if (typeof answer?.payload !== 'string' || typeof answer?.sig !== 'string') throw new Error('not an answer');
    const message = Buffer.from(answer.payload, 'utf8'), sig = Buffer.from(answer.sig, 'base64');
    if (sig.length !== 64 || !keys.some((k) => goodKey(k, message, sig))) throw new Error('bad signature');
    const p = JSON.parse(answer.payload);
    if (p?.v !== 1 || p.product !== PRODUCT || p.device !== d) throw new Error('not for this product or this computer');
    return p;
  }
  async function ask(route, fields, d) {
    const nonce = crypto.randomBytes(16).toString('hex');
    const r = await fetch(server + route, { method: 'POST', redirect: 'error', signal: AbortSignal.timeout(10000), headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ v: 1, product: PRODUCT, device: d, nonce, version, os: OS, ...fields }) });
    if (r.status !== 200) throw new Error(`status ${r.status}`);
    const text = await r.text();
    if (text.length > 8192) throw new Error('answer too long');
    const answer = JSON.parse(text), p = verified(answer, d);
    if (p.nonce !== nonce) throw new Error('an answer to another question');
    return [answer, p];
  }
  const isLicence = (p) => p.kind === 'licence' && num(p.licence) && (p.until === null || p.until === undefined || num(p.until));
  function held(d) {
    try {
      const st = fs.statSync(file);
      if (!st.isFile() || st.size > 8192) return null;
      const p = verified(JSON.parse(fs.readFileSync(file, 'utf8')), d);
      return isLicence(p) ? p : null;
    } catch { return null; }
  }
  // one trial question: want 0 says what is left, want 1 asks for one video. Sets left/total/failed; → granted 0 or 1, or null
  async function trial(want, d) {
    failed = SAY.offline;
    let p;
    try { p = (await ask('/v1/trial', { want_s: want }, d))[1]; } catch { return null; }
    if (p.kind === 'refused' && Object.hasOwn(SAY.refused, p.reason)) { failed = SAY.refused[p.reason]; return null; }
    if (p.kind !== 'trial' || ![p.grant_s, p.left_s, p.total_s].every(num) || p.grant_s < 0 || p.grant_s > want || p.left_s < 0) return null;
    [left, total, failed] = [p.left_s, p.total_s, ''];
    return p.grant_s;
  }
  // the licence file, once per run: a code without an end unlocks with no request; one with an end asks the server's time
  async function look(d) {
    if (licensed !== null) return;
    const h = held(d);
    if (!h) { licensed = false; return; }
    if (h.until === null || h.until === undefined) { licensed = true; return; }
    try {
      const [, p] = await ask('/v1/trial', { want_s: 0 }, d);
      licensed = num(p.at) && p.at < h.until;
      if (!licensed && p.kind === 'trial' && [p.left_s, p.total_s].every(num)) [left, total, failed] = [p.left_s, p.total_s, ''];
    } catch { failed = SAY.timed; }  // licensed stays null: asked again next time
  }
  function status() {
    const base = { left, total, buy: BUY };
    if (licensed) return { ...base, state: 'licensed', message: SAY.licensed };
    if (failed) return { ...base, state: 'offline', message: failed };
    if (left === null) return { ...base, state: 'checking', message: SAY.checking };
    if (left > 0) return { ...base, state: 'trial', message: `Trial: ${left} of ${videos(total)} left.` };
    return { ...base, state: 'over', message: SAY.over(total) };
  }

  return {
    // what the window shows; asks the server what is left once per run (or again after a failure)
    async status() {
      const d = await device();
      if (!d) return { left, total, buy: BUY, state: 'offline', message: SAY.device };
      await look(d);
      if (licensed === false && (left === null || failed)) await trial(0, d);
      return status();
    },
    // right before a new video's first paid step: → { ok, ...status }. Licensed: no request.
    async use() {
      const d = await device();
      if (!d) return { ok: false, left, total, buy: BUY, state: 'offline', message: SAY.device };
      await look(d);
      if (licensed) return { ok: true, ...status() };
      if (licensed === null) return { ok: false, ...status() };  // a dated code the server could not confirm
      const got = await trial(1, d);
      return { ok: got === 1, ...status() };
    },
    // a code from the person: → { ok, message }
    async activate(code) {
      code = typeof code === 'string' ? code.replace(/\s+/g, '') : '';
      if (!code || code.length > 64 || /[^\x21-\x7e]/.test(code)) return { ok: false, message: SAY.refused.unknown_code };
      const d = await device();
      if (!d) return { ok: false, message: SAY.device };
      let answer, p;
      try { [answer, p] = await ask('/v1/activate', { code }, d); } catch { return { ok: false, message: SAY.unreached }; }
      if (p.kind === 'refused') return { ok: false, message: SAY.refused[p.reason] || SAY.unreached };
      if (!isLicence(p)) return { ok: false, message: SAY.unreached };
      if (num(p.until) && !(num(p.at) && p.at < p.until)) return { ok: false, message: SAY.refused.code_off };
      try {  // whole or not at all; unlocked for this run either way
        fs.mkdirSync(path.dirname(file), { recursive: true });
        fs.writeFileSync(file + '.tmp', JSON.stringify({ payload: answer.payload, sig: answer.sig }));
        fs.renameSync(file + '.tmp', file);
      } catch { /* the next start asks for the code again */ }
      licensed = true;
      failed = '';
      return { ok: true, message: SAY.unlocked };
    },
  };
};
