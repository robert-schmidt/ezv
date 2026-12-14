// A stand-in for the licence server (chronic.ro's /api/licence) for the app's tests: the same wire format as the real one
// (licence.js; after faceswapper's app/test/licence_stand_in.mjs), a key pair made fresh for each run, on 127.0.0.1 only.
//   node licence_stand_in.mjs <videos in the trial>
// It prints one line, {"url", "key", "code", "old"}, then one line per request it answered, and ends when its input closes.
// <url>/v1/... counts per computer; <url>/down/v1/... answers every request with HTTP 502. "code" unlocks for good, "old" is
// a code whose end date is past.
import crypto from 'node:crypto';
import http from 'node:http';

const TOTAL = Math.max(1, Math.floor(Number(process.argv[2]) || 2));
const { publicKey, privateKey } = crypto.generateKeyPairSync('ed25519');
const key = Buffer.from(publicKey.export({ format: 'jwk' }).x, 'base64url').toString('hex');
const ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';
const make = () => [...crypto.randomBytes(20)].map((b) => ALPHABET[b % 32]).join('').match(/.{5}/g).join('-');
const code = make(), old = make();
const normal = (c) => c.toUpperCase().replace(/[\s-]/g, '').replace(/O/g, '0').replace(/[IL]/g, '1');
const used = new Map();  // device -> videos granted

const sign = (fields) => {
  const payload = JSON.stringify(fields);
  return JSON.stringify({ payload, sig: crypto.sign(null, Buffer.from(payload), privateKey).toString('base64') });
};
const server = http.createServer((req, res) => {
  const route = /^(\/down)?\/v1\/(trial|activate)$/.exec(req.url);
  if (req.method !== 'POST' || !route) return res.writeHead(404).end('not found');
  let body = '';
  req.setEncoding('utf8');
  req.on('data', (part) => { body += part; if (body.length > 2048) req.destroy(); });
  req.on('end', () => {
    let q = null;
    try { q = JSON.parse(body); } catch { /* answered below */ }
    if (!q || q.v !== 1 || q.product !== 'ezv' || !/^[0-9a-f]{64}$/.test(q.device) || !/^[0-9a-f]{32}$/.test(q.nonce)) return res.writeHead(400).end('bad request');
    const [, down, what] = route;
    if (down) { console.log(JSON.stringify({ what, answer: 'failed' })); return res.writeHead(502).end('bad gateway'); }
    const at = Math.floor(Date.now() / 1000), base = { v: 1, product: q.product, device: q.device, nonce: q.nonce, at };
    let answer;
    if (what === 'trial' && Number.isInteger(q.want_s) && q.want_s >= 0) {
      const before = used.get(q.device) || 0, grant = Math.min(q.want_s, 10, TOTAL - before);
      used.set(q.device, before + grant);
      answer = { ...base, kind: 'trial', grant_s: grant, left_s: TOTAL - before - grant, total_s: TOTAL };
    } else if (what === 'activate' && typeof q.code === 'string' && q.code.length <= 64) {
      const c = normal(q.code);
      answer = c === normal(code) ? { ...base, kind: 'licence', licence: 1, until: null }
        : c === normal(old) ? { ...base, kind: 'licence', licence: 2, until: at - 60 } : { ...base, kind: 'refused', reason: 'unknown_code' };
    } else answer = { ...base, kind: 'refused', reason: 'bad_request' };
    console.log(JSON.stringify({ what, answer: answer.kind, want: q.want_s, grant: answer.grant_s, left: answer.left_s }));
    res.writeHead(200, { 'content-type': 'application/json', 'cache-control': 'no-store' }).end(sign(answer));
  });
});
server.listen(0, '127.0.0.1', () => console.log(JSON.stringify({ url: `http://127.0.0.1:${server.address().port}`, key, code, old })));
process.stdin.on('end', () => process.exit(0)).resume();
