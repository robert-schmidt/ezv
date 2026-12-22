// The only doors from the page to the machine. Each is a named request that main.js checks; the page never gets Node.
const { contextBridge, ipcRenderer, webUtils } = require('electron');

const ask = (name) => (...args) => ipcRenderer.invoke(name, ...args);
contextBridge.exposeInMainWorld('ezv', {
  state: ask('state'), tool: ask('tool'), setKey: ask('setKey'), defaults: ask('defaults'), chooseFolder: ask('chooseFolder'),
  fix: ask('fix'), open: ask('open'), trash: ask('trash'), confirm: ask('confirm'), update: ask('update'), copy: ask('copy'), login: ask('login'), providers: ask('providers'), limits: ask('limits'), universeLimit: ask('universeLimit'), cancelLogin: ask('cancelLogin'),
  licence: ask('licence'), code: ask('code'),
  pathOf: (file) => webUtils.getPathForFile(file),  // where a dropped file is: the CLI copies it from there
  onLog: (fn) => ipcRenderer.on('log', (_e, line) => fn(line)),
  onUpdate: (fn) => ipcRenderer.on('update', (_e, s) => fn(s)),
});
