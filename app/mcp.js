// The app's only backend: the `ezv mcp` server of the installed CLI, spoken to over stdio (JSON-RPC, one message per line).
// Everything the app does to a video is a tool call here, so the CLI can be updated without touching the app.
const { spawn } = require('node:child_process');
const readline = require('node:readline');

const LISTS = new Set(['ezv_list', 'ezv_find', 'ezv_universes']);

class Ezv {
  constructor({ command, args = ['mcp'], env, cwd, onExit }) {
    this.pending = new Map();
    this.id = 0;
    this.child = spawn(command, args, { env, cwd, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true });
    this.stderr = '';
    this.child.stderr.on('data', (b) => { this.stderr = (this.stderr + b).slice(-4000); });
    this.child.on('error', (e) => this.fail(e));
    this.child.on('exit', (code) => { this.fail(new Error(`ezv stopped (${code}). ${this.stderr.trim().split('\n').pop() || ''}`)); onExit?.(code); });
    readline.createInterface({ input: this.child.stdout }).on('line', (line) => {
      let m;
      try { m = JSON.parse(line); } catch { return; }  // anything that is not JSON-RPC is not for us
      const p = this.pending.get(m.id);
      if (!p) return;
      this.pending.delete(m.id);
      m.error ? p.reject(new Error(m.error.message)) : p.resolve(m.result);
    });
    this.ready = this.request('initialize', { protocolVersion: '2025-06-18', capabilities: {}, clientInfo: { name: 'ezv-app', version: '1' } })
      .then((r) => { this.send({ jsonrpc: '2.0', method: 'notifications/initialized' }); this.server = r.serverInfo; return r; });
  }

  fail(err) {
    this.dead = err;
    for (const p of this.pending.values()) p.reject(err);
    this.pending.clear();
  }

  send(msg) { this.child.stdin.write(JSON.stringify(msg) + '\n'); }

  request(method, params) {
    if (this.dead) return Promise.reject(this.dead);
    const id = ++this.id;
    return new Promise((resolve, reject) => { this.pending.set(id, { resolve, reject }); this.send({ jsonrpc: '2.0', id, method, params }); });
  }

  // → the tool's own return value. The server sends a dict as one JSON text block, a list as one block per item (none when empty)
  // and a string as structuredContent.result; a tool error becomes a rejected promise carrying the CLI's own words.
  async call(name, args = {}) {
    await this.ready;
    const r = await this.request('tools/call', { name, arguments: args });
    const blocks = (r.content || []).filter((c) => c.type === 'text').map((c) => { try { return JSON.parse(c.text); } catch { return c.text; } });
    if (r.isError) throw new Error(blocks.join('\n') || `${name} failed`);
    if (r.structuredContent && 'result' in r.structuredContent) return r.structuredContent.result;
    return LISTS.has(name) ? blocks : blocks[0];
  }

  stop() { this.child.kill(); }
}

module.exports = { Ezv };
