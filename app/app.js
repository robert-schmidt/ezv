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
const NEEDS = [  // [doctor keys, name, what it is for, fix name]
  [['ffmpeg', 'ffprobe'], 'ffmpeg', 'cuts, mixes and encodes the video', 'ffmpeg'],
  [['node', 'npx'], 'Node.js', 'runs the editor that assembles the video', 'node'],
  [['renderer'], 'The editor', 'installed once, about 300 MB', 'renderer'],
  [['yt-dlp'], 'yt-dlp', 'optional: openly licensed footage from YouTube', 'yt-dlp'],
];

// the commonest failures in plain words; the CLI's own line is always shown under them
const HINTS = [
  [/No OpenRouter API key/, 'ezv is not signed in to OpenRouter yet. Sign in under Settings.'],
  [/HTTP 401/, 'OpenRouter did not accept the key. Sign in again under Settings.'],
  [/HTTP 402|balance \$/, 'OpenRouter says there is not enough credit for this. Top up, then carry on.'],
  [/^budget|max_cost/, 'This would cost more than the spending limit. Raise the limit or pick a lower quality.'],
];
const KINDS = { image: 'picture', video: 'moving picture', t2v: 'clip', talk: 'someone talking', footage: 'footage', card: 'card', title: 'title', stat: 'number', chart: 'chart' };
const PAID = { images: 'pictures', clips: 'clips', lipsync: 'talking clips', voice: 'voices', sfx: 'sound effects', thumbs: 'thumbnails' };
const plain = (err) => { const h = HINTS.find(([re]) => re.test(err || '')); return h ? `<p>${h[1]}</p>` : ''; };

const S = { app: null, options: null, doctor: null, credit: null, videos: [], view: 'new', slug: null, v: null, timer: null, draft: {}, pending: null, busy: null, log: [] };

function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast.t);
  toast.t = setTimeout(() => { t.hidden = true; }, 7000);
}
const words = (e) => String(e?.message || e).replace(/^Error invoking remote method '[^']+': (Error: )?/, '');
async function tool(name, args) {
  try { return await ezv.tool(name, args); } catch (e) { toast(words(e)); throw e; }
}
// Nothing is paid for before its price is said, in a dialog that can be refused. Free things (usd 0) are not asked about.
async function pay(usd, verb, more = '') {
  if (usd === 0) return true;
  return ezv.confirm(`${verb} for ${about(usd)}?`, `It is paid from your OpenRouter credit${S.credit ? `, which has $${S.credit} left` : ''}. ${more}`.trim(), verb);
}
// changing a written video, undo and posting arrived in ezv 0.3.0: an older command line is offered its update instead
const cli = (...want) => {  // is the command line at least this version?
  const have = String(S.app.version || '0').split('.').map(Number);
  for (let i = 0; i < want.length; i++) if ((have[i] || 0) !== want[i]) return (have[i] || 0) > want[i];
  return true;
};
const can = () => cli(0, 3);

// ---- what is missing before a first video
function problems() {
  if (!S.app.cli) return ['The ezv command line is not installed.'];
  if (!S.doctor) return ['The ezv command line did not answer.'];
  const out = NEEDS.filter(([keys, , , fix]) => fix !== 'yt-dlp' && keys.some((k) => S.doctor[k] !== 'ok')).map(([, name]) => `${name} is missing.`);
  if (S.doctor.key !== 'set') out.push('ezv is not signed in to OpenRouter yet.');
  return out;
}

async function reload() {
  S.app = await ezv.state();
  document.body.classList.toggle('mac', S.app.mac);
  S.options = S.doctor = null;
  if (S.app.cli) {
    [S.options, S.doctor] = await Promise.all([ezv.tool('ezv_options').catch(() => null), ezv.tool('ezv_doctor').catch(() => null)]);
    await refreshList();
  }
  credit();
  update(S.app.update);
}

// the money is the person's own balance on OpenRouter: say where it is wherever an amount is shown
function credit() {
  S.credit = (/\$(-?[\d.]+) credit/.exec(S.doctor?.openrouter || '') || [])[1] || null;
  $('#credit').hidden = !S.credit;
  $('#credit').textContent = `$${S.credit} credit on OpenRouter`;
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
    : u.state === 'latest' || u.state === 'failed' ? '<button class="quiet" data-act="checkUpdate">Look again</button>' : ''}`;
}

async function refreshList() {
  S.videos = (await ezv.tool('ezv_list').catch(() => null)) || [];
  if (S.pending && S.videos.some((v) => v.slug === S.pending.slug)) S.pending = null;
  renderSide();
  clearTimeout(refreshList.t);
  if (S.videos.some((v) => v.running)) refreshList.t = setTimeout(refreshList, 8000);
}

function renderSide() {
  const rows = [...(S.pending ? [{ slug: S.pending.slug, title: short(S.pending.idea), running: true }] : []), ...S.videos];
  $('#videos').innerHTML = rows.map((v) => {
    const state = v.running ? ['Working', 'run'] : v.error ? ['Stopped', 'bad'] : v.stage === 'done' ? [money(v.spent_usd), ''] : ['Script ready', ''];
    return `<button class="vid${S.view === 'video' && S.slug === v.slug ? ' on' : ''}" data-slug="${esc(v.slug)}" title="${esc(v.title || v.slug)}">
      ${v.thumb ? `<img src="${esc(media(v.slug, v.thumb))}" alt="" loading="lazy">` : '<i></i>'}
      <span class="t">${esc(v.title || v.slug)}</span><span class="s ${state[1]}">${state[0]}</span></button>`;
  }).join('') || '<p class="empty">The videos you make are kept here.</p>';
  document.querySelectorAll('#side [data-view]').forEach((b) => b.classList.toggle('on', b.dataset.view === S.view));
}

function show(view, slug) {
  clearTimeout(S.timer);
  $('#toast').hidden = true;  // a note about the screen being left
  S.view = view;
  S.slug = slug || null;
  S.v = null;
  renderSide();
  ({ new: renderNew, video: openVideo, settings: renderSettings, about: renderAbout })[view]();
  main.scrollTop = 0;
}

// ---- a new video
function renderNew() {
  const o = S.options, d = S.draft, miss = problems();
  const pick = (name, items, label) => `<label>${label}<select name="${name}">${Object.keys(items).map((k) =>
    `<option value="${esc(k)}"${k === (d[name] || o.defaults[name]) ? ' selected' : ''}>${esc(cap(k))}</option>`).join('')}</select></label>`;
  main.innerHTML = `<div class="start">
    <h1>What should the video be about?</h1>
    ${miss.length ? `<div class="notice"><p>Before the first video: ${miss.map(esc).join(' ')}</p><button data-view="settings">Finish setup</button></div>` : ''}
    <form id="idea">
      <textarea name="idea" rows="3" placeholder="One line is enough, but you can use complex prompts too." required ${miss.length ? 'disabled' : 'autofocus'}>${esc(d.idea || '')}</textarea>
      <p class="hint" id="reads">${READS}</p>
      ${o ? `<div class="shape">
        ${pick('type', o.types, 'Kind')}${pick('format', o.formats, 'Shape')}${pick('mode', o.modes, 'Quality')}
        <label>Length, seconds<input name="length" type="number" min="8" max="1200" step="1" value="${esc(d.length || '')}"></label>
        <label>Spend at most, $<input name="max_cost" type="number" min="0.05" step="0.05" value="${esc(d.max_cost || '')}"></label>
      </div>
      <p class="about" id="about"></p>` : ''}
      <div class="go">
        <button class="primary" name="go" value="script" title="Ctrl/⌘ Enter" ${miss.length ? 'disabled' : ''}>Write the script</button>
        <button name="go" value="make" ${miss.length ? 'disabled' : ''}>Make the whole video</button>
      </div>
      <p class="hint"><span id="scriptcost">The script costs a few cents.</span> You read it, and see the price of the video, before anything else is spent.
        Making the whole video goes straight through, up to the spending limit.
        ezv is free; the models are paid from your own OpenRouter credit.</p>
    </form>
    <p class="ideas">${IDEAS.map((i) => `<button class="quiet" data-idea="${esc(i)}">${esc(i)}</button>`).join('')}</p>
  </div>`;
  if (o) shape();
}

// the chosen kind, shape and quality in the CLI's own words, what "auto" will come to, and how the CLI reads the text typed so far
const READS = 'A brief or a whole script can be pasted here, or dropped as a text file.';
async function shape() {
  const f = $('#idea'), o = S.options, n = shape.n = (shape.n || 0) + 1;
  if (!f?.mode) return;
  for (const k of ['idea', 'type', 'format', 'mode', 'length', 'max_cost']) S.draft[k] = f[k].value;
  $('#about').innerHTML = [o.types[f.type.value], o.formats[f.format.value], o.modes[f.mode.value]].map((t) => `<span>${esc(t)}</span>`).join('');
  const idea = f.idea.value.trim(), count = idea ? idea.split(/\s+/).length : 0;
  const r = await ezv.tool('ezv_roll', { type: f.type.value, format: f.format.value, mode: f.mode.value, ...(cli(0, 3, 1) ? { idea } : {}) }).catch(() => null);
  if (r && $('#idea') === f && n === shape.n) {
    $('#reads').textContent = r.directed ? `${count} words. This reads as a script or a detailed brief: ezv keeps what it gives as written (lines, scenes, order, directions) and writes only what it leaves open.`
      : count >= 80 ? `${count} words. A long prompt is read whole, and the directions in it are followed.` : READS;
    f.length.placeholder = r.directed ? 'as written' : `${r.settings.length}`;
    f.max_cost.placeholder = Number(r.settings.max_cost).toFixed(2);
    S.draft.script_usd = r.script_usd;
    $('#scriptcost').textContent = `The script costs ${about(r.script_usd)}.`;
  }
}

async function start(kind) {
  const f = $('#idea'), idea = f.idea.value.trim();
  if (!idea || S.busy) return;
  const settings = {};
  if (f.length.value) settings.length = +f.length.value;
  if (f.max_cost.value) settings.max_cost = +f.max_cost.value;
  const base = idea.toLowerCase().normalize('NFKD').replace(/[^a-z0-9\s-]/g, '').trim().replace(/\s+/g, '-').slice(0, 48).replace(/-+$/, '') || 'video';
  let slug = base;
  for (let n = 2; S.videos.some((v) => v.slug === slug); n++) slug = `${base}-${n}`;  // the same idea twice is two videos
  const limit = money(f.max_cost.value || f.max_cost.placeholder);
  if (kind === 'make' ? !(await ezv.confirm(`Make the whole video for up to ${limit}?`, `This goes straight through and can spend up to ${limit} of your OpenRouter credit without asking again. To see the script and the price first, write the script instead.`, 'Make it'))
    : !(await pay(S.draft.script_usd, 'Write the script', 'You read it, and see the price of the video, before anything else is spent.'))) return;
  S.busy = true;
  try {
    await tool(kind === 'make' ? 'ezv_make' : 'ezv_script', { idea, slug, type: f.type.value, format: f.format.value, mode: f.mode.value, settings, wait_seconds: 0 });
    S.pending = { slug, idea };
    S.draft = {};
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
  const v = S.v = { ...(S.v || {}), st };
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
    renderVideo();
    if (v.has && !st.running) estimate();
    if (was) { refreshList(); if (!st.running) { balance(); setTimeout(balance, 45000); } }  // OpenRouter books a job's cost some seconds late
  } else renderProgress();
  clearTimeout(S.timer);
  if (st.running) S.timer = setTimeout(refreshVideo, 2500);
}

function renderVideo() {
  const { st, plan, has, script, desc, video, stills, stamp, post } = S.v, set = plan?.settings || {};
  const idea = plan?.idea || (S.pending?.slug === st.slug ? S.pending.idea : '');
  main.innerHTML = `<div class="thread">
    <header class="head">
      <h1>${esc(plan?.title || short(idea) || st.slug)}</h1>
      <p class="tags">${[plan?.type, set.format, set.aspect, set.mode && `${set.mode} quality`].filter(Boolean).map((t) => `<span>${esc(t)}</span>`).join('')}
        <span class="spent" id="spent" title="Paid from your OpenRouter credit"></span></p>
    </header>
    ${idea ? `<p class="said${idea.length > 420 || idea.split('\n').length > 6 ? ' clamp' : ''}" id="said">${esc(idea)}</p>` : ''}
    ${idea.length > 420 || idea.split('\n').length > 6 ? '<p class="row more"><button class="quiet" data-act="said">Show all of it</button></p>' : ''}
    ${script ? `<section class="block"><h2>The script</h2>
      <div class="page clipped" id="page">${screenplay(script)}</div>
      <p class="row"><button class="quiet" data-act="unclip">Read the whole script</button></p>
    </section>` : ''}
    ${stills ? `<section class="block"><h2>The pictures</h2><img class="sheet" alt="Every still of the video on one sheet" src="${media(st.slug, 'out/stills.jpg', stamp)}"></section>` : ''}
    ${video ? `<section class="block"><h2>The video</h2>
      <div class="player ${ASPECT[set.aspect] || 'tall'}"><video controls preload="metadata" src="${media(st.slug, 'out/video.mp4', stamp)}"></video></div>
      <p class="row"><button class="primary" data-act="show">Show the file</button><button data-act="render" ${st.running ? 'disabled' : ''} title="Free: the same voices, pictures and clips are cut together again.">Edit it again, free</button></p>
      ${desc && !post ? `<details><summary>Title, description and credits for uploading</summary><pre>${esc(desc)}</pre></details>` : ''}
    </section>` : ''}
    ${video && post ? `<section class="block" id="post"><h2>Post it</h2>
      <p class="from">You upload it yourself, signed in as you: ezv never touches your accounts. Open the upload page, choose the video, and paste what is below.</p>
      ${post.places.map((p, i) => `<details name="post"${i ? '' : ' open'}><summary>${esc(p.name)}</summary>
        ${p.fields.map(([label, value], j) => `<div class="paste"><b>${esc(label)}</b><pre>${esc(value)}</pre><button data-copy="${i}.${j}">Copy</button></div>`).join('')}
        <p class="row">${S.app.about.links[`${p.id}-upload`] ? `<button class="primary" data-link="${esc(p.id)}-upload">Open ${esc(p.name.split(' ')[0])}</button>` : ''}
          <button data-act="show">Show the file</button>${S.app.mac ? '<button data-act="share" title="AirDrop it to your phone, or send it another way.">Send it to your phone</button>' : ''}</p>
        <p class="hint">This video is AI-made. ${esc(p.ai)}</p>
      </details>`).join('')}
    </section>` : ''}
    <section class="block" id="change" hidden></section>
    <section class="block" id="scenes" hidden></section>
    <section class="block" id="estimate" hidden></section>
    <section class="block" id="progress" hidden></section>
    ${!st.running && !has ? `<section class="block bad"><h2>The script was not written</h2>
      ${plain(st.error)}<pre>${esc(st.error || 'Nothing was logged.')}</pre>
      <p class="row"><button data-act="again">Start again</button><button class="quiet" data-act="trash">Delete</button></p></section>` : ''}
    ${st.error && has && !st.running ? `<section class="block bad"><h2>${st.error === 'stopped' ? 'Stopped' : st.job === 'revise' ? 'The change was not made' : 'It stopped before the end'}</h2>
      ${st.error === 'stopped' ? '<p>Nothing more is being spent. Everything made so far is kept, so carrying on does not pay for it twice.</p>'
        : `${plain(st.error)}<pre>${esc(st.error)}</pre>${st.job === 'revise' ? '<p>The script is as it was.</p>' : ''}`}</section>` : ''}
    <details class="log"><summary>What ezv printed</summary><pre id="log"></pre></details>
    <p class="row end"><span><button class="quiet" data-act="show">Open the folder</button><button class="quiet" data-act="plan">Open the plan file</button></span><button class="quiet" data-act="trash">Delete this video</button></p>
  </div>`;
  renderProgress();
  main.scrollTop = main.scrollHeight;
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
  p.innerHTML = `<h2>${st.job === 'revise' ? 'Rewriting the script' : has ? 'Making the video' : 'Writing the script'}</h2>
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
        Paid from your OpenRouter credit${S.credit ? `, which has $${esc(S.credit)} left` : ''}. <button class="quiet" data-link="credit">Add credit</button></p>`}
    ${said('✗') ? `<ul class="trouble">${said('✗')}</ul>` : ''}${said('!') ? `<ul class="notes">${said('!')}</ul>` : ''}
    <form id="budget" class="row"><label>Spend at most, $<input name="max" type="number" min="0.05" step="0.05" value="${esc(budget ?? '')}"></label><button>Set</button></form>
    <p class="row"><button class="primary" data-act="run" ${c.ok ? '' : 'disabled'}>${v.video ? 'Make the changes' : c.spent >= 0.05 && made ? 'Carry on' : 'Make the video'}</button><button class="quiet" data-act="check">Check again</button></p>
    <details><summary>The whole check</summary><pre>${esc(c.report)}</pre></details>`;
  main.scrollTop = main.scrollHeight;
}

// Changing a video that is written: say it in words (one small writing call), or edit the scenes by hand (free).
// Either way only what changed is made again, and its price is shown above the button that makes it.
function renderChange() {
  const { check: c, has, st } = S.v, box = $('#change');
  if (!box || !has || st.running) return;
  box.hidden = false;
  if (!can()) {
    box.innerHTML = `<h2>Change something</h2><p class="from">Changing a written video needs a newer ezv command line than ${esc(S.app.version || 'this one')}. <button data-view="settings">Update it in Settings</button></p>`;
    return;
  }
  box.innerHTML = `<h2>Change something</h2>
    <form id="revise"><textarea name="change" rows="2" required placeholder="Say what to change: make the opening shorter, set scene 3 at night, a calmer voice"></textarea>
      <p class="row"><button class="primary">Rewrite it</button><button type="button" data-act="scenes">Edit the scenes yourself</button>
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
        ${drawn ? `<label class="tick"><input type="checkbox" name="redo-${i}"> Make this ${s.show === 't2v' ? 'clip' : s.show === 'video' ? 'picture and its clip' : 'picture'} again from the same words</label>` : ''}</div>
    </fieldset>`;
  }).join('')}
      <p class="row"><button class="primary">Save the changes</button><button type="button" class="quiet" data-act="closeScenes">Close without saving</button></p>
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
  const paid = /^ok, /.test(d.openrouter || ''), refused = /401/.test(d.openrouter || '');
  const openrouter = `<li class="${paid ? 'ok' : 'miss'}"><b>OpenRouter</b><span>${
    paid ? `pays for every model: ${esc(d.openrouter.slice(4))}`
    : refused ? 'does not accept the key this computer holds' : d.key === 'set' ? 'signed in; the credit could not be read just now'
    : 'the account every model is paid from: pay as you go, no subscription'}</span>${
    paid ? '<button class="quiet" data-link="credit">Add credit</button>' : `<button data-act="login"${S.signin ? ' disabled' : ''}>Sign in</button>`}</li>`;
  const select = (name, items) => `<label>${cap(name === 'type' ? 'kind' : name === 'format' ? 'shape' : 'quality')}<select name="${name}">${Object.keys(items).map((k) =>
    `<option value="${esc(k)}"${k === o.defaults[name] ? ' selected' : ''}>${esc(cap(k))}</option>`).join('')}</select></label>`;
  main.innerHTML = `<div class="sheet-view">
    <h1>Settings</h1>
    <section><h2>What ezv needs</h2>
      <ul class="needs">
        <li class="${a.cli ? 'ok' : 'miss'}"><b>ezv command line</b><span>${a.cli ? `version ${esc(a.version || '?')}, at ${esc(a.cli)}` : 'does the work; this window is its face'}</span>${
          a.fixes.cli ? `<button data-fix="cli" class="${a.cli ? 'quiet' : ''}" title="Runs: ${esc(a.fixes.cli)}">${a.cli ? 'Update' : 'Install'}</button>`
          : a.fixes.uv ? `<button data-fix="uv" title="Runs: ${esc(a.fixes.uv)}">Install uv first</button>` : ''}</li>
        ${a.cli ? openrouter + NEEDS.map(([keys, name, note, fix]) => row(keys.every((k) => d[k] === 'ok'), name, note, fix, fix === 'renderer' ? '' : fix === 'node' || !a.mac ? fix : 'brew')).join('') : ''}
      </ul>
      <pre id="fixlog" hidden></pre>
    </section>
    ${a.cli ? `<section><h2>Your OpenRouter account</h2>
      <p>${d.key !== 'set' ? 'ezv pays every model from your own OpenRouter credit. Sign in, or make an account, in your browser: you choose there how much this computer may spend, and ezv never sees your password.'
        : paid ? 'This computer is signed in and OpenRouter accepts its key.'
        : refused ? '<b class="warn">This computer holds a key that OpenRouter does not accept.</b> Sign in again.' : 'This computer is signed in. The credit could not be read just now.'}
        The key OpenRouter makes is stored on this computer by ezv and sent only to openrouter.ai.</p>
      <p class="row" id="signin">${S.signin ? '<span class="live">Waiting for you in the browser</span><button data-act="cancelLogin">Cancel</button>'
        : `<button class="${d.key === 'set' ? '' : 'primary'}" data-act="login">${d.key === 'set' ? 'Sign in again' : 'Sign in with OpenRouter'}</button>${paid ? '<button class="quiet" data-link="credit">Add credit</button>' : ''}`}</p>
      <details${S.keyOpen ? ' open' : ''}><summary>Paste a key instead</summary>
        <form id="key" class="row"><input name="key" type="password" autocomplete="off" placeholder="${d.key === 'set' ? 'Paste a new key to replace it' : 'Paste your key'}" aria-label="OpenRouter key">
          <button>Save</button><button type="button" class="quiet" data-link="keys">Make a key by hand</button></form></details>
    </section>` : ''}
    ${o ? `<section><h2>New videos start as</h2><form id="defaults" class="shape">${select('type', o.types)}${select('format', o.formats)}${select('mode', o.modes)}</form></section>` : ''}
    <section><h2>Where videos are kept</h2>
      <p class="path">${esc(a.workdir)}</p>
      <p class="row"><button data-act="folder">Change</button><button class="quiet" data-act="videos">Open</button></p>
    </section>
  </div>`;
}

async function fix(name) {
  if (S.busy || !(await ezv.confirm('Run this on your computer?', S.app.fixes[name], 'Run it'))) return;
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
      There is no ezv account. Your key and your videos stay on this computer; paid work goes to OpenRouter with your own key.</p>
    <p class="row"><button class="primary" data-link="repo">Source on GitHub</button><button data-link="issues">Report a problem</button><button class="quiet" data-link="licence">MIT licence</button></p>
    <h2>Built on</h2>
    <p>Every model is called through OpenRouter and paid from your credit there. Remotion and ffmpeg do the edit,
      yt-dlp fetches openly licensed footage, uv installs the command line, Electron draws this window.</p>
    <p class="row">${[['openrouter', 'OpenRouter'], ['remotion', 'Remotion'], ['ffmpeg', 'ffmpeg'], ['yt-dlp', 'yt-dlp'], ['uv', 'uv'], ['electron', 'Electron']]
      .map(([k, name]) => `<button class="quiet" data-link="${k}">${name}</button>`).join('')}</p>
    <p class="versions">App ${esc(a.app)}${a.version ? `, ezv ${esc(a.version)}` : ''}. Made by Robert Schmidt.</p>
    <p class="row versions" id="updates">${updateLine()}</p>
  </div>`;
}

// ---- everything that can be clicked
const ACTS = {
  unclip: () => { $('#page').classList.remove('clipped'); document.querySelector('[data-act=unclip]').remove(); },
  plan: () => ezv.open('plan', S.slug),
  show: () => ezv.open('show', S.slug),
  videos: () => ezv.open('videos'),
  check: () => estimate(),
  again: () => { S.draft = { idea: S.pending?.idea || '' }; show('new'); },
  run: async () => {
    const { left, video, check } = S.v, verb = video ? 'Make the changes' : 'Make the video';
    if (!(await pay(left, verb, check?.budget ? `It cannot go over the ${money(check.budget)} you allowed for this video.` : ''))) return;
    await tool('ezv_run', { slug: S.slug, wait_seconds: 0 });
    refreshVideo();
  },
  scenes: () => renderScenes(),
  said: () => { const open = !$('#said').classList.toggle('clamp'); $('[data-act=said]').textContent = open ? 'Show less' : 'Show all of it'; },
  share: () => ezv.open('share', S.slug),
  closeScenes: () => { $('#scenes').hidden = true; $('#scenes').innerHTML = ''; },
  login: async () => {
    if (S.signin) return;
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
  undo: async () => { await tool('ezv_undo', { slug: S.slug }); toast('The script from before the last change is back. Undo again to return to the change.'); refreshVideo(true); },
  render: async () => { await tool('ezv_run', { slug: S.slug, stages: ['render'], wait_seconds: 0 }); refreshVideo(); },
  stop: async () => { await tool('ezv_stop', { slug: S.slug }); refreshVideo(); },
  trash: async () => { if (await ezv.trash(S.slug, S.v?.plan?.title)) { await refreshList(); show('new'); } },
  folder: async () => { if (await ezv.chooseFolder()) { await reload(); renderSettings(); } },
  update: () => ezv.update('install'),
  checkUpdate: () => ezv.update('check'),
};

document.addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b || b.disabled) return;
  const d = b.dataset;
  if (d.view) show(d.view);
  else if (d.slug) show('video', d.slug);
  else if (d.link) ezv.open('link', d.link);
  else if (d.fix) fix(d.fix);
  else if (d.copy) {
    const [i, j] = d.copy.split('.');
    ezv.copy(S.v.post.places[i].fields[j][1]).then(() => { b.textContent = 'Copied'; setTimeout(() => { b.textContent = 'Copy'; }, 2500); });
  }
  else if (d.idea) { $('#idea').idea.value = d.idea; $('#idea').idea.focus(); shape(); } else if (d.act) Promise.resolve(ACTS[d.act]()).catch(() => {});
  else if (b.id === 'new') show('new');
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
    if (!change || !(await pay(S.v.check?.revise_usd, 'Rewrite the script', 'Nothing else is made yet: you see what changed, and what making it again costs, first.'))) return;
    await tool('ezv_revise', { slug: S.slug, change, wait_seconds: 0 });
    refreshVideo();
  } else if (f.id === 'edit') saveScenes(f).catch(() => {});
  else if (f.id === 'key') {
    const r = await ezv.setKey(f.key.value);
    f.key.value = '';
    if (!r.ok) return toast(r.error);
    S.keyOpen = true;
    await reload();
    renderSettings();
    toast('Key saved.');
  }
});

document.addEventListener('change', async (e) => {
  const f = e.target.form;
  if (f?.id === 'idea') shape();
  if (f?.id === 'defaults') {
    const r = await ezv.defaults({ mode: f.mode.value, format: f.format.value, type: f.type.value });
    if (!r.ok) return toast(r.error);
    S.options = await ezv.tool('ezv_options').catch(() => S.options);
    S.draft = {};
  }
});
document.addEventListener('input', (e) => {
  if (e.target.form?.id !== 'idea') return;
  S.draft[e.target.name] = e.target.value;
  if (e.target.name === 'idea') { clearTimeout(shape.t); shape.t = setTimeout(shape, 500); }
});

// a script or a brief kept in a text file can be dropped on the box
document.addEventListener('dragover', (e) => { if (e.target.closest?.('#idea textarea')) e.preventDefault(); });
document.addEventListener('drop', async (e) => {
  const box = e.target.closest?.('#idea textarea'), f = e.dataTransfer?.files?.[0];
  if (!box || !f) return;
  e.preventDefault();
  if (f.size > 200000 || !(f.type.startsWith('text/') || /\.(txt|md|markdown|fountain)$/i.test(f.name))) return toast('That is not a plain text file. A .txt or .md file up to 200 KB can be dropped here.');
  box.value = (await f.text()).trim();
  box.dispatchEvent(new Event('input', { bubbles: true }));
});

document.addEventListener('keydown', (e) => {
  const mod = e.metaKey || e.ctrlKey;
  if (mod && e.key === 'n') { e.preventDefault(); show('new'); }
  if (mod && e.key === ',') { e.preventDefault(); show('settings'); }
  if (mod && e.key === 'Enter' && e.target.form?.id === 'idea') { e.preventDefault(); start('script').catch(() => {}); }
});

ezv.onUpdate(update);
ezv.onLog((line) => { const l = $('#fixlog'); if (l) { l.textContent += line + '\n'; l.scrollTop = l.scrollHeight; } });

reload().then(() => show(S.app.cli && S.options ? 'new' : 'settings')).catch((e) => { main.textContent = words(e); });
