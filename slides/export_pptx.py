"""index.html -> meeting-copilot.pptx, every slide editable: text stays text, panels/lines/arrows become PowerPoint shapes,
screenshots become (cropped) pictures. Only the line icons and the dark slides' gradient background are pictures.
Usage: python export_pptx.py   (needs playwright + Pillow here, and node with pptxgenjs: NODE_PATH=<dir>/node_modules)"""
import json, os, pathlib, subprocess, sys, tempfile, urllib.parse
from PIL import Image
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
TMP = pathlib.Path(tempfile.gettempdir()) / "mc-pptx"; TMP.mkdir(exist_ok=True)

# Runs in the page: the shown slide as a flat list of rect / line / path / circle / text / img / icon items, in paint order.
EXTRACT = r"""() => {
const sec = document.querySelector('section.on'), S = sec.getBoundingClientRect()
// flatten transforms (PowerPoint has no 3D tilt); keep a 2D rotation for pictures
for (const el of sec.querySelectorAll('*')) { const t = getComputedStyle(el).transform
  if (t && t !== 'none') { const m = t.match(/matrix\(([^)]+)\)/); if (m) { const [a, b] = m[1].split(',').map(Number); el.dataset.rot = Math.round(Math.atan2(b, a) * 180 / Math.PI) } el.style.transform = 'none' } }
const out = [], px = v => parseFloat(v) || 0
const col = c => { const m = String(c).match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number)
  const a = p.length > 3 ? p[3] : 1; return a === 0 ? null : { hex: p.slice(0, 3).map(v => Math.round(v).toString(16).padStart(2, '0')).join(''), a } }
const box = r => ({ x: r.left - S.left, y: r.top - S.top, w: r.width, h: r.height })
const shadow = s => { if (!s || s === 'none') return null; const p = s.split(/,(?![^(]*\))/).map(t => t.trim()).find(t => !t.includes('inset')); if (!p) return null
  const n = p.replace(/rgba?\([^)]*\)/, '').trim().split(/\s+/).map(px); return { c: col(p), y: n[1], blur: n[2] } }
const clip = el => { let r = { l: S.left, t: S.top, r: S.right, b: S.bottom }
  for (let a = el.parentElement; a && a !== sec.parentElement; a = a.parentElement) if (getComputedStyle(a).overflow !== 'visible') { const q = a.getBoundingClientRect()
    r = { l: Math.max(r.l, q.left), t: Math.max(r.t, q.top), r: Math.min(r.r, q.right), b: Math.min(r.b, q.bottom) } }
  return r }
const opacity = el => { let o = 1; for (let a = el; a && a !== sec.parentElement; a = a.parentElement) o *= parseFloat(getComputedStyle(a).opacity); return o }
const rot = el => { for (let a = el; a && a !== sec; a = a.parentElement) if (a.dataset.rot) return +a.dataset.rot; return 0 }
const font = f => /consolas|mono/i.test(f) ? 'Consolas' : /segoe/i.test(f) && !/yahei/i.test(f) ? 'Segoe UI' : 'Microsoft YaHei'
const runStyle = (el, t) => { const cs = getComputedStyle(el), c = col(cs.color) || { hex: '000000' }, a = el.closest('a')
  return { t, size: px(cs.fontSize), bold: +cs.fontWeight >= 600, color: c.hex, ls: cs.letterSpacing === 'normal' ? 0 : px(cs.letterSpacing), font: font(cs.fontFamily), link: a ? a.href : null } }
const pos = v => v === 'left' || v === 'top' ? 0 : v === 'right' || v === 'bottom' ? 1 : v === 'center' ? .5 : px(v) / 100
let icon = 0
function rectOf(el, cs) {
  const r = el.getBoundingClientRect(); if (r.width < .5 || r.height < .5) return
  const fill = col(cs.backgroundColor), sh = shadow(cs.boxShadow), rad = Math.min(px(cs.borderTopLeftRadius), r.width / 2, r.height / 2)
  const sides = ['Top', 'Right', 'Bottom', 'Left'].map(s => ({ w: cs[`border${s}Style`] === 'none' ? 0 : px(cs[`border${s}Width`]), c: col(cs[`border${s}Color`]) }))
  const even = sides.every(s => s.w === sides[0].w && s.c && sides[0].c && s.c.hex === sides[0].c.hex)
  const isImg = el.tagName === 'IMG'
  if (fill || sh || (even && sides[0].w)) out.push({ k: 'rect', ...box(r), fill: isImg ? { hex: '1b1c1f', a: 1 } : fill, rad, circle: rad >= Math.min(r.width, r.height) / 2 - .5 && Math.abs(r.width - r.height) < 1,
    line: even && sides[0].w ? { w: sides[0].w, c: sides[0].c } : null, shadow: sh && sh.c ? sh : null })
  if (!even) { const b = box(r); [[b.x, b.y, b.x + b.w, b.y], [b.x + b.w, b.y, b.x + b.w, b.y + b.h], [b.x, b.y + b.h, b.x + b.w, b.y + b.h], [b.x, b.y, b.x, b.y + b.h]]
    .forEach((p, i) => { const s = sides[i]; if (s.w && s.c) { const o = s.w / 2, d = [[0, o], [-o, 0], [0, -o], [o, 0]][i]
      out.push({ k: 'line', x1: p[0] + d[0], y1: p[1] + d[1], x2: p[2] + d[0], y2: p[3] + d[1], w: s.w, c: s.c }) } }) }
}
function textOf(el, cs) {
  const runs = [], nodes = [], pre = cs.whiteSpace.startsWith('pre')
  const walk = n => { for (const c of n.childNodes) {
    if (c.nodeType === 3) { const raw = c.textContent; if (!raw.length) continue
      if (pre) raw.split('\n').forEach((line, i) => { if (i) runs.push({ br: true }); if (line) { runs.push(runStyle(c.parentElement, line)); nodes.push(c) } })
      else { const t = raw.replace(/[ \t\n\r]+/g, ' '); if (t.trim() || runs.length) { runs.push(runStyle(c.parentElement, t)); if (t.trim()) nodes.push(c) } } }
    else if (c.nodeType === 1) { const d = getComputedStyle(c).display; if (d === 'none') continue
      if (c.tagName === 'BR') runs.push({ br: true }); else if (d === 'inline' && !['svg', 'IMG'].includes(c.tagName)) { rectOf(c, getComputedStyle(c)); walk(c) } } } }
  walk(el); if (!nodes.length) return
  if (!pre) { // trim like the browser does at line starts and ends
    for (let i = 0; i < runs.length; i++) if (!runs[i].br && (i === 0 || runs[i - 1].br)) runs[i].t = runs[i].t.replace(/^ +/, '')
    for (let i = runs.length - 1; i >= 0; i--) if (!runs[i].br && (i === runs.length - 1 || runs[i + 1].br)) runs[i].t = runs[i].t.replace(/ +$/, '') }
  const rr = []; for (const n of nodes) { const g = document.createRange(); g.selectNodeContents(n); rr.push(...[...g.getClientRects()].filter(q => q.width > 0)) }
  const u = { l: Math.min(...rr.map(q => q.left)), t: Math.min(...rr.map(q => q.top)), r: Math.max(...rr.map(q => q.right)), b: Math.max(...rr.map(q => q.bottom)) }
  const er = el.getBoundingClientRect(), cl = er.left + px(cs.paddingLeft) + px(cs.borderLeftWidth), cw = er.width - px(cs.paddingLeft) - px(cs.paddingRight) - px(cs.borderLeftWidth) - px(cs.borderRightWidth)
  const lines = new Set(rr.map(q => Math.round(q.top / 4))).size, size = px(cs.fontSize)
  const lh = cs.lineHeight === 'normal' ? size * 1.32 : px(cs.lineHeight)
  let align = /center/.test(cs.textAlign) ? 'center' : /right|end/.test(cs.textAlign) ? 'right' : 'left', valign = 'top', x, w, y = u.t, h = u.b - u.t
  const centred = /grid|flex/.test(cs.display) && /center/.test(cs.alignItems) && (/center/.test(cs.justifyItems) || /center/.test(cs.justifyContent))
  if (centred) { align = 'center'; valign = 'middle'; x = er.left; w = er.width; y = er.top; h = er.height }
  else if (lines === 1 && !pre) { w = (u.r - u.l) * 1.12 + 8; x = align === 'right' ? u.r - w : align === 'center' ? (u.l + u.r - w) / 2 : u.l }
  else { x = cl; w = cw + 6 }
  out.push({ k: 'text', x: x - S.left, y: y - S.top, w, h, align, valign, lh, wrap: lines > 1 || pre, runs: runs.filter(r => r.br || r.t) })
}
function svgOf(svg) {
  if (svg.classList.contains('i')) { out.push({ k: 'icon', idx: icon++, ...box(svg.getBoundingClientRect()) }); return }
  const sr = svg.getBoundingClientRect()
  for (const el of svg.querySelectorAll('line,polyline,path,circle,rect,text')) {
    if (el.closest('defs,marker,pattern')) continue
    const cs = getComputedStyle(el), m = el.getCTM(), P = (x, y) => [m.a * x + m.c * y + m.e + sr.left - S.left, m.b * x + m.d * y + m.f + sr.top - S.top]
    const stroke = cs.stroke !== 'none' ? col(cs.stroke) : null, fill = cs.fill !== 'none' && !cs.fill.startsWith('url') ? col(cs.fill) : null
    const sw = px(cs.strokeWidth), dash = cs.strokeDasharray !== 'none', arrow = (el.getAttribute('marker-end') || el.parentElement.getAttribute('marker-end') || '') !== ''
    const L = { c: stroke, w: sw, dash, arrow }
    const tag = el.tagName
    if (tag === 'text') { const r = el.getBoundingClientRect(), anchor = cs.textAnchor, w = r.width * 1.15 + 8
      const x = anchor === 'middle' ? r.left + r.width / 2 - w / 2 : anchor === 'end' ? r.right - w : r.left
      out.push({ k: 'text', x: x - S.left, y: r.top - S.top, w, h: r.height, align: anchor === 'middle' ? 'center' : anchor === 'end' ? 'right' : 'left', valign: 'top',
        lh: px(cs.fontSize) * 1.25, wrap: false, runs: [{ ...runStyle(el, el.textContent), color: (fill || { hex: '000000' }).hex }] }) }
    else if (tag === 'line') { if (!stroke) continue; const [x1, y1] = P(+el.getAttribute('x1'), +el.getAttribute('y1')), [x2, y2] = P(+el.getAttribute('x2'), +el.getAttribute('y2'))
      out.push({ k: 'line', x1, y1, x2, y2, w: sw, c: stroke, dash, arrow }) }
    else if (tag === 'circle') { const [cx, cy] = P(+el.getAttribute('cx'), +el.getAttribute('cy')), r = +el.getAttribute('r')
      out.push({ k: 'rect', x: cx - r, y: cy - r, w: 2 * r, h: 2 * r, circle: true, fill, line: stroke ? { w: sw, c: stroke } : null }) }
    else if (tag === 'rect') { const [x, y] = P(+el.getAttribute('x'), +el.getAttribute('y'))
      out.push({ k: 'rect', x, y, w: +el.getAttribute('width'), h: +el.getAttribute('height'), rad: +(el.getAttribute('rx') || 0), fill, line: stroke ? { w: sw, c: stroke } : null }) }
    else { // polyline / path (M L H V C Z, absolute) -> list of segments
      const segs = []; let cur = [0, 0]
      if (tag === 'polyline') { const n = el.getAttribute('points').trim().split(/[\s,]+/).map(Number); for (let i = 0; i < n.length; i += 2) segs.push(i ? ['L', P(n[i], n[i + 1])] : ['M', P(n[i], n[i + 1])]) }
      else { const tk = el.getAttribute('d').match(/[MLHVCZ]|-?[\d.]+/g); let i = 0, c
        while (i < tk.length) { if (/[A-Z]/.test(tk[i])) c = tk[i++]; const num = () => +tk[i++]
          if (c === 'M' || c === 'L') { cur = [num(), num()]; segs.push([c, P(...cur)]) }
          else if (c === 'H') { cur = [num(), cur[1]]; segs.push(['L', P(...cur)]) }
          else if (c === 'V') { cur = [cur[0], num()]; segs.push(['L', P(...cur)]) }
          else if (c === 'C') { const a = [num(), num()], b = [num(), num()]; cur = [num(), num()]; segs.push(['C', P(...a), P(...b), P(...cur)]) }
          else if (c === 'Z') segs.push(['Z']) } }
      if (stroke || fill) out.push({ k: 'path', segs, line: L, fill }) }
  }
}
function visit(el) {
  const cs = getComputedStyle(el); if (cs.display === 'none' || cs.visibility === 'hidden') return
  if (el.tagName === 'svg') return svgOf(el)
  if (el !== sec && cs.display !== 'inline') rectOf(el, cs)  // inline backgrounds are drawn by textOf, under their text
  if (el.tagName === 'IMG') { const r = el.getBoundingClientRect(), nw = el.naturalWidth, nh = el.naturalHeight, fit = cs.objectFit
    let dx = r.left, dy = r.top, sx = r.width / nw, sy = r.height / nh
    if (fit === 'cover' || fit === 'contain') { const s = (fit === 'cover' ? Math.max : Math.min)(r.width / nw, r.height / nh), op = cs.objectPosition.split(' ')
      sx = sy = s; dx = r.left + (r.width - nw * s) * pos(op[0]); dy = r.top + (r.height - nh * s) * pos(op[1] || '50%') }
    const c = clip(el), l = Math.max(r.left, c.l, dx), t = Math.max(r.top, c.t, dy), rr = Math.min(r.right, c.r, dx + nw * sx), b = Math.min(r.bottom, c.b, dy + nh * sy)
    if (rr - l > 1 && b - t > 1) out.push({ k: 'img', src: el.src, x: l - S.left, y: t - S.top, w: rr - l, h: b - t, crop: [(l - dx) / sx, (t - dy) / sy, (rr - dx) / sx, (b - dy) / sy], op: opacity(el), rot: rot(el) })
    return }
  if (cs.display !== 'inline') textOf(el, cs)  // inline text is already a run of its block's text box
  for (const c of el.children) visit(c)
}
visit(sec)
return { dark: sec.classList.contains('dark'), bgc: col(getComputedStyle(sec).backgroundColor), items: out }
}"""


def main():
    slides = []
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=3)
        url = (HERE / "index.html").as_uri()
        n = 0
        for i in range(1, 100):
            pg.goto(f"{url}#{i}"); pg.reload(); pg.wait_for_timeout(300)
            if pg.evaluate("location.hash") != f"#{i}": break
            n = i
            d = pg.evaluate(EXTRACT)
            icons = pg.query_selector_all("section.on svg.i")
            for k, it in enumerate(d["items"]):
                if it["k"] == "img":
                    src = pathlib.Path(urllib.parse.unquote(urllib.parse.urlparse(it["src"]).path).lstrip("/"))
                    im = Image.open(src); c = it["crop"]
                    box = (max(0, round(c[0])), max(0, round(c[1])), min(im.width, round(c[2])), min(im.height, round(c[3])))
                    it["path"] = str(TMP / f"s{i}-{k}.jpg"); im.crop(box).convert("RGB").save(it["path"], quality=92)
                elif it["k"] == "icon":
                    it["path"] = str(TMP / f"s{i}-icon{k}.png"); icons[it["idx"]].screenshot(path=it["path"], omit_background=True)
            if d["dark"]:  # the slide's gradient alone, everything on it hidden
                pg.evaluate("document.querySelectorAll('section.on > *').forEach(e => e.style.visibility = 'hidden')")
                d["bg"] = str(TMP / f"s{i}-bg.jpg"); pg.screenshot(path=str(TMP / f"s{i}-bg.png"))
                Image.open(TMP / f"s{i}-bg.png").convert("RGB").resize((1920, 1080)).save(d["bg"], quality=90)
            slides.append(d)
        b.close()
    (TMP / "deck.json").write_text(json.dumps({"slides": slides}, ensure_ascii=False), encoding="utf-8")
    out = HERE / "meeting-copilot.pptx"
    subprocess.run(["node", str(HERE / "build_pptx.js"), str(TMP / "deck.json"), str(out)], check=True)
    print(f"{out.name}: {n} slides")


if __name__ == "__main__":
    main()
