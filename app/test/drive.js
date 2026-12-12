// Drives the real window from inside the app (dev only: main.js loads this when EZV_APP_DRIVE names it).
// Everything here is free: a finished video is edited again from its cache, and the paid path is walked with a key that is not one.
const fs = require('node:fs');
const path = require('node:path');

module.exports = async (win, app, asked) => {
  const shots = process.env.EZV_APP_SHOTS;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const js = (code) => win.webContents.executeJavaScript(`(async () => { ${code} })()`);
  const until = async (what, cond, ms = 20000) => {
    for (const t = Date.now(); ;) {
      const r = await js(`return (${cond})`);
      if (r) return r;
      if (Date.now() - t > ms) throw new Error(`timed out waiting for ${what}`);
      await sleep(250);
    }
  };
  const shot = async (name) => { await sleep(350); fs.writeFileSync(path.join(shots, `${name}.png`), (await win.webContents.capturePage()).toPNG()); };
  const click = (sel) => js(`document.querySelector(${JSON.stringify(sel)}).click()`);
  const text = (sel) => js(`return document.querySelector(${JSON.stringify(sel)})?.textContent || ''`);
  const ok = (cond, what) => { if (!cond) throw new Error(what); console.log('e2e ✓', what); };
  const last = () => asked.at(-1) || {};  // the last thing the app asked permission for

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
      ok((await js(`return [...document.querySelectorAll('.needs li.miss b')].map((b) => b.textContent).join(', ')`)).startsWith('OpenRouter, ffmpeg, Node.js'), 'what is still missing is listed, each with a way to get it');
      await shot('f2-cli-installed');
      console.log('e2e ok');
      return app.exit(0);
    }
    await until('the first screen', `document.querySelector('.start h1')`);
    ok((await text('.notice p')).includes('not signed in to OpenRouter'), 'before signing in the first screen says so and offers setup');
    ok(await js(`return document.querySelector('#idea textarea').disabled`), 'and nothing can be started');
    await shot('1-first-run');

    await click('#videos [data-slug=octopus]');
    await until('the video to load', `document.querySelector('.player video')?.readyState >= 1`);
    ok(await js(`return document.querySelector('video').duration`) > 30, 'a finished video opens and plays from the videos folder');
    const at = await js(`const v = document.querySelector('video'); v.currentTime = 20; await new Promise((r) => v.addEventListener('seeked', r, { once: true })); return v.currentTime`);
    ok(Math.abs(at - 20) < 0.5, 'it can be seeked');
    ok(await js(`return document.querySelectorAll('.page .slug').length > 3 && document.querySelectorAll('.page .cue').length > 3`), 'the script reads as a screenplay');
    ok((await text('#spent')).includes('spent'), `spend is shown: ${await text('#spent')}`);
    await shot('2-video');
    await click('[data-act=unclip]');
    await js(`document.querySelector('.page').scrollIntoView()`);
    await shot('3-script');

    await click('[data-view=settings]');
    await until('settings', `document.querySelector('.needs')`);
    ok(await js(`return document.querySelectorAll('.needs li.ok').length`) >= 4, 'settings list what ezv needs and what is there');
    const needs = (cls) => js(`return [...document.querySelectorAll('.needs li${cls}')].find((li) => li.querySelector('b').textContent === 'OpenRouter')?.textContent || ''`);
    ok((await needs('.miss')).includes('Sign in'), 'OpenRouter is listed with the other things ezv needs, and signing in is what is missing');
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

    await click('#videos [data-slug=draft]');
    await until('the price of a video that has only a script', `document.querySelector('#estimate .price b')`, 60000);
    ok(/OpenRouter credit/.test(await text('#estimate .from')), `the price says where the money comes from: ${await text('#estimate .price')}. ${(await text('#estimate .from')).replace(/\s+/g, ' ').trim()}`);
    asked.refuse = true;
    await click('#estimate [data-act=run]');
    await sleep(500);
    await sleep(600);
    ok(/^Make the video for about \$\d/.test(last().message) && /OpenRouter credit/.test(last().detail) && await js(`return document.querySelector('#progress').hidden`), `making a video asks first, with the price, and No means nothing runs: ${last().message}`);
    asked.refuse = false;
    await shot('6c-price');

    await click('#videos [data-slug=octopus]');
    await until('the video again', `document.querySelector('.player video')`);
    await click('[data-act=render]');
    await until('the edit to start', `document.querySelector('#progress:not([hidden]) .now')?.textContent === 'Edit'`);
    await shot('4-progress');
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
    await shot('5d-scenes');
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

    await click('#new');
    await until('the form', `document.querySelector('#idea textarea') && !document.querySelector('#idea textarea').disabled`);
    await until('the limit of the default quality', `document.querySelector('#idea [name=max_cost]').placeholder`);
    const before = await js(`return document.querySelector('#idea [name=max_cost]').placeholder`);
    await js(`const f = document.querySelector('#idea'); f.idea.value = 'Why the sea is salty'; f.mode.value = 'low'; f.mode.dispatchEvent(new Event('change', { bubbles: true }))`);
    await until('the limit of low quality', `document.querySelector('#idea [name=max_cost]').placeholder !== ${JSON.stringify(before)}`);
    ok(true, `the spending limit follows the quality: ${before} becomes ${await js(`return document.querySelector('#idea [name=max_cost]').placeholder`)}`);
    await shot('7-new');
    await click('#idea button[value=script]');
    await sleep(500);
    await until('the writer to start', `document.querySelector('#progress:not([hidden]) .now')?.textContent === 'Script'`);
    ok(/^Write the script for (about \$|under \$|a few cents)/.test(last().message), `writing a script asks first, with its price: ${last().message}`);
    await shot('8-writing');
    await until('the writer to fail', `document.querySelector('.block.bad h2')?.textContent === 'The script was not written'`, 180000);
    ok((await text('.block.bad pre')).length > 10, `a failed script says why: ${(await text('.block.bad pre')).split('\n').pop().slice(0, 110)}`);
    await shot('9-failed');

    // a balance as the CLI reports one (the test key has none), and a new version as the updater reports one
    await click('[data-view=settings]');
    await until('settings again', `document.querySelector('.needs')`);
    await js(`S.doctor = { ...S.doctor, key: 'set', openrouter: 'ok, $4.20 credit' }; credit(); renderSettings()`);
    ok((await text('#credit')) === '$4.20 credit on OpenRouter', `the balance says whose it is: ${await text('#credit')}`);
    ok((await needs('.ok')).includes('$4.20 credit'), 'and OpenRouter is ticked in the list of needs, with the credit left');
    await shot('6b-openrouter');
    ok(await js(`return document.querySelector('#update').hidden`), 'no update is offered until one is downloaded');
    win.webContents.send('update', { state: 'ready', version: '9.9.9' });
    await until('the update to be offered', `!document.querySelector('#update').hidden`);
    await click('[data-view=about]');
    await until('about', `document.querySelector('.colophon .mark')`);
    ok((await text('#updates')).includes('9.9.9') && (await text('#updates')).includes('Restart to update'), 'a downloaded version is offered in the sidebar and in About');
    ok((await text('.colophon')).includes('OpenRouter') && await js(`return !!document.querySelector('.colophon [data-link=openrouter]')`), 'About names what ezv is built on, OpenRouter first');
    await js(`document.querySelector('#main').scrollTop = 1e6`);
    await shot('10-about');
    console.log('e2e ok');
    app.exit(0);
  } catch (e) {
    console.log('e2e FAILED:', e.message);
    await shot('failed').catch(() => {});
    app.exit(1);
  }
};
