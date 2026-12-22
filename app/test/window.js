// What every drive of the real window needs: run code in its page, wait for something to be true, click, read, take a picture, check.
const fs = require('node:fs');
const path = require('node:path');

module.exports = (win, asked) => {
  const shots = process.env.EZV_APP_SHOTS;
  const run = (code) => win.webContents.executeJavaScript(`(async () => { ${code} })()`);
  // the app's questions are answered in the window itself, by their own buttons: yes, no while asked.refuse is set, left open while asked.hold is.
  // What each one said is kept in `asked`
  const answer = async () => {
    if (asked.hold) return;
    const q = await run(`const b = document.querySelector('#sure'); if (!b?.open) return null;
      const t = (s) => b.querySelector(s).textContent, q = { message: t('h2'), detail: t('.detail'), button: t('[value=yes]'), tone: b.className };
      b.querySelector('[value=${asked.refuse ? 'no' : 'yes'}]').click(); return q`);
    if (q) asked.push(q);
  };
  const js = async (code) => { const r = await run(code); await answer(); return r; };
  const sleep = async (ms) => { for (const t = Date.now(); Date.now() - t < ms;) { await new Promise((r) => setTimeout(r, Math.min(100, ms))); await answer(); } };
  const until = async (what, cond, ms = 20000) => {
    for (const t = Date.now(); ;) {
      const r = await js(`return !!(${cond})`);
      if (r) return r;
      if (Date.now() - t > ms) throw new Error(`timed out waiting for ${what}`);
      await sleep(250);
    }
  };
  return {
    sleep, js, until,
    shot: async (name) => { await sleep(350); fs.writeFileSync(path.join(shots, `${name}.png`), (await win.webContents.capturePage()).toPNG()); },
    click: (sel) => js(`document.querySelector(${JSON.stringify(sel)}).click()`),
    text: (sel) => js(`return document.querySelector(${JSON.stringify(sel)})?.textContent || ''`),
    // a button nobody can tell is one: no edge and no ground of its own. Rows, pictures and named links are told by what they are
    plainButtons: () => js(`return [...document.querySelectorAll('button')].filter((b) => b.checkVisibility() && !b.matches('.link, .x, .vid, .fold, .pic, .face.add, .shelf button, .tries button'))
      .filter((b) => { const c = getComputedStyle(b); return c.borderTopWidth === '0px' || /, 0\\)$/.test(c.borderTopColor); }).map((b) => b.textContent.trim() || b.title)`),
    ok: (cond, what) => { if (!cond) throw new Error(what); console.log('e2e ✓', what); },
  };
};
