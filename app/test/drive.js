// Drives the real window from inside the app (dev only: main.js loads this when EZV_APP_DRIVE names it).
// Everything here is free: a finished video is edited again from its cache, and the paid path is walked with a key that is not one.
const fs = require('node:fs');
const path = require('node:path');

module.exports = async (win, app, asked) => {
  const { sleep, js, until, shot, click, text, ok, plainButtons } = require('./window.js')(win, asked);
  const looks = async (where) => { const bare = await plainButtons(); ok(!bare.length, `every button ${where} looks like one${bare.length ? `, but not: ${bare.join(', ')}` : ''}`); };
  const last = () => asked.at(-1) || {};  // the last thing the app asked permission for
  const act = process.env.EZV_APP_SCENARIO;  // the drive is three acts that need nothing of each other: test/e2e.mjs runs them at the same time
  const needs = (cls) => js(`return [...document.querySelectorAll('.needs li${cls}')].find((li) => li.querySelector('b').textContent.startsWith('OpenRouter'))?.textContent || ''`);

  try {
    if (process.env.EZV_APP_SCENARIO === 'fresh') {  // nothing installed but uv: the app says so and installs the CLI itself
      await until('settings on first run', `document.querySelector('.needs li.miss [data-fix=cli]')?.textContent === 'Install'`);
      ok(true, 'with no ezv on the machine the app opens on setup and offers to install it');
      await shot('f1-nothing-installed');
      await click('[data-fix=cli]');
      await sleep(500);
      ok(/uv tool install/.test(last().detail), `installing is asked first, with the command: ${last().detail.slice(0, 60)}`);
      await until('the install', `[...document.querySelectorAll('.needs li.ok b')].some((b) => b.textContent === 'ezv command line')`, 240000);
      ok((await text('#fixlog')).includes('Done.'), 'Install puts the CLI there and the app finds it');
      ok(/^OpenRouter( or fal)?, ffmpeg, Node\.js/.test(await js(`return [...document.querySelectorAll('.needs li.miss b')].map((b) => b.textContent).join(', ')`)), 'what is still missing is listed, each with a way to get it');
      await shot('f2-cli-installed');
      console.log('e2e ok');
      return app.exit(0);
    }
    await until('the first screen', `document.querySelector('.start h1')`);
    if (act === 'setup') {
    ok((await text('.notice p')).includes('not connected to OpenRouter or fal'), 'before signing in the first screen says so and offers setup');
    ok(await js(`return document.querySelector('#idea textarea').disabled`), 'and nothing can be started');
    ok(await js(`return ['settings', 'about'].every((v) => { const b = document.querySelector('#side [data-view=' + v + ']'); return b.querySelector('svg') && b.getAttribute('aria-label') && b.title && !b.textContent.trim(); })`),
      'Settings and About are icons, each with a name for a pointer and for a screen reader');
    await until('the pictures in the list', `document.querySelector('#videos [data-slug=octopus] img')?.naturalWidth > 0`);
    ok(true, 'a video in the list shows its first picture');
    await shot('1-first-run');

    await click('#videos [data-slug=octopus]');
    await until('the video to load', `document.querySelector('.player video')?.readyState >= 1`);
    ok(await js(`return document.querySelector('video').duration`) > 30, 'a finished video opens and plays from the videos folder');
    const at = await js(`const v = document.querySelector('video'); v.currentTime = 20; await new Promise((r) => v.addEventListener('seeked', r, { once: true })); return v.currentTime`);
    ok(Math.abs(at - 20) < 0.5, 'it can be seeked');
    ok(await js(`return document.querySelectorAll('.page .slug').length > 3 && document.querySelectorAll('.page .cue').length > 3`), 'the script reads as a screenplay');
    ok((await text('#spent')).includes('spent'), `spend is shown: ${await text('#spent')}`);
    ok(await js(`const r = document.querySelector('.player').getBoundingClientRect(); return r.top >= 0 && r.top < innerHeight / 2`), 'and it opens at the video, not at the end of the page');
    await looks('on a video’s page');
    await shot('2a-opened');
    await js(`document.querySelector('.head').scrollIntoView()`);  // the picture for the README: the player, not the end of the page
    await shot('2-video');
    await click('[data-act=unclip]');
    await js(`document.querySelector('.page').scrollIntoView()`);
    await shot('3-script');

    await click('[data-view=settings]');
    await until('settings', `document.querySelector('.needs')`);
    ok(await js(`return document.querySelectorAll('.needs li.ok').length`) >= 4, 'settings list what ezv needs and what is there');
    ok((await needs('.miss')).includes('Sign in'), 'OpenRouter is listed with the other things ezv needs, and signing in is what is missing');
    await looks('in Settings');
    await shot('6-settings');

    // sign in with OpenRouter: the browser comes back to this computer with a code that only the waiting `ezv login` can use
    await click('#signin [data-act=login]');
    await until('the sign-in to wait for the browser', `document.querySelector('#signin .live')`);
    await click('#signin [data-act=cancelLogin]');
    await until('the cancelled sign-in', `/cancelled/.test(document.querySelector('#toast').textContent) && document.querySelector('#signin [data-act=login]')`);
    ok(true, 'a sign-in can be given up, and says nothing was changed');
    asked.login = '';
    await click('#signin [data-act=login]');
    await until('the sign-in to wait again', `document.querySelector('#signin .live')`);
    for (const t = Date.now(); !asked.login; await sleep(200)) if (Date.now() - t > 15000) throw new Error('no sign-in address');
    const auth = new URL(asked.login), back = new URL(auth.searchParams.get('callback_url'));
    ok(auth.origin === 'https://openrouter.ai' && auth.pathname === '/auth' && auth.searchParams.get('code_challenge_method') === 'S256' && back.hostname === 'localhost', `Sign in opens OpenRouter's own page, which answers to this computer only: ${auth.origin}${auth.pathname} → ${back.origin}`);
    await shot('6a-signing-in');
    const wrong = await fetch(`http://127.0.0.1:${back.port}/callback?code=x&state=not-ours`);
    ok(wrong.status === 400 && await js(`return !!document.querySelector('#signin .live')`), 'an answer that is not to our question is refused, and the app keeps waiting');
    await fetch(`http://127.0.0.1:${back.port}/callback?code=not-a-real-code&state=${auth.searchParams.get('state')}`);
    await until('OpenRouter to refuse a made-up code', `/Not signed in/.test(document.querySelector('#toast').textContent) && !document.querySelector('#signin .live')`, 60000);
    ok((await needs('.miss')).includes('Sign in'), `a code OpenRouter does not know signs nobody in: ${(await text('#toast')).slice(0, 90)}`);
    await js(`document.querySelector('#key').closest('details').open = true`);
    await js(`const f = document.querySelector('#key'); f.key.value = 'sk-or-v1-not-a-real-key-000000000000'; f.requestSubmit()`);
    await until('the key to be saved', `document.querySelector('#key input')?.placeholder.startsWith('Paste a new')`, 40000);
    ok(true, 'a key is saved through ezv init');
    ok((await needs('.miss')).includes('does not accept the key'), 'a key OpenRouter refuses is named in the same list');

    // a video whose first read asked questions: answered here, and the answers reach the plan before a word is written
    await click('#videos [data-slug=asked]');
    await until('the questions', `document.querySelector('#answers fieldset')`, 30000);
    ok(/Waiting for your answers/.test(await text('#videos [data-slug=asked]')) && await js(`return document.querySelectorAll('#answers fieldset').length === 2 && document.querySelector('[name=q0]').checked && !document.querySelector('.block.bad')`),
      `a video waiting for answers says so, and shows each question with the likeliest answer ticked: ${await text('#answers legend')}`);
    await js(`const f = document.querySelector('#answers'); f.own0.value = 'For my nephew, who is six'; f.own0.dispatchEvent(new Event('input', { bubbles: true }));
      f.querySelectorAll('[name=q1]')[0].click(); f.querySelectorAll('[name=q1]')[2].click(); f.more.value = 'End on the octopus waving.'`);
    ok(await js(`return ![...document.querySelectorAll('[name=q0]')].some((x) => x.checked)`), 'their own words replace the options');
    await shot('5a-questions');
    const n0 = asked.length;
    await js(`document.querySelector('#answers').requestSubmit()`);
    await until('the answers to reach the plan', `(await ezv.tool('ezv_plan', { slug: 'asked' }).catch(() => null))?.answers?.length === 3`, 60000);
    const qa = await js(`return (await ezv.tool('ezv_plan', { slug: 'asked' })).answers.map((x) => x.answer).join(' | ')`);
    ok(/^Write the script for (under|about) \$/.test(asked[n0]?.message) && qa === 'For my nephew, who is six | The three hearts; Swimming | End on the octopus waving.',
      `answering says the script's price first, and every answer reaches the plan: ${qa}`);
    await until('the writer to stop at the refused key', `document.querySelector('.block.bad h2')?.textContent === 'The script was not written'`, 120000);

    // a stop only the person can fix on OpenRouter's side (here the key it refuses): a helper says what to do, and carrying on runs the same job again
    await until('the helper for the refused key', `document.querySelector('#fixit')?.open`, 10000);
    ok(/did not accept the key/.test(await text('#fixit h2')) && /Sign in again/.test(await text('#fixit')) && await js(`return !!document.querySelector('#fixit [data-view=settings]') && /nothing is paid for twice/.test(document.querySelector('#fixit .from').textContent)`),
      `a stop to fix on OpenRouter's side opens a helper: what happened, what to do, and that nothing made is lost: ${await text('#fixit h2')}`);
    await until('the list to say paused', `/Paused/.test(document.querySelector('#videos [data-slug=asked]')?.textContent)`, 15000);  // the list refreshes after the page
    ok(/^Paused: /.test(await text('.block.bad p b')), 'the video is paused, not failed, in the list and on its page');
    await shot('5b-fix-it');
    asked.refuse = true;
    const n1 = asked.length;
    await click('#fixit [data-act=resume]');
    await sleep(600);
    ok(asked.length === n1 + 1 && /^Carry on for a few cents\?/.test(last().message) && await js(`return document.querySelector('#fixit').open`), `carrying on asks its price first, and No changes nothing: ${last().message}`);
    asked.refuse = false;
    await click('#fixit [data-act=resume]');
    await until('the helper again, the key still refused', `document.querySelector('#fixit')?.open && /still says no/.test(document.querySelector('#fixit').textContent)`, 120000);
    const jobs = await js(`return (await fetch(media('asked', 'log.txt', Date.now())).then((r) => r.text())).split('\\n').filter((l) => l.startsWith('=== ')).map((l) => l.replace(/^=== \\S+ \\S+ /, ''))`);
    ok(jobs.length >= 2 && jobs.slice(-2).every((j) => j === 'ezv answer asked'), `carrying on runs the same job again with the answers kept, and a second refusal says so: ${jobs.slice(-2).join(', ')}`);
    await click('#fixit [data-act=later]');
    ok(await js(`return !document.querySelector('#fixit').open && !!document.querySelector('.block.bad [data-act=fixit]')`), 'Not now closes it, and the page keeps a way back to it');

    await click('#videos [data-slug=draft]');
    await until('the price of a video that has only a script', `document.querySelector('#estimate .price b')`, 60000);
    ok(/OpenRouter credit/.test(await text('#estimate .from')), `the price says where the money comes from: ${await text('#estimate .price')}. ${(await text('#estimate .from')).replace(/\s+/g, ' ').trim()}`);
    asked.refuse = true;
    await click('#estimate [data-act=run]');
    await sleep(500);
    await sleep(600);
    ok(/^Make the video for about \$\d/.test(last().message) && /OpenRouter credit/.test(last().detail) && await js(`return document.querySelector('#progress').hidden`), `making a video asks first, with the price, and No means nothing runs: ${last().message}`);
    asked.refuse = false;
    await looks('beside a price');
    await shot('6c-price');
    asked.hold = true;  // the question itself: seen, and refused with Esc
    await click('#estimate [data-act=run]');
    ok(await js(`const b = document.querySelector('#sure'); return b.open && b.className === 'money' && document.activeElement.value === 'yes'`), 'the question is the app’s own window, marked as one about money');
    await shot('6d-question');
    win.webContents.sendInputEvent({ type: 'keyDown', keyCode: 'Escape' });
    win.webContents.sendInputEvent({ type: 'keyUp', keyCode: 'Escape' });
    await until('Esc to close it', `!document.querySelector('#sure').open`);
    await sleep(400);
    ok(await js(`return document.querySelector('#progress').hidden`), 'and Esc is a no');
    asked.hold = false;
    asked.refuse = true;
    await click('.end [data-act=trash]');
    await sleep(300);
    ok(/^Move “.+” to the Trash\?$/.test(last().message) && last().tone === 'bad' && await js(`return S.view === 'video' && S.videos.some((v) => v.slug === 'draft')`), `deleting asks first, and No keeps it: ${last().message}`);
    asked.refuse = false;
    require('electron').shell.trashItem = async (p) => fs.rmSync(p, { recursive: true });  // the test's own copy, and not into your Trash
    await click('.end [data-act=trash]');
    await until('the deleted video to be gone', `S.view === 'new' && !S.videos.some((v) => v.slug === 'draft')`);
    ok(!fs.existsSync(path.join(await js(`return S.app.workdir`), 'draft')), 'and Yes takes the video and its folder away');
    }
    if (act !== 'setup') await js(`await ezv.setKey('sk-or-v1-not-a-real-key-000000000000'); await reload(); show('new')`);  // the setup act does this by hand

    if (act === 'change') {
    await click('#videos [data-slug=octopus]');
    await until('the video again', `document.querySelector('.player video')`);
    await click('[data-act=render]');
    await until('the edit to start', `document.querySelector('#progress:not([hidden]) .now')?.textContent === 'Edit'`);
    await shot('4-progress');
    asked.refuse = true;
    await click('[data-act=stop]');
    await sleep(300);
    ok(/^Stop making this video\?$/.test(last().message) && !/charged/.test(last().detail) && await js(`return !document.querySelector('#progress').hidden && S.v.st.running`), `stopping asks first, and No lets it carry on: ${last().detail}`);
    asked.refuse = false;
    await click('[data-act=stop]');
    await until('the stop', `document.querySelector('.block.bad h2')?.textContent === 'Stopped'`);
    ok(await js(`return document.querySelector('#progress').hidden`), 'a running job can be stopped');
    await shot('5-stopped');

    await click('[data-act=render]');
    await until('the second edit to start', `document.querySelector('#progress:not([hidden]) .now')`);
    await until('the edit to say something', `/render|frame|%/i.test(document.querySelector('#progress .live')?.textContent || '')`, 60000).catch(() => {});
    await shot('5b-editing');
    await until('the edit to finish', `document.querySelector('#progress').hidden && !document.querySelector('.block.bad') && document.querySelector('.player video')`, 400000);
    await until('the new video to load', `document.querySelector('.player video')?.readyState >= 1`);
    ok(true, 'editing again from the cache runs to the end');

    // posting: what to paste where, copied with one press; nothing is uploaded and no account is asked for
    await until('the post panel', `document.querySelectorAll('#post details').length === 3`, 60000);
    ok((await text('#post details[open] summary')).startsWith('YouTube') && await js(`return !!document.querySelector('#post details[open] [data-link=youtube-upload]')`), `a finished video says where it can go: ${await js(`return [...document.querySelectorAll('#post summary')].map((s) => s.textContent).join(', ')`)}`);
    await click('#post details[open] [data-copy="0.0"]');
    await until('the copy', `document.querySelector('#post [data-copy="0.0"]').textContent === 'Copied'`);
    ok(asked.copied === await text('#post details[open] .paste pre') && asked.copied.length > 10, `Copy puts the title on the clipboard: ${asked.copied}`);
    ok(/AI-made/.test(await text('#post details[open] .hint')), `and the AI label is asked for: ${(await text('#post details[open] .hint')).trim()}`);
    await js(`document.querySelector('#post').scrollIntoView()`);
    await shot('5g-post');

    // changing a finished video: by hand (free to save, priced before it is made), undone, and in words (asked first)
    await until('the change box', `document.querySelector('#change [data-act=scenes]')`, 60000);
    ok(await js(`return document.querySelector('#estimate').hidden`), 'a finished video that shows its script is offered nothing to pay for');
    ok(/Rewriting costs (under|about) \$/.test(await text('#change .hint')), `asking for a change says its price first: ${(await text('#change .hint')).split('.')[0]}`);
    await js(`document.querySelector('#change').scrollIntoView()`);
    await shot('5c-change');
    await click('#change [data-act=scenes]');
    await until('the scenes', `document.querySelectorAll('.scene').length > 5 && document.querySelector('.scene img')?.complete`);
    ok(await js(`return document.querySelectorAll('.scene img').length > 3 && [...document.querySelectorAll('.scene img')].every((i) => i.naturalWidth > 0)`), 'every scene is listed with its picture, its line and what it shows');
    ok(/may have found something wrong in scene \d/.test(await text('#change')) && /a ninth arm appears/.test(await text('#scenes')), 'a flaw seen in a finished clip is said, on the page and beside its scene');
    await shot('5d-scenes');
    await looks('among the scenes');
    await click('[data-act=closeScenes]');
    ok(!/Discard/.test(last().message) && await js(`return document.querySelector('#scenes').hidden`), 'closing scenes nobody touched asks nothing');
    await click('#change [data-act=scenes]');
    asked.refuse = true;
    await js(`document.querySelector('#edit textarea').value += ' Really.'`);
    for (const away of ['[data-act=closeScenes]', '#new', '#side [data-view=settings]', '#change [data-act=undo], [data-act=render]']) {
      const n3 = asked.length;
      await click(away);
      await sleep(200);
      ok(asked.length === n3 + 1 && /^Discard what you have not saved/.test(last().message) && await js(`return S.view === 'video' && / Really\\.$/.test(document.querySelector('#edit textarea').value)`), `a changed scene is not thrown away without a question: ${away}`);
    }
    asked.refuse = false;
    await js(`const t = document.querySelector('#edit textarea'); t.value = t.defaultValue`);
    await js(`const f = document.querySelector('#edit'), el = [...f.querySelectorAll('.scene')].find((s) => /, picture/.test(s.querySelector('legend').textContent)).querySelector('textarea[name^=prompt]'); el.value += ' at dusk'; f.requestSubmit()`);
    await until('the price of the change', `document.querySelector('#estimate h2')?.textContent === 'The video is older than its script' && document.querySelector('#estimate .price b')`, 60000);
    ok(/pictures/i.test(await text('#estimate .from')) && !/voices|clips/i.test(await text('#estimate .from')), `one changed picture is priced alone: ${(await text('#estimate .price')).trim()}. ${(await text('#estimate .from')).split('.')[0]}`);
    // the test key has no balance to read: the picture is taken as someone who is signed in sees it
    await js(`[...document.querySelectorAll('#estimate .notes li')].filter((li) => /read the OpenRouter balance/.test(li.textContent)).forEach((li) => li.remove())`);
    await shot('5e-price-of-change');
    asked.refuse = true;
    await click('#estimate [data-act=run]');
    await sleep(600);
    ok(/^Make the changes for (under|about) \$/.test(last().message) && await js(`return document.querySelector('#progress').hidden`), `making the change asks first: ${last().message}`);
    asked.refuse = false;
    await click('#change [data-act=undo]');
    await until('the undo', `document.querySelector('#change') && document.querySelector('#estimate').hidden && !document.querySelector('.live')`, 60000);
    ok(true, 'undo brings the script back, and with it a video that needs nothing');
    const n = asked.length;
    await js(`const f = document.querySelector('#revise'); f.change.value = 'make the opening line shorter'; f.requestSubmit()`);
    await sleep(500);
    await until('the rewrite to start or fail', `document.querySelector('#progress:not([hidden]) h2')?.textContent === 'Rewriting the script' || document.querySelector('.block.bad')`, 30000);
    ok(asked.length === n + 1 && /^Rewrite the script for (under|about) \$/.test(last().message), `a change asked for in words is asked about first: ${last().message}`);
    await until('the rewrite to fail', `document.querySelector('.block.bad h2')?.textContent === 'The change was not made'`, 120000);
    ok((await text('.block.bad')).includes('The script is as it was'), `a change that cannot be made says so and leaves the script alone: ${(await text('.block.bad pre')).slice(0, 80)}`);
    await shot('5f-change-failed');
    }

    if (act === 'new') {

    await click('#new');
    await until('the form', `document.querySelector('#idea textarea') && !document.querySelector('#idea textarea').disabled`);
    await until('the limit of the default quality', `document.querySelector('#idea [name=max_cost]').placeholder`);
    const before = await js(`return document.querySelector('#idea [name=max_cost]').placeholder`);
    await js(`const f = document.querySelector('#idea'); f.idea.value = 'Why the sea is salty'; f.mode.value = 'low'; f.mode.dispatchEvent(new Event('change', { bubbles: true }))`);
    await until('the limit of low quality', `document.querySelector('#idea [name=max_cost]').placeholder !== ${JSON.stringify(before)}`);
    ok(true, `the spending limit follows the quality: ${before} becomes ${await js(`return document.querySelector('#idea [name=max_cost]').placeholder`)}`);
    await until('the trial line', `!document.querySelector('#trial').hidden`);
    ok((await text('#trial')) === 'Trial: 2 of 2 free videos left.', `a new video says how many free videos are left: ${await text('#trial')}`);
    await looks('on a new video');
    asked.refuse = true;
    await click('#ideas [data-idea]');
    await sleep(200);
    ok(/^Replace what you have typed/.test(last().message) && await js(`return document.querySelector('#idea').idea.value === 'Why the sea is salty'`), 'an example does not replace what was typed without a question');
    asked.refuse = false;
    await shot('7-new');
    await click('#idea button[value=script]');
    await sleep(500);
    await until('the writer to start', `document.querySelector('#progress:not([hidden]) .now')?.textContent === 'Script'`);
    ok(/^Write the script for (about \$|under \$|a few cents)/.test(last().message), `writing a script asks first, with its price: ${last().message}`);
    ok(/Started just now|Running for \d+ min/.test(await text('#progress .from')), `a running job says for how long: ${await text('#progress .from')}`);
    await shot('8-writing');
    await until('the writer to fail', `document.querySelector('.block.bad h2')?.textContent === 'The script was not written'`, 180000);
    ok((await text('.block.bad pre')).length > 10, `a failed script says why: ${(await text('.block.bad pre')).split('\n').pop().slice(0, 110)}`);
    await shot('9-failed');

    // a prompt that is already a script: read as one, sent whole, and not shown whole
    const SCRIPT = ['Scene 1: a lighthouse at dusk, wide shot.', 'NARRATOR: The lamp has not gone out in ninety years.', '[0:06] On screen: 1934',
      'Scene 2: the keeper climbs the stairs, close on her hands.', 'NARRATOR: Tonight it will.', 'Scene 3: the lamp goes dark. Hold.',
      'NARRATOR: And the sea will not wait for morning.', 'Music: none until the last line.'].join('\n');
    const type = (value) => js(`const b = document.querySelector('#idea textarea'); b.value = ${JSON.stringify(value)}; b.dispatchEvent(new Event('input', { bubbles: true }))`);
    await click('#new');
    await until('the form again', `document.querySelector('#idea textarea') && document.querySelector('#idea [name=length]').placeholder`);
    ok((await js(`return document.querySelector('#idea textarea').placeholder`)) === 'One line is enough, but you can use complex prompts too.', 'the box says one line is enough and that more is welcome');
    await type('How to repot an orchid');
    await until('the kind to be picked from the words', `/^Auto: Tutorial, from “How to”/.test(document.querySelector('#about span').textContent)`);
    ok(true, `the kind is picked from the words, free, before anything is paid: ${(await text('#about span')).slice(0, 64)}`);
    const tick = (on) => js(`const t = document.querySelector('#idea [name=ask]'); t.checked = ${on}; t.dispatchEvent(new Event('change', { bubbles: true }))`);
    await tick(true);
    await until('the price of reading it first', `/^Reading it first costs/.test(document.querySelector('#scriptcost').textContent)`);
    ok(true, `asking questions first is a tick box, and its price is said: ${await text('#scriptcost')}`);
    await tick(false);
    const small = await js(`return document.querySelector('#idea textarea').clientHeight`);
    const cheap = await text('#scriptcost');
    await type(SCRIPT);
    await until('the script to be read as one', `/reads as a script/.test(document.querySelector('#reads').textContent)`);
    ok(await js(`return document.querySelector('#idea [name=length]').placeholder === 'as written'`), `a pasted script is recognised, and its length is its own: ${(await text('#reads')).slice(0, 58)}`);
    ok(await js(`const b = document.querySelector('#idea textarea'); return b.clientHeight > ${small} && b.scrollHeight <= b.clientHeight + 2`), 'the box grows with the text');
    await shot('7b-script-pasted');
    await js(`const dt = new DataTransfer(); dt.items.add(new File(['A very long brief. '.repeat(1500)], 'brief.md', { type: 'text/markdown' }));
      document.querySelector('#idea textarea').dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt }))`);
    await until('the dropped file to be counted', `/^6000 words/.test(document.querySelector('#reads').textContent)`);
    ok(await js(`const b = document.querySelector('#idea textarea'); return b.value.length > 28000 && b.clientHeight < innerHeight * 0.5 && b.scrollHeight > b.clientHeight`),
      'a dropped text file fills the box, which scrolls instead of taking the window');
    ok((await text('#scriptcost')) !== cheap || /under/.test(cheap), `a long prompt has its own price: ${await text('#scriptcost')}`);
    // their own material: a wide picture moves the shape, a video and a picture go to the writer with the idea
    await type('');
    await js(`const c = Object.assign(document.createElement('canvas'), { width: 1600, height: 900 }); c.getContext('2d').fillRect(0, 0, 1600, 900);
      const wide = new File([await new Promise((r) => c.toBlob(r, 'image/png'))], 'wide shot.png', { type: 'image/png' });
      await take([wide, new File(['x'], 'notes.pdf', { type: 'application/pdf' })], ['/nowhere/wide shot.png', '/nowhere/notes.pdf'])`);
    await until('the shape to follow the picture', `/The shape is now Landscape/.test(document.querySelector('#reads').textContent)`);
    ok(await js(`return document.querySelectorAll('#files li').length === 1 && document.querySelector('#files .s').textContent === 'Picture, wide' && document.querySelector('#idea').format.value === 'landscape'`),
      `a dropped picture is shown as what it is, and the shape follows it: ${(await text('#reads')).split('itself. ').pop()}`);
    ok(/notes\.pdf: not something ezv can build on/.test(await text('#toast')), 'a file ezv cannot use is named and left out');
    await click('#files [data-drop]');
    await js(`const f = document.querySelector('#idea'); f.format.value = 'short'; f.format.dispatchEvent(new Event('change', { bubbles: true }))`);
    const still = await js(`return S.videos.find((v) => v.slug === 'octopus').thumb`);
    await js(`const get = async (rel, name, type) => new File([await (await fetch(media('octopus', rel))).blob()], name, { type });
      await take([await get('out/video.mp4', 'my clip.mp4', 'video/mp4'), await get(${JSON.stringify(still)}, 'my photo.jpg', 'image/jpeg'), await get('song.wav', 'our song.wav', 'audio/wav')],
        ['out/video.mp4', ${JSON.stringify(still)}, 'song.wav'].map((rel) => S.app.workdir + '/octopus/' + rel))`);
    ok(await js(`const s = [...document.querySelectorAll('#files .s')].map((x) => x.textContent); return /^Video, 3\\d s, tall$/.test(s[0]) && /^Picture, /.test(s[1]) && s[2] === 'Music, 1 s' && document.querySelector('#idea').format.value === 'short'`),
      `a video, a picture and a music track are told apart, with their lengths: ${await js(`return [...document.querySelectorAll('#files .s')].map((x) => x.textContent).join(' / ')`)}`);
    await until('the note on the material', `/tick Ask me questions first and ezv looks at them itself.*Your music plays under the whole video/.test(document.querySelector('#reads').textContent)`);
    ok(/what each one shows/.test(await js(`return document.querySelector('#idea textarea').placeholder`)), 'and the box says what happens to them and what to write');
    await until('the kind to follow the files', `/^Auto: Transform, because you added your own pictures and videos/.test(document.querySelector('#about span').textContent)`);
    ok(await js(`return document.querySelectorAll('#ideas [data-add]').length === 6`),
      `with files of their own the kind is Transform, and what people make from them is offered: ${(await text('#about span')).slice(0, 72)}`);
    await type('A day with the octopus. My clip is the octopus swimming; my photo is its portrait.');
    await click('#ideas [data-add]');
    ok(await js(`return document.querySelector('#idea textarea').value === 'A day with the octopus. My clip is the octopus swimming; my photo is its portrait. Keep its own sound and add music.'`),
      'a suggestion is added to what was typed, not put in its place');
    await shot('7c-own-material');
    await click('#idea button[value=script]');
    await until('the writer to start on the material', `S.view === 'video' && document.querySelector('#progress:not([hidden])')`);
    await until('the files to be in the plan', `(await ezv.tool('ezv_plan', { slug: S.slug }).catch(() => null))?.material?.length === 2`, 60000);
    const mine = await js(`return (await ezv.tool('ezv_plan', { slug: S.slug })).material`);
    ok(await js(`return (await ezv.tool('ezv_plan', { slug: S.slug })).settings.music === 'mine/song.wav'`), 'the music track is the soundtrack, not a scene');
    ok(mine[0].file === 'mine/video.mp4' && mine[0].kind === 'video' && mine[0].secs > 30 && mine[1].kind === 'picture', `the files are copied into the video's folder and measured: ${mine.map((m) => m.file).join(', ')}`);
    await until('the writer to fail on the material', `document.querySelector('.block.bad h2')?.textContent === 'The script was not written'`, 180000);
    ok(await js(`return document.querySelectorAll('.mine video, .mine img').length === 2`), 'the video shows what it was to be built from');
    await click('#new');
    await until('the form once more', `document.querySelector('#idea textarea') && document.querySelector('#idea [name=length]').placeholder`);
    await type(SCRIPT);
    await until('the script again', `/^\\d+ words\\. This reads as a script/.test(document.querySelector('#reads').textContent)`);
    // the trial: 2 new videos are made (sea, octopus), so a third is asked for a code, after its price question and before anything runs
    ok((await text('#trial')) === 'The 2 free videos of the trial are made. Enter a code to keep making new videos in the app.', `the form says when the trial is used: ${await text('#trial')}`);
    const n2 = asked.length, slugs = await js(`return S.videos.length`);
    await click('#idea button[value=script]');
    await until('the code dialog', `document.querySelector('#lock')?.open`);
    ok(asked.length === n2 + 1 && /^Write the script/.test(last().message) && /trial are made/.test(await text('#lock p')) && await js(`return !!document.querySelector('#lock [data-link=buy]')`),
      `a new video past the trial asks for a code, with a way to get one: ${await text('#lock h2')}`);
    await js(`await refreshList()`);
    ok(await js(`return S.view === 'new' && S.videos.length === ${slugs} && document.querySelector('#idea textarea').value.startsWith('Scene 1')`), 'nothing is started and the words are kept');
    await shot('8a-trial-over');
    await js(`const f = document.querySelector('#code'); f.code.value = 'WRONG-CODE'; f.requestSubmit()`);
    await until('the wrong code', `/not known/.test(document.querySelector('#codenote').textContent)`);
    ok(await js(`return document.querySelector('#lock').open`), 'a wrong code is refused and the dialog stays');
    await js(`const f = document.querySelector('#code'); f.code.value = ${JSON.stringify(process.env.EZV_APP_TEST_CODE)}; f.requestSubmit()`);
    await until('the unlock', `!document.querySelector('#lock').open`);
    ok(/^Unlocked\. Thank you\./.test(await text('#toast')) && await js(`return document.querySelector('#trial').hidden`), `the code unlocks the app: ${await text('#toast')}`);
    ok(fs.existsSync(path.join(app.getPath('userData'), 'licence.json')), 'and is kept on this computer');
    await click('#idea button[value=script]');
    await until('the writer to start on it', `S.view === 'video' && document.querySelector('#said')`);
    await until('the whole script to reach the plan', `(await ezv.tool('ezv_plan', { slug: S.slug }).catch(() => null))?.idea === ${JSON.stringify(SCRIPT)}`, 60000);
    const head = await js(`return (await ezv.tool('ezv_status', { slug: S.slug })).log_tail.find((l) => l.startsWith('==='))`);
    ok(/ezv script @.*idea\.txt --slug/.test(head) && head.length < 400, `a prompt of many lines reaches the writer whole, as a file: ${head.slice(24, 110)}`);
    ok(await js(`return document.querySelector('#said').classList.contains('clamp') && document.querySelector('.head h1').textContent.length < 100`), 'on its page the long prompt is folded, and the title is its first line');
    await shot('8b-long-prompt');
    await click('[data-act=said]');
    ok(await js(`return !document.querySelector('#said').classList.contains('clamp') && document.querySelector('[data-act=said]').textContent === 'Show less'`), 'and it unfolds');
    await until('the writer to fail again', `document.querySelector('.block.bad h2')?.textContent === 'The script was not written'`, 180000);

    // an older command line: the app says so where it matters instead of failing
    await click('[data-view=settings]');
    await until('settings', `document.querySelector('.needs')`);
    const real = await js(`return S.app.version`);
    await js(`S.app.version = '0.2.3'; renderSettings()`);
    ok(/older than this app expects \(0\.10\.0\)/.test(await text('.needs li')) && await js(`return !document.querySelector('[data-fix=cli]').classList.contains('quiet')`), 'an older command line is named in Settings, with its Update button');
    await click('#signin [data-act=login]');
    await until('the note about signing in', `/needs a newer ezv command line than 0\\.2\\.3/.test(document.querySelector('#toast').textContent)`);
    ok(await js(`return !document.querySelector('#signin .live')`), 'and signing in asks for the update instead of failing');
    await js(`S.app.version = ${JSON.stringify(real)}; renderSettings()`);

    // a balance as the CLI reports one (the test key has none), and a new version as the updater reports one
    await click('[data-view=settings]');
    await until('settings again', `document.querySelector('.needs')`);
    await js(`S.doctor.providers.openrouter = { on: true, key: true, left: 4.2, cap: null, error: null, why: null }; credit(); renderSettings()`);
    ok((await text('#credit')) === '$4.20 credit on OpenRouter', `the balance says whose it is: ${await text('#credit')}`);
    ok((await needs('.ok')).includes('$4.20 left') && (await text('.providers li')).includes('$4.20 left'), 'and OpenRouter is ticked in the list of needs, with the credit left');
    await shot('6b-openrouter');
    ok(await js(`return document.querySelector('#update').hidden`), 'no update is offered until one is downloaded');
    win.webContents.send('update', { state: 'ready', version: '9.9.9' });
    await until('the update to be offered', `!document.querySelector('#update').hidden`);
    await click('[data-view=about]');
    await until('about', `document.querySelector('.colophon .mark')`);
    ok((await text('#updates')).includes('9.9.9') && (await text('#updates')).includes('Restart to update'), 'a downloaded version is offered in the sidebar and in About');
    ok((await text('.colophon')).includes('OpenRouter') && await js(`return !!document.querySelector('.colophon [data-link=openrouter]')`), 'About names what ezv is built on, OpenRouter first');
    await until('the trial state in About', `document.querySelector('#licence-state').textContent === 'Unlocked on this computer.'`);
    ok(await js(`return document.querySelector('#licence-links').hidden`), 'About says the app is unlocked, and offers no code once it is');
    await looks('in About');
    asked.refuse = true;
    await click('#update');
    await sleep(200);
    ok(/^Restart to install version 9\.9\.9/.test(last().message), `restarting asks first: ${last().detail}`);
    await shot('10a-about');
    await js(`document.querySelector('#main').scrollTop = 1e6`);
    await shot('10-about');
    }
    const discards = asked.filter((q) => /^Discard/.test(q.message)).length;
    ok(discards === (act === 'change' ? 4 : 0), `nobody is asked about unsaved work when there is none: ${discards}`);
    console.log('e2e ok');
    app.exit(0);
  } catch (e) {
    console.log('e2e FAILED:', e.message);
    await shot('failed').catch(() => {});
    app.exit(1);
  }
};
