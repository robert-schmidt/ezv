// ezv for the desktop. The window is a face for the `ezv` command line: every action on a video is a tool call to
// `ezv mcp` (mcp.js), and setup is `ezv init` / `ezv setup`. The app keeps one setting of its own (the videos folder);
// the key and the defaults live in the CLI's config, so the terminal and the window always agree.
const { app, BrowserWindow, ipcMain, protocol, shell, dialog, clipboard, ShareMenu } = require('electron');
const path = require('node:path');
const fs = require('node:fs');
const os = require('node:os');
const { spawn, execFile } = require('node:child_process');
const { Readable } = require('node:stream');
const { Ezv } = require('./mcp.js');
const licence = require('./licence.js');
const ABOUT = require('./about.json');

if (process.env.EZV_APP_DATA) app.setPath('userData', process.env.EZV_APP_DATA);  // tests keep their own settings

const WIN = process.platform === 'win32';
const TOOLS = new Set(['ezv_doctor', 'ezv_limits', 'ezv_options', 'ezv_roll', 'ezv_list', 'ezv_status', 'ezv_plan', 'ezv_check', 'ezv_script', 'ezv_make', 'ezv_run', 'ezv_stop', 'ezv_revise', 'ezv_undo', 'ezv_post', 'ezv_answer', 'ezv_resume',
  'ezv_universes', 'ezv_universe', 'ezv_character', 'ezv_recast', 'ezv_pitch']);
const SLUG = /^[A-Za-z0-9][\w.-]*$/;  // a folder name in the videos folder, never a path
const TYPES = { '.mp4': 'video/mp4', '.jpg': 'image/jpeg', '.png': 'image/png', '.md': 'text/plain; charset=utf-8', '.txt': 'text/plain; charset=utf-8',
  '.srt': 'text/plain; charset=utf-8', '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.svg': 'image/svg+xml' };
const PAGE = new Set(['index.html', 'app.css', 'app.js', 'universe.js']);
const INSTALL = 'ezv-video @ https://github.com/robert-schmidt/ezv/archive/refs/heads/main.zip';  // no git needed

let win, ezv, cli, signin, lic, PATH = process.env.PATH || '';  // signin: the `ezv login` that is waiting for the browser
let update = { state: 'off' }, updater = null;  // off: a development copy, which does not update itself
const asked = [];  // tests only: every question the app put to the person, answered yes unless asked.refuse is set

protocol.registerSchemesAsPrivileged([
  { scheme: 'app', privileges: { standard: true, secure: true, supportFetchAPI: true } },
  { scheme: 'media', privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true, stream: true } },
]);

// ---- settings: the videos folder
const settingsFile = () => path.join(app.getPath('userData'), 'settings.json');
function settings() {
  let s = {};
  try { s = JSON.parse(fs.readFileSync(settingsFile(), 'utf8')); } catch { /* first run */ }
  return { workdir: path.join(app.getPath('videos'), 'ezv'), ...s };
}
function save(patch) {
  const tmp = settingsFile() + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify({ ...settings(), ...patch }, null, 2));
  fs.renameSync(tmp, settingsFile());
}
function workdir() {
  const w = settings().workdir;
  fs.mkdirSync(w, { recursive: true });
  return fs.realpathSync(w);
}
function inside(slug, ...rest) {  // → a path in a video's folder, or null: nothing outside the videos folder is ever served or opened
  const root = workdir();
  const p = path.resolve(root, String(slug), ...rest);
  return SLUG.test(String(slug)) && p.startsWith(root + path.sep) ? p : null;
}

// ---- the tools ezv needs are found the way a terminal finds them: an app started from the Dock gets a bare PATH
async function findPath() {
  if (process.env.EZV_APP_PATH) { PATH = process.env.EZV_APP_PATH; return; }  // tests: a machine with nothing installed
  const home = os.homedir();
  const extra = WIN
    ? [path.join(home, '.local', 'bin'), path.join(process.env.LOCALAPPDATA || '', 'Microsoft', 'WinGet', 'Links'), 'C:\\Program Files\\nodejs']
    : [path.join(home, '.local', 'bin'), '/opt/homebrew/bin', '/usr/local/bin'];
  let fromShell = '';
  if (!WIN) {
    fromShell = await new Promise((done) => execFile(process.env.SHELL || '/bin/zsh', ['-ilc', 'printf "__P__%s__P__" "$PATH"'],
      { timeout: 5000, encoding: 'utf8' }, (_e, out) => done((/__P__(.*)__P__/s.exec(out || '') || [])[1] || '')));
  }
  PATH = [...new Set([...fromShell.split(path.delimiter), ...(process.env.PATH || '').split(path.delimiter), ...extra].filter(Boolean))].join(path.delimiter);
}
function which(cmd) {
  for (const dir of PATH.split(path.delimiter)) {
    for (const ext of WIN ? ['.exe', '.cmd', '.bat'] : ['']) {
      const p = path.join(dir, cmd + ext);
      try { if (fs.statSync(p).isFile()) return p; } catch { /* not here */ }
    }
  }
  return null;
}
const env = () => ({ ...process.env, PATH, EZV_WORKDIR: workdir(), PYTHONUTF8: '1', PYTHONUNBUFFERED: '1' });

function connect() {
  ezv?.stop();
  ezv = null;
  cli = process.env.EZV_APP_CLI || which('ezv');
  if (!cli) return;
  const mine = ezv = new Ezv({ command: cli, env: env(), cwd: os.homedir(), onExit: () => { if (ezv === mine) ezv = null; } });
  ezv.ready.catch(() => {});  // a failed start shows up on the first call
}

// run a command to its end, its output going line by line to the window; `input` is written to stdin (the key travels there);
// `tap` is handed the process, then each line
function run(cmd, args, input, tap = () => {}) {
  return new Promise((done) => {
    const p = spawn(cmd, args, { env: env(), cwd: os.homedir(), windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] });
    tap(p);
    let tail = '', part = '';
    const say = (b) => {
      tail = (tail + b).slice(-2000);
      const lines = (part + b).split(/\r?\n/);
      part = lines.pop();
      for (const line of lines) if (line.trim()) { tap(p, line); win?.webContents.send('log', line); }
    };
    p.stdout.on('data', say);
    p.stderr.on('data', say);
    p.on('error', (e) => done({ ok: false, error: e.message }));
    p.on('exit', (code) => { say('\n'); done({ ok: code === 0, error: code === 0 ? null : tail.trim().split('\n').pop() || `exit ${code}` }); });
    p.stdin.end(input ? input + '\n' : '');
  });
}

// what the app can install for the user, as the exact command it runs (shown before the click)
function fixes() {
  const uv = which('uv'), brew = which('brew'), winget = which('winget');
  const pkg = (formula, id) => (WIN ? winget && [winget, 'install', '-e', '--id', id, '--accept-source-agreements', '--accept-package-agreements'] : brew && [brew, 'install', formula]);
  return {
    uv: !uv && (WIN ? ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', 'irm https://astral.sh/uv/install.ps1 | iex']
      : ['/bin/sh', '-c', 'curl -LsSf https://astral.sh/uv/install.sh | sh']),
    cli: uv && (cli ? [uv, 'tool', 'upgrade', 'ezv-video'] : [uv, 'tool', 'install', INSTALL]),
    ffmpeg: pkg('ffmpeg', 'Gyan.FFmpeg'),
    node: pkg('node', 'OpenJS.NodeJS.LTS'),
    'yt-dlp': pkg('yt-dlp', 'yt-dlp.yt-dlp'),
    renderer: cli && [cli, 'setup'],
  };
}

// ---- updates. A release build asks GitHub (the "publish" entry in package.json) whether there is a newer release, downloads it
// and says so. It is installed when the person presses "Restart to update" or next quits, never in the middle of something:
// videos being made are the CLI's own processes and carry on either way. macOS installs only what is signed by the same developer.
function updates() {
  if (!app.isPackaged || !fs.existsSync(path.join(process.resourcesPath, 'app-update.yml'))) return;
  const test = process.env.EZV_APP_SELFTEST === 'update';  // the built app updates itself and says how it went
  updater = require('electron-updater').autoUpdater;
  updater.logger = null;
  const say = (s) => {
    update = s;
    win?.webContents.send('update', s);
    if (!test) return;
    if (s.percent === undefined || s.percent % 25 === 0) console.log('update', JSON.stringify(s));
    if (s.state === 'ready') updater.quitAndInstall(true, true);
    if (s.state === 'latest' || s.state === 'failed') app.exit(s.state === 'latest' ? 0 : 1);
  };
  updater.on('checking-for-update', () => say({ state: 'checking' }));
  updater.on('update-not-available', () => say({ state: 'latest' }));
  updater.on('update-available', (i) => say({ state: 'downloading', version: i.version, percent: 0 }));
  updater.on('download-progress', (p) => { const percent = Math.floor(p.percent); if (percent !== update.percent) say({ ...update, percent }); });
  updater.on('update-downloaded', (i) => say({ state: 'ready', version: i.version }));
  updater.on('error', (e) => say({ state: 'failed', error: String(e?.message || e).split('\n')[0].slice(0, 200) }));
  updater.check = () => { if (!['checking', 'downloading', 'ready'].includes(update.state)) updater.checkForUpdates().catch(() => {}); };  // failures arrive as 'error'
  setTimeout(updater.check, test ? 0 : 8000);
  setInterval(updater.check, 4 * 3600000);
}

async function state() {
  const f = fixes();
  return { cli, update, version: ezv ? (await ezv.ready.catch(() => null))?.serverInfo?.version : null, app: app.getVersion(), workdir: workdir(), win: WIN,
    mac: process.platform === 'darwin', about: ABOUT, fixes: Object.fromEntries(Object.entries(f).map(([k, v]) => [k, v ? v.map((a) => path.basename(a) === a || a.includes(' ') ? a : path.basename(a)).join(' ') : null])) };
}

const USD = /^\d{1,6}(\.\d+)?$/, ONOFF = /^(on|off)$/;
const flags = (to, may) => Object.entries(to || {}).filter(([k, v]) => Object.hasOwn(may, k) && may[k].test(String(v))).flatMap(([k, v]) => [`--${k}`, String(v)]);

const handlers = {
  state,
  async tool(name, args = {}) {
    if (!TOOLS.has(name)) throw new Error(`not a tool of this app: ${name}`);
    for (const k of ['slug', 'universe']) if (args[k] !== undefined && !SLUG.test(String(args[k]))) throw new Error('not a video name');
    if (!ezv) connect();
    if (!ezv) throw new Error('The ezv command line is not installed yet. Open Settings to install it.');
    // the trial: a new video (its first paid step, after the page asked its price) takes one of the free videos.
    // Carrying on with a video that exists takes none.
    if ((name === 'ezv_script' || name === 'ezv_make') && !(args.slug && fs.existsSync(inside(args.slug) || ''))) {
      const t = await lic.use();
      if (!t.ok) throw new Error(`licence: ${t.message}`);
    }
    return ezv.call(name, args);
  },
  // the key goes from the field to `ezv init` over stdin and is stored by the CLI (0600); the app keeps no copy
  async setKey(key, who) {
    key = String(key || '').trim();
    if (!/^\S{16,}$/.test(key)) return { ok: false, error: 'That does not look like a key.' };
    return run(cli, ['init', who === 'fal' ? '--fal-key' : '--key', '-'], key);
  },
  // Who is paid and how much at most is the person's to say: commands of their own, never tools that an AI connected to ezv could call
  providers: (to) => run(cli, ['providers', ...flags(to, { openrouter: ONOFF, fal: ONOFF, fallback: ONOFF, first: /^(cheapest|openrouter|fal)$/ })]),
  limits: (to) => run(cli, ['limits', ...flags(to, { month: USD, universe: USD, video: USD })]),
  universeLimit: async (slug, usd) => (SLUG.test(String(slug)) && USD.test(String(usd)) ? run(cli, ['universe', 'edit', slug, `limit=${usd}`]) : { ok: false, error: 'The limit is an amount in $.' }),
  // Sign in with OpenRouter: `ezv login` opens OpenRouter's page in the browser, waits for the answer on this computer and stores
  // the key OpenRouter makes. The app never sees the key or a password. Tests get the address instead of an open browser.
  async login() {
    if (signin) return { ok: false, error: 'A sign-in is already waiting in your browser.' };
    const test = process.env.EZV_APP_DRIVE && !app.isPackaged;
    const r = await run(cli, ['login', ...(test ? ['--no-browser'] : [])], null, (p, line) => { signin = p; if (test && line?.startsWith('sign in at: ')) asked.login = line.slice(12); });
    signin = null;
    return r;
  },
  cancelLogin() { signin?.kill(); return true; },
  licence: () => lic.status(),
  code: (code) => lic.activate(code),
  defaults: ({ mode, format, type }) => run(cli, ['init', '--mode', String(mode), '--format', String(format), '--type', String(type)]),
  async chooseFolder() {
    const r = await dialog.showOpenDialog(win, { title: 'Where videos are kept', defaultPath: workdir(), properties: ['openDirectory', 'createDirectory'] });
    if (r.canceled) return null;
    save({ workdir: r.filePaths[0] });
    connect();
    return workdir();
  },
  async fix(name) {
    const cmd = fixes()[name];
    if (!cmd) return { ok: false, error: 'Nothing to run for that here.' };
    const r = await run(cmd[0], cmd.slice(1));
    await findPath();
    connect();
    return r;
  },
  async open(what, arg) {
    if (what === 'link') {
      const url = Object.hasOwn(ABOUT.links, arg) ? ABOUT.links[arg] : '';  // only the links the app ships with
      if (/^https:\/\//.test(url)) await shell.openExternal(url);
    } else if (what === 'fix') {  // the page named for the fix (a key's own page, where credit is added): these two sites and nothing else
      const url = URL.canParse(arg) && ['https://openrouter.ai', 'https://fal.ai'].includes(new URL(arg).origin) ? String(arg) : '';
      if (url && process.env.EZV_APP_DRIVE && !app.isPackaged) asked.opened = url; else if (url) await shell.openExternal(url);
    } else if (what === 'show') {
      const p = inside(arg, 'out', 'video.mp4');
      if (p && fs.existsSync(p)) shell.showItemInFolder(p); else if (inside(arg)) await shell.openPath(inside(arg));
    } else if (what === 'plan') {
      const p = inside(arg, 'plan.json');
      if (p && fs.existsSync(p)) await shell.openPath(p);
    } else if (what === 'share') {  // macOS: the system's share sheet for the finished video (AirDrop to a phone, Messages, Mail)
      const p = inside(arg, 'out', 'video.mp4');
      if (p && fs.existsSync(p) && ShareMenu) new ShareMenu({ filePaths: [p] }).popup({ window: win });
    } else if (what === 'videos') await shell.openPath(workdir());
  },
  // a title or a caption, to paste into an upload page (tests keep it off the real clipboard)
  copy(text) {
    if (process.env.EZV_APP_DRIVE && !app.isPackaged) asked.copied = String(text); else clipboard.writeText(String(text));
    return true;
  },
  update(what) {
    if (what === 'check') updater?.check();
    if (what === 'install' && update.state === 'ready') updater.quitAndInstall(true, true);  // quietly, and the app comes back
    return update;
  },
  // before money is spent or something is installed: what, how much, and a way to say no
  async confirm(message, detail, button) {
    if (process.env.EZV_APP_DRIVE && !app.isPackaged) { asked.push({ message: String(message), detail: String(detail), button: String(button) }); return !asked.refuse; }
    const r = await dialog.showMessageBox(win, { type: 'question', buttons: [String(button), 'Cancel'], defaultId: 0, cancelId: 1, message: String(message), detail: String(detail) });
    return r.response === 0;
  },
  async trash(slug, title, episodes) {  // episodes: how many a universe has; undefined for a video
    const dir = inside(slug);
    if (!dir || !fs.existsSync(dir)) return false;
    const r = await dialog.showMessageBox(win, { type: 'warning', buttons: ['Move to Trash', 'Cancel'], defaultId: 1, cancelId: 1,
      message: `Move “${title || slug}” to the Trash?`, detail: episodes === undefined ? 'The video, its script and everything made for it go to the Trash together.'
        : `Its rules and its cast go to the Trash. ${episodes ? 'Its episodes stay, as videos of their own.' : 'It has no episodes yet.'}` });
    if (r.response !== 0) return false;
    await ezv?.call('ezv_stop', { slug }).catch(() => {});
    await shell.trashItem(dir);
    return true;
  },
};

function file(p, req) {  // a file as a Response, byte ranges included: a video is not seekable without them
  let size;
  try { size = fs.statSync(p).size; } catch { return new Response('not found', { status: 404 }); }
  const head = { 'content-type': TYPES[path.extname(p).toLowerCase()] || 'application/octet-stream', 'accept-ranges': 'bytes', 'cache-control': 'no-store', 'access-control-allow-origin': 'app://ezv' };
  const m = /bytes=(\d*)-(\d*)/.exec(req.headers.get('range') || '');
  if (!m || (!m[1] && !m[2])) return new Response(size ? Readable.toWeb(fs.createReadStream(p)) : '', { headers: { ...head, 'content-length': String(size) } });
  const start = m[1] ? +m[1] : Math.max(0, size - +m[2]);
  const end = m[1] && m[2] ? Math.min(+m[2], size - 1) : size - 1;
  if (start > end) return new Response('', { status: 416, headers: { 'content-range': `bytes */${size}` } });
  return new Response(Readable.toWeb(fs.createReadStream(p, { start, end })),
    { status: 206, headers: { ...head, 'content-range': `bytes ${start}-${end}/${size}`, 'content-length': String(end - start + 1) } });
}

app.whenReady().then(async () => {
  protocol.handle('app', (req) => {
    const name = decodeURIComponent(new URL(req.url).pathname).slice(1);
    return PAGE.has(name) ? file(path.join(__dirname, name), req) : new Response('not found', { status: 404 });
  });
  protocol.handle('media', (req) => {  // media://v/<video>/<file in its folder>
    const [slug, ...rest] = decodeURIComponent(new URL(req.url).pathname).slice(1).split('/');
    const p = rest.length ? inside(slug, ...rest) : null;
    return p ? file(p, req) : new Response('not found', { status: 404 });
  });
  for (const [name, fn] of Object.entries(handlers)) ipcMain.handle(name, (_e, ...a) => fn(...a));
  // tests name their own stand-in server (test/licence_stand_in.mjs); a built app always asks chronic.ro
  const stand = process.env.EZV_APP_DRIVE && !app.isPackaged && process.env.EZV_APP_LICENCE ? JSON.parse(process.env.EZV_APP_LICENCE) : {};
  lic = licence({ file: path.join(app.getPath('userData'), 'licence.json'), version: app.getVersion(), ...stand });

  await findPath();
  connect();
  win = new BrowserWindow({
    width: 1240, height: 820, minWidth: 940, minHeight: 600, backgroundColor: '#0b0d12', show: !process.env.EZV_APP_HIDE,
    titleBarStyle: process.platform === 'darwin' ? 'hiddenInset' : 'default', autoHideMenuBar: true,
    webPreferences: { preload: path.join(__dirname, 'preload.js'), contextIsolation: true, sandbox: true, spellcheck: false },
  });
  win.webContents.on('will-navigate', (e) => e.preventDefault());
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.on('closed', () => { win = null; });
  await win.loadURL('app://ezv/index.html');

  updates();
  if (process.env.EZV_APP_SELFTEST && process.env.EZV_APP_SELFTEST !== 'update') {  // the built app checks itself: window up, CLI found and answering
    const s = await state();
    const list = s.cli ? await handlers.tool('ezv_list').catch((e) => `error: ${e.message}`) : null;
    const ui = await win.webContents.executeJavaScript('document.querySelector("#side .mark") ? document.title : ""');
    console.log(JSON.stringify({ ui, cli: s.cli, version: s.version, videos: Array.isArray(list) ? list.length : list }));
    console.log(ui && (!s.cli || Array.isArray(list)) ? 'app ok' : 'app FAILED');
    app.exit(ui ? 0 : 1);
  }
  if (process.env.EZV_APP_DRIVE && !app.isPackaged) require(process.env.EZV_APP_DRIVE)(win, app, asked);
});

app.on('window-all-closed', () => app.quit());
app.on('quit', () => { signin?.kill(); ezv?.stop(); });  // running videos carry on: they are the CLI's own processes, and the list finds them again
