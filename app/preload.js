const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('mc', {
  config: () => ipcRenderer.invoke('config'),
  opacity: v => ipcRenderer.send('opacity', v),
  win: cmd => ipcRenderer.send('win', cmd),
  openHome: id => ipcRenderer.send('open-home', id),
  mouse: inside => ipcRenderer.send('mouse', inside),
  drag: (phase, dx, dy) => ipcRenderer.send('drag', phase, dx, dy),
  saveMeeting: m => ipcRenderer.invoke('save-meeting', m),
  diarize: id => ipcRenderer.invoke('diarize', id),
  meetings: () => ipcRenderer.invoke('meetings'),
  meeting: id => ipcRenderer.invoke('meeting', id),
  saveNames: (id, names) => ipcRenderer.invoke('save-names', id, names),
  rename: (id, title) => ipcRenderer.invoke('rename', id, title),
  keyterms: terms => ipcRenderer.invoke('keyterms', terms),
  showFolder: id => ipcRenderer.send('show-folder', id),
  on: (ch, fn) => ipcRenderer.on(ch, (_e, ...a) => fn(...a)),
})
