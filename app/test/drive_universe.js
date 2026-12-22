// A universe from nothing to its second episode, in the real window with the real command line; only the paid models are stand-ins
// (stand_in/sitecustomize.py), so nothing is spent.
const fs = require('node:fs');
const path = require('node:path');

module.exports = async (win, app, asked) => {
  const { js, until, shot, click, text, ok, sleep, plainButtons } = require('./window.js')(win, asked);
  const looks = async (where) => { const bare = await plainButtons(); ok(!bare.length, `every button ${where} looks like one${bare.length ? `, but not: ${bare.join(', ')}` : ''}`); };
  const last = () => asked.at(-1) || {};
  const videos = JSON.parse(fs.readFileSync(path.join(app.getPath('userData'), 'settings.json'))).workdir;
  const fill = (form, v) => js(`const f = document.querySelector('${form}'); for (const [k, x] of Object.entries(${JSON.stringify(v)})) { if (typeof x === 'boolean') f[k].checked = x; else f[k].value = x; f[k].dispatchEvent?.(new Event('input', { bubbles: true })); }`);
  const send = (form) => js(`document.querySelector('${form}').requestSubmit()`);
  const cast = () => js(`return [...document.querySelectorAll('#cast .face:not(.add) b')].map((b) => b.textContent)`);
  try {
    await until('the first screen', `document.querySelector('#idea textarea')?.disabled === false`);
    ok(await js(`return !document.querySelector('#newuniverse').hidden && !document.querySelector('#who')`), 'a new video is as it was, and beside it is New universe');

    await click('#newuniverse');
    await until('the form', `document.querySelector('#universe')`);
    await click('[data-world="0"]');
    ok(await js(`const f = document.querySelector('#universe'); return f.name.value === 'Night Shift' && f.type.value === 'comedy' && f.rules.value.length > 80`), 'an example fills the form');
    await shot('u1-new-universe');
    await fill('#universe', { story: 'continues', mode: 'low', talk: 'acted' });
    await send('#universe');
    await until('the universe', `S.view === 'universe' && document.querySelector('#cast .add')`);
    ok(asked.length === 0, 'creating a universe is free and asks nothing');
    ok(await js(`return S.u.story === 'continues' && S.u.settings.talk === 'acted' && document.querySelectorAll('.uni').length === 1`), 'it keeps what was chosen and is in the sidebar');
    ok((await text('#nexth')) === 'Episode 1' && (await text('#who')).includes('Nobody lives here yet'), 'the first episode waits for its first idea, and an empty cast is explained');
    await shot('u2-empty');

    // the first character: from words, priced, refused once, then drawn
    await click('.face.add');
    await fill('#newchar', { name: 'Maya', look: 'a tired cashier in her thirties' });
    await shot('u3-new-character');
    asked.refuse = true;
    win.webContents.sendInputEvent({ type: 'keyDown', keyCode: 'Escape' });
    win.webContents.sendInputEvent({ type: 'keyUp', keyCode: 'Escape' });
    await sleep(400);
    ok(/^Discard/.test(last().message) && await js(`return document.querySelector('#char').open && document.querySelector('#newchar').name.value === 'Maya'`), 'Esc does not throw away a character half described');
    await send('#newchar');
    await sleep(500);
    ok(/^Draw Maya for (about|under) \$/.test(last().message) && await js(`return !S.u.running && !Object.keys(S.u.characters).length`), `a portrait says its price first, and no means no: ${last().message}`);
    asked.refuse = false;
    await send('#newchar');
    await until('it to be drawing', `document.querySelector('#char .live')`);
    await until('Maya', `document.querySelector('#char .portrait img')?.naturalWidth > 0 && !S.u.running`, 20000);
    ok((await text('#char-h')) === 'Maya' && (await text('#char .from')).includes('short black bob'), 'the window turns to the new character, described as the portrait shows them');
    await fill('#redraw', { change: 'a red scarf' });
    await send('#redraw');
    await until('the second portrait', `document.querySelectorAll('.tries button').length === 2 && !S.u.running`, 20000);
    const second = await js(`return S.u.characters.maya.ref`);
    await looks('in the casting window');
    await shot('u4-character');
    await click('[data-try="0"]');
    await until('the first one back', `S.u.characters.maya.ref !== ${JSON.stringify(second)}`);
    ok(true, 'a change is drawn from the portrait, and the earlier one is a free click away');
    await fill('#details', { role: 'Cashier', voice: 'florence' });
    await send('#details');
    await until('the details', `S.u.characters.maya.voice === 'florence' && S.u.characters.maya.role === 'Cashier'`);
    ok(true, 'name, role and voice are changed for free');
    await click('[data-act=closeChar]');

    // the second: from a photo, which needs a yes
    const photo = path.join(videos, 'night-shift', await js(`return S.u.characters.maya.ref`));  // any picture will do: no real person is in this test
    await click('.face.add');
    await js(`S.ch.photo = { path: ${JSON.stringify(photo)}, url: ${JSON.stringify(`media://v/night-shift/cast/${path.basename(photo)}`)} }; casting()`);
    await fill('#newchar', { name: 'Otto' });
    ok(await js(`return !document.querySelector('#newchar').checkValidity()`), 'a photo cannot be used before the person says it is them or someone who agreed');
    await js(`const f = document.querySelector('#newchar'); f.agreed.checked = true; [...f.how].find((x) => x.value === 'photo').click()`);
    ok(await js(`const f = document.querySelector('#newchar'); return f.agreed.checked && f.name.value === 'Otto' && f.querySelector('.primary').textContent === 'Add them'`), 'using the photo itself keeps what was filled in');
    await shot('u5-photo');
    await js(`S.ch.keep = S.ch.photo; takePhoto(new File(['x'], 'other.png', { type: 'image/png' }))`);
    ok(await js(`const f = document.querySelector('#newchar'); return !f.agreed.checked && f.name.value === 'Otto'`), 'another photo needs its own yes');
    await js(`S.ch.photo = S.ch.keep; casting(); document.querySelector('#newchar').agreed.checked = true`);
    await send('#newchar');
    await until('Otto', `S.u.characters.otto && !S.u.running && document.querySelector('#char-h')?.textContent === 'Otto'`, 20000);
    await click('[data-act=closeChar]');
    ok(String(await cast()) === 'Maya,Otto', 'both are in the cast');

    // who is in the next episode, and ideas for it
    await click('.pic[data-pickchar=maya]');
    ok((await text('#who')).includes('Maya') && !(await text('#who')).includes('Otto') && await js(`return document.querySelector('.pic[data-pickchar=maya]').getAttribute('aria-pressed') === 'true'`), 'a click on a face puts them in the episode');
    await js(`document.querySelector('#idea').idea.value = 'half a thought'; document.querySelector('#idea').idea.dispatchEvent(new Event('input', { bubbles: true }))`);
    await click('[data-act=pitch]');
    ok(/^Pitch three ideas for/.test(last().message), `ideas say their price: ${last().message}`);
    await until('three ideas', `document.querySelectorAll('.pitches button').length === 3`, 20000);
    ok(await js(`return document.querySelector('#idea').idea.value === 'half a thought'`), 'what was being typed is left alone while they are thought up');
    await looks('on a universe’s page');
    await js(`document.querySelector('.thread').scrollIntoView()`);
    await shot('u6-universe');
    await js(`document.querySelector('.composer').scrollIntoView()`);
    await shot('u6b-ideas');
    asked.refuse = true;
    await click('[data-pitch="1"]');
    await sleep(200);
    ok(/^Replace what you have typed/.test(last().message) && await js(`return document.querySelector('#idea').idea.value === 'half a thought'`), 'an idea does not replace what was typed without a question');
    asked.refuse = false;
    await click('[data-pitch="1"]');
    await until('the idea', `document.querySelector('#idea').idea.value.startsWith('Idea 2')`);
    const n = asked.length;
    await click('[data-pitch="0"]');
    await click('[data-pitch="1"]');
    ok(asked.length === n, 'going from one idea to another asks nothing');
    ok(await js(`const f = document.querySelector('#idea'); return f.idea.value.startsWith('Idea 2. Maya find') && S.draft.cast.join() === 'maya'`), 'a click takes an idea, with its people');
    await click('#newuniverse');
    await click('#new');
    ok(await js(`return document.querySelector('#idea').idea.value === ''`), 'and it stays with its universe: a new video starts empty');
    await click('[data-universe=night-shift]');
    await until('the idea again', `document.querySelector('#idea')?.idea.value.startsWith('Idea 2')`);
    ok(true, 'back in the universe it is still there');

    // the first episode, from that idea
    await click('#idea button[value=script]');
    await until('the script', `S.view === 'video' && document.querySelector('.page')`, 25000);
    ok(/^Write the script for/.test(last().message) && /Night Shift\s*Episode 1/.test(await text('.crumb')), 'the script is priced, and its page says where it belongs');
    const plan = await js(`return ezv.tool('ezv_plan', { slug: S.slug })`);
    ok(plan.characters.maya.voice === 'florence' && plan.style.startsWith('stop-motion clay') && plan.settings.talk === 'acted' && !plan.characters.otto, 'the plan has the universe’s Maya, look and settings, not the model’s');
    ok(await js(`return document.querySelector('.crumb img').naturalWidth > 0`), 'with the face of who is in it');
    await until('the list', `document.querySelector('.eps:not([hidden]) .vid.on .s')?.textContent.startsWith('1. ')`);
    ok(true, 'in the sidebar it is under its universe, which is open');
    await until('the price', `/to make/.test(document.querySelector('#estimate')?.textContent || '')`);
    await js(`document.querySelector('.head').scrollIntoView()`);
    await shot('u7-episode');
    await click('[data-fold=night-shift]');
    ok(await js(`return document.querySelector('.eps').hidden && document.querySelector('.fold').getAttribute('aria-expanded') === 'false'`), 'the universe folds');
    await click('[data-fold=night-shift]');

    // once it is made, the people in it are fixed; another age of them is not
    const first = await js(`return S.slug`);
    await js(`document.querySelector('.crumb [data-universe]').click()`);
    await until('the page', `S.view === 'universe' && document.querySelector('.shelf button')`);
    ok((await text('#nexth')) === 'Episode 2' && (await text('[data-char=maya]')) === 'Change', 'a script alone locks nobody');
    fs.mkdirSync(path.join(videos, first, 'img'), { recursive: true });
    fs.writeFileSync(path.join(videos, first, 'img', 'x.jpg'), 'made');
    await click('#newuniverse');
    await click('[data-universe=night-shift]');
    await until('the lock', `document.querySelector('[data-char=maya]')?.textContent === 'About them'`);
    await click('[data-char=maya]');
    ok(await js(`return !document.querySelector('#redraw') && !document.querySelector('#details')`) && (await text('#char')).includes('they stay as they are'), 'a character in a made episode cannot be changed, and the window says why');
    await click('[data-age="75"]');
    ok(/^Draw Maya at 75 for/.test(last().message), 'another age is offered, and priced');
    await until('the old Maya', `document.querySelector('#char-h')?.textContent === 'Maya at 75' && !S.u.running`, 20000);
    await shot('u8-older');
    ok(await js(`return !!document.querySelector('#redraw') && !document.querySelector('#age')`), 'she is a character of her own, who can still be changed');
    await click('[data-act=closeChar]');
    ok(String(await cast()) === 'Maya,Maya at 75,Otto', 'and stands beside the younger one');

    // a surprise, with two of them
    await js(`document.querySelector('.pic[data-pickchar=maya-at-75]').click(); document.querySelector('.pic[data-pickchar=otto]').click()`);
    await click('#idea button[value=surprise]');
    await until('the surprise', `S.view === 'video' && document.querySelector('.page')`, 25000);
    const two = await js(`return ezv.tool('ezv_plan', { slug: S.slug })`);
    ok(/^Write a surprise for/.test(last().message) && two.idea === 'Surprise me, with Maya at 75 and Otto' && two.universe.episode === 2 && two.universe.before[0].title === 'The Key on the Counter', 'a surprise is written with exactly the people picked, knowing what happened before');
    await until('both episodes', `document.querySelectorAll('.eps .vid').length === 2`);

    // the rules can change; the past does not
    await click('[data-universe=night-shift]');
    await until('the page again', `document.querySelector('[data-act=editUniverse]')`);
    await click('[data-act=editUniverse]');
    await click('[data-act=closeUniverse]');
    ok(await js(`return document.querySelector('#edituniverse').hidden`), 'the form opens and closes again, untouched, without a question');
    await click('[data-act=editUniverse]');
    await fill('#universe', { rules: 'Now it is a bakery.', length: '30', talk: '' });
    await shot('u9-edit');
    asked.refuse = true;
    await click('#new');
    await sleep(200);
    ok(/^Discard/.test(last().message) && await js(`return S.view === 'universe' && document.querySelector('#universe').rules.value === 'Now it is a bakery.'`), 'changed rules are not left behind without a question');
    await click('[data-act=trashUniverse]');
    await sleep(200);
    ok(/^Move “Night Shift” to the Trash/.test(last().message) && /Its episodes stay/.test(last().detail) && await js(`return S.view === 'universe'`), `deleting a universe says what goes and what stays: ${last().detail}`);
    asked.refuse = false;
    await send('#universe');
    await until('the new rules', `document.querySelector('.rules')?.textContent === 'Now it is a bakery.'`);
    ok(await js(`return S.u.settings.length === 30 && !('talk' in S.u.settings) && (await ezv.tool('ezv_plan', { slug: ${JSON.stringify(first)} })).universe.rules !== 'Now it is a bakery.'`), 'new rules count from the next episode; the ones written keep theirs');
    ok(await js(`return document.querySelectorAll('.shelf button').length === 2`), 'and the page shows both episodes');

    // fal beside OpenRouter: connected with a key, switched, asked first; the price then names whose money it is
    await click('#side footer [data-view=settings]');
    await until('the providers', `document.querySelector('#falkey') && !document.querySelector('#spending').hidden`);
    ok(await js(`return document.querySelector('[name=fal]').disabled && !document.querySelector('[name=first]')`) && (await text('#credit')) === '$9.00 credit on OpenRouter', 'without a key fal cannot be switched on, and there is nothing to choose between');
    await js(`const f = document.querySelector('#falkey'); f.closest('details').open = true; f.key.value = 'only-one-part-00000'; f.requestSubmit()`);
    await until('the refusal', `/not a fal key/.test(document.querySelector('#toast').textContent)`);
    await js(`const f = document.querySelector('#falkey'); f.key.value = 'stand-in-key-id:only-a-stand-in-secret'; f.requestSubmit()`);
    await until('both to be on', `document.querySelector('[name=fal]')?.checked && document.querySelector('[name=first]:checked')?.value === 'cheapest' && document.querySelector('[name=fallback]').checked`);
    ok((await text('#credit')) === '$9.00 OpenRouter, $8.10 fal' && (await text('.needs li:nth-child(2)')).includes('$9.00 left on OpenRouter, $8.10 left on fal'), `a pasted key switches fal on, and both balances are shown: ${await text('#credit')}`);
    ok(!(await js(`return document.body.innerHTML`)).includes('only-a-stand-in-secret'), 'the key itself is nowhere on the page');
    asked.refuse = true;
    await js(`const f = document.querySelector('#falkey'); f.key.value = 'another-key-id:another-stand-in-secret'; f.requestSubmit()`);
    await sleep(300);
    ok(/^Replace the fal key/.test(last().message) && last().tone === 'bad' && await js(`return document.querySelector('[name=fal]').checked`), `a key that works is not replaced without a question: ${last().detail}`);
    asked.refuse = false;
    await shot('u10-providers');
    await click('[name=first][value=fal]');
    await until('fal to be first', `S.doctor.providers.use_first === 'fal' && document.querySelector('[name=first][value=fal]')?.checked && !document.querySelector('[name=first]').disabled`);
    await click('[name=fallback]');
    await until('no fallback', `S.doctor.providers.fallback === false && document.querySelector('[name=fallback]')?.checked === false`);
    ok(true, 'who is asked first, and whether the other steps in, are kept by the command line');
    await click('[data-universe=night-shift]');
    await until('the page once more', `document.querySelector('.face.add')`);
    asked.refuse = true;
    await click('[data-char=maya-at-75]');
    await fill('#redraw', { change: 'a blue scarf' });
    await send('#redraw');
    await sleep(500);
    ok(/^It is paid from your fal credit \(\$8\.10 left\)\./.test(last().detail), `the price names the account that pays: ${last().detail.slice(0, 60)}`);
    asked.refuse = false;
    await send('#redraw');
    await until('her blue scarf', `document.querySelectorAll('.tries button').length === 2 && !S.u.running`, 20000);
    ok(/\tfal\n$/.test(fs.readFileSync(path.join(videos, 'night-shift', 'cost.log'), 'utf8')), 'and fal drew it, as the record says');
    await click('[data-act=closeChar]');

    // limits: for all of a universe, on its page; for the month and each video, in Settings. One that is reached pauses the job
    await click('[data-act=editUniverse]');
    await fill('#universe', { limit: '20' });
    await send('#universe');
    await until('the universe’s limit', `/of \\$20\\.00 in all/.test(document.querySelector('.tags .spent').textContent)`);
    ok(await js(`return S.u.own_limit === 20`), `a universe has a limit of its own: ${await text('.tags .spent')}`);
    await click('#side footer [data-view=settings]');
    await until('the spending', `!document.querySelector('#spending').hidden`);
    await fill('#limits', { month: '0.05', video: '2.5' });
    await send('#limits');
    await until('the month’s limit', `document.querySelector('#spending progress')`);
    const month = (await text('.month')).replace(/\s+/g, ' ').trim();
    ok(/^\w+ \$0\.\d\d of \$0\.05$/.test(month) && /OpenRouter \$0\.\d\d, fal \$0\.01/.test(await text('#spending .from')), `the month is measured against its limit, by provider: ${month}. ${(await text('#spending .from')).trim()}`);
    await js(`document.querySelector('#spending').scrollIntoView({ block: 'end' })`);
    await shot('u11-spending');
    await click('#new');
    await until('the new video’s own limit', `document.querySelector('#idea').max_cost.placeholder === '2.50'`);
    ok(true, 'a new video starts from the limit set for each video');
    await click('[data-universe=night-shift]');
    await until('the page yet again', `document.querySelector('.face.add')`);
    await click('[data-char=maya-at-75]');
    await fill('#redraw', { change: 'a green scarf' });
    await send('#redraw');
    await until('the month to be full', `/Your limit for this month is reached/.test(document.querySelector('#char').textContent)`, 20000);
    ok(/Raise it in Settings/.test(await text('#char .bad')) && await js(`return document.querySelectorAll('.tries button').length === 2`), 'a portrait that would pass it is not drawn, and the page says which limit and where to raise it');
    await shot('u12-month-full');
    await click('[data-act=closeChar]');
    await js(`await ezv.limits({ month: '0.02' }); await tool('ezv_revise', { slug: ${JSON.stringify(first)}, change: 'shorter', wait_seconds: 0 }); show('video', ${JSON.stringify(first)})`);
    await until('the video to pause', `document.querySelector('#fixit').open`, 30000);
    ok(/limit for this month/.test(await text('#fixit h2')) && await js(`return !!document.querySelector('#fixit [data-view=settings]') && document.querySelector('#fixit summary').textContent === 'What ezv said'`), `a video pauses on it too: ${await text('#fixit h2')}`);
    await shot('u13-paused');
    await click('#fixit [data-view=settings]');
    await until('the limits again', `document.querySelector('#limits')`);
    await fill('#limits', { month: '' });
    await send('#limits');
    await until('no limit', `!document.querySelector('#spending progress')`);
    ok(true, 'and an empty field takes the limit away');

    // the universe gone, its episodes are videos of their own
    fs.rmSync(path.join(videos, 'night-shift'), { recursive: true });
    await js(`await refreshList(); show('video', ${JSON.stringify(first)})`);
    await until('the orphan', `document.querySelector('.crumb')`);
    ok(await js(`return !document.querySelector('.uni') && document.querySelectorAll('#videos .vid').length === 2 && !document.querySelector('.crumb button') && document.querySelector('.crumb img').naturalWidth > 0`), 'without its universe an episode is still whole');
    const discards = asked.filter((x) => /^Discard/.test(x.message)).length;
    ok(discards === 2, `nobody is asked about unsaved work when there is none: ${discards}`);
    console.log('e2e ✓ universe done');
    app.exit(0);
  } catch (e) {
    console.log('e2e ✗', e.message);
    await shot('u-failed').catch(() => {});
    console.log('e2e   page says:', (await text('#toast').catch(() => '')) || '(no note)', '|', (await text('#char').catch(() => '')).slice(0, 300));
    app.exit(1);
  }
};
