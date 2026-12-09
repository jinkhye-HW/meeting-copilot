const { contextBridge, ipcRenderer, webUtils } = require('electron')

const inv = ch => (...a) => ipcRenderer.invoke(ch, ...a), snd = ch => (...a) => ipcRenderer.send(ch, ...a)
contextBridge.exposeInMainWorld('mc', {
  config: inv('config'), settings: inv('settings'),
  opacity: snd('opacity'), win: snd('win'), openHome: snd('open-home'), startStop: snd('start-stop'),
  recState: snd('rec-state'), mouse: snd('mouse'), drag: snd('drag'),
  saveMeeting: inv('save-meeting'), diarize: inv('diarize'), meetings: inv('meetings'), meeting: inv('meeting'),
  saveNames: inv('save-names'), rename: inv('rename'), keyterms: inv('keyterms'), showFolder: snd('show-folder'),
  ask: inv('ask'), docs: inv('docs'), deleteDoc: inv('delete-doc'), addDocs: inv('add-docs'),
  filePath: f => webUtils.getPathForFile(f), // for drag-and-drop uploads
  on: (ch, fn) => ipcRenderer.on(ch, (_e, ...a) => fn(...a)),
})
