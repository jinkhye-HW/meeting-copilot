// Library: list of meetings, transcript by speaker (rename once, applies everywhere), click a line to play it.
const $ = id => document.getElementById(id)
const COLORS = ['#9ecbff', '#f2b8a2', '#b4e0c4', '#e3cf96', '#cbb8f0', '#a6d6de', '#f0b4cc', '#c9c9c9'] // muted, only to tell speakers apart
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const when = id => new Date(+id.slice(0, 4), id.slice(4, 6) - 1, +id.slice(6, 8), +id.slice(9, 11), +id.slice(11, 13))
  .toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
let current = null

async function loadList(select) {
  const ms = await window.mc.meetings()
  $('list').innerHTML = ms.map(m => `<div class="item" data-id="${m.id}"><b>${esc(m.title || m.id)}</b><small>${when(m.id)}
    ${m.status === 'processing' ? '<span class="wait">· processing</span>' : m.status === 'failed' ? '<span class="warn">· failed</span>' : ''}</small></div>`).join('')
  $('list').querySelectorAll('.item').forEach(el => el.onclick = () => open(el.dataset.id))
  const id = select || current?.id || ms[0]?.id
  id ? open(id) : center('No meetings yet', 'Start a recording from the subtitle bar. It will appear here.')
}

function center(title, sub, btn) {
  $('view').innerHTML = `<div class="center">${btn === 'spin' ? '<span class="spinner"></span>' : ''}<b>${esc(title)}</b><span>${esc(sub)}</span>
    ${btn && btn !== 'spin' ? `<button class="btn" id="act">${btn}</button>` : ''}</div>`
}

async function open(id) {
  const m = current = await window.mc.meeting(id)
  document.querySelectorAll('.item').forEach(el => el.classList.toggle('on', el.dataset.id === id))
  if (m.status === 'processing') return center('Working out who said what…', 'This takes about 1 minute per 10 minutes of audio.', 'spin')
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
      <div class="people"><div class="label" style="padding-left:0">Speakers</div>${spk.map(s => `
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
  $('view').querySelectorAll('.person .field').forEach(inp => inp.onchange = async () => {
    const v = inp.value.trim(); v ? m.names[inp.dataset.s] = v : delete m.names[inp.dataset.s]
    await window.mc.saveNames(id, m.names); renderTx()
  })
  $('title').onblur = () => window.mc.rename(id, $('title').textContent.trim() || id).then(() => loadList(id))
  $('title').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('title').blur() } }
  $('folder').onclick = () => window.mc.showFolder(id)
}

$('terms').onclick = async () => { $('termsBox').value = (await window.mc.keyterms()).join('\n'); $('modal').hidden = false }
$('termsCancel').onclick = () => $('modal').hidden = true
$('termsSave').onclick = async () => { await window.mc.keyterms($('termsBox').value.split('\n')); $('modal').hidden = true }
$('min').onclick = () => window.mc.win('min')
$('max').onclick = () => window.mc.win('max')
$('close').onclick = () => window.mc.win('close')
window.mc.on('open-meeting', id => loadList(id))
loadList(location.hash.slice(1) || undefined)
