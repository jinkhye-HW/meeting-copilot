// deck.json (from export_pptx.py) -> editable .pptx. Slide is 1920 x 1080 px = 13.333 x 7.5 in, so 1 px = 1/144 in = 0.5 pt.
const pptxgen = require('pptxgenjs'), fs = require('fs')
const [, , src, dst] = process.argv
const deck = JSON.parse(fs.readFileSync(src, 'utf8'))
const pres = new pptxgen()
pres.layout = 'LAYOUT_WIDE'; pres.title = '会议助手 Meeting Copilot'
const I = v => v / 144, PT = v => v * 0.5
const tr = a => Math.round((1 - (a ?? 1)) * 100)
const lineOf = l => l && l.c ? { color: l.c.hex, width: Math.max(PT(l.w), 0.5), transparency: tr(l.c.a), ...(l.dash ? { dashType: 'dash' } : {}), ...(l.arrow ? { endArrowType: 'triangle' } : {}) } : { type: 'none' }

for (const sd of deck.slides) {
  const s = pres.addSlide()
  s.background = sd.bg ? { path: sd.bg } : { color: sd.bgc ? sd.bgc.hex : 'FFFFFF' }
  for (const it of sd.items) {
    if (it.k === 'rect') {
      const o = { x: I(it.x), y: I(it.y), w: I(it.w), h: I(it.h), fill: it.fill ? { color: it.fill.hex, transparency: tr(it.fill.a) } : { type: 'none' }, line: lineOf(it.line) }
      if (it.shadow) o.shadow = { type: 'outer', color: it.shadow.c.hex, opacity: Math.min(1, it.shadow.c.a * 1.6), blur: Math.min(PT(it.shadow.blur), 30), offset: Math.max(PT(it.shadow.y), 0), angle: 90 }
      if (it.circle) s.addShape(pres.shapes.OVAL, o)
      else if (it.rad > 0) s.addShape(pres.shapes.ROUNDED_RECTANGLE, { ...o, rectRadius: I(it.rad) })
      else s.addShape(pres.shapes.RECTANGLE, o)
    } else if (it.k === 'line') {
      s.addShape(pres.shapes.LINE, { x: I(Math.min(it.x1, it.x2)), y: I(Math.min(it.y1, it.y2)), w: I(Math.abs(it.x2 - it.x1)), h: I(Math.abs(it.y2 - it.y1)),
        flipH: it.x2 < it.x1, flipV: it.y2 < it.y1, line: lineOf({ c: it.c, w: it.w, dash: it.dash, arrow: it.arrow }) })
    } else if (it.k === 'path') {
      const xs = [], ys = []; it.segs.forEach(g => g.slice(1).forEach(p => { xs.push(p[0]); ys.push(p[1]) }))
      const x0 = Math.min(...xs), y0 = Math.min(...ys), w = Math.max(Math.max(...xs) - x0, 1), h = Math.max(Math.max(...ys) - y0, 1)
      const q = p => ({ x: I(p[0] - x0), y: I(p[1] - y0) })
      const points = it.segs.map(g => g[0] === 'M' ? { ...q(g[1]), moveTo: true } : g[0] === 'L' ? q(g[1]) : g[0] === 'Z' ? { close: true }
        : { ...q(g[3]), curve: { type: 'cubic', x1: q(g[1]).x, y1: q(g[1]).y, x2: q(g[2]).x, y2: q(g[2]).y } })
      s.addShape(pres.shapes.CUSTOM_GEOMETRY, { x: I(x0), y: I(y0), w: I(w), h: I(h), points, line: lineOf(it.line), fill: it.fill ? { color: it.fill.hex } : { type: 'none' } })
    } else if (it.k === 'text') {
      const runs = []
      it.runs.forEach((r, i) => {
        if (r.br) { const last = runs[runs.length - 1]; if (last && !last.options.breakLine) last.options.breakLine = true; else runs.push({ text: ' ', options: { breakLine: true, fontSize: PT(it.runs.find(q => q.size)?.size || 20) } }); return }  // two breaks in a row = blank line
        runs.push({ text: r.t, options: { fontSize: PT(r.size), bold: r.bold, color: r.color, fontFace: r.font, ...(r.ls ? { charSpacing: PT(r.ls) } : {}), ...(r.link ? { hyperlink: { url: r.link } } : {}) } })
      })
      if (!runs.length) continue
      s.addText(runs, { x: I(it.x), y: I(it.y), w: I(it.w), h: I(Math.max(it.h, 4)), margin: 0, align: it.align, valign: it.valign, wrap: it.wrap,
        lineSpacing: PT(it.lh), isTextBox: true, fit: 'none' })
    } else if (it.k === 'img' || it.k === 'icon') {
      s.addImage({ path: it.path, x: I(it.x), y: I(it.y), w: I(it.w), h: I(it.h), ...(it.op < 1 ? { transparency: tr(it.op) } : {}), ...(it.rot ? { rotate: it.rot } : {}) })
    }
  }
}
pres.writeFile({ fileName: dst }).then(() => console.log('wrote', dst))
