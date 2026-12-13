// Floating windows opened from the caption bar.
// ?kind=brief: the meeting goal, the agenda as a checklist (ticked live by the server as the conversation covers a topic, or by a
// click), then what is still open and what to watch out for.  ?kind=cards: every copilot suggestion of this meeting, newest first.
const $ = id => document.getElementById(id)
const kind = new URLSearchParams(location.search).get('kind')
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
const CARD = { answer: 'Suggested answer', 'heads-up': 'Heads-up', missing: 'Not covered yet', ask: 'You could ask', 'follow-up': 'Still open from before' }
let plan = { title: '', agenda: [], brief: {} }, live = null, cards = []
const manual = new Set() // agenda topics ticked by hand in this window

function renderBrief() {
  const b = plan.brief || {}, items = live?.items || plan.agenda.map(text => ({ text, done: false }))
  const isDone = (x, i) => x.done || manual.has(i), done = items.filter(isDone).length
  const list = (h, xs) => xs?.length ? `<div class="sec">${L(h)}</div><ul>${xs.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : ''
  $('n').textContent = items.length ? `${done} ${L('of')} ${items.length}` : ''
  $('body').innerHTML = (b.goal ? `<p class="goal">${esc(b.goal)}</p>` : '')
    + (items.length ? `<div class="sec">${L('Agenda')}</div><div class="bar"><b style="width:${done / items.length * 100}%"></b></div>`
      + items.map((x, i) => `<div class="ag${isDone(x, i) ? ' done' : ''}${i === live?.now ? ' now' : ''}" data-i="${i}"><i></i>
          <span>${esc(x.text)}${b.topics?.[i] ? `<small>${esc(b.topics[i])}</small>` : ''}</span></div>`).join('') : '')
    + list('Still open', b.open) + list('Watch out', b.watch)
    || `<p class="faint">${L('No plan yet. Add one on the Prep page.')}</p>`
  $('body').querySelectorAll('.ag').forEach(el => el.onclick = () => { const i = +el.dataset.i; manual.has(i) ? manual.delete(i) : manual.add(i); renderBrief() })
}

function renderCards() {
  $('n').textContent = cards.length || ''
  $('body').innerHTML = cards.map((c, i) => `<div class="sg${i === 0 ? ' new' : ''}"><div class="k">${esc(L(CARD[c.kind] || CARD.answer))}</div>
      ${c.q ? `<div class="q">${esc(c.q)}</div>` : ''}<div class="a">${esc(c.a)}</div>
      ${c.sources?.length ? `<div class="s">${L('From')} ${c.sources.map(s => esc(s.title)).join(', ')}</div>` : ''}</div>`).join('')
    || `<p class="faint">${L('Answers, heads-ups and questions to ask will appear here.')}</p>`
}

async function load() {
  if (kind === 'cards') { $('h').textContent = L('Suggestions'); cards = await window.mc.panelLast('cards') || []; return renderCards() }
  plan = await window.mc.call('/plan').catch(() => plan)
  live = await window.mc.panelLast('brief') || null
  $('h').textContent = plan.title || L('Brief')
  renderBrief()
}
window.mc.on('panel-data', d => {
  if (kind === 'cards') return d ? (cards = [d, ...cards], renderCards()) : load()
  if (d) { live = d; renderBrief() } else { manual.clear(); load() } // d = live ticks; null = the plan changed or a meeting started
})
load()

$('x').onclick = () => window.mc.win('close')
$('grip').onpointerdown = e => { // resize: the main process applies the pointer movement to the window size
  const x0 = e.screenX, y0 = e.screenY
  $('grip').setPointerCapture(e.pointerId); window.mc.panelResize('start')
  $('grip').onpointermove = m => window.mc.panelResize('move', m.screenX - x0, m.screenY - y0)
  $('grip').onpointerup = () => { $('grip').onpointermove = $('grip').onpointerup = null; window.mc.panelResize('end') }
}
