const { contextBridge, ipcRenderer, webUtils } = require('electron')

const inv = ch => (...a) => ipcRenderer.invoke(ch, ...a), snd = ch => (...a) => ipcRenderer.send(ch, ...a)
contextBridge.exposeInMainWorld('mc', {
  config: inv('config'), settings: inv('settings'), lang: ipcRenderer.sendSync('lang'), // UI language, needed before the page draws
  opacity: snd('opacity'), win: snd('win'), openHome: snd('open-home'), startStop: snd('start-stop'), showBar: snd('show-bar'),
  recState: snd('rec-state'), mouse: snd('mouse'), drag: snd('drag'),
  panel: snd('panel'), panelData: snd('panel-data'), panelLast: inv('panel-last'), panelOpen: inv('panel-open'), panelResize: snd('panel-resize'),
  saveMeeting: inv('save-meeting'), diarize: inv('diarize'), importMeetings: inv('import-meetings'), deleteMeeting: inv('delete-meeting'),meetings: inv('meetings'), meeting: inv('meeting'),
  saveNames: inv('save-names'), saveTranscript: inv('save-transcript'), rename: inv('rename'), keyterms: inv('keyterms'), showFolder: snd('show-folder'), mail: snd('mail'),
  ask: inv('ask'), call: inv('call'), docs: inv('docs'), deleteDoc: inv('delete-doc'), addDocs: inv('add-docs'),
  filePath: f => webUtils.getPathForFile(f), // for drag-and-drop uploads
  on: (ch, fn) => ipcRenderer.on(ch, (_e, ...a) => fn(...a)),
})
