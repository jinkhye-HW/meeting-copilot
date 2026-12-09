// Meeting Copilot - thin Windows client. Keys and models live on the server; this app captures audio and shows results.
// Windows: `home` (main app: start, ask, meetings, knowledge, settings) and `overlay` (caption pill + suggestions, hidden from screen share).
const { app, BrowserWindow, ipcMain, globalShortcut, session, desktopCapturer, shell, screen, Tray, Menu, dialog } = require('electron')
const path = require('path'), fs = require('fs'), { spawn } = require('child_process')

try { process.loadEnvFile(path.join(__dirname, '.env')) } catch { /* settings come from the environment instead */ }
const SERVER = process.env.SERVER_URL || 'http://127.0.0.1:8620'
const TOKEN = process.env.APP_TOKEN || ''
const DATA = app.getPath('userData'), MEETINGS = path.join(DATA, 'meetings')
fs.mkdirSync(MEETINGS, { recursive: true })
const readJson = (f, d) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')) } catch { return d } }
const SETTINGS = path.join(DATA, 'settings.json')
let settings = { show: 'en', me: true, them: true, ...readJson(SETTINGS, {}) }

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

function openHome(meetingId) {
  if (home && !home.isDestroyed()) { home.show(); home.focus(); if (meetingId) send(home, 'open-meeting', meetingId); return }
  home = win({ width: 1200, height: 800, minWidth: 880, minHeight: 560, backgroundColor: '#161618' })
  home.loadFile('renderer/home.html', meetingId ? { hash: meetingId } : undefined)
  home.once('ready-to-show', () => home.show())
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
  tray.setToolTip('Meeting Copilot')
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Open Meeting Copilot', click: () => openHome() },
    { label: 'Start / stop live captions   Ctrl+Shift+R', click: startStop },
    { label: 'Show / hide captions   Ctrl+Shift+H', click: toggleOverlay },
    { label: 'Reset caption position', click: () => { fs.rmSync(path.join(DATA, 'overlay.json'), { force: true }); const v = overlay.isVisible(); overlay.destroy(); createOverlay(); v && overlay.once('ready-to-show', () => overlay.showInactive()) } },
    { type: 'separator' }, { label: 'Quit', click: () => app.quit() }]))
  tray.on('click', () => openHome())
  globalShortcut.register('Control+Shift+H', toggleOverlay)
  globalShortcut.register('Control+Shift+R', startStop)
})
app.on('will-quit', () => { globalShortcut.unregisterAll(); tunnel?.kill() })

// --- window plumbing
ipcMain.handle('config', () => ({ server: SERVER, token: TOKEN, settings }))
ipcMain.handle('settings', (_e, patch) => {
  if (patch) { settings = { ...settings, ...patch }; fs.writeFileSync(SETTINGS, JSON.stringify(settings)) }
  return settings
})
ipcMain.on('opacity', (_e, v) => overlay.setOpacity(Math.min(1, Math.max(0.2, +v))))
ipcMain.on('win', (e, cmd) => {
  const w = BrowserWindow.fromWebContents(e.sender)
  if (cmd === 'close') w === overlay ? overlay.hide() : (recording ? w.hide() : app.quit()) // keep running while a meeting is live
  else if (cmd === 'min') w === overlay ? w.hide() : w.minimize()
  else if (cmd === 'max') w.isMaximized() ? w.unmaximize() : w.maximize()
})
ipcMain.on('open-home', (_e, id) => openHome(id))
ipcMain.on('start-stop', startStop)
ipcMain.on('rec-state', (_e, s) => { recording = s; send(home, 'rec-state', s); if (!s) send(home, 'meetings-changed') })
ipcMain.on('meetings-changed', () => send(home, 'meetings-changed'))
ipcMain.on('mouse', (_e, inside) => overlay.setIgnoreMouseEvents(!inside, { forward: true }))
let dragFrom // drag the caption pill: the renderer sends how far the pointer moved since mousedown
ipcMain.on('drag', (_e, phase, dx, dy) => {
  if (phase === 'start') dragFrom = overlay.getPosition()
  else if (phase === 'move' && dragFrom) overlay.setPosition(Math.round(dragFrom[0] + dx), Math.round(dragFrom[1] + dy))
  else if (phase === 'end') { const [x, y] = overlay.getPosition(); fs.writeFileSync(path.join(DATA, 'overlay.json'), JSON.stringify({ x, y })) }
})

// --- meetings on disk: <userData>/meetings/<id>/{audio.webm, captions.json, diarized.json, names.json, meta.json}
const dir = id => { if (!/^[\w-]+$/.test(id)) throw new Error('bad id'); return path.join(MEETINGS, id) }

ipcMain.handle('save-meeting', (_e, { audio, captions, title }) => {
  const d = new Date(), p = n => String(n).padStart(2, '0') // local time, e.g. 20261209-170856
  const id = `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`
  fs.mkdirSync(dir(id))
  fs.writeFileSync(path.join(dir(id), 'audio.webm'), Buffer.from(audio))
  fs.writeFileSync(path.join(dir(id), 'captions.json'), JSON.stringify(captions))
  fs.writeFileSync(path.join(dir(id), 'meta.json'), JSON.stringify({ title: title || `Meeting ${d.toLocaleString()}`, status: 'processing' }))
  send(home, 'meetings-changed')
  return id
})

ipcMain.handle('diarize', async (_e, id) => {
  const meta = readJson(path.join(dir(id), 'meta.json'), {})
  try {
    const form = new FormData()
    form.append('file', new Blob([fs.readFileSync(path.join(dir(id), 'audio.webm'))]), 'audio.webm')
    form.append('keyterms', JSON.stringify(readJson(path.join(DATA, 'keyterms.json'), [])))
    form.append('title', meta.title); form.append('id', id)
    form.append('names', JSON.stringify(readJson(path.join(dir(id), 'names.json'), {})))
    fs.writeFileSync(path.join(dir(id), 'diarized.json'), JSON.stringify(await api('/diarize', { method: 'POST', body: form })))
    meta.status = 'ready'; delete meta.error
  } catch (err) { meta.status = 'failed'; meta.error = String(err.message || err) }
  fs.writeFileSync(path.join(dir(id), 'meta.json'), JSON.stringify(meta))
  send(home, 'meetings-changed')
  return meta
})

ipcMain.handle('meetings', () => fs.readdirSync(MEETINGS).filter(n => fs.existsSync(path.join(MEETINGS, n, 'meta.json')))
  .sort().reverse().map(id => ({ id, ...readJson(path.join(MEETINGS, id, 'meta.json'), {}) })))

ipcMain.handle('meeting', (_e, id) => ({
  id, ...readJson(path.join(dir(id), 'meta.json'), {}),
  audio: 'file:///' + path.join(dir(id), 'audio.webm').replace(/\\/g, '/'),
  diarized: readJson(path.join(dir(id), 'diarized.json'), null),
  captions: readJson(path.join(dir(id), 'captions.json'), []),
  names: readJson(path.join(dir(id), 'names.json'), {}),
}))

const syncMeta = (id, meta) => api(`/meetings/${id}/meta`, { method: 'POST', json: meta }).catch(() => {}) // search keeps names in step
ipcMain.handle('save-names', (_e, id, names) => { fs.writeFileSync(path.join(dir(id), 'names.json'), JSON.stringify(names)); syncMeta(id, { names }) })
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

// --- knowledge + ask (server side)
ipcMain.handle('ask', (_e, q, history) => api('/ask', { method: 'POST', json: { q, history } }))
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
