// Universes: the rules, the look and the cast that several videos (episodes) share. Loaded after app.js, whose helpers it uses.
// Like there, nothing here knows how a face is drawn or a story written: every button is an `ezv mcp` tool call.
const many = () => cli(0, 9);  // universes arrived in ezv 0.9.0
const WORLDS = [  // three to start from, as different as they can be; a click fills the form
  { name: 'Night Shift', type: 'comedy', story: 'alone', look: 'stop-motion clay miniature, soft practical light, visible fingerprints in the clay',
    rules: 'A petrol station on a road nobody uses. The customers are ghosts and never know it; the staff are too polite to say. Deadpan and kind, never gory. Every episode is one night and ends at sunrise.' },
  { name: 'Tiny Detectives', type: 'story', story: 'continues', look: 'warm hand-painted storybook, big shadows, low camera at floor height',
    rules: 'Two mice solve crimes in a flat while the humans sleep. To them a stolen crumb is a bank robbery. Every clue can be spotted by the viewer. Somebody bigger is behind it all, and each case brings them a step closer.' },
  { name: 'Kitchen Physics', type: 'explainer', story: 'alone', look: 'bright natural kitchen, macro lens, shallow depth of field, morning light',
    rules: 'One law of physics per episode, shown with what is in the kitchen. One of them asks, the other answers by doing it, never by lecturing. Everything said is true. It ends with something to try at home.' },
];
const AGES = [['8', 'As a child'], ['16', 'As a teenager'], ['45', 'At 45'], ['75', 'Very old']];
const TALK = { '': 'By quality', lipsync: 'Lip-synced', acted: 'Acted', still: 'Moving picture' };
const pitching = (u) => u.job?.[1] === 'pitch';  // else the job draws somebody
const face = (u, c, ref = c.ref) => media(u.slug, ref);

// ---- the sidebar: a universe opens to its episodes, the newest first
const opened = () => new Set(JSON.parse(localStorage.getItem('open') || '[]'));
function unfold(slug, on = true) {
  if (!slug) return;
  const o = opened();
  o[on ? 'add' : 'delete'](slug);
  localStorage.setItem('open', JSON.stringify([...o]));
}
function sideUniverse(u, eps, row) {
  const open = opened().has(u.slug), working = eps.some((v) => v.running), on = S.view === 'universe' && S.slug === u.slug;
  return `<section class="uni">
    <div class="unirow${on ? ' on' : ''}">
      <button class="fold" data-fold="${esc(u.slug)}" aria-expanded="${open}" aria-controls="eps-${esc(u.slug)}" aria-label="Episodes of ${esc(u.name)}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg></button>
      <button class="vid" data-universe="${esc(u.slug)}" title="${esc(u.name)}">
        <span class="faces n${Math.min(u.faces.length, 4)}">${u.faces.map((f) => `<img src="${esc(media(u.slug, f))}" alt="" loading="lazy">`).join('')}</span>
        <span class="t">${esc(u.name)}</span><span class="s${working && !open ? ' run' : ''}">${working && !open ? 'Working' : eps.length ? `${eps.length} episode${eps.length > 1 ? 's' : ''}` : 'No episodes yet'}</span></button>
    </div>
    <div class="eps" id="eps-${esc(u.slug)}"${open ? '' : ' hidden'}>${[...eps].sort((a, b) => (b.episode || 0) - (a.episode || 0)).map(row).join('')}
      <button class="quiet neweps" data-next="${esc(u.slug)}">New episode</button></div>
  </section>`;
}

// ---- starting one, and changing it: the same form
function universeForm(u) {
  const o = S.options, d = u || {}, set = d.settings || {};
  const pick = (name, items, label, was) => `<label>${label}<select name="${name}">${Object.entries(items).map(([k, t]) => `<option value="${esc(k)}"${k === was ? ' selected' : ''}>${esc(t)}</option>`).join('')}</select></label>`;
  const names = (x) => Object.fromEntries(Object.keys(x).filter((k) => k !== 'auto').map((k) => [k, cap(k)]));
  return `<form id="universe" class="stack">
    <label>Name<input name="name" required maxlength="80" value="${esc(d.name || '')}" placeholder="Night Shift"${u ? '' : ' autofocus'}></label>
    <label>What it is, and its rules<textarea name="rules" rows="5" placeholder="What it is about, the tone, what always happens and what never does. Every episode is written by these rules.">${esc(d.rules || '')}</textarea></label>
    <label>The look of every picture<textarea name="look" rows="1" placeholder="${u ? '' : 'Leave it empty and ezv picks one, which then stays'}"${u ? ' required' : ''}>${esc(d.look || '')}</textarea></label>
    ${u && Object.keys(u.characters).length ? '<p class="hint">A new look is for the pictures still to come: the portraits of the cast stay as they are.</p>' : ''}
    <fieldset class="choice"><legend>The episodes</legend>
      <label class="opt"><input type="radio" name="story" value="alone"${d.story === 'continues' ? '' : ' checked'}> <span>Stand on their own, in any order</span></label>
      <label class="opt"><input type="radio" name="story" value="continues"${d.story === 'continues' ? ' checked' : ''}> <span>Tell one story: each carries on from the ones before it</span></label></fieldset>
    <div class="shape">${pick('type', names(o.types), 'Kind', d.type || 'story')}${pick('format', names(o.formats), 'Shape', d.format || o.defaults.format)}${pick('mode', names(o.modes), 'Quality', d.mode || o.defaults.mode)}
      ${pick('talk', TALK, 'How they talk', set.talk || '')}
      ${u ? pick('voice', Object.fromEntries(Object.entries(o.voices).map(([k, t]) => [k, `${cap(k)}: ${t}`])), 'Narrator', d.voice) : ''}
      <label>Length, seconds<input name="length" type="number" min="8" max="1200" value="${esc(set.length || '')}" placeholder="by shape"></label>
      ${cli(0, 10) ? `<label>Spend in all, $<input name="limit" type="number" min="0" step="any" value="${esc(d.own_limit || '')}" placeholder="${S.spend?.limits.universe ? `${money(S.spend.limits.universe)}, as set` : 'no limit'}"></label>` : ''}
      <label>Spend per episode, $<input name="max_cost" type="number" min="0.05" step="0.05" value="${esc(set.max_cost || '')}" placeholder="by quality"></label>
      ${u ? `<label>Spend on the cast, $<input name="budget" type="number" min="0.05" step="0.05" required value="${esc(d.budget)}"></label>` : ''}</div>
    <p class="hint">How they talk: lip-synced keeps each voice the same in every episode. Acted films a whole exchange in one take, with the best acting, but voices can differ from one episode to the next. Moving picture is the cheapest: their portrait moves while the voice speaks.${cli(0, 10) ? ' Spend in all counts the cast and every episode together.' : ''}</p>
    <p class="row"><button class="primary">${u ? 'Save the changes' : 'Create it'}</button>${u ? '<button type="button" class="quiet" data-act="closeUniverse">Close</button>' : ''}</p>
    <p class="hint">${u ? 'Free. It counts from the next episode on; what is already written stays as it is.' : 'Free. You add the characters next, and can change all of this later.'}</p>
  </form>`;
}
function renderNewUniverse() {
  if (!S.options) return show('settings');
  main.innerHTML = `<div class="start wide"><h1>Create a universe</h1>
    <p class="lead">The rules, the look and the people your videos share. Write it once, then every episode starts from it.</p>
    <p class="ideas"><span class="hint">Start from an example:</span>${WORLDS.map((w, i) => `<button class="quiet" data-world="${i}">${esc(w.name)}</button>`).join('')}</p>
    ${universeForm()}</div>`;
}
async function saveUniverse(f) {
  const v = Object.fromEntries(['name', 'rules', 'look', 'story', 'type', 'format', 'mode', 'voice', 'budget', 'talk', 'length', 'max_cost'].filter((k) => f[k]).map((k) => [k, f[k].value.trim()]));
  // the limit on all of it is the person's own to set: a command, which no AI program connected to ezv has
  const limit = async (slug) => { const r = await ezv.universeLimit(slug, f.limit.value || '0'); if (!r.ok) toast(r.error, true); return r.ok; };
  if (S.u) {
    if (f.limit && +f.limit.value !== +(S.u.own_limit || 0) && !(await limit(S.u.slug))) return;
    S.u = await tool('ezv_universe', { slug: S.u.slug, change: v });
    toast('Saved, for the episodes to come.');
    refreshList();
    return renderUniverse();
  }
  const { talk, length, max_cost, ...rest } = v, settings = { ...(talk && { talk }), ...(length && { length: +length }), ...(max_cost && { max_cost: +max_cost }) };
  const u = await tool('ezv_universe', { ...rest, settings });
  if (+f.limit?.value) await limit(u.slug);
  await refreshList();
  show('universe', u.slug);
}

// ---- one universe: what it is, who is in it, the next episode, the episodes so far
async function openUniverse() {
  const slug = S.slug;
  main.innerHTML = '<div class="thread"><p class="live">Opening</p></div>';
  const u = await ezv.tool('ezv_universe', { slug }).catch((e) => ({ gone: words(e) }));
  if (S.view !== 'universe' || S.slug !== slug) return;
  if (u.gone) { main.innerHTML = `<div class="thread"><section class="block bad"><h2>This universe cannot be opened</h2><p>${esc(u.gone)}</p></section></div>`; return; }
  S.u = u;
  renderUniverse();
  if (u.running) S.timer = setTimeout(watch, 1500);
}
const quality = (u) => [cap(u.type), cap(u.format), `${cap(u.mode)} quality`, u.story === 'continues' ? 'One continuing story' : 'Episodes stand alone'];
const costs = (u) => [u.spent_usd >= 0.005 ? `${money(u.spent_usd)} spent on the cast` : '', u.limit ? `${money(u.total_usd)} of ${money(u.limit)} in all` : u.total_usd >= u.spent_usd + 0.005 ? `${money(u.total_usd)} in all` : ''].filter(Boolean).join(', ');
function renderUniverse() {
  const u = S.u, long = u.rules.length > 420 || u.rules.split('\n').length > 6;
  draft(u.slug);
  main.innerHTML = `<div class="thread universe">
    <header class="head">
      <h1>${esc(u.name)}</h1>
      <p class="tags">${quality(u).map((t) => `<span>${esc(t)}</span>`).join('')}<span class="spent" title="Paid from your ${esc(purse())} credit. The cast: portraits and ideas">${costs(u)}</span></p>
      ${u.rules ? `<p class="rules${long ? ' clamp' : ''}" id="said">${esc(u.rules)}</p>` : ''}
      <p class="from">The look: ${esc(u.look)}.</p>
      <p class="row">${long ? '<button class="quiet" data-act="said">Show all of it</button>' : ''}<button data-act="editUniverse">Change the rules, the look or the defaults</button></p>
    </header>
    <section class="block" id="edituniverse" hidden></section>
    <section class="block"><h2>The cast</h2><p class="hint" id="casthint"></p><div class="cast" id="cast"></div></section>
    <section class="block composer"><h2 id="nexth"></h2>${notReady()}${ideaForm(u)}<div id="pitches"></div></section>
    <section class="block" id="episodes"></section>
    <p class="row end"><span><button class="quiet" data-act="show">Open the folder</button></span><button class="danger" data-act="trashUniverse">Delete this universe</button></p>
  </div>`;
  fillCast();
  fillPitches();
  fillEpisodes();
  readyForm();
}
// a version of someone at another age stands right after them
const inOrder = (u) => Object.entries(u.characters).filter(([, c]) => !c.of || !u.characters[c.of]).flatMap(([k, c]) => [[k, c], ...Object.entries(u.characters).filter(([, x]) => x.of === k)]);
function fillCast() {
  const u = S.u, picked = (S.draft.cast = (S.draft.cast || []).filter((k) => u.characters[k])), all = inOrder(u);
  $('#cast').innerHTML = all.map(([k, c]) => `<div class="face${picked.includes(k) ? ' in' : ''}">
      <button class="pic" data-pickchar="${esc(k)}" aria-pressed="${picked.includes(k)}" title="${picked.includes(k) ? 'Leave them out of the next episode' : 'Put them in the next episode'}"><img src="${esc(face(u, c))}" alt="${esc(c.name)}: ${esc(c.look)}"></button>
      <b>${esc(c.name)}</b><span class="s">${esc(c.role || cap(c.voice))}${c.episodes ? `, in ${c.episodes} episode${c.episodes > 1 ? 's' : ''}` : ''}</span>
      <button class="small" data-char="${esc(k)}" aria-label="${c.locked ? 'About' : 'Change'} ${esc(c.name)}">${c.locked ? 'About them' : 'Change'}</button></div>`).join('')
    + `<button class="face add" data-char=""><i aria-hidden="true">+</i><b>${all.length ? 'Add a character' : 'Add the first character'}</b><span class="s">From words, or from a photo</span></button>`;
  $('#casthint').textContent = !all.length ? 'Everyone here keeps their face, clothes and voice in every episode.' : 'Click a face to put them in the next episode. Pick nobody, and the story takes whoever it needs.';
  const names = picked.map((k) => u.characters[k].name);
  $('#who').innerHTML = !all.length ? 'Nobody lives here yet: ezv makes up the people of this episode, for this episode only.'
    : names.length ? `With ${picked.map((k) => `<span class="chip"><img src="${esc(face(u, u.characters[k]))}" alt="">${esc(u.characters[k].name)}<button type="button" class="quiet x" data-pickchar="${esc(k)}" aria-label="Leave ${esc(u.characters[k].name)} out">×</button></span>`).join('')}`
      : 'With whoever the story needs. Click faces above to choose.';
}
function fillPitches() {
  const u = S.u, busy = u.running && pitching(u), failed = u.error && pitching(u);
  $('#pitches').innerHTML = `<h3>Or start from an idea</h3><p class="row"><button data-act="pitch" ${u.running || problems().length ? 'disabled' : ''}>${u.pitches?.length ? 'Pitch three other ideas' : 'Pitch me three ideas'}</button>
      ${busy ? '<span class="live">Thinking them up</span>' : `<span class="hint">${cap(about(u.usd.pitch))}. From the rules, the people you picked and what happened before.</span>`}</p>
    ${failed ? trouble(u) : ''}
    ${u.pitches?.length && !busy ? `<div class="pitches">${u.pitches.map((p, i) => `<button data-pitch="${i}"><b>${esc(p.title)}</b><span>${esc(p.idea)}</span>
      <span class="chips">${p.cast.filter((k) => u.characters[k]).map((k) => `<img src="${esc(face(u, u.characters[k]))}" alt="${esc(u.characters[k].name)}" title="${esc(u.characters[k].name)}">`).join('')}</span></button>`).join('')}</div>` : ''}`;
}
const trouble = (u) => `<div class="block bad">${u.blocked ? `<p><b>${esc(u.blocked.title)}.</b> ${coded(u.blocked.fix)}</p>` : plain(u.error)}<pre>${esc(u.error)}</pre></div>`;
function fillEpisodes() {
  const u = S.u, eps = S.videos.filter((v) => v.universe === u.slug).sort((a, b) => (b.episode || 0) - (a.episode || 0));
  $('#nexth').textContent = `Episode ${Math.max(0, ...eps.map((v) => v.episode || 0)) + 1}`;
  $('#episodes').innerHTML = eps.length ? `<h2>So far</h2><div class="shelf">${eps.map((v) => `<button data-slug="${esc(v.slug)}">
      ${v.thumb ? `<img src="${esc(media(v.slug, v.thumb))}" alt="" loading="lazy">` : '<i></i>'}<b>${esc(v.episode)}. ${esc(v.title || v.slug)}</b>
      <span class="s">${v.running ? 'Working' : v.blocked ? 'Paused' : v.error ? 'Stopped' : v.stage === 'done' ? money(v.spent_usd) : v.stage === 'questions' ? 'Waiting for your answers' : 'Script ready'}</span></button>`).join('')}</div>` : '';
}

// a portrait or ideas under way: only the parts that show them are drawn again, so what is being typed is left alone
async function watch() {
  const slug = S.slug, was = S.u;
  const u = await ezv.tool('ezv_universe', { slug }).catch(() => null);
  if (S.view !== 'universe' || S.slug !== slug || S.u !== was) return;
  clearTimeout(S.timer);
  if (!u) { S.timer = setTimeout(watch, 4000); return; }
  S.u = u;
  if (u.running) S.timer = setTimeout(watch, 1500);
  if (u.running && was.running) return;
  if (!u.running) { balance(); refreshList().then(() => { if (S.u === u) fillEpisodes(); }); }
  const made = Object.keys(u.characters).find((k) => !was.characters[k]);
  fillCast();
  fillPitches();
  document.querySelector('.universe .spent').textContent = costs(u);
  if ($('#char').open) { if (made) S.ch = { id: made }; casting(); } else if (made) toast(`${u.characters[made].name} is in the cast.`);
}
async function began(call) {  // a paid job of the universe: started, then watched
  await call;
  S.u = await tool('ezv_universe', { slug: S.u.slug });
  clearTimeout(S.timer);
  S.timer = setTimeout(watch, 1200);
}

// ---- the casting window: a new character, or one that exists
function casting() {
  const u = S.u, ch = S.ch, c = u.characters[ch.id], box = $('#char'), price = about(u.usd.draw), busy = u.running, drawing = busy && !pitching(u);
  const failed = !busy && u.error && ch.asked && !pitching(u) ? trouble(u) : '', off = busy ? 'disabled' : '';
  if (!c) {
    box.innerHTML = `<h2 id="char-h">Who joins ${esc(u.name)}?</h2>
      <form id="newchar" class="stack">
        <label>Name<input name="name" required maxlength="60" value="${esc(ch.name || '')}" ${off}></label>
        <label>Who they are and how they look<textarea name="look" rows="3" ${ch.photo ? '' : 'required'} ${off} placeholder="${ch.photo ? 'Optional: what to change or add, a uniform, a hat' : 'A tired cashier in her thirties, short black bob, mustard cardigan, always chewing a pen'}">${esc(ch.look || '')}</textarea></label>
        <input type="file" id="photo" accept="image/jpeg,image/png,image/webp" hidden>
        ${ch.photo ? `<div class="photo"><img src="${esc(ch.photo.url)}" alt="Your photo"><div>
            <label class="opt"><input type="radio" name="how" value="draw" ${off}${ch.how === 'photo' ? '' : ' checked'}> <span>Draw them in the look of ${esc(u.name)}</span></label>
            <label class="opt"><input type="radio" name="how" value="photo" ${off}${ch.how === 'photo' ? ' checked' : ''}> <span>Use the photo itself as their portrait</span></label>
            <label class="tick"><input type="checkbox" name="agreed" required ${off}${ch.agreed ? ' checked' : ''}> <span>This is me, someone who agreed to be in my videos, or not a real person</span></label>
            <button type="button" class="quiet small" data-act="dropPhoto" ${off}>Remove the photo</button></div></div>
          <p class="hint">They speak in one of ezv’s own voices, never in a copy of theirs. The photo is sent to the models that draw them, through ${purse() === 'own' ? 'OpenRouter' : purse()}, and nowhere else.</p>`
          : `<button type="button" class="drop" data-act="pickPhoto" ${off}>Or start from a portrait photo: drop it here, or click to choose one</button>`}
        ${failed}
        <p class="row"><button class="primary" ${off}>${ch.photo && ch.how === 'photo' ? 'Add them' : 'Draw them'}</button><button type="button" class="quiet" data-act="closeChar">${drawing ? 'Close, it carries on' : 'Cancel'}</button>
          ${drawing ? '<span class="live">Drawing, about half a minute</span>' : `<span class="hint">${ch.photo && ch.how === 'photo' ? 'Under $0.01: a look at the photo, to put it into words.' : `${cap(price)}. You can have it changed until it is right.`}</span>`}</p>
      </form>`;
  } else {
    const aged = c.of && u.characters[c.of], voices = Object.entries(S.options.voices);
    box.innerHTML = `<div class="who2">
      <div><div class="portrait${drawing ? ' busy' : ''}"><img src="${esc(face(u, c))}" alt="${esc(c.look)}">${drawing ? '<span class="live">Drawing</span>' : ''}</div>
        ${!c.locked && c.tries.length > 1 ? `<p class="tries" aria-label="Earlier portraits">${c.tries.map((t, i) => `<button data-try="${i}" ${off} class="${t.ref === c.ref ? 'on' : ''}" title="${esc(t.asked || 'The first one')}" aria-label="Portrait ${i + 1}: ${esc(t.asked || 'the first one')}"><img src="${esc(face(u, c, t.ref))}" alt=""></button>`).join('')}</p>` : ''}</div>
      <div class="stack">
        <h2 id="char-h">${esc(c.name)}</h2>
        <p class="from">${esc(c.look)}</p>
        ${aged ? `<p class="from">${esc(aged.name)} at another age.</p>` : ''}
        ${c.locked ? `<p><b>${esc(c.name)} is in “${esc(c.locked)}”, which is already made, so they stay as they are.</b> ${aged ? '' : 'You can still make them older or younger: that is a new character.'}</p>
          <p class="from">Voice: ${esc(cap(c.voice))}, ${esc(S.options.voices[c.voice] || '')}. ${esc(cap(c.delivery))}.</p>`
        : `<form id="redraw" class="stack part"><label>What to change<textarea name="change" rows="2" required ${off} placeholder="Longer hair, a red scarf, friendlier">${esc(ch.change || '')}</textarea></label>
            <p class="row"><button class="primary" ${off}>Draw them again</button><span class="hint">${cap(price)}. Earlier portraits are kept.</span></p></form>
          <form id="details" class="stack part"><div class="shape"><label>Name<input name="name" required maxlength="60" value="${esc(c.name)}" ${off}></label><label>What they are here<input name="role" value="${esc(c.role || '')}" placeholder="Cashier, the new one" ${off}></label></div>
            <div class="shape"><label>Voice<select name="voice" ${off}>${voices.map(([k, t]) => `<option value="${esc(k)}"${k === c.voice ? ' selected' : ''}>${esc(cap(k))}: ${esc(t)}</option>`).join('')}</select></label>
            <label>How they speak<input name="delivery" value="${esc(c.delivery)}" ${off}></label></div>
            <p class="row"><button ${off}>Save the details</button></p></form>`}
        ${c.of ? '' : `<form id="age" class="stack part"><h3>At another age</h3><p class="row">${AGES.map(([n, t]) => `<button type="button" data-age="${n}" ${off}>${t}</button>`).join('')}
            <label class="years">or, years<input name="age" type="number" min="3" max="110" required ${off}></label><button ${off}>Make it</button></p>
            <p class="hint">${cap(price)}. The same person as a new character; ${esc(c.name)} stays.</p></form>`}
        ${failed}
        <p class="row end"><button class="quiet" data-act="closeChar">${drawing ? 'Close, it carries on' : 'Close'}</button>${c.locked ? '' : `<button class="danger" data-act="removeChar" ${off}>Remove ${esc(c.name)}</button>`}</p>
      </div></div>`;
  }
  if (!box.open) box.showModal();
}
async function closeChar() {
  const f = $('#newchar'), typed = f ? !S.u.running && !!(f.name.value.trim() || f.look.value.trim() || S.ch.photo) : [$('#redraw'), $('#details')].some(touched);
  if (!typed || await discard()) $('#char').close();
}
function openChar(id) { S.ch = { id: id || null }; casting(); }
async function drawChar(args, verb, more) {
  if (!(await pay(args.as_is ? 0.003 : S.u.usd.draw, verb, more, S.u.by?.[args.as_is ? 'pitch' : 'draw']))) return;
  S.ch.asked = true;
  await began(tool('ezv_character', { universe: S.u.slug, wait_seconds: 0, ...args }));
  casting();
  fillPitches();
}
const makeAge = (age) => drawChar({ id: S.ch.id, age: String(age) }, `Draw ${S.u.characters[S.ch.id].name} at ${age}`, 'It is a new character; the one you have stays as it is.');
function takePhoto(f) {
  if (!f || KIND(f) !== 'picture') return toast('A portrait is a picture: jpg, png or webp.');
  const el = $('#newchar');
  if (S.ch.photo) URL.revokeObjectURL(S.ch.photo.url);
  S.ch = { ...S.ch, name: el.name.value, look: el.look.value, photo: { path: ezv.pathOf(f), url: URL.createObjectURL(f) }, agreed: false };  // another photo, another yes
  casting();
}

// ---- an episode's page: where it belongs, and who is in it
function crumb(w, slug) {
  const here = S.universes.some((u) => u.slug === w.slug);
  return `<p class="crumb">${here ? `<button class="quiet" data-universe="${esc(w.slug)}">${esc(w.name)}</button>` : `<span>${esc(w.name)}</span>`}<span>Episode ${esc(w.episode)}</span>
    <span class="chips">${Object.entries(S.v.plan.characters || {}).filter(([k]) => w.cast[k]).map(([, c]) => `<img src="${esc(media(slug, c.ref))}" alt="${esc(c.name)}" title="${esc(c.name)}">`).join('')}</span></p>`;
}

// ---- everything that can be clicked, dropped or sent here
Object.assign(ACTS, {
  editUniverse: () => { const box = $('#edituniverse'); if (!box.hidden) return box.scrollIntoView({ block: 'start' }); box.hidden = false; box.innerHTML = `<h2>The rules, the look and the defaults</h2>${universeForm(S.u)}`; box.scrollIntoView({ block: 'start' }); },
  closeUniverse: async () => { if (!(await leave('#universe'))) return; $('#edituniverse').hidden = true; $('#edituniverse').innerHTML = ''; },
  trashUniverse: async () => {
    const { slug, name, episodes } = S.u;
    if (!(await ask(`Move “${name}” to the Trash?`, `Its rules and its cast go to the Trash. ${episodes.length ? 'Its episodes stay, as videos of their own.' : 'It has no episodes yet.'}`, 'Move to Trash', { tone: 'bad' }))) return;
    if (await bin(slug)) delete S.drafts[slug];
  },
  pitch: async () => {
    if (!(await pay(S.u.usd.pitch, 'Pitch three ideas', 'You pick one, change it as you like, and see the price of its script before it is written.', S.u.by?.pitch))) return;
    const cast = S.draft.cast || [];
    await began(tool('ezv_pitch', { universe: S.u.slug, wait_seconds: 0, ...(cast.length ? { cast } : {}) }));
    fillPitches();
  },
  closeChar,
  pickPhoto: () => $('#photo').click(),
  dropPhoto: () => { const f = $('#newchar'); URL.revokeObjectURL(S.ch.photo.url); S.ch = { ...S.ch, name: f.name.value, look: f.look.value, photo: null, how: '', agreed: false }; casting(); },
  removeChar: async () => {
    const c = S.u.characters[S.ch.id];
    if (!(await ask(`Remove ${c.name} from ${S.u.name}?`, 'No episode has been made with them. What their portrait cost is not given back.', 'Remove', { tone: 'bad' }))) return;
    S.u = await tool('ezv_recast', { universe: S.u.slug, id: S.ch.id, remove: true });
    $('#char').close();
    fillCast();
    refreshList();
  },
});
document.addEventListener('click', (e) => {
  const b = e.target.closest('button');
  if (!b || b.disabled) return;
  const d = b.dataset;
  if (d.fold) { unfold(d.fold, b.getAttribute('aria-expanded') !== 'true'); renderSide(); document.querySelector(`[data-fold="${CSS.escape(d.fold)}"]`)?.focus(); }
  else if (d.next) { if (S.view === 'universe' && S.slug === d.next) nextEpisode(); else { go('universe', d.next); until(() => $('#idea') && S.slug === d.next).then(nextEpisode); } }
  else if (d.world) {
    const f = $('#universe'), w = WORLDS[+d.world], own = ['name', 'rules', 'look'];
    replaces(own.map((k) => f[k].value), WORLDS.flatMap((x) => own.map((k) => x[k]))).then((yes) => { if (yes) { for (const k of [...own, 'type', 'story']) f[k].value = w[k]; f.name.focus(); } });
  }
  else if (d.pickchar) {
    const at = S.draft.cast.indexOf(d.pickchar);
    if (at < 0) S.draft.cast.push(d.pickchar); else S.draft.cast.splice(at, 1);
    fillCast();
    document.querySelector(`.pic[data-pickchar="${CSS.escape(d.pickchar)}"]`)?.focus();
  } else if (d.char !== undefined) openChar(d.char);
  else if (d.try) tool('ezv_recast', { universe: S.u.slug, id: S.ch.id, pick: +d.try }).then((u) => { S.u = u; casting(); fillCast(); }).catch(() => {});
  else if (d.age) makeAge(d.age).catch(() => {});
  else if (d.pitch) {
    const p = S.u.pitches[+d.pitch], f = $('#idea'), said = (x) => `${x.title}. ${x.idea}`;
    replaces([f.idea.value], S.u.pitches.map(said)).then((yes) => {
      if (!yes) return;
      f.idea.value = S.draft.idea = said(p);
      S.draft.cast = p.cast.filter((k) => S.u.characters[k]);
      fillCast();
      shape();
      f.idea.focus();
    });
  }
});
const until = async (cond) => { for (let i = 0; i < 100 && !cond(); i++) await new Promise((r) => setTimeout(r, 50)); };
const nextEpisode = () => { $('.composer')?.scrollIntoView({ block: 'center' }); $('#idea textarea')?.focus({ preventScroll: true }); };
document.addEventListener('submit', (e) => {
  const f = e.target, v = (k) => f[k].value.trim();
  if (f.id === 'universe') saveUniverse(f).catch(() => {});
  else if (f.id === 'newchar') {
    const { photo } = S.ch, as_is = !!photo && f.how.value === 'photo';
    S.ch = { ...S.ch, name: v('name'), look: v('look'), how: photo ? f.how.value : '', agreed: photo ? f.agreed.checked : false };
    drawChar({ name: v('name'), look: v('look'), ...(photo ? { photo: photo.path, agreed: f.agreed.checked, as_is } : {}) }, as_is ? `Add ${v('name')}` : `Draw ${v('name')}`,
      as_is ? 'The photo is the portrait; a model looks at it once, to put it into words.' : 'You can have them drawn again, and changed, until an episode is made with them.').catch(() => {});
  } else if (f.id === 'redraw') { S.ch.change = v('change'); drawChar({ id: S.ch.id, change: v('change') }, 'Draw them again', 'The portrait you have now is kept, and going back to it is free.').then(() => { S.ch.change = ''; }).catch(() => {}); }
  else if (f.id === 'age') makeAge(v('age')).catch(() => {});
  else if (f.id === 'details') {
    tool('ezv_recast', { universe: S.u.slug, id: S.ch.id, change: Object.fromEntries(['name', 'role', 'voice', 'delivery'].map((k) => [k, v(k)])) })
      .then((u) => { S.u = u; casting(); fillCast(); toast('Saved.'); }).catch(() => {});
  }
});
document.addEventListener('change', (e) => {
  if (e.target.id === 'photo') takePhoto(e.target.files[0]);
  else if (e.target.name === 'how') { const f = e.target.form; S.ch = { ...S.ch, name: f.name.value, look: f.look.value, how: e.target.value, agreed: f.agreed.checked }; casting(); }
});
document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !e.isComposing && $('#char').open && !$('#sure').open) { e.preventDefault(); closeChar(); } });  // the key, not the dialog's cancel: the browser does not always send that
$('#char').addEventListener('dragover', (e) => { if ($('#newchar')) e.preventDefault(); });
$('#char').addEventListener('drop', (e) => { if (!$('#newchar')) return; e.preventDefault(); takePhoto(e.dataTransfer.files[0]); });
