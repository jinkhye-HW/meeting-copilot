// Meeting Copilot - thin Windows client. Keys and models live on the server; this app captures audio and shows results.
const { app, BrowserWindow, ipcMain, globalShortcut, session, desktopCapturer, shell, screen, Tray, Menu } = require('electron')
const path = require('path'), fs = require('fs'), { spawn } = require('child_process')

try { process.loadEnvFile(path.join(__dirname, '.env')) } catch { /* settings come from the environment instead */ }
const SERVER = process.env.SERVER_URL || 'http://127.0.0.1:8620'
const TOKEN = process.env.APP_TOKEN || ''
const MEETINGS = path.join(app.getPath('userData'), 'meetings')
fs.mkdirSync(MEETINGS, { recursive: true })

let overlay, home, tunnel, tray
const toggleOverlay = () => overlay.isVisible() ? overlay.hide() : overlay.showInactive()

function win(opts) {
  return new BrowserWindow({ frame: false, show: false, webPreferences: { preload: path.join(__dirname, 'preload.js') }, ...opts })
}

function createOverlay() {
  // caption strip at the bottom centre of the main screen; only the pill is drawn, the rest is transparent
  // transparent, not acrylic: Windows turns acrylic flat grey whenever the window is unfocused, which an overlay always is
  const wa = screen.getPrimaryDisplay().workArea, width = Math.min(1000, Math.round(wa.width * 0.64)), height = 440 // room for the menu
  const saved = readJson(path.join(app.getPath('userData'), 'overlay.json'), null) // where the user last dragged it
  overlay = win({ width, height, x: saved?.x ?? wa.x + Math.round((wa.width - width) / 2), y: saved?.y ?? wa.y + wa.height - height - 12,
    transparent: true, backgroundColor: '#00000000', alwaysOnTop: true, skipTaskbar: true, resizable: false, hasShadow: false, focusable: true })
  overlay.setAlwaysOnTop(true, 'screen-saver')
  overlay.setIgnoreMouseEvents(true, { forward: true }) // clicks reach the apps underneath; the renderer re-enables over the pill
  overlay.setContentProtection(process.env.SHOW_IN_CAPTURE !== '1') // hidden from screen share (Win10 2004+)
  overlay.loadFile('renderer/overlay.html')
  overlay.once('ready-to-show', () => overlay.show())
}

function openHome(meetingId) {
  if (home && !home.isDestroyed()) { home.show(); home.focus(); if (meetingId) home.webContents.send('open-meeting', meetingId); return }
  home = win({ width: 1180, height: 780, minWidth: 820, minHeight: 520, backgroundColor: '#161618' })
  home.loadFile('renderer/home.html', meetingId ? { hash: meetingId } : undefined)
  home.once('ready-to-show', () => home.show())
}

app.whenReady().then(() => {
  // SSH tunnel to the backend, so nothing on the server is exposed to the internet
  if (process.env.SSH_HOST) {
    const port = new URL(SERVER).port
    tunnel = spawn('ssh', ['-N', '-o', 'ExitOnForwardFailure=yes', '-o', 'ServerAliveInterval=30', '-L', `${port}:127.0.0.1:${port}`, process.env.SSH_HOST], { windowsHide: true })
  }
  // System audio ("them") = WASAPI loopback; the screen video track is dropped in the renderer
  session.defaultSession.setDisplayMediaRequestHandler((_req, cb) =>
    desktopCapturer.getSources({ types: ['screen'] }).then(s => cb({ video: s[0], audio: 'loopback' })))
  createOverlay()
  // tray icon: the way back after hiding the captions
  tray = new Tray(path.join(__dirname, 'assets', 'tray.png'))
  tray.setToolTip('Meeting Copilot')
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: 'Show / hide captions   Ctrl+Shift+H', click: toggleOverlay },
    { label: 'Start / stop   Ctrl+Shift+R', click: () => overlay.webContents.send('toggle-record') },
    { label: 'Reset caption position', click: () => { fs.rmSync(path.join(app.getPath('userData'), 'overlay.json'), { force: true }); overlay.destroy(); createOverlay() } },
    { label: 'Meeting library', click: () => openHome() },
    { type: 'separator' }, { label: 'Quit', click: () => app.quit() }]))
  tray.on('click', toggleOverlay)
  globalShortcut.register('Control+Shift+H', toggleOverlay)
  globalShortcut.register('Control+Shift+R', () => overlay.webContents.send('toggle-record'))
})
app.on('will-quit', () => { globalShortcut.unregisterAll(); tunnel?.kill() })
app.on('window-all-closed', () => app.quit())

ipcMain.handle('config', () => ({ server: SERVER, token: TOKEN }))
ipcMain.on('opacity', (_e, v) => overlay.setOpacity(Math.min(1, Math.max(0.2, +v))))
ipcMain.on('win', (e, cmd) => {
  const w = BrowserWindow.fromWebContents(e.sender)
  if (cmd === 'close') w === overlay ? app.quit() : w.close()
  else if (cmd === 'min') w === overlay ? w.hide() : w.minimize()
  else if (cmd === 'max') w.isMaximized() ? w.unmaximize() : w.maximize()
})
ipcMain.on('open-home', (_e, id) => openHome(id))
ipcMain.on('mouse', (_e, inside) => overlay.setIgnoreMouseEvents(!inside, { forward: true }))
// drag the caption pill: the renderer sends how far the pointer moved since mousedown
let dragFrom
ipcMain.on('drag', (_e, phase, dx, dy) => {
  if (phase === 'start') dragFrom = overlay.getPosition()
  else if (phase === 'move' && dragFrom) overlay.setPosition(Math.round(dragFrom[0] + dx), Math.round(dragFrom[1] + dy))
  else if (phase === 'end') { const [x, y] = overlay.getPosition(); fs.writeFileSync(path.join(app.getPath('userData'), 'overlay.json'), JSON.stringify({ x, y })) }
})

// --- meetings on disk: <userData>/meetings/<id>/{audio.webm, captions.json, diarized.json, names.json}
const dir = id => { if (!/^[\w-]+$/.test(id)) throw new Error('bad id'); return path.join(MEETINGS, id) }
const readJson = (f, d) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')) } catch { return d } }

ipcMain.handle('save-meeting', (_e, { audio, captions, title }) => {
  const d = new Date(), p = n => String(n).padStart(2, '0') // local time, e.g. 20261209-170856
  const id = `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`
  fs.mkdirSync(dir(id))
  fs.writeFileSync(path.join(dir(id), 'audio.webm'), Buffer.from(audio))
  fs.writeFileSync(path.join(dir(id), 'captions.json'), JSON.stringify(captions))
  fs.writeFileSync(path.join(dir(id), 'meta.json'), JSON.stringify({ title: title || `Meeting ${id}`, status: 'processing' }))
  return id
})

ipcMain.handle('diarize', async (_e, id) => {
  const meta = readJson(path.join(dir(id), 'meta.json'), {})
  try {
    const form = new FormData()
    form.append('file', new Blob([fs.readFileSync(path.join(dir(id), 'audio.webm'))]), 'audio.webm')
    form.append('keyterms', JSON.stringify(readJson(path.join(MEETINGS, '..', 'keyterms.json'), [])))
    form.append('title', meta.title)
    const r = await fetch(`${SERVER}/diarize`, { method: 'POST', headers: { 'x-token': TOKEN }, body: form })
    if (!r.ok) throw new Error(`server ${r.status}: ${(await r.text()).slice(0, 200)}`)
    fs.writeFileSync(path.join(dir(id), 'diarized.json'), await r.text())
    meta.status = 'ready'
  } catch (err) { meta.status = 'failed'; meta.error = String(err.message || err) }
  fs.writeFileSync(path.join(dir(id), 'meta.json'), JSON.stringify(meta))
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

ipcMain.handle('save-names', (_e, id, names) => fs.writeFileSync(path.join(dir(id), 'names.json'), JSON.stringify(names)))
ipcMain.handle('rename', (_e, id, title) => {
  const f = path.join(dir(id), 'meta.json'), m = readJson(f, {}); m.title = String(title).slice(0, 120)
  fs.writeFileSync(f, JSON.stringify(m))
})
ipcMain.handle('keyterms', (_e, terms) => {
  const f = path.join(MEETINGS, '..', 'keyterms.json')
  if (terms) fs.writeFileSync(f, JSON.stringify(terms.map(String).map(t => t.trim().slice(0, 30)).filter(Boolean).slice(0, 20)))
  return readJson(f, [])
})
ipcMain.on('show-folder', (_e, id) => shell.openPath(dir(id)))
