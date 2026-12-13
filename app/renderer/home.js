// Main window: start live captions, Ask (chat over meetings + docs), Meetings (transcripts by speaker), Knowledge (prep docs), Settings.
const $ = id => document.getElementById(id)
const COLORS = ['#9ecbff', '#f2b8a2', '#b4e0c4', '#e3cf96', '#cbb8f0', '#a6d6de', '#f0b4cc', '#c9c9c9'] // muted, only to tell speakers apart
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
const mmss = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const when = id => /^\d{8}-\d{6}$/.test(id) ? new Date(+id.slice(0, 4), id.slice(4, 6) - 1, +id.slice(6, 8), +id.slice(9, 11), +id.slice(11, 13))
  .toLocaleString(LANG === 'zh' ? 'zh-CN' : 'en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '' // "9 Dec, 09:08", same as Ask answers
// light markdown for Ask answers and the prep brief: **bold**, "- " bullets, plain lines; cite() rewrites [n] markers
const md = (text, cite = s => s) => cite(esc(text).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>'))
  .split('\n').filter(l => l.trim()).map(l => /^\s*[-*•] /.test(l) ? `<li>${l.replace(/^\s*[-*•] /, '')}</li>` : `<p>${l}</p>`).join('')
  .replace(/(<li>.*?<\/li>)+/g, '<ul>$&</ul>')
const ARROW = '<svg viewBox="0 0 24 24"><path d="M12 19V5M5 12l7-7 7 7"/></svg>'

// after a rewrite, mark what is new: words (single characters in Chinese) of `after` not in `before`, by longest common subsequence
function marked(before, after) {
  const tok = s => s.match(/[一-鿿]|[^\s一-鿿]+|\s+/g) || [], a = tok(before), b = tok(after)
  if (a.length * b.length > 4e6) return esc(after) // too long to compare quickly: show it plain
  const L = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1))
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--) L[i][j] = a[i] === b[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1])
  let i = 0, j = 0, out = ''
  const add = w => out += /^\s+$/.test(w) ? w : `<mark>${esc(w)}</mark>`
  while (j < b.length) {
    if (i < a.length && a[i] === b[j]) { out += esc(b[j]); i++; j++ }
    else if (i < a.length && L[i + 1][j] >= L[i][j + 1]) i++
    else add(b[j++])
  }
  return out.replace(/<\/mark>(\s*)<mark>/g, '$1') // one highlight per changed phrase
}

// "tell it what to change" box: one instruction rewrites the whole draft (no chat); set(newText, oldText) shows it; returns undo()
function rewriter(box, get, set, hint) {
  box.innerHTML = `<input placeholder="${esc(hint)}"><button class="go" title="${L('Apply')}">${ARROW}</button>`
  const [input, btn] = box.children, past = []
  const run = async () => {
    const ask = input.value.trim(); if (!ask) return
    const before = get(); input.disabled = btn.disabled = true; box.classList.add('busy')
    try { const { text } = await window.mc.call('/rewrite', { text: before, instruction: ask }); past.push(before); set(text, before); input.value = '' }
    catch { input.value = ''; input.placeholder = L('Couldn’t apply that - try again') }
    input.disabled = btn.disabled = false; box.classList.remove('busy'); input.focus()
  }
  input.onkeydown = e => { if (e.key === 'Enter') run() }; btn.onclick = run
  return () => { if (past.length) { const t = past.pop(); set(t, null) } }
}

// --- navigation
function go(page, select) {
  document.querySelectorAll('.page').forEach(p => p.hidden = p.id !== page)
  document.querySelectorAll('.nav').forEach(n => n.classList.toggle('on', n.dataset.page === (page === 'knowledge' ? 'ask' : page))) // Knowledge sits inside Ask
  if (page === 'meetings') loadList(select)
  if (page === 'knowledge') loadDocs()
  if (page === 'prep') loadPrep()
  if (page === 'settings') loadVoices()
  $('gear').classList.toggle('on', page === 'settings')
  if (page === 'ask') $('q').focus()
}
document.querySelectorAll('.nav').forEach(n => n.onclick = () => go(n.dataset.page))
$('kbOpen').onclick = () => go('knowledge'); $('kbBack').onclick = () => go('ask')
$('gear').onclick = () => go('settings')

// --- live captions button (mirrors the overlay's recording state)
let recTimer
let recOn = false // idle: the button only opens the meeting bar, so you can get ready first; recording: it stops
$('live').onclick = () => recOn ? window.mc.startStop() : window.mc.showBar()
window.mc.on('rec-state', s => {
  clearInterval(recTimer); $('live').classList.toggle('on', !!s); recOn = !!s
  if (!s) return $('liveText').textContent = L('Open meeting bar')
  const tick = () => $('liveText').textContent = `${L('Recording')} ${mmss((Date.now() - s.t0) / 1000)} · ${L('Stop')}`
  tick(); recTimer = setInterval(tick, 1000)
})

// --- Ask
const chatLog = [] // earlier turns, so follow-up questions work
const q = $('q')
q.oninput = () => { q.style.height = 'auto'; q.style.height = q.scrollHeight + 'px'; $('send').disabled = !q.value.trim() }
q.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() } }
$('send').onclick = send
document.querySelectorAll('.chips .chip').forEach(c => c.onclick = () => { q.value = c.textContent; send() })

function bubble(cls, html) {
  $('welcome').hidden = true; $('newChat').hidden = false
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
  const el = bubble('bot', `<div class="thinking"><span class="spinner"></span>${L('Searching your meetings and docs…')}</div>`)
  const cite = sources => h => h.replace(/\[(\d+)\]/g, (m, n) => sources[n - 1] ? `<span class="cite" data-n="${n}">${n}</span>` : '')
  const sid = Math.random().toString(36).slice(2); let srcs = []
  askStreams[sid] = o => { // Studio's Ask Library sends the answer in one piece; {text} chunks only if the server streams again
    if (o.sources) srcs = o.sources
    if (o.text) { el.innerHTML = `<div class="text">${md(o.text, cite(srcs))}</div>`; $('thread').scrollTop = $('thread').scrollHeight }
  }
  try {
    const r = await window.mc.ask(text, chatLog, sid)
    chatLog.push({ role: 'user', content: text }, { role: 'assistant', content: r.answer })
    const used = [...new Set([...r.answer.matchAll(/\[(\d+)\]/g)].map(m => +m[1]))].filter(n => r.sources[n - 1])
    el.innerHTML = `<div class="text">${md(r.answer, cite(r.sources))}</div>`
      + (used.length ? `<div class="srcs">${used.map(n => { const s = r.sources[n - 1]
        return `<button class="src" data-n="${n}" title="${esc(s.text.slice(0, 400))}"><b>${n}</b>${s.kind === 'meeting' ? esc(s.title.startsWith('Meeting ') ? when(s.source.slice(2)) || s.title : s.title) : L('Doc') + ' · ' + esc(s.title)}${s.t != null ? ` · ${L('at')} ` + mmss(s.t) : ''}</button>` }).join('')}</div>` : '')
    el.querySelectorAll('[data-n]').forEach(b => b.onclick = () => openSource(r.sources[b.dataset.n - 1]))
  } catch (e) { el.innerHTML = `<div class="text faint">${L("Couldn't reach the server.")} ${esc(e.message)}</div>` }
  delete askStreams[sid]
  $('thread').scrollTop = $('thread').scrollHeight
}
$('newChat').onclick = () => { // back to the start screen with the example questions
  $('thread').querySelectorAll('.msg').forEach(el => el.remove()); chatLog.length = 0
  $('welcome').hidden = false; $('newChat').hidden = true; q.focus()
}
const askStreams = {} // stream id -> handler for the answer being written
window.mc.on('ask-chunk', (sid, o) => askStreams[sid]?.(o))

// --- Meetings
let current = null, seekTo = null, txView = 'tidy', pane = 'tx' // txView 'tidy' | 'orig': which transcript; pane 'tx' | 'notes'
async function loadList(select) {
  const ms = await window.mc.meetings()
  $('nMeet').textContent = ms.length || ''
  $('list').innerHTML = `<div class="drop slim" id="mDrop" title="${L('Audio or video recording')}" style="margin:0 0 12px"><svg viewBox="0 0 24 24"><path d="M12 15V4M7 9l5-5 5 5M5 15v4h14v-4"/></svg>${L('Import')}</div>` + (ms.map(m => `<div class="item" data-id="${m.id}"><b>${esc(m.title || m.id)}</b><small>${when(m.id)}
    ${m.status === 'processing' ? '· ' + L('processing') : m.status === 'failed' ? `<span class="warn">· ${L('failed')}</span>` : ''}</small>
    ${m.status === 'processing' ? '' : `<button class="ibtn del" title="${L('Delete')}"><svg viewBox="0 0 24 24"><path d="M7 7l10 10M17 7L7 17"/></svg></button>`}</div>`).join('')
    || `<div class="center"><span>${L('No meetings yet')}</span></div>`)
  $('list').querySelectorAll('.item').forEach(el => el.onclick = () => open(el.dataset.id))
  $('list').querySelectorAll('.del').forEach(b => b.onclick = e => { // × turns the row into "Delete? [Delete] [Cancel]"
    e.stopPropagation()
    const el = b.parentElement, id = el.dataset.id
    el.classList.add('confirm'); el.onclick = e => e.stopPropagation()
    el.querySelector('small').outerHTML = `<div class="sure"><span>${L('Delete?')}</span><button class="btn red">${L('Delete')}</button><button class="btn">${L('Cancel')}</button></div>`
    const [yes, no] = el.querySelectorAll('.sure .btn')
    no.onclick = () => loadList()
    yes.onclick = async () => {
      yes.disabled = no.disabled = true
      try { await window.mc.deleteMeeting(id) } catch {
        el.querySelector('.sure span').outerHTML = `<span class="warn">${L('Server unreachable')}</span>`; no.disabled = false; return
      }
      if (current?.id === id) current = null
      loadList()
    }
  })
  $('mDrop').onclick = () => importRecs()
  const id = select || current?.id || ms[0]?.id
  id ? open(id) : center(L('Nothing recorded yet'), L('Open the meeting bar and press Start when your meeting begins, or drop a recording here.'))
}
async function importRecs(paths) { const ids = await window.mc.importMeetings(paths); if (ids.length) loadList(ids[0]) }
// the whole Meetings page takes a dropped file, not just the box
$('meetings').ondragover = e => { e.preventDefault(); $('mDrop')?.classList.add('over') }
$('meetings').ondragleave = e => { if (!$('meetings').contains(e.relatedTarget)) $('mDrop')?.classList.remove('over') }
$('meetings').ondrop = e => { e.preventDefault(); $('mDrop')?.classList.remove('over'); importRecs([...e.dataTransfer.files].map(window.mc.filePath)) }
function openMeeting(id, t) { seekTo = t; if (t != null) pane = 'tx'; go('meetings', id) } // one list load: a second one re-opened the meeting without the time

function center(title, sub, btn) {
  $('view').innerHTML = `<div class="center">${btn === 'spin' ? '<span class="spinner"></span>' : ''}<b>${esc(L(title))}</b><span>${esc(L(sub))}</span>
    ${btn && btn !== 'spin' ? `<button class="btn" id="act">${L(btn)}</button>` : ''}</div>`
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
  let segs = m.diarized.segments
  const spk = [...new Set(segs.map(s => s.speaker))].sort()
  const col = Object.fromEntries(spk.map((s, i) => [s, COLORS[i % COLORS.length]]))
  const talk = Object.fromEntries(spk.map(s => [s, segs.filter(x => x.speaker === s).reduce((a, x) => a + x.end - x.start, 0)]))
  const total = Object.values(talk).reduce((a, b) => a + b, 0) || 1
  const name = s => m.names[s] || s
  // a meeting still called "Meeting 10/12/2026, …" takes the name its notes suggest; a name the user typed is never replaced
  const auto = t => !t || t === id || /^Meeting /.test(t)
  const adoptName = n => {
    if (!auto(m.title) || auto(n?.title)) return
    m.title = n.title; window.mc.rename(id, n.title)
    if (current?.id === id && $('title')) $('title').textContent = n.title
    const item = document.querySelector(`.item[data-id="${id}"] b`); if (item) item.textContent = n.title
  }
  // the gist under the title comes from the notes: fetched in the background (written now if the meeting has none yet, which also names it)
  const showGist = n => { const g = n?.gist || n?.summary?.[0] || ''; if (current?.id === id && $('gist')) { $('gist').textContent = g; $('gist').hidden = !g } }
  window.mc.call(`/meetings/${id}/notes`, { segments: segs, title: m.title || id, names: m.names, lang: (await window.mc.settings()).show })
    .then(n => { notes ??= n; adoptName(n); showGist(notes) }, () => {})

  $('view').innerHTML = `
    <div class="head"><div id="title" contenteditable spellcheck="false">${esc(m.title || id)}</div>
      <button class="ibtn" id="folder" title="${L('Show files')}"><svg viewBox="0 0 24 24"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg></button></div>
    <p class="gist" id="gist" hidden></p>
    <div class="sub">${when(id)} · ${mmss(m.diarized.duration || 0)} · ${spk.length} ${L('speakers')}</div>
    <div class="txbar" id="txbar"></div>
    <audio controls preload="metadata" src="${m.audio}"></audio>
    <div class="cols">
      <div id="tx"></div>
      <div><div class="label" style="margin-bottom:12px">${L('Speakers')}</div>${spk.map(s => `
        <div class="person" style="--c:${col[s]}"><div class="row"><span class="dot"></span>
          <input class="field" data-s="${s}" value="${esc(m.names[s] || '')}" placeholder="${s} · ${L('add name')}"></div>
          <div class="bar"><b style="width:${(talk[s] / total * 100).toFixed(1)}%"></b></div>
          <small>${Math.round(talk[s] / total * 100)}% ${L('of talk time')}</small></div>`).join('')}
</div>
    </div>`

  const audio = $('view').querySelector('audio')
  const renderTx = () => {
    const turns = []
    for (const s of segs) turns.at(-1)?.sp === s.speaker ? turns.at(-1).ss.push(s) : turns.push({ sp: s.speaker, ss: [s] })
    $('tx').innerHTML = turns.map(t => `<div class="turn" style="--c:${col[t.sp]}"><div class="who" title="${esc(name(t.sp))}">${esc(name(t.sp))}<span>${mmss(t.ss[0].start)}</span></div><p>`
      + t.ss.map(s => `<span class="seg" title="${L('Click to hear · double-click to edit')}" data-i="${segs.indexOf(s)}" data-t="${s.start}" data-e="${s.end}">${esc(txView === 'orig' ? s.text : s.tidy || s.text)}</span>`).join('') + '</p></div>').join('')
    $('tx').querySelectorAll('.seg').forEach(el => {
      el.onclick = () => { if (!el.isContentEditable) { audio.currentTime = +el.dataset.t; audio.play() } }
      // edits go into the clean text; "Verbatim" always stays exactly as heard, so before/after is never lost
      el.ondblclick = () => {
        if (txView === 'orig' && segs.some(s => s.tidy)) return
        audio.pause(); el.contentEditable = 'plaintext-only'; el.focus()
        el.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); el.blur() } if (e.key === 'Escape') { el.dataset.cancel = 1; el.blur() } }
        el.onblur = async () => {
          const s = segs[el.dataset.i], v = el.textContent.trim()
          if (!el.dataset.cancel && v && v !== (s.tidy || s.text)) { s.tidy = v; m.diarized = await window.mc.saveTranscript(id, segs); segs = m.diarized.segments; txView = 'tidy'; renderBar() }
          renderTx()
        }
      }
    })
  }
  // two quiet tabs: Transcript (with speakers) and Notes (summary, decisions, action items, then the minutes email, collapsed)
  const show = () => { renderBar(); pane === 'tx' ? renderTx() : renderNotes() }
  const renderBar = () => {
    const link = pane !== 'tx' ? `<button class="link" id="regen" title="${L('Write the notes and email again from the transcript; your changes are replaced')}">${L('Regenerate')}</button>`
      : segs.some(s => s.tidy) ? `<button class="link" data-v="${txView === 'orig' ? 'tidy' : 'orig'}" title="${L(txView === 'orig' ? 'Show the cleaned-up text' : 'Show it word for word, as it was heard')}">${L(txView === 'orig' ? 'Clean' : 'Verbatim')}</button>`
      : `<button class="link" id="tidy" title="${L('Drops filler words and fixes punctuation. The word-for-word version is kept.')}">${L('Clean up')}</button>`
    $('txbar').innerHTML = `<button class="tab" data-p="tx">${L('Transcript')}</button><button class="tab" data-p="notes">${L('Notes')}</button><span class="grow"></span>` + link
    $('view').querySelector('.cols').classList.toggle('wide', pane !== 'tx') // speakers only beside the transcript
    $('txbar').querySelectorAll('[data-p]').forEach(b => { b.classList.toggle('on', b.dataset.p === pane); b.onclick = () => { pane = b.dataset.p; show() } })
    $('txbar').querySelectorAll('[data-v]').forEach(b => b.onclick = () => { txView = b.dataset.v; renderBar(); renderTx() })
    if ($('regen')) $('regen').onclick = () => renderNotes(true)
    if ($('tidy')) $('tidy').onclick = async () => {
      $('tidy').disabled = true; $('tidy').textContent = L('Cleaning up…')
      try { m.diarized = await window.mc.saveTranscript(id, segs, true); segs = m.diarized.segments; txView = 'tidy'; renderBar(); renderTx() }
      catch (e) { $('tidy').disabled = false; $('tidy').textContent = L('Couldn’t clean up - try again'); $('tidy').title = e.message }
    }
  }
  let notes = null, mailOpen = false
  const saveNotes = () => window.mc.call(`/meetings/${id}/notes`, { notes, names: m.names, title: m.title || id })
  const renderNotes = async regen => {
    if (!notes || regen) {
      $('tx').innerHTML = `<div class="center" style="height:100%"><span class="spinner"></span><span>${L('Writing notes…')}</span></div>`
      try {
        notes = await window.mc.call(`/meetings/${id}/notes`, { segments: segs, title: m.title || id, names: m.names, lang: (await window.mc.settings()).show, regen: !!regen })
      } catch (e) {
        $('tx').innerHTML = `<div class="center" style="height:100%"><b>${L('Couldn’t write notes')}</b><span>${esc(e.message)}</span><button class="btn" id="nRetry">${L('Try again')}</button></div>`
        return $('nRetry').onclick = () => renderNotes(regen)
      }
      adoptName(notes); showGist(notes)
    }
    if (pane !== 'notes' || current?.id !== id) return // the user moved on while it was writing
    const n = notes
      const at =t => t != null ? `<button class="time" data-t="${t}" title="${L('Play from here')}">${mmss(t)}</button>` : ''
      const section = (h, rows) => `<div class="sec"><span class="label">${L(h)}</span>${rows || `<p class="faint">${L('None')}</p>`}</div>`
      $('tx').innerHTML = `<div class="notes">
        ${section('Decisions', n.decisions.map(d => `<div class="nrow"><span class="t">${esc(d.text)}</span>${at(d.t)}</div>`).join(''))}
        ${section('Action items', n.actions.map((a, i) => `<div class="nrow${a.done ? ' done' : ''}"><button class="chk" data-i="${i}" title="${L('Done')}"></button>
          <span class="t">${esc(a.text)}${a.owner || a.due ? `<small>${[a.owner, a.due && L('due') + ' ' + a.due].filter(Boolean).map(esc).join(' · ')}</small>` : ''}</span>${at(a.t)}</div>`).join(''))}
        <details class="sec mailbox"${mailOpen ? ' open' : ''}><summary><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/></svg><b>${L('Minutes email')}</b><span class="faint">${L('Draft ready to send')}</span><span class="more"><span class="s">${L('Show')}</span><span class="h">${L('Hide')}</span><i></i></span></summary>
          <div class="mail"><div class="tools">
        <button class="ibtn" id="undo" title="${L('Undo the last change')}"><svg viewBox="0 0 24 24"><path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/></svg></button>
        <button class="ibtn" id="copy" title="${L('Copy')}"><svg viewBox="0 0 24 24"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg></button>
        <button class="ibtn" id="mail" title="${L('Open in your email app')}"><svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/></svg></button></div>
        <div class="draft" id="draft" contenteditable="plaintext-only" spellcheck="false">${esc(n.minutes)}</div></div>
      <div class="box tell" id="tell"></div>
        </details>
      </div>`
      $('tx').querySelector('.mailbox').ontoggle = e => mailOpen = e.target.open // stays open while you work on it
      $('tx').querySelectorAll('.time').forEach(b => b.onclick = () => { audio.currentTime = +b.dataset.t; audio.play() })
      $('tx').querySelectorAll('.chk').forEach(b => b.onclick = () => { const a = n.actions[b.dataset.i]; a.done = !a.done; b.parentElement.classList.toggle('done', a.done); saveNotes() })
    // the minutes email: edit it directly or tell it what to change; undo / copy / mail as small icons on the draft
    const draft = $('draft')
    draft.onblur = () => { if (draft.innerText !== n.minutes) { n.minutes = draft.innerText; saveNotes() } }
    $('undo').onclick = rewriter($('tell'), () => draft.innerText, (text, before) => { draft.innerHTML = before == null ? esc(text) : marked(before, text); n.minutes = text; saveNotes() },
      L('Tell it what to change - e.g. shorter, add next steps, in Chinese'))
    $('copy').onclick = () => { navigator.clipboard.writeText(draft.innerText); $('copy').title = L('Copied'); $('copy').classList.add('ok'); setTimeout(() => $('copy')?.classList.remove('ok'), 1200) }
    $('mail').onclick = () => window.mc.mail(`${L('Minutes')}: ${m.title || when(id)}`, draft.innerText)
  }
  show()
  let cur = null
  audio.ontimeupdate = () => {
    const t = audio.currentTime, s = [...$('tx').querySelectorAll('.seg')].find(x => t >= +x.dataset.t && t < +x.dataset.e)
    if (s !== cur) { cur?.classList.remove('now'); cur = s; s?.classList.add('now'); s?.scrollIntoView({ block: 'nearest' }) }
  }
  const t = seekTo; seekTo = null // set when we came from an Ask citation: jump to that moment
  audio.addEventListener('loadedmetadata', () => {
    const go = () => { if (t != null) { audio.currentTime = t; audio.ontimeupdate() } else audio.currentTime = 0 }
    // MediaRecorder WebM has no duration header -> Infinity, seek bar races ahead; seeking past the end makes Chromium find the real length
    if (audio.duration === Infinity) { audio.addEventListener('durationchange', go, { once: true }); audio.currentTime = 1e101 }
    else if (t != null) go()
  }, { once: true })
  if (t != null) { const s = [...$('tx').querySelectorAll('.seg')].find(x => +x.dataset.e > t); s?.scrollIntoView({ block: 'center' }); s?.classList.add('now') }
  $('view').querySelectorAll('.person .field').forEach(inp => inp.onchange = async () => {
    const v = inp.value.trim(); v ? m.names[inp.dataset.s] = v : delete m.names[inp.dataset.s]
    await window.mc.saveNames(id, m.names); if (pane === 'tx') renderTx()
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
  try { docs = await window.mc.docs(); setConn(true) } catch (e) { setConn(false); $('docs').innerHTML = `<p class="faint">${L('Server not reachable.')} ${esc(e.message)}</p>`; return }
  $('docs').innerHTML = docs.length ? `<div class="label" style="margin-bottom:4px">${docs.length} ${L(docs.length > 1 ? 'documents' : 'document')}</div>` + docs.map(d => `
    <div class="doc"><span class="ext">${esc((d.title.split('.').pop() || '').toUpperCase().slice(0, 4))}</span>
      <div class="t"><b>${esc(d.title)}</b>${d.status === 'ready' ? `<small>${d.chunks} ${L('passages')} · ${L('ready')}</small>`
        : d.status === 'indexing' ? `<small>${L('Reading and indexing…')}</small>` : `<small class="err">${esc(d.status)}</small>`}</div>
      <button class="ibtn" data-del="${d.id}" title="${L('Remove')}"><svg viewBox="0 0 24 24"><path d="M7 7l10 10M17 7L7 17"/></svg></button></div>`).join('')
    : `<p class="faint">${L('No documents yet.')}</p>`
  $('docs').querySelectorAll('[data-del]').forEach(b => b.onclick = async () => { await window.mc.deleteDoc(b.dataset.del); loadDocs() })
  if (docs.some(d => d.status === 'indexing')) docPoll = setTimeout(loadDocs, 2000)
}
async function upload(paths) { await window.mc.addDocs(paths); loadDocs() }
$('drop').onclick = () => upload()
$('drop').ondragover = e => { e.preventDefault(); $('drop').classList.add('over') }
$('drop').ondragleave = () => $('drop').classList.remove('over')
$('drop').ondrop = e => { e.preventDefault(); $('drop').classList.remove('over'); upload([...e.dataTransfer.files].map(window.mc.filePath)) }
document.addEventListener('dragover', e => e.preventDefault()); document.addEventListener('drop', e => e.preventDefault()) // never navigate to a dropped file

// --- Prep: the next meeting's name + agenda (shown live beside the captions), a one-page brief, and promises still open
let plan = { title: '', agenda: [], brief: {} }, planTimer
const agendaOf = () => $('pAgenda').value.split('\n').map(s => s.trim()).filter(Boolean)
const savePlan = () => window.mc.call('/plan', { title: $('pTitle').value.trim(), agenda: agendaOf() }).then(p => { plan = p; showBrief() })
function showBrief() { // same layout as the floating Brief window: goal, one hint per topic, still open, watch out
  const b = plan.brief, list = (h, xs) => xs?.length ? `<div class="sec">${L(h)}</div><ul>${xs.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''
  $('pBrief').hidden = !b?.goal
  if (b?.goal) $('brief').innerHTML = `<p class="goal">${esc(b.goal)}</p><div class="sec">${L('Agenda')}</div><ul>`
    + plan.agenda.map((a, i) => `<li>${esc(a)}${b.topics[i] ? `<small>${esc(b.topics[i])}</small>` : ''}</li>`).join('') + '</ul>' + list('Still open', b.open) + list('Watch out', b.watch)
  $('pMake').textContent = L(b?.goal ? 'Regenerate' : 'Create brief')
  window.mc.panelData('brief', null) // the floating Brief window reloads
}
async function loadPrep() {
  try { plan = await window.mc.call('/plan') } catch (e) { $('pOk').textContent = L('Server not reachable'); return }
  $('pTitle').value = plan.title; $('pAgenda').value = plan.agenda.join('\n'); showBrief()
  loadOpen()
}
async function loadOpen() {
  const acts = await window.mc.call('/actions').catch(() => [])
  $('open').innerHTML = acts.map((a, i) => `<div class="nrow"><button class="chk" data-i="${i}" title="${L('Done')}"></button>
    <span class="t">${esc(a.text)}<small>${[a.title && !a.title.startsWith('Meeting ') ? a.title : a.when, a.owner, a.due && L('due') + ' ' + a.due].filter(Boolean).map(esc).join(' · ')}</small></span>
    <button class="time" data-m="${esc(a.meeting)}" title="${L('Open the meeting')}">${L('Open')}</button></div>`).join('') || `<p class="faint">${L('Nothing open. Action items from your meetings show up here until you tick them.')}</p>`
  $('open').querySelectorAll('.chk').forEach(b => b.onclick = async () => {
    const a = acts[b.dataset.i]; b.parentElement.classList.add('done')
    await window.mc.call('/actions/done', { meeting: a.meeting, id: a.id, done: true }); setTimeout(loadOpen, 600)
  })
  $('open').querySelectorAll('[data-m]').forEach(b => b.onclick = () => { pane = 'notes'; openMeeting(b.dataset.m) })
}
for (const el of [$('pTitle'), $('pAgenda')]) el.oninput = () => { clearTimeout(planTimer); planTimer = setTimeout(() => savePlan().then(() => { $('pOk').textContent = L('Saved'); setTimeout(() => $('pOk').textContent = '', 1200) }), 600) }
$('pMake').onclick = async () => {
  $('pMake').disabled = true; $('pMake').innerHTML = '<span class="spinner" style="display:inline-block;vertical-align:-2px;margin-right:8px"></span>' + L('Creating brief…')
  try { await savePlan(); plan = await window.mc.call('/plan/brief', {}) } catch (e) { $('pOk').textContent = e.message.replace(/^.*?: /, '') }
  $('pMake').disabled = false; showBrief()
}
$('pClear').onclick = async () => { $('pTitle').value = $('pAgenda').value = ''; await savePlan() }

// --- Settings
async function loadSettings() {
  const s = await window.mc.settings()
  $('showSeg').querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.v === s.show))
  document.querySelectorAll('.switch').forEach(b => b.classList.toggle('on', !!s[b.dataset.k]))
  $('terms').value = (await window.mc.keyterms()).join('\n')
  loadVoices()
}
async function loadVoices() { // saved voiceprints, each removable
  const v = await window.mc.call('/voices').catch(() => null)
  $('voices').innerHTML = !v ? `<span class="faint">${L('Server not reachable.')}</span>` : v.names.map(n => `<span class="chip vname">${esc(n)}<button class="ibtn" data-n="${esc(n)}" title="${L('Forget this voice')}"><svg viewBox="0 0 24 24"><path d="M7 7l10 10M17 7L7 17"/></svg></button></span>`).join('')
    || `<span class="faint">${L('None yet.')}</span>`
  $('voices').querySelectorAll('[data-n]').forEach(b => b.onclick = () => window.mc.call('/voices/forget', { name: b.dataset.n }).then(loadVoices))
}
$('showSeg').querySelectorAll('button').forEach(b => b.onclick = () => window.mc.settings({ show: b.dataset.v }).then(loadSettings))
document.querySelectorAll('.switch').forEach(b => b.onclick = () => window.mc.settings({ [b.dataset.k]: !b.classList.contains('on') }).then(loadSettings))
$('termsSave').onclick = async () => { await window.mc.keyterms($('terms').value.split('\n')); $('termsOk').textContent = L('Saved'); setTimeout(() => $('termsOk').textContent = '', 1500) }

// --- connection indicator
function setConn(ok) { $('conn').className = 'conn ' + (ok ? 'ok' : 'bad'); $('connText').textContent = L(ok ? 'Server connected' : 'Server offline') }
const ping = () => window.mc.docs().then(() => setConn(true), () => setConn(false))
setTimeout(ping, 1500); setInterval(ping, 30000) // the SSH tunnel needs a moment at start

$('min').onclick = () => window.mc.win('min')
$('max').onclick = () => window.mc.win('max')
$('close').onclick = () => window.mc.win('close')
loadSettings()
window.mc.meetings().then(ms => $('nMeet').textContent = ms.length || '')
setTimeout(loadOpen, 2000) // open-items count on Prep; the SSH tunnel needs a moment
location.hash.length > 1 ? openMeeting(location.hash.slice(1)) : go('ask')
