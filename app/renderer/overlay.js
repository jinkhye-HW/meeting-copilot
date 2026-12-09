// Subtitle bar: capture Me (mic) + Them (call audio), stream each to the backend's /live, show captions + translations,
// record both mixed to WebM, then hand the recording to the backend for the speaker split.
const $ = id => document.getElementById(id)
const subs = $('subs'), on = { me: true, them: true }
let cfg, lang = 'zh', rec = null, captions = [], lines = new Map(), pending = {}

const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

// one status line in place of the subtitles (idle hint, progress, result, errors)
function status(html, action) {
  subs.innerHTML = `<div class="hint">${html}</div>`
  if (action) { const b = document.createElement('button'); b.className = 'btn solid'; b.textContent = action[0]; b.onclick = action[1]; subs.firstChild.append(b) }
}

function cue(who) {
  if (!subs.querySelector('.cue')) subs.replaceChildren()
  const atBottom = subs.scrollTop + subs.clientHeight >= subs.scrollHeight - 30
  const el = document.createElement('div')
  el.className = `cue ${who}`
  el.innerHTML = `<div class="who">${who === 'me' ? 'You' : 'Them'}</div><div><div class="src"></div><div class="tr"></div></div>`
  subs.append(el)
  if (atBottom) subs.scrollTop = subs.scrollHeight // follow live text unless the user scrolled up to read
  return el
}

function onEvent(who, { action, data = {} }) {
  const key = `${who}:${data.turn}`, find = () => captions.find(c => c.who === who && c.turn === data.turn)
  if (action === 'input.transcript.updated') {
    const el = pending[who] ||= cue(who), t = data.text || '', st = data.stable_text || ''
    el.querySelector('.src').innerHTML = t.startsWith(st) ? `${esc(st)}<span class="u">${esc(t.slice(st.length))}</span>` : esc(t)
  } else if (action === 'input.transcript.done') {
    const el = pending[who] || cue(who); pending[who] = null
    el.querySelector('.src').textContent = data.text
    lines.set(key, el)
    captions.push({ who, turn: data.turn, t: (Date.now() - rec.t0) / 1000, text: data.text, tr: '' })
  } else if (action === 'input.transcript.revised') {
    lines.get(key)?.querySelector('.src').replaceChildren(data.text); const c = find(); if (c) c.text = data.text
  } else if (action === 'translation') {
    lines.get(key)?.querySelector('.tr').replaceChildren(data.text); const c = find(); if (c) c.tr = data.text
  } else if (action === 'error') {
    console.warn('live error', who, data)
  }
}

async function liveStream(who, stream) {
  const ctx = new AudioContext({ sampleRate: 16000 }) // Chromium resamples the source to 16 kHz
  await ctx.audioWorklet.addModule('pcm-worklet.js')
  const node = new AudioWorkletNode(ctx, 'pcm16')
  ctx.createMediaStreamSource(stream).connect(node); node.connect(ctx.destination) // worklet writes no output, so this is silent
  const s = { ctx, ws: null }, other = lang === 'zh' ? 'en' : 'zh'
  const connect = () => {
    s.ws = new WebSocket(`${cfg.server.replace(/^http/, 'ws')}/live?token=${encodeURIComponent(cfg.token)}&source=${lang}&target=${other}`)
    s.ws.onmessage = e => onEvent(who, JSON.parse(e.data))
    s.ws.onclose = () => { if (rec && !rec.stopping) setTimeout(connect, 1000) } // MOSS ends sessions at 60 min; just reconnect
  }
  connect()
  node.port.onmessage = e => s.ws.readyState === 1 && s.ws.send(e.data)
  return s
}

async function start() {
  captions = []; lines = new Map(); pending = {}
  const streams = []
  try {
    if (on.me) streams.push(['me', await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } })])
    if (on.them) {
      const d = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true })
      d.getVideoTracks().forEach(t => t.stop()) // only the loopback audio is needed
      if (d.getAudioTracks().length) streams.push(['them', new MediaStream(d.getAudioTracks())])
    }
  } catch (e) { streams.forEach(([, s]) => s.getTracks().forEach(t => t.stop())); return status(`Could not open audio: ${esc(e.message)}`) }
  if (!streams.length) return status('Turn on a source in the ⋯ menu first')

  rec = { t0: Date.now(), streams, chunks: [], live: [] }
  const mix = new AudioContext(), dest = mix.createMediaStreamDestination() // one mixed recording for the speaker split
  streams.forEach(([, s]) => mix.createMediaStreamSource(s).connect(dest))
  rec.mix = mix
  rec.recorder = new MediaRecorder(dest.stream, { mimeType: 'audio/webm;codecs=opus' })
  rec.recorder.ondataavailable = e => e.data.size && rec.chunks.push(e.data)
  rec.recorder.start(1000)
  for (const [who, s] of streams) rec.live.push(await liveStream(who, s))

  status('<span class="faint">Listening…</span>')
  document.body.classList.replace('idle', 'rec') || document.body.classList.add('rec')
  $('lang').disabled = true
  const tick = () => $('recText').textContent = mmss((Date.now() - rec.t0) / 1000)
  tick(); rec.timer = setInterval(tick, 500)
}

async function stop() {
  const r = rec; r.stopping = true
  clearInterval(r.timer)
  document.body.classList.replace('rec', 'idle'); $('recText').textContent = 'Start'; $('lang').disabled = false
  await new Promise(res => { r.recorder.onstop = res; r.recorder.stop() })
  r.live.forEach(s => { s.ws.close(); s.ctx.close() }); r.mix.close()
  r.streams.forEach(([, s]) => s.getTracks().forEach(t => t.stop()))
  rec = null
  const audio = await new Blob(r.chunks, { type: 'audio/webm' }).arrayBuffer()
  const id = await window.mc.saveMeeting({ audio, captions })
  status('<span class="spinner"></span>Saved. Working out who said what…')
  const meta = await window.mc.diarize(id)
  if (meta.status === 'ready') status('Transcript ready, split by speaker', ['Open', () => window.mc.openHome(id)])
  else status(`Speaker split failed. Recording is saved. <span class="faint">${esc(meta.error || '')}</span>`, ['Library', () => window.mc.openHome(id)])
}

let busy = false
async function toggle() { if (busy) return; busy = true; try { rec ? await stop() : await start() } finally { busy = false } }

// menu
const menu = $('menu')
const setMenu = v => { menu.hidden = !v; document.body.classList.toggle('menu', v) }
$('more').onclick = e => { e.stopPropagation(); setMenu(menu.hidden) }
document.addEventListener('click', e => { if (!menu.contains(e.target)) setMenu(false) })
menu.querySelectorAll('[data-src]').forEach(b => b.onclick = () => {
  if (rec) return
  on[b.dataset.src] = !on[b.dataset.src]; b.querySelector('.chk').textContent = on[b.dataset.src] ? '✓' : ''
})
$('opacity').oninput = e => window.mc.opacity(e.target.value)
$('ghost').onclick = () => { setMenu(false); window.mc.clickThrough() }
$('hide').onclick = () => { setMenu(false); window.mc.win('min') }
$('lib').onclick = () => { setMenu(false); window.mc.openHome() }
$('quit').onclick = () => window.mc.win('close')

$('lang').onclick = () => { lang = lang === 'zh' ? 'en' : 'zh'; $('lang').textContent = lang === 'zh' ? '中 → EN' : 'EN → 中' }
$('rec').onclick = toggle
window.mc.on('toggle-record', toggle)
window.mc.on('click-through', v => $('ghost').firstChild.textContent = v ? 'Click-through: on ' : 'Click-through ')
window.mc.config().then(c => cfg = c)
