// What every drive of the real window needs: run code in its page, wait for something to be true, click, read, take a picture, check.
const fs = require('node:fs');
const path = require('node:path');

module.exports = (win) => {
  const shots = process.env.EZV_APP_SHOTS;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const js = (code) => win.webContents.executeJavaScript(`(async () => { ${code} })()`);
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
    ok: (cond, what) => { if (!cond) throw new Error(what); console.log('e2e ✓', what); },
  };
};
