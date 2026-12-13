// Caption line: capture the room mic + call audio, stream each to the backend's /live, show ONE line in the reader's language,
// record both mixed to WebM, then hand the recording to the backend for the speaker split.
const $ = id => document.getElementById(id)
const on = { me: true, them: true }
let cfg, show = 'en', rec = null, captions = [], latest = {}, fadeTimer, suggTimer, overSugg = false

const CARD = { answer: 'Suggested answer', 'heads-up': 'Heads-up', missing: 'Not covered yet', ask: 'You could ask', 'follow-up': 'Still open from before' }
let agendaDone = 0
function agenda({ items, now }) { // from the server: Prep-page topics, ticked as the conversation covers them
  const done = items.filter(x => x.done).length
  $('agendaBtn').hidden = !items.length; $('agendaN').textContent = `${done}/${items.length}`
  if (done > agendaDone) { $('agendaBtn').classList.add('ping'); setTimeout(() => $('agendaBtn').classList.remove('ping'), 1500) }
  agendaDone = done
  window.mc.panelData('brief', { items, now }) // the floating Brief window shows the checklist
}
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
// same rule as the server's is_zh: more Han characters than Latin words = Chinese
const isZh = t => (t.match(/[一-鿿]/g) || []).length > (t.match(/[A-Za-z]+/g) || []).length
const readable = t => isZh(t) === (show === 'zh')

function caption(html) { // show a line, fade it out after a few quiet seconds
  $('text').className = ''; $('text').innerHTML = html; $('pill').classList.remove('quiet')
  clearTimeout(fadeTimer); fadeTimer = setTimeout(() => rec && $('pill').classList.add('quiet'), 7000)
}
function status(html, action) {
  $('text').className = 'hint'; $('text').innerHTML = `<span style="display:flex;align-items:center;gap:10px">${html}</span>`
  if (action) { const b = document.createElement('button'); b.className = 'act'; b.textContent = action[0]; b.onclick = action[1]; $('text').firstChild.append(b) }
}

function onEvent(who, { action, data = {} }) {
  const entry = () => captions.find(c => c.who === who && c.turn === data.turn)
  if (action === 'input.transcript.updated') {
    const t = data.text || '', st = data.stable_text || ''
    if (t && readable(t)) caption(t.startsWith(st) ? `${esc(st)}<span class="u">${esc(t.slice(st.length))}</span>` : esc(t))
  } else if (action === 'input.transcript.done') {
    captions.push({ who, turn: data.turn, t: (Date.now() - rec.t0) / 1000, text: data.text, tr: '' })
    if (readable(data.text)) caption(esc(data.text)) // otherwise wait for its translation
  } else if (action === 'input.transcript.revised') {
    const c = entry(); if (c) c.text = data.text
  } else if (action === 'translation' || action === 'translation.partial') {
    // drafts (no turn) belong to the sentence being spoken; never let an older sentence replace a newer one
    if (data.turn && +data.turn < (latest[who] || 0)) { const c = entry(); if (c && action === 'translation') c.tr = data.text; return }
    if (data.turn) latest[who] = +data.turn
    if (action === 'translation') { const c = entry(); if (c) c.tr = data.text }
    caption(esc(data.text))
  } else if (action === 'suggestion') {
    window.mc.panelData('cards', data) // kept in the Suggestions window; the pop-up card only shows when that window is closed
    window.mc.panelOpen('cards').then(open => open || popCard(data))
  } else if (action === 'agenda') agenda(data)
  else if (action === 'error') console.warn('live error', who, data)
}

function popCard(data) {
  $('suggK').textContent = L(CARD[data.kind] || CARD.answer); $('suggQ').textContent = data.q; $('suggA').textContent = data.a
  $('suggS').textContent = data.sources?.length ? L('From') + ' ' + data.sources.map(s => s.kind === 'meeting' && s.t != null ? `${s.title} · ${mmss(s.t)}` : s.title).join(', ') : ''
  $('sugg').hidden = false; $('sugg').style.animation = 'none'; $('sugg').offsetHeight; $('sugg').style.animation = '' // replay the entrance
  clearTimeout(suggTimer); suggTimer = setTimeout(() => { if (!overSugg) $('sugg').hidden = true }, 30000)
}

async function liveStream(who, stream) {
  const ctx = new AudioContext({ sampleRate: 16000 }) // Chromium resamples the source to 16 kHz
  await ctx.audioWorklet.addModule('pcm-worklet.js')
  const node = new AudioWorkletNode(ctx, 'pcm16')
  ctx.createMediaStreamSource(stream).connect(node); node.connect(ctx.destination) // worklet writes no output, so this is silent
  const s = { ctx, ws: null }
  const connect = () => {
    s.ws = new WebSocket(`${cfg.server.replace(/^http/, 'ws')}/live?token=${encodeURIComponent(cfg.token)}&source=zh&target=en&show=${show}&who=${who}&meeting=${rec.t0}`)
    s.ws.onmessage = e => onEvent(who, JSON.parse(e.data))
    s.ws.onclose = () => { if (rec && !rec.stopping) setTimeout(connect, 1000) } // MOSS ends sessions at 60 min; just reconnect
  }
  connect()
  node.port.onmessage = e => s.ws.readyState === 1 && s.ws.send(e.data)
  return s
}

async function start() {
  captions = []; latest = {}; $('sugg').hidden = true; agendaDone = 0; $('agendaBtn').hidden = true
  cfg = await window.mc.config(); show = cfg.settings.show; Object.assign(on, { me: cfg.settings.me, them: cfg.settings.them })
  const streams = []
  try {
    if (on.me) streams.push(['me', await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })])
    if (on.them) {
      const d = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true })
      d.getVideoTracks().forEach(t => t.stop()) // only the loopback audio is needed
      if (d.getAudioTracks().length) streams.push(['them', new MediaStream(d.getAudioTracks())])
    }
  } catch (e) { streams.forEach(([, s]) => s.getTracks().forEach(t => t.stop())); return status(`${L('Could not open audio:')} ${esc(e.message)}`) }
  if (!streams.length) return status(L('Turn on a microphone or computer sound in Settings'))

  rec = { t0: Date.now(), streams, chunks: [], live: [] }
  const mix = new AudioContext(), dest = mix.createMediaStreamDestination() // one mixed recording for the speaker split
  streams.forEach(([, s]) => mix.createMediaStreamSource(s).connect(dest))
  rec.mix = mix
  rec.recorder = new MediaRecorder(dest.stream, { mimeType: 'audio/webm;codecs=opus' })
  rec.recorder.ondataavailable = e => e.data.size && rec.chunks.push(e.data)
  rec.recorder.start(1000)
  for (const [who, s] of streams) rec.live.push(await liveStream(who, s))

  document.body.classList.replace('idle', 'rec')
  caption(`<span class="u">${L('Listening…')}</span>`)
  const tick = () => $('timer').textContent = mmss((Date.now() - rec.t0) / 1000)
  tick(); rec.timer = setInterval(tick, 500)
  window.mc.recState({ t0: rec.t0 })
}

async function stop() {
  const r = rec; r.stopping = true
  clearInterval(r.timer); clearTimeout(fadeTimer)
  document.body.classList.replace('rec', 'idle'); $('pill').classList.remove('quiet')
  await new Promise(res => { r.recorder.onstop = res; r.recorder.stop() })
  r.live.forEach(s => { s.ws.close(); s.ctx.close() }); r.mix.close()
  r.streams.forEach(([, s]) => s.getTracks().forEach(t => t.stop()))
  rec = null; $('sugg').hidden = true
  window.mc.recState(null)
  const audio = await new Blob(r.chunks, { type: 'audio/webm' }).arrayBuffer()
  const id = await window.mc.saveMeeting({ audio, captions })
  status('<span class="spinner"></span>' + L('Saved · working out who said what…'))
  const meta = await window.mc.diarize(id)
  if (meta.status === 'ready') status(L('Transcript ready'), [L('Open'), () => { window.mc.openHome(id); window.mc.win('min') }])
  else status(L('Speaker split failed · recording saved'), [L('Open'), () => { window.mc.openHome(id); window.mc.win('min') }])
  setTimeout(() => { if (!rec && !over) window.mc.win('min') }, 12000) // the pill's job is done; the meeting is in the app
}

let busy = false
async function toggle() { if (busy) return; busy = true; try { rec ? await stop() : await start() } finally { busy = false } }

// clicks pass through the window except over the pill or the open menu
const menu = $('menu')
let over = false
const interactive = () => window.mc.mouse(over || !menu.hidden)
for (const el of [$('pill'), menu]) { el.onmouseenter = () => { over = true; interactive() }; el.onmouseleave = () => { over = false; interactive() } }
$('sugg').onmouseenter = () => { over = overSugg = true; interactive() }
$('sugg').onmouseleave = () => { over = overSugg = false; interactive() }
$('suggX').onclick = () => { $('sugg').hidden = true; over = overSugg = false; interactive() }
const setMenu = v => { menu.hidden = !v; document.body.classList.toggle('menu', v); interactive() }
$('more').onclick = e => { e.stopPropagation(); setMenu(menu.hidden) }
document.addEventListener('click', e => { if (!menu.contains(e.target)) setMenu(false) })
$('agendaBtn').onclick = $('briefOpen').onclick = () => window.mc.panel('brief')
$('cardsOpen').onclick = () => { window.mc.panel('cards'); $('sugg').hidden = true }
$('opacity').oninput = e => window.mc.opacity(e.target.value)
// text size, remembered between runs
const setSize = px => { document.body.style.setProperty('--fs', px + 'px'); localStorage.size = px
  menu.querySelectorAll('[data-size]').forEach(b => b.classList.toggle('on', b.dataset.size === String(px))) }
menu.querySelectorAll('[data-size]').forEach(b => b.onclick = () => setSize(b.dataset.size))
setSize(localStorage.size || 18)
// drag the pill anywhere (buttons excluded); position is remembered by the main process
$('pill').onpointerdown = e => {
  if (e.button !== 0 || e.target.closest('button')) return
  const x0 = e.screenX, y0 = e.screenY; let moved = false
  $('pill').setPointerCapture(e.pointerId); window.mc.drag('start')
  $('pill').onpointermove = m => { moved = true; window.mc.drag('move', m.screenX - x0, m.screenY - y0) }
  $('pill').onpointerup = () => { $('pill').onpointermove = $('pill').onpointerup = null; if (moved) window.mc.drag('end') }
}
$('lib').onclick = () => { setMenu(false); window.mc.openHome() }
$('close').onclick = () => window.mc.win('min') // hides the bar only; quit from the main window's × or the tray
$('start').onclick = toggle
$('rec').onclick = toggle
window.mc.on('toggle-record', toggle)
window.mc.config().then(c => cfg = c)
