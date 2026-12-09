// Main window: start live captions, Ask (chat over meetings + docs), Meetings (transcripts by speaker), Knowledge (prep docs), Settings.
const $ = id => document.getElementById(id)
const COLORS = ['#9ecbff', '#f2b8a2', '#b4e0c4', '#e3cf96', '#cbb8f0', '#a6d6de', '#f0b4cc', '#c9c9c9'] // muted, only to tell speakers apart
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const when = id => /^\d{8}-\d{6}$/.test(id) ? new Date(+id.slice(0, 4), id.slice(4, 6) - 1, +id.slice(6, 8), +id.slice(9, 11), +id.slice(11, 13))
  .toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''

// --- navigation
function go(page) {
  document.querySelectorAll('.page').forEach(p => p.hidden = p.id !== page)
  document.querySelectorAll('.nav').forEach(n => n.classList.toggle('on', n.dataset.page === page))
  if (page === 'meetings') loadList()
  if (page === 'knowledge') loadDocs()
  if (page === 'ask') $('q').focus()
}
document.querySelectorAll('.nav').forEach(n => n.onclick = () => go(n.dataset.page))

// --- live captions button (mirrors the overlay's recording state)
let recTimer
$('live').onclick = () => window.mc.startStop()
window.mc.on('rec-state', s => {
  clearInterval(recTimer); $('live').classList.toggle('on', !!s)
  if (!s) return $('liveText').textContent = 'Start live captions'
  const tick = () => $('liveText').textContent = `Recording ${mmss((Date.now() - s.t0) / 1000)} · Stop`
  tick(); recTimer = setInterval(tick, 1000)
})

// --- Ask
const chatLog = [] // earlier turns, so follow-up questions work
const q = $('q')
q.oninput = () => { q.style.height = 'auto'; q.style.height = q.scrollHeight + 'px'; $('send').disabled = !q.value.trim() }
q.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }
$('send').onclick = send
document.querySelectorAll('.chip').forEach(c => c.onclick = () => { q.value = c.textContent; send() })

function bubble(cls, html) {
  $('welcome')?.remove()
  const el = document.createElement('div'); el.className = `col msg ${cls}`; el.innerHTML = html
  $('thread').append(el); $('thread').scrollTop = $('thread').scrollHeight
  return el
}
function openSource(s) {
  if (s.kind === 'meeting') return openMeeting(s.source.replace(/^m-/, ''), s.t)
  go('knowledge')
}
async function send() {
  const text = q.value.trim(); if (!text) return
  q.value = ''; q.oninput()
  bubble('user', `<div>${esc(text)}</div>`)
  const el = bubble('bot', '<div class="thinking"><span class="spinner"></span>Searching your meetings and docs…</div>')
  try {
    const r = await window.mc.ask(text, chatLog)
    chatLog.push({ role: 'user', content: text }, { role: 'assistant', content: r.answer })
    const used = [...new Set([...r.answer.matchAll(/\[(\d+)\]/g)].map(m => +m[1]))].filter(n => r.sources[n - 1])
    el.innerHTML = `<div class="text">${esc(r.answer).replace(/\[(\d+)\]/g, (m, n) => r.sources[n - 1] ? `<span class="cite" data-n="${n}">${n}</span>` : '')}</div>`
      + (used.length ? `<div class="srcs">${used.map(n => { const s = r.sources[n - 1]
        return `<button class="src" data-n="${n}" title="${esc(s.text.slice(0, 400))}"><b>${n}</b>${s.kind === 'meeting' ? 'Meeting' : 'Doc'} · ${esc(s.title)}${s.t != null ? ' · ' + mmss(s.t) : ''}</button>` }).join('')}</div>` : '')
    el.querySelectorAll('[data-n]').forEach(b => b.onclick = () => openSource(r.sources[b.dataset.n - 1]))
  } catch (e) { el.innerHTML = `<div class="text faint">Couldn't reach the server. ${esc(e.message)}</div>` }
  $('thread').scrollTop = $('thread').scrollHeight
}

// --- Meetings
let current = null, seekTo = null
async function loadList(select) {
  const ms = await window.mc.meetings()
  $('nMeet').textContent = ms.length || ''
  $('list').innerHTML = ms.map(m => `<div class="item" data-id="${m.id}"><b>${esc(m.title || m.id)}</b><small>${when(m.id)}
    ${m.status === 'processing' ? '· processing' : m.status === 'failed' ? '<span class="warn">· failed</span>' : ''}</small></div>`).join('')
    || '<div class="center" style="height:100%"><span>No meetings yet</span></div>'
  $('list').querySelectorAll('.item').forEach(el => el.onclick = () => open(el.dataset.id))
  const id = select || current?.id || ms[0]?.id
  id ? open(id) : center('Nothing recorded yet', 'Press “Start live captions” when your meeting begins.')
}
function openMeeting(id, t) { seekTo = t; go('meetings'); loadList(id) }

function center(title, sub, btn) {
  $('view').innerHTML = `<div class="center">${btn === 'spin' ? '<span class="spinner"></span>' : ''}<b>${esc(title)}</b><span>${esc(sub)}</span>
    ${btn && btn !== 'spin' ? `<button class="btn" id="act">${btn}</button>` : ''}</div>`
}

async function open(id) {
  let m
  try { m = current = await window.mc.meeting(id) } catch { return center('This meeting is not on this computer', 'It was recorded elsewhere; it is still searchable in Ask.') }
  document.querySelectorAll('.item').forEach(el => el.classList.toggle('on', el.dataset.id === id))
  if (!m.status) return center('This meeting is not on this computer', 'It was recorded elsewhere; it is still searchable in Ask.')
  if (m.status === 'processing') return center('Working out who said what…', 'About 1 minute per 10 minutes of audio.', 'spin')
  if (!m.diarized) {
    center('Speaker split failed', m.error || 'No transcript yet.', 'Try again')
    $('act').onclick = async () => { center('Working out who said what…', '', 'spin'); await window.mc.diarize(id); loadList(id) }
    return
  }
  const segs = m.diarized.segments, spk = [...new Set(segs.map(s => s.speaker))].sort()
  const col = Object.fromEntries(spk.map((s, i) => [s, COLORS[i % COLORS.length]]))
  const talk = Object.fromEntries(spk.map(s => [s, segs.filter(x => x.speaker === s).reduce((a, x) => a + x.end - x.start, 0)]))
  const total = Object.values(talk).reduce((a, b) => a + b, 0) || 1
  const name = s => m.names[s] || s

  $('view').innerHTML = `
    <div id="title" contenteditable spellcheck="false">${esc(m.title || id)}</div>
    <div class="sub">${when(id)} · ${mmss(m.diarized.duration || 0)} · ${spk.length} speakers · click a line to hear it</div>
    <audio controls preload="metadata" src="${m.audio}"></audio>
    <div class="cols">
      <div id="tx"></div>
      <div><div class="label" style="margin-bottom:12px">Speakers</div>${spk.map(s => `
        <div class="person" style="--c:${col[s]}"><div class="row"><span class="dot"></span>
          <input class="field" data-s="${s}" value="${esc(m.names[s] || '')}" placeholder="${s} · add name"></div>
          <div class="bar"><b style="width:${(talk[s] / total * 100).toFixed(1)}%"></b></div>
          <small>${Math.round(talk[s] / total * 100)}% of talk time</small></div>`).join('')}
        <button class="btn" id="folder" style="margin-top:8px">Show files</button></div>
    </div>`

  const audio = $('view').querySelector('audio')
  const renderTx = () => {
    const turns = []
    for (const s of segs) turns.at(-1)?.sp === s.speaker ? turns.at(-1).ss.push(s) : turns.push({ sp: s.speaker, ss: [s] })
    $('tx').innerHTML = turns.map(t => `<div class="turn" style="--c:${col[t.sp]}"><div class="who" title="${esc(name(t.sp))}">${esc(name(t.sp))}<span>${mmss(t.ss[0].start)}</span></div><p>`
      + t.ss.map(s => `<span class="seg" data-t="${s.start}" data-e="${s.end}">${esc(s.text)}</span>`).join('') + '</p></div>').join('')
    $('tx').querySelectorAll('.seg').forEach(el => el.onclick = () => { audio.currentTime = +el.dataset.t; audio.play() })
  }
  renderTx()
  let cur = null
  audio.ontimeupdate = () => {
    const t = audio.currentTime, s = [...$('tx').querySelectorAll('.seg')].find(x => t >= +x.dataset.t && t < +x.dataset.e)
    if (s !== cur) { cur?.classList.remove('now'); cur = s; s?.classList.add('now'); s?.scrollIntoView({ block: 'nearest' }) }
  }
  if (seekTo != null) { // came from an Ask citation: jump to that moment
    const t = seekTo; seekTo = null
    audio.addEventListener('loadedmetadata', () => { audio.currentTime = t; audio.ontimeupdate() }, { once: true })
    const s = [...$('tx').querySelectorAll('.seg')].find(x => +x.dataset.e > t); s?.scrollIntoView({ block: 'center' }); s?.classList.add('now')
  }
  $('view').querySelectorAll('.person .field').forEach(inp => inp.onchange = async () => {
    const v = inp.value.trim(); v ? m.names[inp.dataset.s] = v : delete m.names[inp.dataset.s]
    await window.mc.saveNames(id, m.names); renderTx()
  })
  $('title').onblur = () => window.mc.rename(id, $('title').textContent.trim() || id).then(() => loadList(id))
  $('title').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('title').blur() } }
  $('folder').onclick = () => window.mc.showFolder(id)
}
window.mc.on('open-meeting', id => openMeeting(id))
window.mc.on('meetings-changed', () => { if (!$('meetings').hidden) loadList(); else window.mc.meetings().then(ms => $('nMeet').textContent = ms.length || '') })

// --- Knowledge
let docPoll
async function loadDocs() {
  clearTimeout(docPoll)
  let docs
  try { docs = await window.mc.docs(); setConn(true) } catch (e) { setConn(false); $('docs').innerHTML = `<p class="faint">Server not reachable. ${esc(e.message)}</p>`; return }
  $('nDocs').textContent = docs.length || ''
  $('docs').innerHTML = docs.length ? `<div class="label" style="margin-bottom:4px">${docs.length} document${docs.length > 1 ? 's' : ''}</div>` + docs.map(d => `
    <div class="doc"><span class="ext">${esc((d.title.split('.').pop() || '').toUpperCase().slice(0, 4))}</span>
      <div class="t"><b>${esc(d.title)}</b>${d.status === 'ready' ? `<small>${d.chunks} passages · ready</small>`
        : d.status === 'indexing' ? '<small>Reading and indexing…</small>' : `<small class="err">${esc(d.status)}</small>`}</div>
      <button class="ibtn" data-del="${d.id}" title="Remove"><svg viewBox="0 0 24 24"><path d="M7 7l10 10M17 7L7 17"/></svg></button></div>`).join('')
    : '<p class="faint">No documents yet.</p>'
  $('docs').querySelectorAll('[data-del]').forEach(b => b.onclick = async () => { await window.mc.deleteDoc(b.dataset.del); loadDocs() })
  if (docs.some(d => d.status === 'indexing')) docPoll = setTimeout(loadDocs, 2000)
}
async function upload(paths) { await window.mc.addDocs(paths); loadDocs() }
$('drop').onclick = () => upload()
$('drop').ondragover = e => { e.preventDefault(); $('drop').classList.add('over') }
$('drop').ondragleave = () => $('drop').classList.remove('over')
$('drop').ondrop = e => { e.preventDefault(); $('drop').classList.remove('over'); upload([...e.dataTransfer.files].map(window.mc.filePath)) }
document.addEventListener('dragover', e => e.preventDefault()); document.addEventListener('drop', e => e.preventDefault()) // never navigate to a dropped file

// --- Settings
async function loadSettings() {
  const s = await window.mc.settings()
  $('showSeg').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.v === s.show))
  document.querySelectorAll('.switch').forEach(b => b.classList.toggle('on', !!s[b.dataset.k]))
  $('terms').value = (await window.mc.keyterms()).join('\n')
}
$('showSeg').querySelectorAll('button').forEach(b => b.onclick = () => window.mc.settings({ show: b.dataset.v }).then(loadSettings))
document.querySelectorAll('.switch').forEach(b => b.onclick = () => window.mc.settings({ [b.dataset.k]: !b.classList.contains('on') }).then(loadSettings))
$('termsSave').onclick = async () => { await window.mc.keyterms($('terms').value.split('\n')); $('termsOk').textContent = 'Saved'; setTimeout(() => $('termsOk').textContent = '', 1500) }

// --- connection indicator
function setConn(ok) { $('conn').className = 'conn ' + (ok ? 'ok' : 'bad'); $('connText').textContent = ok ? 'Server connected' : 'Server offline' }
const ping = () => window.mc.docs().then(d => { setConn(true); $('nDocs').textContent = d.length || '' }, () => setConn(false))
setTimeout(ping, 1500); setInterval(ping, 30000) // the SSH tunnel needs a moment at start

$('min').onclick = () => window.mc.win('min')
$('max').onclick = () => window.mc.win('max')
$('close').onclick = () => window.mc.win('close')
loadSettings()
window.mc.meetings().then(ms => $('nMeet').textContent = ms.length || '')
location.hash.length > 1 ? openMeeting(location.hash.slice(1)) : go('ask')
