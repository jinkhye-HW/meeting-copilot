// Meeting Copilot - thin Windows client. Keys and models live on the server; this app captures audio and shows results.
// Windows: `home` (main app: start, ask, meetings, knowledge, settings) and `overlay` (caption pill + suggestions, hidden from screen share).
const { app, BrowserWindow, ipcMain, globalShortcut, session, desktopCapturer, shell, screen, Tray, Menu, dialog, nativeTheme } = require('electron')
const path = require('path'), fs = require('fs'), { spawn } = require('child_process')

try { process.loadEnvFile(path.join(__dirname, '.env')) } catch { /* settings come from the environment instead */ }
const SERVER = process.env.SERVER_URL || 'http://127.0.0.1:8620'
const TOKEN = process.env.APP_TOKEN || ''
const DATA = app.getPath('userData'), MEETINGS = path.join(DATA, 'meetings')
fs.mkdirSync(MEETINGS, { recursive: true })
const readJson = (f, d) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')) } catch { return d } }
const SETTINGS = path.join(DATA, 'settings.json')
let settings = { show: 'zh', me: true, them: true, ...readJson(SETTINGS, {}) }

let overlay, home, tunnel, tray, recording = null // recording = {t0} while live
const send = (w, ch, ...a) => w && !w.isDestroyed() && w.webContents.send(ch, ...a)
const toggleOverlay = () => overlay.isVisible() ? overlay.hide() : overlay.showInactive()
const startStop = () => { if (!recording) overlay.showInactive(); send(overlay, 'toggle-record') }

async function api(p, opts = {}) {
  const r = await fetch(SERVER + p, { ...opts, headers: { 'x-token': TOKEN, ...(opts.json ? { 'content-type': 'application/json' } : {}), ...opts.headers },
    body: opts.json ? JSON.stringify(opts.json) : opts.body })
  if (!r.ok) throw new Error(`server ${r.status}: ${(await r.text()).slice(0, 200)}`)
  return r.json()
}

function win(opts) {
  return new BrowserWindow({ frame: false, show: false, webPreferences: { preload: path.join(__dirname, 'preload.js') }, ...opts })
}

function createOverlay() {
  // caption strip at the bottom centre of the main screen; only the pill (and a suggestion card) is drawn, the rest is transparent
  // transparent, not acrylic: Windows turns acrylic flat grey whenever the window is unfocused, which an overlay always is
  const wa = screen.getPrimaryDisplay().workArea, width = Math.min(1000, Math.round(wa.width * 0.64)), height = Math.min(560, wa.height - 40)
  const saved = readJson(path.join(DATA, 'overlay.json'), null) // where the user last dragged it, kept on screen
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v))
  overlay = win({ width, height,
    x: clamp(saved?.x ?? wa.x + Math.round((wa.width - width) / 2), wa.x - width / 2, wa.x + wa.width - width / 2),
    y: clamp(saved?.y ?? wa.y + wa.height - height - 12, wa.y - height + 120, wa.y + wa.height - height),
    transparent: true, backgroundColor: '#00000000', alwaysOnTop: true, skipTaskbar: true, resizable: false, hasShadow: false })
  overlay.setAlwaysOnTop(true, 'screen-saver')
  overlay.setIgnoreMouseEvents(true, { forward: true }) // clicks reach the apps underneath; the renderer re-enables over the pill
  overlay.setContentProtection(process.env.SHOW_IN_CAPTURE !== '1') // hidden from screen share (Win10 2004+)
  overlay.loadFile('renderer/overlay.html') // stays hidden until a meeting starts
}

// small "Recording" tag, top-right, while live; unlike the captions it is NOT hidden from screen share, so people on the call can see it
let badge
function recBadge(on) {
  if (!on) { badge?.destroy(); badge = null; return }
  if (badge) return
  const wa = screen.getPrimaryDisplay().workArea
  badge = win({ width: 108, height: 26, x: wa.x + wa.width - 120, y: wa.y + 10, transparent: true, backgroundColor: '#00000000', alwaysOnTop: true,
    skipTaskbar: true, resizable: false, hasShadow: false, focusable: false, minimizable: false, maximizable: false })
  badge.setAlwaysOnTop(true, 'screen-saver'); badge.setIgnoreMouseEvents(true)
  badge.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(`<body style="margin:0;display:grid;place-items:center;height:100vh;font:500 12px 'Segoe UI Variable','Segoe UI',sans-serif">
    <div style="display:flex;align-items:center;gap:6px;padding:4px 10px;border-radius:13px;background:rgba(20,20,22,.55);border:.5px solid rgba(255,255,255,.18);color:rgba(255,255,255,.78)">
    <span style="width:6px;height:6px;border-radius:3px;background:#ff5f57"></span>${settings.show === 'zh' ? '录音中' : 'Recording'}</div></body>`))
  badge.once('ready-to-show', () => badge?.showInactive())
}

// floating windows toggled from the caption bar: Brief (with the live agenda checklist) and Suggestions; each keeps its position and size
const panels = {}, panelLast = {}, PANELS = path.join(DATA, 'panels.json')
function togglePanel(kind) {
  const p = panels[kind]
  if (p && !p.isDestroyed()) return p.isVisible() ? p.hide() : p.showInactive()
  const wa = screen.getPrimaryDisplay().workArea
  // Brief top-right; Suggestions a wide, short strip at the top centre, under the webcam, so reading one keeps your eyes near the camera
  const b = readJson(PANELS, {})[kind] || (kind === 'cards' ? { width: Math.min(720, Math.round(wa.width * 0.5)), height: 150, x: wa.x + Math.round((wa.width - Math.min(720, Math.round(wa.width * 0.5))) / 2), y: wa.y + 6 }
    : { width: 300, height: 360, x: wa.x + wa.width - 320, y: wa.y + 80 })
  const w = panels[kind] = win({ ...b, transparent: true, backgroundColor: '#00000000', alwaysOnTop: true, skipTaskbar: true, resizable: false,
    hasShadow: false, minimizable: false, maximizable: false })
  w.setAlwaysOnTop(true, 'screen-saver')
  w.setContentProtection(process.env.SHOW_IN_CAPTURE !== '1') // hidden from screen share, like the captions
  w.loadFile('renderer/panel.html', { query: { kind } })
  w.once('ready-to-show', () => w.showInactive())
  w.on('moved', () => keepPanel(kind))
}
const keepPanel = kind => { const all = readJson(PANELS, {}); all[kind] = panels[kind].getBounds(); fs.writeFileSync(PANELS, JSON.stringify(all)) }

function openHome(meetingId) {
  if (home && !home.isDestroyed()) { home.show(); home.focus(); if (meetingId) send(home, 'open-meeting', meetingId); return }
  // acrylic = real blurred-desktop glass (Win11 22H2+; flattens when unfocused, older Windows falls back to the page's dark smoke)
  nativeTheme.themeSource = 'dark' // dark acrylic even when Windows is in light mode
  home = win({ width: 1200, height: 800, minWidth: 880, minHeight: 560, backgroundColor: '#00000000', backgroundMaterial: 'acrylic' })
  home.loadFile('renderer/home.html', meetingId ? { hash: meetingId } : undefined)
  home.once('ready-to-show', () => { home.show(); if (process.env.DEMO_FULLSCREEN === '1') home.setFullScreen(true) }) // demo recording: nothing else on screen
}

app.whenReady().then(() => {
  // SSH tunnel to the backend, so nothing on the server is exposed to the internet
  if (process.env.SSH_HOST) {
    const port = new URL(SERVER).port
    tunnel = spawn('ssh', ['-N', '-o', 'ExitOnForwardFailure=yes', '-o', 'ServerAliveInterval=30', '-L', `${port}:127.0.0.1:${port}`, process.env.SSH_HOST], { windowsHide: true })
  }
  // System audio (the call) = WASAPI loopback; the screen video track is dropped in the renderer
  session.defaultSession.setDisplayMediaRequestHandler((_req, cb) =>
    desktopCapturer.getSources({ types: ['screen'] }).then(s => cb({ video: s[0], audio: 'loopback' })))
  createOverlay()
  openHome()
  tray = new Tray(path.join(__dirname, 'assets', 'tray.png'))
  const zh = settings.show === 'zh' // tray menu in the language set at start
  tray.setToolTip(zh ? '会议助手' : 'Meeting Copilot')
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: zh ? '打开会议助手' : 'Open Meeting Copilot', click: () => openHome() },
    { label: (zh ? '开始 / 停止实时字幕' : 'Start / stop live captions') + '   Ctrl+Shift+R', click: startStop },
    { label: (zh ? '显示 / 隐藏字幕' : 'Show / hide captions') + '   Ctrl+Shift+H', click: toggleOverlay },
    { label: zh ? '重置字幕位置' : 'Reset caption position', click: () => { fs.rmSync(path.join(DATA, 'overlay.json'), { force: true }); const v = overlay.isVisible(); overlay.destroy(); createOverlay(); v && overlay.once('ready-to-show', () => overlay.showInactive()) } },
    { type: 'separator' }, { label: zh ? '退出' : 'Quit', click: () => app.quit() }]))
  tray.on('click', () => openHome())
  globalShortcut.register('Control+Shift+H', toggleOverlay)
  globalShortcut.register('Control+Shift+R', startStop)
})
app.on('will-quit', () => { globalShortcut.unregisterAll(); tunnel?.kill() })

// --- window plumbing
ipcMain.handle('config', () => ({ server: SERVER, token: TOKEN, settings }))
ipcMain.handle('settings', (_e, patch) => {
  const lang = settings.show
  if (patch) { settings = { ...settings, ...patch }; fs.writeFileSync(SETTINGS, JSON.stringify(settings)) }
  // new language: redraw every window in it (the caption bar only when idle, so a live meeting keeps going)
  if (settings.show !== lang) BrowserWindow.getAllWindows().forEach(w => (w !== overlay || !recording) && w.webContents.reload())
  return settings
})
ipcMain.on('lang', e => e.returnValue = settings.show)
ipcMain.on('opacity', (_e, v) => overlay.setOpacity(Math.min(1, Math.max(0.2, +v))))
ipcMain.on('win', (e, cmd) => {
  const w = BrowserWindow.fromWebContents(e.sender)
  if (Object.values(panels).includes(w)) return w.hide()
  if (cmd === 'close') w === overlay ? overlay.hide() : (recording ? w.hide() : app.quit()) // keep running while a meeting is live
  else if (cmd === 'min') w === overlay ? w.hide() : w.minimize()
  else if (cmd === 'max') w.isMaximized() ? w.unmaximize() : w.maximize()
})
ipcMain.on('open-home', (_e, id) => openHome(id))
ipcMain.on('start-stop', startStop)
ipcMain.on('show-bar', () => overlay.showInactive()) // the caption bar, idle: Start, Brief, Suggestions are on it
ipcMain.on('rec-state', (_e, s) => {
  recording = s; send(home, 'rec-state', s); recBadge(!!s); if (!s) send(home, 'meetings-changed')
  if (s) for (const k of ['brief', 'cards']) { panelLast[k] = null; send(panels[k], 'panel-data', null) } // a new meeting starts clean
})
ipcMain.on('meetings-changed', () => send(home, 'meetings-changed'))
ipcMain.on('mouse', (_e, inside) => overlay.setIgnoreMouseEvents(!inside, { forward: true }))
ipcMain.on('panel', (_e, kind) => ['brief', 'cards'].includes(kind) && togglePanel(kind))
ipcMain.on('panel-data', (_e, kind, data) => {
  if (kind === 'cards' && data) panelLast.cards = [data, ...(panelLast.cards || [])].slice(0, 50) // this meeting's suggestions, newest first
  else if (data) panelLast[kind] = data
  send(panels[kind], 'panel-data', data)
})
ipcMain.handle('panel-open', (_e, kind) => !!panels[kind] && !panels[kind].isDestroyed() && panels[kind].isVisible())
ipcMain.handle('panel-last', (_e, kind) => panelLast[kind])
let resizeFrom
ipcMain.on('panel-resize', (e, phase, dx, dy) => {
  const w = BrowserWindow.fromWebContents(e.sender), kind = Object.keys(panels).find(k => panels[k] === w)
  if (!kind) return
  if (phase === 'start') resizeFrom = w.getBounds()
  else if (phase === 'move' && resizeFrom) w.setBounds({ ...resizeFrom, width: Math.max(220, Math.round(resizeFrom.width + dx)), height: Math.max(140, Math.round(resizeFrom.height + dy)) })
  else if (phase === 'end') keepPanel(kind)
})
let dragFrom // drag the caption pill: the renderer sends how far the pointer moved since mousedown
ipcMain.on('drag', (_e, phase, dx, dy) => {
  if (phase === 'start') dragFrom = overlay.getPosition()
  else if (phase === 'move' && dragFrom) overlay.setPosition(Math.round(dragFrom[0] + dx), Math.round(dragFrom[1] + dy))
  else if (phase === 'end') { const [x, y] = overlay.getPosition(); fs.writeFileSync(path.join(DATA, 'overlay.json'), JSON.stringify({ x, y })) }
})

// --- meetings on disk: <userData>/meetings/<id>/{audio.webm, captions.json, diarized.json, names.json, meta.json}
const dir = id => { if (!/^[\w-]+$/.test(id)) throw new Error('bad id'); return path.join(MEETINGS, id) }
const p2 = n => String(n).padStart(2, '0')
const stamp = d => `${d.getFullYear()}${p2(d.getMonth() + 1)}${p2(d.getDate())}-${p2(d.getHours())}${p2(d.getMinutes())}${p2(d.getSeconds())}` // local time, e.g. 20261209-170856
const audioFile = id => path.join(dir(id), fs.readdirSync(dir(id)).find(f => f.startsWith('audio.')) || 'audio.webm') // recorded = .webm, imported = original type

ipcMain.handle('save-meeting', (_e, { audio, captions, title }) => {
  const d = new Date(), id = stamp(d)
  fs.mkdirSync(dir(id))
  fs.writeFileSync(path.join(dir(id), 'audio.webm'), Buffer.from(audio))
  fs.writeFileSync(path.join(dir(id), 'captions.json'), JSON.stringify(captions))
  fs.writeFileSync(path.join(dir(id), 'meta.json'), JSON.stringify({ title: title || `Meeting ${d.toLocaleString()}`, status: 'processing' }))
  send(home, 'meetings-changed')
  return id
})

const diarize = async id => {
  const meta = readJson(path.join(dir(id), 'meta.json'), {})
  try {
    const form = new FormData(), a = audioFile(id)
    // shortcut: reads the whole file into memory; a 2 GB+ video would fail, stream it if people import long videos
    form.append('file', new Blob([fs.readFileSync(a)]), path.basename(a))
    form.append('keyterms', JSON.stringify(readJson(path.join(DATA, 'keyterms.json'), [])))
    form.append('title', meta.title); form.append('id', id); form.append('lang', settings.show) // notes + minutes in the reader's language
    form.append('names', JSON.stringify(readJson(path.join(dir(id), 'names.json'), {})))
    const d = await api('/diarize', { method: 'POST', body: form })
    fs.writeFileSync(path.join(dir(id), 'diarized.json'), JSON.stringify(d))
    if (/^Meeting /.test(meta.title) && d.title && !/^Meeting /.test(d.title)) meta.title = d.title // the server named it from what was said
    const namesFile = path.join(dir(id), 'names.json') // speakers recognised by voice; names the user already typed win
    if (Object.keys(d.voice_names || {}).length) fs.writeFileSync(namesFile, JSON.stringify({ ...d.voice_names, ...readJson(namesFile, {}) }))
    meta.status = 'ready'; delete meta.error
  } catch (err) { meta.status = 'failed'; meta.error = String(err.message || err) }
  fs.writeFileSync(path.join(dir(id), 'meta.json'), JSON.stringify(meta))
  send(home, 'meetings-changed')
  return meta
}
ipcMain.handle('diarize', (_e, id) => diarize(id))
ipcMain.handle('delete-meeting', async (_e, id) => { // the list asks "Delete?" first
  await api(`/meetings/${id}`, { method: 'DELETE' }) // server first: if it is offline, nothing is lost and Ask never cites a meeting that is gone
  fs.rmSync(dir(id), { recursive: true, force: true })
})

// an existing recording (Teams/Zoom export, phone voice memo): copy it in, then the same speaker split as a live meeting
const RECORDINGS = ['mp3', 'm4a', 'wav', 'webm', 'ogg', 'flac', 'aac', 'mp4', 'mov'] // all play in the app's player; the server converts them for MOSS
ipcMain.handle('import-meetings', async (_e, paths) => {
  if (!paths?.length) {
    const r = await dialog.showOpenDialog(home, { properties: ['openFile', 'multiSelections'], filters: [{ name: 'Audio or video', extensions: RECORDINGS }] })
    paths = r.canceled ? [] : r.filePaths
  }
  const ids = []
  for (const f of paths.filter(f => RECORDINGS.includes(path.extname(f).slice(1).toLowerCase()))) {
    let t = fs.statSync(f).mtime, id = stamp(t) // dated by the file, so an old meeting sorts where it happened
    while (fs.existsSync(dir(id))) id = stamp(t = new Date(t.getTime() + 1000))
    fs.mkdirSync(dir(id))
    fs.copyFileSync(f, path.join(dir(id), 'audio' + path.extname(f).toLowerCase()))
    fs.writeFileSync(path.join(dir(id), 'meta.json'), JSON.stringify({ title: `Meeting ${t.toLocaleString()}`, status: 'processing' })) // placeholder: the server names it from what was said
    ids.push(id)
  }
  if (ids.length) send(home, 'meetings-changed');
  (async () => { for (const id of ids) await diarize(id) })() // one at a time in the background; each meeting shows "processing" till done
  return ids
})

ipcMain.handle('meetings', () => fs.readdirSync(MEETINGS).filter(n => fs.existsSync(path.join(MEETINGS, n, 'meta.json')))
  .sort().reverse().map(id => ({ id, ...readJson(path.join(MEETINGS, id, 'meta.json'), {}) })))

ipcMain.handle('meeting', (_e, id) => ({
  id, ...readJson(path.join(dir(id), 'meta.json'), {}),
  audio: 'file:///' + audioFile(id).replace(/\\/g, '/'),
  diarized: readJson(path.join(dir(id), 'diarized.json'), null),
  captions: readJson(path.join(dir(id), 'captions.json'), []),
  names: readJson(path.join(dir(id), 'names.json'), {}),
}))

const syncMeta = (id, meta) => api(`/meetings/${id}/meta`, { method: 'POST', json: meta }).catch(() => {}) // search keeps names in step
ipcMain.handle('save-names', (_e, id, names) => { fs.writeFileSync(path.join(dir(id), 'names.json'), JSON.stringify(names)); syncMeta(id, { names }) })
// a line edited by hand (saved here first, so the edit survives the server being offline) or "Tidy up" on an older meeting (needs the server)
ipcMain.handle('save-transcript', async (_e, id, segments, doTidy) => {
  const f = path.join(dir(id), 'diarized.json'), d = readJson(f, null)
  if (!d) throw new Error('no transcript')
  if (!doTidy) { d.segments = segments; fs.writeFileSync(f, JSON.stringify(d)) }
  const sync = api(`/meetings/${id}/transcript`, { method: 'POST', json: { segments, tidy: !!doTidy, title: readJson(path.join(dir(id), 'meta.json'), {}).title,
    names: readJson(path.join(dir(id), 'names.json'), {}), keyterms: readJson(path.join(DATA, 'keyterms.json'), []) } })
  if (!doTidy) { sync.catch(() => {}); return d } // Ask catches up on the next edit or tidy
  d.segments = (await sync).segments; fs.writeFileSync(f, JSON.stringify(d))
  return d
})
ipcMain.handle('rename', (_e, id, title) => {
  const f = path.join(dir(id), 'meta.json'), m = readJson(f, {}); m.title = String(title).slice(0, 120)
  fs.writeFileSync(f, JSON.stringify(m)); syncMeta(id, { title: m.title })
})
ipcMain.handle('keyterms', (_e, terms) => {
  const f = path.join(DATA, 'keyterms.json')
  if (terms) fs.writeFileSync(f, JSON.stringify(terms.map(String).map(t => t.trim().slice(0, 30)).filter(Boolean).slice(0, 20)))
  return readJson(f, [])
})
ipcMain.on('show-folder', (_e, id) => shell.openPath(dir(id)))
ipcMain.on('mail', (_e, subject, body) => shell.openExternal(`mailto:?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`)) // the user's own mail app, nothing is sent

// --- knowledge + ask (server side)
// Ask streams: each NDJSON line ({sources} | {text: answer so far} | {done} | {error}) goes to the window as it arrives
ipcMain.handle('ask', async (e, q, history, sid) => {
  const r = await fetch(SERVER + '/ask', { method: 'POST', headers: { 'x-token': TOKEN, 'content-type': 'application/json' }, body: JSON.stringify({ q, history, stream: true }) })
  if (!r.ok) throw new Error(`server ${r.status}: ${(await r.text()).slice(0, 200)}`)
  const dec = new TextDecoder(), out = {}
  let buf = ''
  for await (const chunk of r.body) {
    buf += dec.decode(chunk, { stream: true })
    for (let i; (i = buf.indexOf('\n')) >= 0; buf = buf.slice(i + 1)) {
      const o = JSON.parse(buf.slice(0, i)); Object.assign(out, o)
      if (!e.sender.isDestroyed()) e.sender.send('ask-chunk', sid, o)
    }
  }
  if (out.error) throw new Error(out.error)
  return { answer: out.done ?? out.text ?? '', sources: out.sources || [] }
})
// notes, open actions, rewrite box, prep plan: plain JSON calls, limited to these paths
ipcMain.handle('call', (_e, p, json) => {
  if (!/^\/(meetings\/[\w-]+\/notes|actions(\/done)?|rewrite|plan(\/brief)?|voices(\/forget)?)$/.test(p)) throw new Error('not allowed: ' + p)
  return api(p, json === undefined ? {} : { method: 'POST', json })
})
ipcMain.handle('docs', () => api('/docs'))
ipcMain.handle('delete-doc', (_e, id) => api(`/docs/${encodeURIComponent(id)}`, { method: 'DELETE' }))
ipcMain.handle('add-docs', async (_e, paths) => {
  if (!paths?.length) {
    const r = await dialog.showOpenDialog(home, { properties: ['openFile', 'multiSelections'],
      filters: [{ name: 'Documents', extensions: ['pdf', 'docx', 'pptx', 'txt', 'md', 'csv'] }] })
    paths = r.canceled ? [] : r.filePaths
  }
  const out = []
  for (const p of paths) {
    const form = new FormData(); form.append('file', new Blob([fs.readFileSync(p)]), path.basename(p))
    try { out.push(await api('/docs', { method: 'POST', body: form })) } catch (e) { out.push({ title: path.basename(p), status: 'error: ' + e.message }) }
  }
  return out
})
