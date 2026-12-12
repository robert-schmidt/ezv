// Step check for mcp.js: talks to the real `ezv mcp` of the installed CLI. Free: no paid call is made.
// run: node test/bridge.mjs   (EZV=path/to/ezv to pick the binary)
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import fs from 'node:fs';
const { Ezv } = createRequire(import.meta.url)('../mcp.js');

const work = fs.mkdtempSync(path.join(os.tmpdir(), 'ezv-app-'));
const ezv = new Ezv({ command: process.env.EZV || 'ezv', env: { ...process.env, EZV_WORKDIR: work, EZV_HOME: path.join(work, 'home') } });
const init = await ezv.ready;
console.log('server', init.serverInfo, 'protocol', init.protocolVersion);
const doctor = await ezv.call('ezv_doctor');
console.log('doctor', doctor);
const options = await ezv.call('ezv_options');
assert.ok(options.modes.low && options.formats.short && options.types.explainer, 'options carry modes, formats and types');
console.log('options', Object.keys(options), Object.keys(options.types).join(' '));
assert.deepEqual(await ezv.call('ezv_list'), []);
const made = await ezv.call('ezv_new', { slug: 'bridge-test', type: 'explainer', format: 'short', mode: 'low' });
assert.ok(made.plan.settings.max_cost > 0);
const list = await ezv.call('ezv_list');
assert.equal(list[0].slug, 'bridge-test');
console.log('list', list);
const status = await ezv.call('ezv_status', { slug: 'bridge-test' });
assert.equal(status.running, false);
console.log('status keys', Object.keys(status).join(' '));
await assert.rejects(ezv.call('ezv_status', { slug: 'nope' }), /no video 'nope'/);
ezv.stop();
fs.rmSync(work, { recursive: true, force: true });
console.log('bridge ok');
