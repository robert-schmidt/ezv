// The page: your videos on the left, one video's story on the right, newest step at the bottom like a conversation.
// It knows nothing about making videos. It asks the CLI (window.ezv.tool → `ezv mcp`) and shows what comes back.
const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const money = (n) => '$' + Number(n || 0).toFixed(2);
const about = (n) => (n === undefined || n === null ? 'a few cents' : n < 0.01 ? 'under $0.01' : `about ${money(n)}`);
const cap = (s) => String(s || '').replace(/^./, (c) => c.toUpperCase());
const short = (s) => { const t = String(s || '').trim().split('\n')[0]; return t.length > 90 ? `${t.slice(0, 88)}…` : t; };  // a long prompt, as a title
const media = (slug, rel, t = '') => `media://v/${encodeURIComponent(slug)}/${rel}${t ? '?t=' + encodeURIComponent(t) : ''}`;
const main = $('#main');

// the CLI's stages, grouped into the steps a person would name
const STEPS = [['Script', ['script']], ['Footage', ['check', 'sources', 'footage']], ['Voices', ['voice']], ['Pictures', ['images']],
  ['Clips', ['clips']], ['Music', ['music', 'sfx', 'thumbs']], ['Edit', ['render', 'cutdowns', 'preview']]];
const ASPECT = { '9:16': 'tall', '4:5': 'tall', '16:9': 'wide', '1:1': 'square' };
const IDEAS = ['Why octopuses have three hearts', 'A lighthouse keeper and her stubborn cat ride out a storm', 'Three mistakes people make brewing coffee at home'];
// what people make from a picture or a video of their own; a click adds it to what they typed (what the file shows stays)
const OWN = { music: [], picture: ['Bring it to life', 'Make them grow older, with music', 'Tell a short story with it'],
  video: ['Keep its own sound and add music', 'Add a title and music', 'Tell what happens in it, in a voice-over'] };
const NEEDS = [  // [doctor keys, name, what it is for, fix name]
  [['ffmpeg', 'ffprobe'], 'ffmpeg', 'cuts, mixes and encodes the video', 'ffmpeg'],
  [['node', 'npx'], 'Node.js', 'runs the editor that assembles the video', 'node'],
  [['renderer'], 'The editor', 'installed once, about 300 MB', 'renderer'],
  [['yt-dlp'], 'yt-dlp', 'optional: openly licensed footage from YouTube', 'yt-dlp'],
];

// the commonest failures in plain words; the CLI's own line is always shown under them
const HINTS = [
  [/No OpenRouter API key/, 'ezv is not connected to OpenRouter or fal yet. Do it under Settings.'],
  [/HTTP 401/, 'The key was not accepted. Connect again under Settings.'],
  [/HTTP 402|^credit: |balance \$/, 'There is not enough credit for this. Top up, then carry on.'],
  [/^limit: /, 'This would pass a spending limit you set. Raise it in Settings, or on the universe’s page if it is the universe’s own.'],
  [/^budget|max_cost/, 'This would cost more than this video may. Raise its limit or pick a lower quality.'],
];
const KINDS = { image: 'picture', video: 'moving picture', t2v: 'clip', talk: 'someone talking', footage: 'footage', card: 'card', title: 'title', stat: 'number', chart: 'chart' };
const PAID = { images: 'pictures', clips: 'clips', lipsync: 'talking clips', voice: 'voices', sfx: 'sound effects', thumbs: 'thumbnails' };
const plain = (err) => { const h = HINTS.find(([re]) => re.test(err || '')); return h ? `<p>${h[1]}</p>` : ''; };

const S = { app: null, options: null, doctor: null, videos: [], universes: [], view: 'new', slug: null, v: null, u: null, spend: null, timer: null, draft: {}, drafts: {}, pending: null, busy: null, log: [] };

function toast(msg, bad) {  // a popover, so that it is seen over an open window too
  const t = $('#toast');
  t.textContent = msg;
  t.className = bad ? 'bad' : '';
  t.hidePopover();
  t.showPopover();
  clearTimeout(toast.t);
  toast.t = setTimeout(() => t.hidePopover(), 7000);
}
const words = (e) => String(e?.message || e).replace(/^Error invoking remote method '[^']+': (Error: )?/, '');
async function tool(name, args) {
  try { return await ezv.tool(name, args); } catch (e) {
    const w = words(e);
    if (w.startsWith('licence: ')) lock(w.slice(9)); else toast(w, true);
    throw e;
  }
}

// ---- a question the person can refuse, over whatever is open: before money is spent, something is installed, stopped or taken away.
// Closing it any other way (Esc, a click beside it) is a no. tone: 'money', or 'bad' for what cannot be had back, where no is the ready answer.
function ask(message, detail, yes, { no = 'Cancel', tone = '', code } = {}) {
  const box = $('#sure');
  if (box.open) return Promise.resolve(false);
  box.className = tone;
  box.innerHTML = `<h2 id="sure-h">${esc(message)}</h2>${code ? `<pre class="detail">${esc(detail)}</pre>` : `<p class="detail">${esc(detail)}</p>`}
    <p class="row"><button class="primary${tone === 'bad' ? ' danger' : ''}" value="yes">${esc(yes)}</button><button class="quiet" value="no">${esc(no)}</button></p>`;
  box.returnValue = '';
  box.showModal();
  $(tone === 'bad' ? '[value=no]' : '[value=yes]', box).focus();
  return new Promise((done) => box.addEventListener('close', () => done(box.returnValue === 'yes'), { once: true }));
}
$('#sure').addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) $('#sure').close(b.value); });

// ---- what was typed and not saved is not thrown away without a question
const flat = (s) => String(s).replace(/[\r\n]+/g, '');  // a one-line field drops line breaks by itself: that is no change
const touched = (form) => !!form && [...form.elements].some((x) => (x.type === 'checkbox' || x.type === 'radio' ? x.checked !== x.defaultChecked
  : x.tagName === 'SELECT' ? x.selectedIndex !== Math.max(0, [...x.options].findIndex((o) => o.defaultSelected))
    : x.defaultValue !== undefined && flat(x.value) !== flat(x.defaultValue)));
const discard = () => ask('Discard what you have not saved?', 'What you typed or changed here has not been saved or sent, and is lost if you go on.', 'Discard it', { no: 'Keep editing', tone: 'bad' });
const leave = async (forms = '#edit, #universe, #answers, #revise, #limits') => ![...document.querySelectorAll(forms)].some(touched) || discard();
async function go(view, slug) { if (await leave()) show(view, slug); }  // where the person goes; show() is where the app goes
// an example, an idea or a dropped text over what is in the fields: asked about when it is the person's own
const replaces = async (texts, known = []) => texts.every((t) => !t.trim() || known.includes(t.trim()))
  || ask('Replace what you have typed?', 'What is there now is not kept.', 'Replace it', { no: 'Keep mine', tone: 'bad' });

// ---- the trial (licence.js in main.js counts it): 2 new videos free on each computer, then a code
function lock(message) {
  const box = $('#lock');
  box.innerHTML = `<h2 id="lock-h">Enter a code to keep making videos</h2>
    <p>${esc(message)}</p>
    <form id="code" class="row"><input name="code" placeholder="XXXXX-XXXXX-XXXXX-XXXXX" autocomplete="off" spellcheck="false" aria-label="Code" required><button class="primary">Unlock</button></form>
    <p class="still" id="codenote" hidden></p>
    <p class="from">A code unlocks the app on this computer for good. The ezv command line, and the videos you have already started, stay free.</p>
    <p class="row"><button data-link="buy">Get a code</button><button class="quiet" data-act="unlockLater">Not now</button></p>`;
  if (!box.open) box.showModal();
}
async function trialLine() {  // under the new video's buttons: how many free videos are left, while it is a trial
  const l = await ezv.licence().catch(() => null), el = $('#trial');
  if (el && l && l.state !== 'licensed') { el.hidden = false; el.textContent = l.message; }
}
// Who makes things and is paid for it: the person's own account at OpenRouter, at fal, or both. ezv 0.10.0 tells them apart; before
// it there was only OpenRouter, in words. left: $, or null when it is not known (fal shows it only to keys that may read it).
const NAME = { openrouter: 'OpenRouter', fal: 'fal' };
const CREDIT = { openrouter: 'credit', fal: 'falcredit' };  // where credit is added: a link of about.json
function accounts() {
  const d = S.doctor || {}, p = d.providers, said = d.openrouter || '';
  if (p) return Object.keys(NAME).map((id) => ({ id, name: NAME[id], ...p[id] }));
  return [{ id: 'openrouter', name: 'OpenRouter', on: true, key: d.key === 'set', left: +(/\$(-?[\d.]+) credit/.exec(said) || [])[1] || null, cap: null,
    error: d.key === 'set' && !said.startsWith('ok') ? said || 'no answer' : null, why: /401/.test(said) ? 'auth' : null }];
}
const using = () => accounts().filter((a) => a.on && a.key);
const purse = () => using().map((a) => a.name).join(' or ') || 'own';
// Whose money a price is. by: the one asked first, or { openrouter: $, fal: $ } when each makes a part; not known: whoever is on
function paidFrom(by) {
  const on = using(), part = typeof by === 'string' ? { [by]: 1 } : by || {}, of = on.filter((a) => part[a.id] >= 0.0005);
  const has = (a) => `${a.name} credit${a.left == null ? '' : ` (${money(a.left)} left)`}`;
  if (!on.length) return '';
  return of.length > 1 ? `${of.map((a, i) => `${i ? about(part[a.id]) : cap(about(part[a.id]))} from your ${has(a)}`).join(', ')}.`
    : `It is paid from your ${(of.length ? of : on).map(has).join(' or ')}.`;
}
// Nothing is paid for before its price is said, in a dialog that can be refused. Free things (usd 0) are not asked about.
async function pay(usd, verb, more = '', by) {
  if (usd === 0) return true;
  return ask(`${verb} for ${about(usd)}?`, `${paidFrom(by)} ${more}`.trim(), verb, { tone: 'money' });
}
// changing a written video, undo and posting arrived in ezv 0.3.0: an older command line is offered its update instead
const cli = (...want) => {  // is the command line at least this version?
  const have = String(S.app.version || '0').split('.').map(Number);
  for (let i = 0; i < want.length; i++) if ((have[i] || 0) !== want[i]) return (have[i] || 0) > want[i];
  return true;
};
const can = () => cli(0, 3);
const NEEDS_CLI = [0, 10, 0];  // the command line this version of the app was made for; an older one still works, with less

// ---- what is missing before a first video
function problems() {
  if (!S.app.cli) return ['The ezv command line is not installed.'];
  if (!S.doctor) return ['The ezv command line did not answer.'];
  const out = NEEDS.filter(([keys, , , fix]) => fix !== 'yt-dlp' && keys.some((k) => S.doctor[k] !== 'ok')).map(([, name]) => `${name} is missing.`);
  if (!using().length) out.push(accounts().some((a) => a.key) ? 'OpenRouter and fal are both off: one of them has to make things.' : S.doctor.providers ? 'ezv is not connected to OpenRouter or fal yet.' : 'ezv is not signed in to OpenRouter yet.');
  return out;
}

async function reload() {
  S.app = await ezv.state();
  document.body.classList.toggle('mac', S.app.mac);
  S.options = S.doctor = null;
  if (S.app.cli) {
    [S.options, S.doctor] = await Promise.all([ezv.tool('ezv_options').catch(() => null), ezv.tool('ezv_doctor').catch(() => null)]);
    S.spend = cli(0, 10) ? await ezv.tool('ezv_limits').catch(() => null) : null;
    await refreshList();
  }
  credit();
  update(S.app.update);
}

// the money is the person's own balance: say where it is wherever an amount is shown
function credit() {
  const on = using().filter((a) => a.left != null), b = $('#credit');
  b.hidden = !on.length;
  b.textContent = on.length === 1 ? `${money(on[0].left)} credit on ${on[0].name}` : on.map((a) => `${money(a.left)} ${a.name}`).join(', ');
  b.title = `What is left on ${on.map((a) => a.name).join(' and ')}. ezv pays the models from it. ${on.length === 1 ? `Opens ${on[0].name}, where you add credit.` : 'Opens Settings.'}`;
}

const balance = () => ezv.tool('ezv_doctor').then((d) => { S.doctor = d; credit(); }).catch(() => {});

// a newer version of the app: downloaded in the background, installed on restart
const UPDATE = {
  checking: () => 'Looking for a newer version.',
  latest: () => 'This is the newest version.',
  downloading: (u) => `Version ${u.version} is downloading: ${u.percent}%.`,
  ready: (u) => `Version ${u.version} is downloaded. It is installed when the app next starts.`,
  failed: (u) => `Could not look for a newer version just now. ${u.error || ''}`,
};
function update(u) {
  S.app.update = u;
  $('#update').hidden = u.state !== 'ready';
  $('#update').title = u.state === 'ready' ? `Version ${u.version} is downloaded. Videos being made carry on.` : '';
  const line = $('#updates');
  if (line) line.innerHTML = updateLine();
}
function updateLine() {
  const u = S.app.update;
  if (!UPDATE[u.state]) return '';
  return `<span>${esc(UPDATE[u.state](u))}</span>${u.state === 'ready' ? '<button class="primary" data-act="update">Restart to update</button>'
    : u.state === 'latest' || u.state === 'failed' ? '<button class="quiet small" data-act="checkUpdate">Look again</button>' : ''}`;
}

async function refreshList() {
  const was = new Set(S.videos.filter((v) => v.running).map((v) => v.slug));
  [S.videos, S.universes] = (await Promise.all([ezv.tool('ezv_list').catch(() => null), many() ? ezv.tool('ezv_universes').catch(() => null) : null])).map((x) => x || []);
  const paused = S.videos.find((v) => v.blocked && was.has(v.slug) && !(S.view === 'video' && S.slug === v.slug));
  if (paused) toast(`“${short(paused.title || paused.slug)}” is paused: ${paused.blocked}. Open it to see what to do and carry on.`);
  if (S.pending && S.videos.some((v) => v.slug === S.pending.slug)) S.pending = null;
  renderSide();
  clearTimeout(refreshList.t);
  if (S.videos.some((v) => v.running)) refreshList.t = setTimeout(refreshList, 8000);
}

function renderSide() {
  const rows = [...(S.pending ? [{ slug: S.pending.slug, title: short(S.pending.idea), running: true, universe: S.pending.universe, episode: S.pending.episode }] : []), ...S.videos];
  const row = (v) => {
    const state = v.running ? ['Working', 'run'] : v.blocked ? ['Paused', 'wait'] : v.error ? ['Stopped', 'bad'] : v.stage === 'done' ? [money(v.spent_usd), ''] : v.stage === 'questions' ? ['Waiting for your answers', 'wait'] : ['Script ready', ''];
    return `<button class="vid${S.view === 'video' && S.slug === v.slug ? ' on' : ''}" data-slug="${esc(v.slug)}" title="${esc(v.title || v.slug)}">
      ${v.thumb ? `<img src="${esc(media(v.slug, v.thumb))}" alt="" loading="lazy">` : '<i></i>'}
      <span class="t">${esc(v.title || v.slug)}</span><span class="s ${state[1]}">${v.episode ? `${v.episode}. ` : ''}${state[0]}</span></button>`;
  };
  const known = new Set(S.universes.map((u) => u.slug)), alone = rows.filter((v) => !known.has(v.universe));  // an episode outlives its universe, as a video
  $('#videos').innerHTML = S.universes.map((u) => sideUniverse(u, rows.filter((v) => v.universe === u.slug), row)).join('')
    + (S.universes.length && alone.length ? '<h2>Other videos</h2>' : '') + alone.map(row).join('') || '<p class="empty">The videos you make are kept here.</p>';
  $('#newuniverse').hidden = !many();
  document.querySelectorAll('#side [data-view]').forEach((b) => b.classList.toggle('on', b.dataset.view === S.view));
}

function show(view, slug) {
  clearTimeout(S.timer);
  document.querySelectorAll('dialog[open]').forEach((d) => d.close());
  $('#toast').hidePopover();  // a note about the screen being left
  S.view = view;
  S.slug = slug || null;
  S.v = S.u = null;
  unfold(view === 'universe' ? slug : view === 'video' && [S.pending, ...S.videos].find((v) => v?.slug === slug)?.universe);
  renderSide();
  ({ new: renderNew, video: openVideo, settings: renderSettings, about: renderAbout, universe: openUniverse, newuniverse: renderNewUniverse })[view]();
  main.scrollTop = 0;
}

// ---- a new video. What is typed is kept for each place it is typed in: a new video, or a universe's next episode
const draft = (of = '') => (S.draft = S.drafts[of] ||= {});
const fresh = (of = '', d = {}) => (S.draft = S.drafts[of] = d);
function renderNew() {
  draft();
  main.innerHTML = `<div class="start"><h1>What should the video be about?</h1>${notReady()}${ideaForm()}</div>`;
  readyForm();
}
function notReady() {
  const miss = problems();
  return miss.length ? `<div class="notice"><p>Before the first video: ${miss.map(esc).join(' ')}</p><button data-view="settings">Finish setup</button></div>` : '';
}
function readyForm() {
  S.draft.files ||= [];
  renderFiles();
  if (S.options) shape();
  trialLine();
}
// u: the universe this is the next episode of; its kind, shape and quality are chosen until the person picks others
function ideaForm(u) {
  const o = S.options, d = S.draft, miss = problems(), kinds = u && o ? Object.fromEntries(Object.entries(o.types).filter(([k]) => k !== 'auto')) : o?.types;
  const pick = (name, items, label) => `<label>${label}<select name="${name}">${Object.keys(items).map((k) =>
    `<option value="${esc(k)}"${k === (d[name] || (u || o.defaults)[name]) ? ' selected' : ''}>${esc(cap(k))}</option>`).join('')}</select></label>`;
  return `<form id="idea">
      ${u ? '<p class="who" id="who"></p>' : ''}
      <div class="box">
      <textarea name="idea" rows="3" placeholder="" aria-label="${u ? 'What happens in this episode' : 'What the video is about'}" required ${miss.length ? 'disabled' : u ? '' : 'autofocus'}>${esc(d.idea || '')}</textarea>
      <ul class="files" id="files"></ul>
      <div class="adds"><button type="button" class="small" data-act="pick" ${miss.length ? 'disabled' : ''}>Add your videos, pictures or music</button>
        <p class="hint" id="reads">${READS}</p></div>
      <input type="file" id="pick" multiple accept="video/*,image/jpeg,image/png,image/webp,audio/*,.txt,.md" hidden>
      </div>
      ${o ? `<div class="opts"><div class="shape">
        ${pick('type', kinds, 'Kind')}${pick('format', o.formats, 'Shape')}${pick('mode', o.modes, 'Quality')}
        <label>Length, seconds<input name="length" type="number" min="8" max="1200" step="1" value="${esc(d.length || '')}"></label>
        <label>Spend at most, $<input name="max_cost" type="number" min="0.05" step="0.05" value="${esc(d.max_cost || '')}"></label>
      </div>
      <p class="about" id="about"></p>
      ${cli(0, 5) ? `<label class="tick ask"><input type="checkbox" name="ask"${localStorage.getItem('ask') === '1' ? ' checked' : ''}> <span>Ask me questions first: ezv reads your words and files, and asks about what is unclear before it writes</span></label>` : ''}</div>` : ''}
      <div class="go">
        <button class="primary" name="go" value="script" title="Ctrl/⌘ Enter" ${miss.length ? 'disabled' : ''}>Write the script</button>
        <button name="go" value="make" ${miss.length ? 'disabled' : ''}>Make the whole video</button>
        ${u ? `<button name="go" value="surprise" formnovalidate ${miss.length ? 'disabled' : ''} title="ezv invents the episode, with the characters you picked">Surprise me</button>` : ''}
      </div>
      <p class="hint"><span id="scriptcost">The script costs a few cents.</span> You read it, and see the price of the video, before anything else is spent.
        Making the whole video goes straight through, up to the spending limit.
        The models are paid from your ${purse() === 'own' ? 'own' : `own ${purse()}`} credit.</p>
      <p class="hint" id="trial" hidden></p>
    </form>
    ${u ? '' : '<p class="ideas" id="ideas"></p>'}`;
}

// ---- the person's own videos and pictures, dropped on the new video or picked: each becomes a scene (the CLI's --use)
const KIND = (f) => (/^video\//.test(f.type) || /\.(mp4|mov|m4v|webm|mkv|avi)$/i.test(f.name) ? 'video'
  : /^image\/(jpeg|png|webp)$/.test(f.type) || /\.(jpe?g|png|webp)$/i.test(f.name) ? 'picture'
  : /^audio\//.test(f.type) || /\.(mp3|m4a|wav|aac|ogg|flac)$/i.test(f.name) ? 'music'
  : f.type.startsWith('text/') || /\.(txt|md|markdown|fountain)$/i.test(f.name) ? 'text' : null);
const lean = (w, h) => (h > w * 1.1 ? 'tall' : w > h * 1.1 ? 'wide' : 'square');
const measure = (it) => new Promise((done) => {  // its size and length, read by the window itself for the label
  const el = document.createElement({ video: 'video', music: 'audio' }[it.kind] || 'img');
  el.onloadedmetadata = () => done({ w: el.videoWidth, h: el.videoHeight, secs: el.duration });
  el.onload = () => done({ w: el.naturalWidth, h: el.naturalHeight });
  el.onerror = () => done({});
  setTimeout(() => done({}), 4000);
  el.src = it.url;
});
async function take(list, paths) {
  const refused = [];
  for (const [i, f] of [...list].entries()) {
    const kind = KIND(f), box = $('#idea textarea');
    if (kind === 'text' && f.size <= 200000 && box) {  // a text file is the brief or the script itself
      if (!(await replaces([box.value], IDEAS))) continue;
      box.value = (await f.text()).trim();
      box.dispatchEvent(new Event('input', { bubbles: true }));
    } else if (!kind || kind === 'text') refused.push(f.name);
    else if (kind === 'music' && !cli(0, 6)) return toast(`Your own music needs a newer ezv command line than ${S.app.version || 'this one'}. Update it in Settings.`);
    else if (kind === 'music' && S.draft.files.some((x) => x.kind === 'music')) toast('One music track plays under the whole video: the first one stays.');
    else if (!cli(0, 4)) return toast(`Building on your own videos and pictures needs a newer ezv command line than ${S.app.version || 'this one'}. Update it in Settings.`);
    else {
      const path = paths ? paths[i] : ezv.pathOf(f);
      if (!path || S.draft.files.some((x) => x.path === path)) continue;
      const it = { name: f.name, path, kind, url: URL.createObjectURL(f) };
      S.draft.files.push(Object.assign(it, await measure(it)));
    }
  }
  if (refused.length) toast(`${refused.join(', ')}: not something ezv can build on. It takes videos (mp4, mov, webm), pictures (jpg, png, webp), a music track (mp3, m4a, wav) and text files.`);
  renderFiles();
  suit();
}
function renderFiles() {
  const box = $('#files');
  if (!box) return;
  box.innerHTML = S.draft.files.map((x, i) => `<li>${x.kind === 'video' ? `<video src="${esc(x.url)}#t=0.1" preload="metadata" muted></video>`
    : x.kind === 'music' ? '<i class="note" aria-hidden="true">♪</i>' : `<img src="${esc(x.url)}" alt="">`}
    <span class="t" title="${esc(x.name)}">${esc(x.name)}</span>
    <span class="s">${[cap(x.kind), x.secs ? `${Math.round(x.secs)} s` : '', x.w ? lean(x.w, x.h) : ''].filter(Boolean).join(', ')}</span>
    <button type="button" class="quiet x" data-drop="${i}" aria-label="Remove ${esc(x.name)}" title="Remove">×</button></li>`).join('');
  const ta = $('#idea textarea'), n = S.draft.files.filter((x) => x.kind !== 'music').length, kinds = [...new Set(S.draft.files.map((x) => x.kind))];
  ta.placeholder = !n ? (S.u ? 'What happens in this episode? One line is enough.' : 'One line is enough, but you can use complex prompts too.')
    : n === 1 ? 'Say what it shows and what to do with it: bring it to life, make us older, add music.'
      : 'Say what each one shows and what to do with them: bring them to life, make us older, add music.';
  if ($('#ideas')) $('#ideas').innerHTML = S.draft.files.length ? kinds.flatMap((k) => OWN[k]).map((i) => `<button class="quiet" data-add="${esc(i)}">${esc(i)}</button>`).join('')
    : IDEAS.map((i) => `<button class="quiet" data-idea="${esc(i)}">${esc(i)}</button>`).join('');
}
// the shape follows the material, until the person picks a shape themselves: a wide video in a tall frame loses its sides
function suit() {
  const f = $('#idea'), m = S.draft.files.find((x) => x.kind === 'video' && x.w) || S.draft.files.find((x) => x.w);
  S.draft.suited = '';
  if (m && f?.format && !S.draft.shaped) {
    const of = (k) => { const a = /^(\d+):(\d+)/.exec(S.options.formats[k] || ''); return a ? lean(+a[1], +a[2]) : ''; };
    const want = lean(m.w, m.h), first = { wide: 'landscape', square: 'square', tall: 'short' }[want];
    const to = of(f.format.value) === want ? null : of(first) === want ? first : Object.keys(S.options.formats).find((k) => of(k) === want);
    if (to) {
      f.format.value = to;
      S.draft.suited = ` The shape is now ${cap(to)}, to match your ${m.kind}, which is ${want}; another shape crops it.`;
    }
  }
  shape();
}

// the chosen kind, shape and quality in the CLI's own words, what "auto" will come to, and how the CLI reads the text typed so far
const READS = 'Drop your own videos, pictures or a text file here, or paste a whole brief or script.';
async function shape() {
  const f = $('#idea'), o = S.options, n = shape.n = (shape.n || 0) + 1;
  if (!f?.mode) return;
  for (const k of ['idea', 'type', 'format', 'mode', 'length', 'max_cost']) S.draft[k] = f[k].value;
  const auto = f.type.value === 'auto', was = $('#about span')?.textContent || '';  // the last pick stays up until the new one is in
  $('#about').innerHTML = [auto && was.startsWith('Auto:') ? was : o.types[f.type.value], o.formats[f.format.value], o.modes[f.mode.value]].map((t) => `<span>${esc(cap(t))}</span>`).join('');
  const idea = f.idea.value.trim(), count = idea ? idea.split(/\s+/).length : 0;
  const r = await ezv.tool('ezv_roll', { type: f.type.value, format: f.format.value, mode: f.mode.value, ...(cli(0, 3, 1) ? { idea } : {}), ...(S.u ? { settings: S.u.settings } : {}),
    ...(cli(0, 5) ? { files: S.draft.files.map((x) => x.path) } : {}) }).catch(() => null);
  if (r && $('#idea') === f && n === shape.n) {
    const n = S.draft.files.filter((x) => x.kind !== 'music').length, it = n === 1 ? 'it' : 'them', ask = f.ask?.checked;
    if (auto) $('#about span').textContent = r.kind ? `Auto: ${cap(r.kind)}, ${r.why}. ${o.types[r.kind] ? `${cap(o.types[r.kind])}.` : ''}` : 'Auto: ezv reads your words and picks the kind when it writes the script.';
    $('#reads').textContent = [n ? `${ask ? `ezv looks at ${it} before it writes, and asks what to do with ${it}.` : `Say what ${n === 1 ? 'it shows' : 'each one shows'} and what to do with ${it}, or tick Ask me questions first and ezv looks at ${it} itself.`} ${n === 1 ? 'Shown as it is, it is' : 'Shown as they are, they are'} free; brought to life or changed, paid like any clip or picture.${S.draft.suited || ''}` : '',
      S.draft.files.some((x) => x.kind === 'music') ? 'Your music plays under the whole video, in place of music ezv would compose.' : '',
      r.directed ? `${count} words. This reads as a script or a detailed brief: ezv keeps what it gives as written (lines, scenes, order, directions) and writes only what it leaves open.`
        : count >= 80 ? `${count} words. A long prompt is read whole, and the directions in it are followed.` : n ? '' : READS].filter(Boolean).join(' ');
    f.length.placeholder = r.directed ? 'as written' : `${r.settings.length}`;
    f.max_cost.placeholder = Number(r.settings.max_cost).toFixed(2);
    S.draft.script_usd = r.script_usd;
    S.draft.read_usd = r.read_usd;
    S.draft.by = r.script_by;
    $('#scriptcost').textContent = f.ask?.checked ? `Reading it first costs ${about(r.read_usd)}; the script, written after you answer, ${about(r.script_usd)}.` : `The script costs ${about(r.script_usd)}.`;
  }
}

async function start(kind) {
  const f = $('#idea'), u = S.u, surprise = u && kind === 'surprise', idea = surprise ? '' : f.idea.value.trim();
  if ((!idea && !surprise) || S.busy || !(await leave('#universe'))) return;
  const settings = {};
  if (f.length.value) settings.length = +f.length.value;
  if (f.max_cost.value) settings.max_cost = +f.max_cost.value;
  const base = idea.toLowerCase().normalize('NFKD').replace(/[^a-z0-9\s-]/g, '').trim().replace(/\s+/g, '-').slice(0, 48).replace(/-+$/, '') || 'video';
  const next = u && Math.max(0, ...S.videos.filter((v) => v.universe === u.slug).map((v) => v.episode || 0)) + 1, start_ = surprise ? `${u.slug}-episode-${next}` : base;
  let slug = start_;
  for (let n = 2; [...S.videos, ...S.universes].some((v) => v.slug === slug); n++) slug = `${start_}-${n}`;  // the same idea twice is two videos
  const limit = money(f.max_cost.value || f.max_cost.placeholder), asks = !!f.ask?.checked && !surprise;
  if (asks ? !(await pay(S.draft.read_usd, 'Read it first', 'ezv reads your words and files and asks about what is unclear. Nothing else is spent before you answer, and the next step says its price.', S.draft.by))
    : kind === 'make' ? !(await ask(`Make the whole video for up to ${limit}?`, `This goes straight through and can spend up to ${limit} of your ${purse()} credit without asking again. To see the script and the price first, write the script instead.`, 'Make it', { tone: 'money' }))
    : !(await pay(S.draft.script_usd, surprise ? 'Write a surprise' : 'Write the script', 'You read it, and see the price of the video, before anything else is spent.', S.draft.by))) return;
  S.busy = true;
  try {
    const files = S.draft.files.map((x) => x.path);
    await tool(kind === 'make' ? 'ezv_make' : 'ezv_script', { idea, slug, type: f.type.value, format: f.format.value, mode: f.mode.value, settings, wait_seconds: 0, ...(files.length ? { files } : {}), ...(asks ? { ask: true } : {}),
      ...(u ? { universe: u.slug, ...(S.draft.cast?.length ? { cast: S.draft.cast } : {}) } : {}) });
    S.pending = { slug, idea: idea || 'A surprise', ...(u ? { universe: u.slug, episode: next } : {}) };
    S.draft.files.forEach((x) => URL.revokeObjectURL(x.url));
    fresh(u?.slug);
    show('video', slug);
  } finally { S.busy = false; }
}

// ---- one video
async function openVideo() {
  main.innerHTML = '<div class="thread"><p class="live">Opening</p></div>';
  await refreshVideo(true);
}

async function refreshVideo(full) {
  const slug = S.slug;
  const st = await ezv.tool('ezv_status', { slug }).catch((e) => ({ gone: words(e) }));
  if (S.slug !== slug || S.view !== 'video') return;
  if (st.gone) { main.innerHTML = `<div class="thread"><section class="block bad"><h2>This video cannot be opened</h2><p>${esc(st.gone)}</p></section></div>`; return; }
  const v = S.v ||= {};  // one object per open video: two refreshes under way at once must not each hold their own copy
  v.st = st;
  const outs = st.outputs.map((p) => p.split(/[\\/]/).pop());
  v.video = outs.includes('video.mp4');
  v.stills = outs.includes('stills.jpg');
  const key = JSON.stringify([st.running, !!st.plan, !!st.script, st.error, v.video, v.stills, st.stage === 'done']);
  if (full === true || key !== v.key) {
    const was = v.key;
    v.key = key;
    v.stamp = Date.now();
    v.plan = st.plan ? await ezv.tool('ezv_plan', { slug }).catch(() => null) : null;
    v.has = !!v.plan?.scenes?.length;  // the writer leaves settings and the idea in plan.json first; it is a plan once it has scenes
    const text = (rel) => fetch(media(slug, rel, v.stamp)).then((r) => (r.ok ? r.text() : '')).catch(() => '');
    [v.script, v.desc, v.post] = await Promise.all([st.script ? text('script.md') : '', v.video ? text('out/description.txt') : '',
      v.video && can() ? ezv.tool('ezv_post', { slug }).catch(() => null) : null]);
    if (S.slug !== slug) return;
    v.check = null;
    v.atVideo = v.video && !st.running && !st.error && (!was || JSON.parse(was)[0]);  // opened, or just made: the video is what they came for
    renderVideo();
    if (st.blocked && !st.running && S.fixShown !== `${slug}|${st.started}`) fixit();
    else if (!st.running && S.again === slug) S.again = null;  // it carried on without stopping again
    if (v.has && !st.running) estimate();
    if (was) { refreshList(); if (!st.running) { balance(); setTimeout(balance, 45000); } }  // a provider books a job's cost some seconds late
  } else renderProgress();
  clearTimeout(S.timer);
  if (st.running) S.timer = setTimeout(refreshVideo, 2500);
}

function renderVideo() {
  const { st, plan, has, script, desc, video, stills, stamp, post } = S.v, set = plan?.settings || {};
  const idea = plan?.idea || (S.pending?.slug === st.slug ? S.pending.idea : '');
  main.innerHTML = `<div class="thread">
    <header class="head">
      ${plan?.universe ? crumb(plan.universe, st.slug) : ''}
      <h1>${esc(plan?.title || short(idea) || st.slug)}</h1>
      <p class="tags">${[plan?.type, set.format, set.aspect, set.mode && `${set.mode} quality`].filter(Boolean).map((t) => `<span>${esc(cap(t))}</span>`).join('')}
        <span class="spent" id="spent" title="Paid from your ${esc(purse())} credit"></span></p>
    </header>
    ${idea ? `<p class="said${idea.length > 420 || idea.split('\n').length > 6 ? ' clamp' : ''}" id="said">${esc(idea)}</p>` : ''}
    ${idea.length > 420 || idea.split('\n').length > 6 ? '<p class="row more"><button class="quiet small" data-act="said">Show all of it</button></p>' : ''}
    ${plan?.material?.length ? `<p class="mine" aria-label="Your own material">${plan.material.map((m) => (m.kind === 'video'
      ? `<video src="${esc(media(st.slug, m.file))}#t=0.1" preload="metadata" muted title="${esc(m.file.slice(5))}"></video>`
      : `<img src="${esc(media(st.slug, m.file))}" alt="${esc(m.about || '')}" title="${esc(m.file.slice(5))}${m.about ? `: ${esc(m.about)}` : ''}">`)).join('')}</p>` : ''}
    ${st.questions && !st.running ? asking(st.questions) : ''}
    ${script ? `<section class="block"><h2>The script</h2>
      <div class="page clipped" id="page">${screenplay(script)}</div>
      <p class="row"><button class="quiet" data-act="unclip">Read the whole script</button></p>
    </section>` : ''}
    ${stills ? `<section class="block"><h2>The pictures</h2><img class="sheet" alt="Every still of the video on one sheet" src="${media(st.slug, 'out/stills.jpg', stamp)}"></section>` : ''}
    ${video ? `<section class="block" id="video"><h2>The video</h2>
      <div class="player ${ASPECT[set.aspect] || 'tall'}"><video controls preload="metadata" src="${media(st.slug, 'out/video.mp4', stamp)}"></video></div>
      <p class="row"><button class="primary" data-act="show">Show the file</button><button data-act="render" ${st.running ? 'disabled' : ''} title="Free: the same voices, pictures and clips are cut together again.">Edit it again, free</button></p>
      ${desc && !post ? `<details><summary>Title, description and credits for uploading</summary><pre>${esc(desc)}</pre></details>` : ''}
    </section>` : ''}
    ${video && post ? `<section class="block" id="post"><h2>Post it</h2>
      <p class="from">You upload it yourself, signed in as you: ezv never touches your accounts. Open the upload page, choose the video, and paste what is below.</p>
      ${post.places.map((p, i) => `<details name="post"${i ? '' : ' open'}><summary>${esc(p.name)}</summary>
        ${p.fields.map(([label, value], j) => `<div class="paste"><b>${esc(label)}</b><pre>${esc(value)}</pre><button class="small" data-copy="${i}.${j}">Copy</button></div>`).join('')}
        <p class="row">${S.app.about.links[`${p.id}-upload`] ? `<button data-link="${esc(p.id)}-upload">Open ${esc(p.name.split(' ')[0])}</button>` : ''}
          <button data-act="show">Show the file</button>${S.app.mac ? '<button data-act="share" title="AirDrop it to your phone, or send it another way.">Send it to your phone</button>' : ''}</p>
        <p class="hint">This video is AI-made. ${esc(p.ai)}</p>
      </details>`).join('')}
    </section>` : ''}
    <section class="block" id="change" hidden></section>
    <section class="block" id="scenes" hidden></section>
    <section class="block" id="estimate" hidden></section>
    <section class="block" id="progress" hidden></section>
    ${!st.running && !has && !st.questions ? `<section class="block bad"><h2>The script was not written</h2>
      ${st.blocked ? paused(st.blocked) : plain(st.error)}<pre>${esc(st.error || 'Nothing was logged.')}</pre>
      <p class="row">${st.blocked ? '<button class="primary" data-act="resume">Carry on</button><button data-act="fixit">What to do</button>' : ''}<button data-act="again">Start again</button><button class="danger" data-act="trash">Delete this video</button></p></section>` : ''}
    ${st.error && has && !st.running ? `<section class="block bad"><h2>${st.error === 'stopped' ? 'Stopped' : st.job === 'revise' ? 'The change was not made' : 'It stopped before the end'}</h2>
      ${st.error === 'stopped' ? '<p>Nothing more is being spent. Everything made so far is kept, so carrying on does not pay for it twice.</p>'
        : `${st.blocked ? paused(st.blocked) : plain(st.error)}<pre>${esc(st.error)}</pre>${st.job === 'revise' ? '<p>The script is as it was.</p>' : ''}`}
      ${st.blocked ? '<p class="row"><button data-act="fixit">What to do</button></p>' : ''}</section>` : ''}
    <details class="log"><summary>What ezv printed</summary><pre id="log"></pre></details>
    <p class="row end"><span><button class="quiet" data-act="show">Open the folder</button><button class="quiet" data-act="plan">Open the plan file</button></span><button class="danger" data-act="trash">Delete this video</button></p>
  </div>`;
  renderProgress();
  if (S.v.atVideo) $('#video').scrollIntoView({ block: 'start' }); else main.scrollTop = main.scrollHeight;
}

// ---- a job stopped by something only the person can fix (on a provider's side: a key's limit, credit, the key, a busy model, no
// connection; or their own limit for the month or the universe): what to do, where, and a way to carry on once it is done. Everything made is kept; carrying on makes only the rest.
const coded = (t) => esc(t).replace(/`([^`]+)`/g, '<code>$1</code>');  // the CLI's words, with its commands as code
const paused = (b) => `<p><b>Paused: ${esc(b.title)}.</b> ${coded(b.fix)}</p>`;
function fixit() {
  const { st, has, plan } = S.v, b = st.blocked, again = S.again === S.slug, who = b.who === null ? 'ezv' : NAME[b.who] || 'OpenRouter', site = /fal\.ai/.test(b.url || '') ? 'fal' : 'OpenRouter';
  S.fixShown = `${S.slug}|${st.started}`;
  S.again = null;
  const box = $('#fixit');
  box.innerHTML = `<h2 id="fixit-h">${esc(b.title)}</h2>
    ${again ? `<p class="still">You carried on, and ${who} still says no.</p>` : ''}
    <p>${coded(b.fix)}</p>
    ${b.url || ['auth', 'month', 'universe'].includes(b.why) ? `<p class="row">${b.url ? `<button data-act="openFix">Open it on ${site}</button>` : ''}${
      b.why === 'universe' ? `<button data-universe="${esc(plan?.universe?.slug || '')}">Open the universe</button>` : ['auth', 'month'].includes(b.why) ? '<button data-view="settings">Open Settings</button>' : ''}</p>` : ''}
    <p class="from">Nothing made so far is lost${st.spent_usd >= 0.005 ? `: the ${money(st.spent_usd)} spent on this video is in its folder` : ''}.
      Carrying on makes only what is missing${has ? '' : ' (the script first)'}, so nothing is paid for twice.</p>
    <p class="still" id="fixnote" hidden></p>
    <p class="row"><button class="primary" data-act="resume">It is fixed: carry on</button><button class="quiet" data-act="later">Not now</button></p>
    <details><summary>What ${who} said</summary><pre>${esc(st.error)}</pre></details>`;
  if (!box.open) box.showModal();
}
async function resume() {
  const { st, has, plan } = S.v, b = st.blocked || {}, note = (t) => { const n = $('#fixnote'); if (n) { n.hidden = false; n.textContent = t; } else toast(t); };
  let yes;
  if (has) {  // the price of the rest, from the CLI's own check, which also says when there is still too little credit
    const c = await tool('ezv_check', { slug: S.slug });
    const trouble = c.report.split('\n').filter((l) => l.trim().startsWith('✗')).map((l) => l.trim().slice(1).trim());
    const limit = c.report.split('\n').find((l) => /key's own spending limit has \$0\.00 left/.test(l));  // OpenRouter still shows the key's limit used up
    if (limit) return note(`Not yet: ${limit.trim().replace(/^!\s*/, '')}`);
    if (st.job !== 'revise' && !c.ok) return note(`Not yet: ${trouble.join(' ') || 'the check did not pass.'}`);
    yes = await pay(st.job === 'revise' ? c.revise_usd : c.left?.total, 'Carry on', st.job === 'revise' ? 'The change is written again; nothing else is made yet.'
      : `What is already made is not paid for again.${c.budget ? ` It cannot go over the ${money(c.budget)} you allowed for this video.` : ''}`, st.job === 'revise' ? c.revise_by : c.paid_by);
  } else if (b.through) {
    const limit = money(plan?.settings?.max_cost);
    yes = await ask(`Carry on and make the whole video for up to ${limit}?`, `The script is written and the video made in one go, and it can spend up to ${limit} of your ${purse()} credit without asking again.`, 'Carry on', { tone: 'money' });
  } else yes = await pay(undefined, 'Carry on', 'The script is written; you read it, and see the price of the video, before anything else is spent.');
  if (!yes) return;
  if ($('#fixit').open) $('#fixit').close();
  S.again = S.slug;
  await tool('ezv_resume', { slug: S.slug, wait_seconds: 0 });
  refreshVideo(true);
}

// what the first read made of the idea and the files, and what it asks: an option is picked for each (the likeliest is ticked), the
// person's own words replace it, and anything else they add goes along. The next step says its price before it runs.
function asking(q) {
  return `<section class="block" id="ask"><h2>Before the script</h2>
    ${q.understood ? `<p>${esc(q.understood)}</p>` : ''}
    <form id="answers">
      ${q.questions.map((x, i) => `<fieldset><legend>${esc(x.ask)}</legend>
        ${x.options.map((o, j) => `<label class="opt"><input type="${x.multi ? 'checkbox' : 'radio'}" name="q${i}" value="${esc(o.label)}"${!x.multi && !j ? ' checked' : ''}> ${esc(o.label)}</label>`).join('')}
        <input name="own${i}" placeholder="Or say it in your own words" aria-label="${esc(x.ask)} In your own words">
      </fieldset>`).join('')}
      <label class="extra">Anything else to add?<textarea name="more" rows="2" placeholder="Optional"></textarea></label>
      <p class="row"><button class="primary">${q.then === 'script' ? 'Write the script' : 'Make the video'}</button></p>
      <p class="hint">${q.then === 'script' ? `The script costs ${about(q.script_usd)}. You read it, and see the price of the video, before anything else is spent.`
        : 'The script is written and the whole video made in one go, up to the spending limit.'}</p>
    </form></section>`;
}
async function answerQuestions(f) {
  const q = S.v.st.questions, answers = {};
  q.questions.forEach((x, i) => {
    const own = f[`own${i}`].value.trim(), picked = [...f.querySelectorAll(`[name=q${i}]:checked`)].map((e) => e.value);
    if (own || picked.length) answers[i + 1] = own || (x.multi ? picked : picked[0]);
  });
  if (f.more.value.trim()) answers.more = f.more.value.trim();
  const limit = money(S.v.plan?.settings?.max_cost);
  if (q.then === 'script' ? !(await pay(q.script_usd, 'Write the script', 'You read it, and see the price of the video, before anything else is spent.'))
    : !(await ask(`Make the whole video for up to ${limit}?`, `This goes straight through and can spend up to ${limit} of your ${purse()} credit without asking again.`, 'Make it', { tone: 'money' }))) return;
  await tool('ezv_answer', { slug: S.slug, answers, wait_seconds: 0 });
  refreshVideo(true);
}

// the parts that change while a job runs
function renderProgress() {
  const { st, plan, has } = S.v, p = $('#progress');
  if (!p) return;
  const lines = st.log_tail.slice(st.log_tail.findLastIndex((l) => l.startsWith('===')) + 1).filter((l) => l.trim());  // this job's lines only
  $('#log').textContent = st.log_tail.join('\n');
  const budget = plan?.settings?.max_cost;
  $('#spent').textContent = st.spent_usd || budget ? `${money(st.spent_usd)} spent${budget ? ` of ${money(budget)}` : ''}` : '';
  p.hidden = !st.running;
  if (!st.running) return;
  const now = has ? Math.max(1, STEPS.findIndex(([, stages]) => stages.includes(st.stage))) : 0;
  const mins = st.started ? Math.max(0, Math.round((Date.now() - new Date(st.started.replace(' ', 'T'))) / 60000)) : null;
  p.innerHTML = `<h2>${st.job === 'revise' ? 'Rewriting the script' : st.stage === 'reading' ? 'Reading your idea' : has ? 'Making the video' : 'Writing the script'}</h2>
    ${st.job === 'revise' ? '' : `<ol class="strip">${STEPS.map(([name], i) => `<li class="${i < now ? 'done' : i === now ? 'now' : ''}"${i === now ? ' aria-current="step"' : ''}>${name}</li>`).join('')}</ol>`}
    <p class="live">${esc(lines.filter((l) => !/^\s*!/.test(l)).pop() || 'Starting')}</p>
    <p class="from">${mins === null ? '' : mins < 1 ? 'Started just now. ' : `Running for ${mins} min. `}It carries on while you look at other videos.</p>
    <p class="row"><button data-act="stop">Stop</button></p>`;
}

// What happens next and what it costs, from the CLI's own check: a video not made yet, or one whose script has changed since.
async function estimate() {
  const slug = S.slug, box = $('#estimate'), v = S.v;
  if (!v.video) {
    box.hidden = false;
    box.innerHTML = '<h2>Ready to make</h2><p class="live">Working out the price</p>';
  }
  const c = await ezv.tool('ezv_check', { slug }).catch((e) => ({ ok: false, report: words(e) }));
  if (S.slug !== slug || !$('#estimate') || S.v !== v || v.st.running) return;
  v.check = c;
  v.left = c.left ? c.left.total : (/est\. cost \$([\d.]+)/.exec(c.report) || [])[1];  // an older command line says it only in words
  v.left = v.left === undefined ? undefined : +v.left;
  renderChange();
  box.hidden = v.video && !c.stale;  // a finished video that shows its script needs nothing
  if (box.hidden) return;
  const budget = c.budget ?? v.plan?.settings?.max_cost, made = c.estimate && c.estimate.total - v.left > 0.004;
  const said = (mark) => c.report.split('\n').filter((l) => l.trim().startsWith(mark)).map((l) => `<li>${esc(l.trim().slice(1).trim())}</li>`).join('');
  const kinds = Object.entries(c.left || {}).filter(([k, usd]) => PAID[k] && usd >= 0.0005).map(([k, usd]) => `${PAID[k]} ${usd < 0.01 ? 'under $0.01' : money(usd)}`).join(', ');
  const changes = v.plan?.revision?.changes || [];
  box.innerHTML = `<h2>${!c.ok ? 'Not ready yet' : v.video ? 'The video is older than its script' : 'Ready to make'}</h2>
    ${changes.length ? `<ul class="changes">${changes.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : ''}
    ${v.left === undefined ? '' : v.left === 0 ? '<p class="price"><b>Free</b> to make: everything it needs is already made, only the edit runs again</p>'
      : `<p class="price"><b>${esc(cap(about(v.left)))}</b> to make ${v.video ? 'the changes' : made ? 'the rest' : 'it'}</p>
      <p class="from">${kinds ? `${esc(cap(kinds))}. ` : ''}${made ? 'What is already made is not paid for again. ' : ''}${budget ? `${c.spent >= 0.005 ? `${money(c.spent)} spent so far of` : 'You allowed'} ${money(budget)} for this video. ` : ''}
        ${esc(paidFrom(c.paid_by))}</p>
      ${c.limits?.length ? `<p class="from">${c.limits.map((x) => `${x.kind === 'universe' ? esc(x.name) : 'This month'}: ${money(x.used)} of ${money(x.cap)} spent`).join('. ')}.</p>` : ''}`}
    ${said('✗') ? `<ul class="trouble">${said('✗')}</ul>` : ''}${said('!') ? `<ul class="notes">${said('!')}</ul>` : ''}
    <p class="row"><button class="primary" data-act="run" ${c.ok ? '' : 'disabled'}>${v.video ? 'Make the changes' : c.spent >= 0.05 && made ? 'Carry on' : 'Make the video'}</button><button class="quiet" data-act="check">Check again</button>
      ${v.left ? using().map((a, _, all) => `<button class="quiet" data-link="${CREDIT[a.id]}">Add credit${all.length > 1 ? ` on ${a.name}` : ''}</button>`).join('') : ''}</p>
    <form id="budget" class="row"><label>Spend at most, $<input name="max" type="number" min="0.05" step="0.05" value="${esc(budget ?? '')}"></label><button>Set the limit</button></form>
    <details><summary>The whole check</summary><pre>${esc(c.report)}</pre></details>`;
  if (!v.atVideo) main.scrollTop = main.scrollHeight;
}

// Changing a video that is written: say it in words (one small writing call), or edit the scenes by hand (free).
// Either way only what changed is made again, and its price is shown above the button that makes it.
function renderChange() {
  const { check: c, has, st } = S.v, box = $('#change');
  if (!box || !has || st.running) return;
  box.hidden = false;
  if (!can()) {
    box.innerHTML = `<h2>Change something</h2><p class="from">Changing a written video needs a newer ezv command line than ${esc(S.app.version || 'this one')}. </p><p class="row"><button data-view="settings">Update it in Settings</button></p>`;
    return;
  }
  const flawed = (c?.scenes || []).filter((s) => s.problems?.length).map((s) => s.n + 1);
  box.innerHTML = `<h2>Change something</h2>
    ${flawed.length ? `<p>ezv looked at the finished clips and may have found something wrong in scene ${esc(flawed.join(', '))}. Open the scenes to read what, and tick the ones to make again.</p>` : ''}
    <form id="revise"><textarea name="change" rows="2" required placeholder="Say what to change: make the opening shorter, set scene 3 at night, a calmer voice"></textarea>
      <p class="row"><button>Rewrite it</button><button type="button" data-act="scenes">Edit the scenes yourself</button>
        ${c?.undo ? '<button type="button" class="quiet" data-act="undo">Undo the last change</button>' : ''}</p></form>
    <p class="hint">Rewriting costs ${about(c?.revise_usd)}. You then see what changed, and what making it again costs, before anything is made.
      Editing the scenes yourself is free. Only what changes is paid for again.</p>`;
}

// every scene with what it says and shows, to change by hand; saved through the CLI, which checks it and prices what changed
function renderScenes() {
  const { plan, check, stamp } = S.v, box = $('#scenes'), info = check?.scenes || [];
  const field = (i, s, k, label, rows) => (s[k] === undefined ? '' : `<label>${label}${rows
    ? `<textarea name="${k}-${i}" rows="${rows}">${esc(s[k])}</textarea>` : `<input name="${k}-${i}" value="${esc(s[k])}">`}</label>`);
  box.hidden = false;
  box.innerHTML = `<h2>The scenes</h2>
    <form id="edit">${plan.scenes.map((s, i) => {
    const made = info[i] || {}, drawn = ['image', 'video', 'talk', 't2v'].includes(s.show) && s.prompt && !s.file;
    return `<fieldset class="scene"><legend>Scene ${i + 1}, ${esc(KINDS[s.show] || s.show)}${made.todo?.length ? `<span>to make: ${esc(made.todo.join(', '))}</span>` : ''}</legend>
      ${made.still ? `<img src="${esc(media(S.slug, made.still, stamp))}" alt="The picture of scene ${i + 1}" loading="lazy">` : '<i></i>'}
      <div>${field(i, s, 'say', 'Says', 2)}${field(i, s, 'text', 'Text on screen', 0)}${field(i, s, 'prompt', 'Shows', 3)}${field(i, s, 'action', 'What moves', 0)}
        ${made.problems?.length ? `<p class="hint">ezv looked at this clip and saw: ${esc(made.problems.join('; '))}</p>` : ''}
        ${drawn ? `<label class="tick"><input type="checkbox" name="redo-${i}"> Make this ${s.show === 't2v' ? 'clip' : s.show === 'video' ? 'picture and its clip' : 'picture'} again from the same words</label>` : ''}</div>
    </fieldset>`;
  }).join('')}
      <p class="row"><button class="primary">Save the changes</button><button type="button" class="quiet" data-act="closeScenes">Close</button></p>
      <p class="hint">Saving is free, and can be undone. You see what making the changed scenes costs before anything is made.
        A changed line has its whole paragraph read again; a changed picture is drawn again, and its clip with it.</p>
    </form>`;
  box.scrollIntoView({ block: 'start' });
}

async function saveScenes(f) {
  const plan = structuredClone(S.v.plan);
  let n = 0;
  plan.scenes.forEach((s, i) => {
    for (const k of ['say', 'text', 'prompt', 'action']) {
      const el = f[`${k}-${i}`];
      if (el && el.value.trim() !== String(s[k]).trim()) { s[k] = el.value.trim(); n++; }
    }
    if (f[`redo-${i}`]?.checked) { s.redo = (s.redo || 0) + 1; n++; }
  });
  if (!n) return toast('Nothing was changed.');
  delete plan.revision;  // the note of the last rewrite no longer describes this plan
  await tool('ezv_plan', { slug: S.slug, plan });
  refreshVideo(true);
}

// script.md as a screenplay page: scene headings, action lines, a cue and its line
function inline(s) {
  return esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/(^|[\s(])[*_]([^*_]+)[*_](?=$|[\s).,;:])/g, '$1<i>$2</i>');
}
function screenplay(md) {
  const out = [];
  let list = false, scenes = false, m;
  for (const line of md.split('\n')) {
    const item = /^(?:- |(\d+)\. )(.*)/.exec(line);
    if (list && !item) { out.push('</ul>'); list = false; }
    if (!line.trim()) continue;
    if (item) {
      if (!list) { out.push('<ul>'); list = true; }
      out.push(`<li>${item[1] !== undefined ? `<b>${item[1]}</b> ` : ''}${inline(item[2])}</li>`);
    } else if ((m = /^# (.*)/.exec(line))) out.push(`<h3>${inline(m[1])}</h3>`);
    else if ((m = /^## (.*)/.exec(line))) out.push(`<h4>${inline(m[1])}</h4>`);
    else if ((m = /^\*\*(\d+)\. ([^*]+)\*\*(.*)/.exec(line))) {
      scenes = true;
      out.push(`<p class="slug">${esc(m[1])}. ${esc(m[2])}${m[3].split(' · ').filter((x) => x.trim()).map((x) => `<span>${esc(x.trim())}</span>`).join('')}</p>`);
    } else if ((m = /^> (.*)/.exec(line))) out.push(`<p class="action">${inline(m[1])}</p>`);
    else if (scenes && (m = /^\*\*([^*]+)\*\*: (.*)/.exec(line))) out.push(`<p class="cue">${esc(m[1])}</p><p class="line">${inline(m[2])}</p>`);
    else out.push(`<p>${inline(line)}</p>`);
  }
  return out.join('') + (list ? '</ul>' : '');
}

// ---- settings
function renderSettings() {
  const a = S.app, d = S.doctor || {}, o = S.options;
  const row = (ok, name, note, fix, link) => `<li class="${ok ? 'ok' : 'miss'}"><b>${esc(name)}</b><span>${esc(note)}</span>${
    !ok && a.fixes[fix] ? `<button data-fix="${fix}" title="Runs: ${esc(a.fixes[fix])}">Install</button>` : !ok && link ? `<button class="quiet" data-link="${link}">How to install</button>` : ''}</li>`;
  const on = using(), pays = on.filter((x) => !x.error), known = pays.filter((x) => x.left != null);
  const account = `<li class="${pays.length ? 'ok' : 'miss'}"><b>${(on.length ? on : accounts()).map((x) => x.name).join(on.length ? ' and ' : ' or ')}</b><span>${
    pays.length ? `${pays.length > 1 ? 'pay' : 'pays'} for every model${known.length ? `: ${known.map((x) => `${money(x.left)} left${known.length > 1 ? ` on ${x.name}` : ''}`).join(', ')}` : ''}`
    : on.length ? on.map((x) => (x.why === 'auth' ? 'does not accept the key this computer holds' : 'connected; the credit could not be read just now')).join('; ')
    : 'the account every model is paid from: pay as you go, no subscription'}</span>${pays.length ? '' : `<button data-act="login"${S.signin ? ' disabled' : ''}>Sign in</button>`}</li>`;
  const select = (name, items) => `<label>${cap(name === 'type' ? 'kind' : name === 'format' ? 'shape' : 'quality')}<select name="${name}">${Object.keys(items).map((k) =>
    `<option value="${esc(k)}"${k === o.defaults[name] ? ' selected' : ''}>${esc(cap(k))}</option>`).join('')}</select></label>`;
  main.innerHTML = `<div class="sheet-view">
    <h1>Settings</h1>
    <section><h2>What ezv needs</h2>
      <ul class="needs">
        <li class="${a.cli ? 'ok' : 'miss'}"><b>ezv command line</b><span>${a.cli ? `version ${esc(a.version || '?')}${cli(...NEEDS_CLI) ? '' : `, older than this app expects (${NEEDS_CLI.join('.')}): update it`}, at ${esc(a.cli)}` : 'does the work; this window is its face'}</span>${
          a.fixes.cli ? `<button data-fix="cli" class="${a.cli && cli(...NEEDS_CLI) ? 'quiet' : ''}" title="Runs: ${esc(a.fixes.cli)}">${a.cli ? 'Update' : 'Install'}</button>`
          : a.fixes.uv ? `<button data-fix="uv" title="Runs: ${esc(a.fixes.uv)}">Install uv first</button>` : ''}</li>
        ${a.cli ? account + NEEDS.map(([keys, name, note, fix]) => row(keys.every((k) => d[k] === 'ok'), name, note, fix, fix === 'renderer' ? '' : fix === 'node' || !a.mac ? fix : 'brew')).join('') : ''}
      </ul>
      <pre id="fixlog" hidden></pre>
    </section>
    ${a.cli ? '<section id="providers"></section><section id="spending" hidden></section>' : ''}
    ${o ? `<section><h2>New videos start as</h2><form id="defaults" class="shape">${select('type', o.types)}${select('format', o.formats)}${select('mode', o.modes)}</form></section>` : ''}
    <section><h2>Where videos are kept</h2>
      <p class="path">${esc(a.workdir)}</p>
      <p class="row"><button data-act="folder">Change the folder</button><button class="quiet" data-act="videos">Open it</button></p>
      <p class="hint">The list on the left then shows the new folder. The videos you have stay where they are.</p>
    </section>
  </div>`;
  renderProviders();
  spending();
}

// the accounts that make things and are paid for it: a switch, what is left and a way to connect for each; with both on, who is asked first
function renderProviders() {
  const box = $('#providers'), d = S.doctor || {}, two = !!d.providers, all = accounts(), on = using();
  if (!box) return;
  const state = (x) => (!x.key ? 'not connected' : !x.on ? 'off' : x.why === 'auth' ? '<b class="warn">does not accept the key this computer holds</b>' : x.error ? `could not be read just now: ${esc(x.error)}`
    : x.left != null ? `<b>${money(x.left)}</b> left${x.cap != null ? `; this key may spend ${money(x.cap)} more` : ''}` : 'connected. Its credit shows here only with a key that may read billing');
  const paste = (id, x, link) => `<details${S.keyOpen === id ? ' open' : ''}><summary>${x.key ? 'Paste another key' : id === 'key' ? 'Paste a key instead' : 'Paste your key'}</summary>
      <form id="${id}" class="row"><input name="key" type="password" autocomplete="off" placeholder="${x.key ? 'Paste a new key to replace it' : 'Paste your key'}" aria-label="${x.name} key" required><button>Save</button>
        <button type="button" class="quiet" data-link="${link}">Make a key</button></form></details>`;
  const card = (x) => `<li class="${x.on && x.key && !x.error ? 'ok' : ''}">
      ${two ? `<label class="tick"><input type="checkbox" role="switch" name="${x.id}" form="routing"${x.on && x.key ? ' checked' : ''}${x.key ? '' : ' disabled'}> <b>${x.name}</b></label>` : `<b>${x.name}</b>`}
      <span>${state(x)}</span>${x.key ? `<button class="quiet small" data-link="${CREDIT[x.id]}">Add credit</button>` : '<i></i>'}
      <div>${x.id === 'fal' ? paste('falkey', x, 'falkeys') : `<p class="row" id="signin">${S.signin ? '<span class="live">Waiting for you in the browser</span><button class="quiet small" data-act="cancelLogin">Cancel</button>'
        : `<button class="${on.length ? 'quiet' : 'primary'} small" data-act="login">${x.key ? 'Sign in again' : 'Sign in with OpenRouter'}</button>`}</p>${paste('key', x, 'keys')}`}</div></li>`;
  const first = (v, label) => `<label class="opt"><input type="radio" name="first" value="${v}" form="routing"${d.providers.use_first === v ? ' checked' : ''}> <span>${label}</span></label>`;
  box.innerHTML = `<h2>Providers</h2>
    <p>${two ? 'OpenRouter and fal run the models, and you pay them directly, from your own credit there. Use either one, or both.' : 'OpenRouter runs the models, and you pay it directly, from your own credit there.'}
      A key is stored on this computer and sent only to the one it belongs to.</p>
    <ul class="providers">${all.map(card).join('')}</ul>
    ${two ? `<form id="routing"></form>${on.length > 1 ? `<fieldset class="choice"><legend>Use first</legend>${first('cheapest', 'The cheaper one, for each thing')}${first('openrouter', 'OpenRouter')}${first('fal', 'fal')}</fieldset>
      <label class="tick"><input type="checkbox" name="fallback" form="routing"${d.providers.fallback ? ' checked' : ''}> <span>If one can’t, use the other: when it has no credit, is busy or cannot be reached, the other makes it with the same model, at its own price</span></label>` : ''}` : ''}`;
}

// what was spent this month and what may be spent at most. The limits are the person's: ezv's tools for AI programs can only read them
async function spending() {
  const s = S.spend = cli(0, 10) ? await ezv.tool('ezv_limits').catch(() => null) : null, box = $('#spending');
  if (!s || !box) return;
  const top = s.limits.month, month = new Date(`${s.month}-15`).toLocaleString('en', { month: 'long' }), by = Object.entries(s.by).filter(([, usd]) => usd >= 0.005);
  const field = (k, label, none) => `<label>${label}, $<input name="${k}" type="number" min="0" step="any" value="${esc(s.limits[k] || '')}" placeholder="${none}"></label>`;
  box.hidden = false;
  box.innerHTML = `<h2>Spending</h2>
    <p class="month"><span>${month}</span> <b>${money(s.spent)}</b> <span>${top ? `of ${money(top)}` : 'spent'}</span></p>
    ${top ? `<progress max="${top}" value="${Math.min(top, s.spent)}" aria-label="Spent of this month’s limit"></progress>` : ''}
    <p class="from">${by.length > 1 ? `${by.map(([k, usd]) => `${NAME[k] || esc(k)} ${money(usd)}`).join(', ')}. ` : ''}${s.being_made >= 0.005 ? `About ${money(s.being_made)} more is being made now. ` : ''}Deleted videos stay counted.</p>
    <form id="limits"><p>Spend at most</p><div class="shape">${field('month', 'A month', 'no limit')}${field('universe', 'A universe', 'no limit')}${field('video', 'A video', 'by quality')}</div>
      <p class="row"><button>Save the limits</button></p></form>
    <p class="hint">ezv stops before it would pass a limit, and says which one. A universe counts its cast and all its episodes, and can have a limit of its own on its page. By quality, a video may cost $1, $4 or $15.
      AI programs that use ezv for you can see the limits for the month and for universes, not raise them.</p>`;
}

async function fix(name) {
  if (S.busy || !(await ask('Run this on your computer?', S.app.fixes[name], 'Run it', { code: true }))) return;
  S.busy = true;
  const log = $('#fixlog');
  log.hidden = false;
  log.textContent = `${S.app.fixes[name]}\n`;
  document.querySelectorAll('[data-fix]').forEach((b) => { b.disabled = true; });
  const r = await ezv.fix(name);
  S.busy = false;
  await reload();
  if (S.view === 'settings') {
    const said = log.textContent;
    renderSettings();
    $('#fixlog').hidden = false;
    $('#fixlog').textContent = said + (r.ok ? 'Done.' : `Did not work: ${r.error}`);
  }
}

function renderAbout() {
  const a = S.app;
  main.innerHTML = `<div class="sheet-view colophon">
    <div class="mark big" aria-label="ezv">ezv<i></i></div>
    <p class="lead">One line in, a finished video out: script, voices, pictures, clips, music, captions and the edit.</p>
    <p>This window is a face for the ezv command line, which does all the work and is updated on its own, in Settings.
      There is no ezv account. Your keys and your videos stay on this computer; paid work goes to OpenRouter or fal, whichever you use, with your own key.</p>
    <p class="row"><button class="primary" data-link="repo">Source on GitHub</button><button data-link="issues">Report a problem</button><button class="quiet" data-link="licence">MIT licence</button></p>
    <section><h2>Trial</h2>
    <p id="licence-state">Checking the trial…</p>
    <p class="row" id="licence-links" hidden><button data-act="enterCode">Enter a code</button><button class="quiet" data-link="buy">Get a code</button></p>
    <p class="from">The app makes 2 new videos free on each computer; then a code unlocks it. Carrying on with a video you have started
      (making it, changing it, answering its questions) is not counted, and the ezv command line is free. The trial is counted by the licence
      server for this computer, so reinstalling the app does not start it again; the check sends a scrambled identifier of this computer,
      nothing else.</p></section>
    <section><h2>Built on</h2>
    <p>Every model is called through OpenRouter or fal and paid from your credit there. Remotion and ffmpeg do the edit,
      yt-dlp fetches openly licensed footage, uv installs the command line, Electron draws this window.</p>
    <p class="places">${[['openrouter', 'OpenRouter'], ['fal', 'fal'], ['remotion', 'Remotion'], ['ffmpeg', 'ffmpeg'], ['yt-dlp', 'yt-dlp'], ['uv', 'uv'], ['electron', 'Electron']]
      .map(([k, name]) => `<button class="link" data-link="${k}">${name}</button>`).join('')}</p></section>
    <section><h2>Version</h2>
    <p class="versions">App ${esc(a.app)}${a.version ? `, ezv ${esc(a.version)}` : ''}. Made by Robert Schmidt.</p>
    <p class="row versions" id="updates">${updateLine()}</p></section>
  </div>`;
  ezv.licence().then((l) => {
    if (S.view !== 'about') return;
    $('#licence-state').textContent = l.message;
    $('#licence-links').hidden = l.state === 'licensed';
  }).catch(() => {});
}

async function bin(slug) {
  if (!(await ezv.trash(slug).catch((e) => { toast(words(e), true); return false; }))) return false;
  await refreshList();
  show('new');
  return true;
}

// ---- everything that can be clicked
const ACTS = {
  unclip: () => { $('#page').classList.remove('clipped'); document.querySelector('[data-act=unclip]').remove(); },
  plan: () => ezv.open('plan', S.slug),
  show: () => ezv.open('show', S.slug),
  videos: () => ezv.open('videos'),
  check: () => estimate(),
  again: () => {
    const of = S.v?.plan?.universe?.slug || S.pending?.universe, idea = S.v?.plan?.idea || S.pending?.idea || '';
    if (of && S.universes.some((u) => u.slug === of)) { fresh(of, { idea: /^(Surprise me|A surprise)\b/.test(idea) ? '' : idea }); show('universe', of); } else { fresh('', { idea }); show('new'); }
  },
  run: async () => {
    if (!(await leave('#edit'))) return;
    const { left, video, check } = S.v, verb = video ? 'Make the changes' : 'Make the video';
    if (!(await pay(left, verb, check?.budget ? `It cannot go over the ${money(check.budget)} you allowed for this video.` : '', check?.paid_by))) return;
    await tool('ezv_run', { slug: S.slug, wait_seconds: 0 });
    refreshVideo();
  },
  scenes: () => renderScenes(),
  pick: () => $('#pick').click(),
  said: () => { const open = !$('#said').classList.toggle('clamp'); $('[data-act=said]').textContent = open ? 'Show less' : 'Show all of it'; },
  share: () => ezv.open('share', S.slug),
  closeScenes: async () => { if (!(await leave('#edit'))) return; $('#scenes').hidden = true; $('#scenes').innerHTML = ''; },
  login: async () => {
    if (S.signin) return;
    if (!can()) return toast(`Signing in with OpenRouter needs a newer ezv command line than ${S.app.version || 'this one'}. Press Update beside “ezv command line” first.`);
    S.signin = true;
    if (S.view === 'settings') renderSettings();
    const r = await ezv.login();
    const gaveUp = S.signin === 'cancelled';
    S.signin = false;
    if (r.ok) await reload();
    if (S.view === 'settings') renderSettings();
    toast(r.ok ? 'Signed in. OpenRouter made a key for ezv on this computer.' : gaveUp ? 'The sign-in was cancelled. Nothing was changed.' : `Not signed in. ${r.error || ''}`);
  },
  cancelLogin: () => { S.signin = 'cancelled'; return ezv.cancelLogin(); },
  undo: async () => { if (!(await leave('#edit'))) return; await tool('ezv_undo', { slug: S.slug }); toast('The script from before the last change is back. Undo again to return to the change.'); refreshVideo(true); },
  render: async () => { if (!(await leave('#edit'))) return; await tool('ezv_run', { slug: S.slug, stages: ['render'], wait_seconds: 0 }); refreshVideo(); },
  stop: async () => {
    const { st, has } = S.v, free = ['check', 'render', 'cutdowns', 'preview'].includes(st.stage);
    const [what, then] = st.job === 'revise' ? ['rewriting the script', 'The script stays as it was.'] : has ? ['making this video', 'What is made so far is kept, and carrying on later does not pay for it twice.']
      : ['writing the script', 'What is written so far is not kept.'];
    if (!(await ask(`Stop ${what}?`, `${then}${free ? '' : ' What a model is making at this moment may still be charged.'}`, 'Stop', { no: 'Let it carry on', tone: 'bad' }))) return;
    await tool('ezv_stop', { slug: S.slug });
    refreshVideo();
  },
  resume: () => resume(),
  fixit: () => fixit(),
  later: () => $('#fixit').close(),
  openFix: () => ezv.open('fix', S.v.st.blocked.url),
  credit: () => { const on = using().filter((a) => a.left != null); if (on.length === 1) ezv.open('link', CREDIT[on[0].id]); else show('settings'); },
  trash: async () => {
    const { st, plan } = S.v;
    if (await ask(`Move “${plan?.title || short(plan?.idea) || S.slug}” to the Trash?`, `The video, its script and everything made for it go to the Trash together.${st.running ? ' It is being made now: that stops.' : ''}`, 'Move to Trash', { tone: 'bad' })) await bin(S.slug);
  },
  folder: async () => { if (await ezv.chooseFolder()) { await reload(); renderSettings(); } },
  update: async () => { if (await ask(`Restart to install version ${S.app.update.version}?`, 'Videos being made carry on. What you have typed and not sent is not kept.', 'Restart')) ezv.update('install'); },
  checkUpdate: () => ezv.update('check'),
  enterCode: async () => lock((await ezv.licence()).message),
  unlockLater: () => $('#lock').close(),
};

document.addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b || b.disabled) return;
  const d = b.dataset;
  if (d.view) go(d.view);
  else if (d.slug) go('video', d.slug);
  else if (d.universe) go('universe', d.universe);
  else if (d.link) ezv.open('link', d.link);
  else if (d.fix) fix(d.fix);
  else if (d.drop) { URL.revokeObjectURL(S.draft.files.splice(+d.drop, 1)[0].url); renderFiles(); suit(); }
  else if (d.copy) {
    const [i, j] = d.copy.split('.');
    ezv.copy(S.v.post.places[i].fields[j][1]).then(() => { b.textContent = 'Copied'; setTimeout(() => { b.textContent = 'Copy'; }, 2500); });
  }
  else if (d.idea || d.add) {
    const box = $('#idea').idea, had = d.add && box.value.trim().replace(/[.\s]*$/, '');
    replaces(d.idea ? [box.value] : [], IDEAS).then((yes) => {
      if (!yes) return;
      box.value = had ? `${had}. ${d.add}.` : d.idea || `${d.add}.`;
      box.focus();
      shape();
    });
  } else if (d.act) Promise.resolve(ACTS[d.act]()).catch(() => {});
  else if (b.id === 'new') go('new');
});

document.addEventListener('submit', async (e) => {
  e.preventDefault();
  const f = e.target;
  if (f.id === 'idea') start(e.submitter?.value).catch(() => {});
  else if (f.id === 'budget' && +f.max.value > 0) {  // the limit is the plan's own setting, written back through the CLI
    const plan = S.v.plan;
    await tool('ezv_plan', { slug: S.slug, plan: { ...plan, settings: { ...plan.settings, max_cost: +f.max.value } } });
    refreshVideo(true);
  } else if (f.id === 'revise') {
    const change = f.change.value.trim();
    if (!change || !(await leave('#edit')) || !(await pay(S.v.check?.revise_usd, 'Rewrite the script', 'Nothing else is made yet: you see what changed, and what making it again costs, first.', S.v.check?.revise_by))) return;
    await tool('ezv_revise', { slug: S.slug, change, wait_seconds: 0 });
    refreshVideo();
  } else if (f.id === 'edit') saveScenes(f).catch(() => {});
  else if (f.id === 'answers') answerQuestions(f).catch(() => {});
  else if (f.id === 'code') {
    const note = $('#codenote'), button = f.querySelector('button');
    button.disabled = true;
    note.hidden = false;
    note.textContent = 'Checking…';
    const r = await ezv.code(f.code.value);
    button.disabled = false;
    if (!r.ok) { note.textContent = r.message; return; }
    $('#lock').close();
    toast(`${r.message} ${S.view === 'new' ? 'Press the button again to start the video.' : ''}`.trim());
    if (S.view === 'about') renderAbout();
    if (S.view === 'new') $('#trial').hidden = true;
  }
  else if (f.id === 'key' || f.id === 'falkey') {
    const who = accounts().find((a) => a.id === (f.id === 'falkey' ? 'fal' : 'openrouter'));
    if (who.key && !who.error && !(await ask(`Replace the ${who.name} key?`, `The key this computer holds now is not kept. ezv pays with the new one from here on.`, 'Replace it', { tone: 'bad' }))) return;
    const r = await ezv.setKey(f.key.value, who.id);
    f.key.value = '';
    if (!r.ok) return toast(r.error, true);
    await reload();
    S.keyOpen = using().some((a) => a.error && a.id === who.id) ? f.id : '';  // open for another try
    renderSettings();
    toast('Key saved.');
  } else if (f.id === 'limits') {
    const r = await ezv.limits(Object.fromEntries(['month', 'universe', 'video'].map((k) => [k, f[k].value || '0'])));
    if (!r.ok) return toast(r.error, true);
    S.options = await ezv.tool('ezv_options').catch(() => S.options);  // a new video's own limit starts from the one for each video
    await spending();
    toast('Saved. ezv stops before it would pass a limit.');
  }
});

document.addEventListener('change', async (e) => {
  const f = e.target.form;
  if (e.target.id === 'pick') { await take(e.target.files); e.target.value = ''; return; }
  if (f?.id === 'answers' && /^q\d/.test(e.target.name)) f[`own${e.target.name.slice(1)}`].value = '';  // an option picked: their words for it are dropped
  if (e.target.name === 'ask' && f?.id === 'idea') localStorage.setItem('ask', e.target.checked ? '1' : '0');
  if (f?.id === 'idea' && e.target.name === 'format') { S.draft.shaped = true; S.draft.suited = ''; }  // their choice now, not the material's
  if (f?.id === 'idea') shape();
  if (f?.id === 'routing') {  // a switch, who is asked first, or the fallback: written back through the CLI, then read again
    const { name, value, checked, type } = e.target;
    [...f.elements].forEach((x) => { x.disabled = true; });
    const r = await ezv.providers({ [name]: type === 'checkbox' ? (checked ? 'on' : 'off') : value });
    if (!r.ok) toast(r.error, true);
    await balance();
    if (S.view === 'settings') { renderProviders(); document.querySelector(`#providers [name=${name}]${type === 'radio' ? ':checked' : ''}`)?.focus(); }
  }
  if (f?.id === 'defaults') {
    const r = await ezv.defaults({ mode: f.mode.value, format: f.format.value, type: f.type.value });
    if (!r.ok) return toast(r.error, true);
    S.options = await ezv.tool('ezv_options').catch(() => S.options);
    fresh();
    toast('Saved. New videos start like this.');
  }
});
document.addEventListener('input', (e) => {
  const own = e.target.form?.id === 'answers' && /^own(\d+)$/.exec(e.target.name);
  if (own && e.target.value.trim()) e.target.form.querySelectorAll(`[name=q${own[1]}]`).forEach((x) => { x.checked = false; });  // their own words replace the options
  if (e.target.form?.id !== 'idea') return;
  S.draft[e.target.name] = e.target.value;
  if (e.target.name === 'idea') { clearTimeout(shape.t); shape.t = setTimeout(shape, 500); }
});

// files dropped anywhere on the new video: videos and pictures to build on, or a text file that is the brief or the script
const over = (on) => $('.start, .composer')?.classList.toggle('over', on);
document.addEventListener('dragover', (e) => { if (e.target.closest?.('.start, .composer') && $('#idea textarea')?.disabled === false) { e.preventDefault(); over(true); } });
document.addEventListener('dragleave', (e) => { if (!e.relatedTarget) over(false); });
document.addEventListener('drop', (e) => {
  over(false);
  if (!e.target.closest?.('.start, .composer') || $('#idea textarea')?.disabled !== false || !e.dataTransfer?.files?.length) return;
  e.preventDefault();
  take(e.dataTransfer.files);
});

document.addEventListener('keydown', (e) => {
  const mod = e.metaKey || e.ctrlKey;
  if ($('#sure').open) return;  // the question first
  if (mod && e.key === 'n') { e.preventDefault(); go('new'); }
  if (mod && e.key === ',') { e.preventDefault(); go('settings'); }
  if (mod && e.key === 'Enter' && e.target.form?.id === 'idea') { e.preventDefault(); start('script').catch(() => {}); }
});

ezv.onUpdate(update);
ezv.onLog((line) => { const l = $('#fixlog'); if (l) { l.textContent += line + '\n'; l.scrollTop = l.scrollHeight; } });

// once universe.js is there too: with no ezv installed the answer comes back before the page has read that file
document.addEventListener('DOMContentLoaded', () => reload().then(() => show(S.app.cli && S.options ? 'new' : 'settings')).catch((e) => { main.textContent = words(e); }));
