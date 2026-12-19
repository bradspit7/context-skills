// Builds a side-by-side sketch of the row style in every project, from
// the same data the mod sends (hooks/register.ts: PALETTES and rowStyleFor).
// Run with Node 24 or newer:  node preview/rows.mjs [out.html]
//
// A sketch of the app's layout, not its paint: the app's own sizes for body text,
// headings and tool rows are not known here, so "Now" is an approximation and the
// real look has to be judged in the app.

import { readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const hooks = join(here, '..', 'hooks')
const { PROJECTS, PALETTES, rowStyleFor } = await import(pathToFileURL(join(hooks, 'register.ts')).href)

// make-colors.js keeps its token graph private; read it from the file itself.
const source = readFileSync(join(hooks, 'make-colors.js'), 'utf8')
const start = source.indexOf('var THEME_GRAPH = {')
const end = source.indexOf('\n};', start)
if (start < 0 || end < 0) throw Error('THEME_GRAPH not found in make-colors.js')
const GRAPH = new Function(`return ${source.slice(start + 'var THEME_GRAPH = '.length, end + 2)}`)()

const hexToRgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16))

function resolve(token, stops, depth = 0) {
  if (depth > 20) throw Error(`token loop at ${token}`)
  if (stops[token] !== undefined) return stops[token]
  let value = GRAPH[token]
  if (value === undefined) throw Error(`unknown token ${token}`)
  if (Array.isArray(value)) value = value[1]
  if (value.startsWith('@')) {
    const [name, pct] = value.slice(1).split('/')
    const [r, g, b] = hexToRgb(resolve(name, stops, depth + 1))
    return `rgba(${r}, ${g}, ${b}, ${Number(pct) / 100})`
  }
  return resolve(value, stops, depth + 1)
}

const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
const FONTS = {
  // Single quotes only: these go inside a double-quoted HTML attribute.
  sans: "system-ui, 'Segoe UI', sans-serif",
  code: "'Cascadia Code', 'Cascadia Mono', Consolas, ui-monospace, monospace",
}

function column(project) {
  const stops = PALETTES.get(project.name).theme.inputs.dark
  const t = name => (name.startsWith('#') ? name : resolve(name, stops))
  const s = rowStyleFor(project)
  const c = {
    page: t('surface-0'),
    text: t('text-primary'),
    secondary: t('text-secondary'),
    muted: t('text-muted'),
    accent: t('text-accent'),
    border: t('border'),
    user: t('bg-user-message'),
    panel: t('surface-2'),
    success: t('text-success'),
  }
  const u = s.UserMessage
  const tool = s.ToolUse
  // Each trial value as a CSS custom property; "Now" leaves them unset.
  const trial = [
    `--user-bg:${t(u.backgroundColor)}`,
    `--user-border:${t(u.borderColor)}`,
    `--user-bw:${u.borderWidth}px`,
    `--user-radius:${u.radius}px`,
    `--user-color:${t(u.color)}`,
    `--tool-color:${t(tool.color)}`,
    `--tool-bg:${t(tool.backgroundColor)}`,
    `--tool-font:${FONTS[tool.fontFamily[0]]}`,
    `--h-weight:${{ regular: 400, medium: 500, semibold: 600, bold: 700 }[s.Heading.fontWeight]}`,
    `--h-size:${s.Heading.fontSize}px`,
    `--lh:${s.Text.lineHeight}px`,
  ].join(';')
  const now = [`--user-bg:${c.user}`, `--user-color:${c.text}`, `--tool-color:${c.muted}`].join(';')

  return `
<section class="col" style="background:${c.page};color:${c.text};border-color:${c.border};--accent:${c.accent};--secondary:${c.secondary};--muted:${c.muted};--panel:${c.panel};--border:${c.border}"
  data-trial="${trial}" data-now="${now}">
  <header><span class="dot" style="background:${c.accent}"></span><strong>${esc(project.name)}</strong></header>
  <div class="chat">
    <div class="user">Can you tidy the tool rows and box my messages? Keep the colors as they are.</div>
    <div class="reply">
      <p>Done. Your messages now sit in a faint box, and the tool rows are quieter.</p>
      <div class="tool"><span class="glyph">&#9656;</span> Read hooks/register.ts</div>
      <div class="tool"><span class="glyph">&#9656;</span> Edit hooks/register.ts <span class="add" style="color:${c.success}">+48</span></div>
      <div class="tool"><span class="glyph">&#9656;</span> Bash claude plugin test project-colors-trial</div>
      <h2>What changed</h2>
      <p>Three things, all in the row style. The colors are <a>exactly as they were</a>, so each project keeps its own.</p>
      <ul><li>Your messages: a faint fill and a thin border.</li><li>Tool rows: the code font, a dimmer tone.</li></ul>
      <h3>Not changed</h3>
      <p>Claude's replies stay unboxed, and body text stays plain white.</p>
    </div>
    <div class="user">Looks good. Show me the other projects.</div>
  </div>
  <footer>
    <span>box <code>${esc(u.backgroundColor)}</code> border <code>${esc(u.borderColor)}</code></span>
    <span>tool <code>${esc(tool.color)}</code> &middot; heading ${s.Heading.fontSize}pt ${s.Heading.fontWeight} &middot; line ${s.Text.lineHeight}pt</span>
  </footer>
</section>`
}

const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Row style trial</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin: 0; padding: 14px; background: #000; color: #ddd; font: 13px/1.45 ${FONTS.sans}; }
  .top { display: flex; align-items: baseline; gap: 14px; flex-wrap: wrap; margin-bottom: 10px; }
  h1 { font-size: 15px; font-weight: 600; margin: 0; color: #f5f5f5; }
  .note { color: #8e8e8e; font-size: 12px; margin: 0; }
  .toggle button { font: inherit; background: #151515; color: #ccc; border: 1px solid #333; padding: 3px 12px; border-radius: 6px; cursor: pointer; }
  .toggle button.on { background: #2a2a2a; color: #fff; border-color: #777; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 10px; }
  .col { border: 1px solid; border-radius: 10px; overflow: hidden; display: flex; flex-direction: column; }
  header { display: flex; align-items: center; gap: 8px; padding: 9px 12px; border-bottom: 1px solid var(--border); font-size: 13px; }
  .dot { width: 9px; height: 9px; border-radius: 50%; }
  .chat { padding: 12px 14px; display: flex; flex-direction: column; gap: 10px; flex: 1; font-size: 14px; line-height: var(--lh, 21px); }
  .user { align-self: flex-end; max-width: 88%; padding: 8px 12px; background: var(--user-bg); color: var(--user-color);
          border: var(--user-bw, 0px) solid var(--user-border, transparent); border-radius: var(--user-radius, 12px); }
  .reply p { margin: 0 0 8px; }
  .reply a { color: var(--accent); text-decoration: underline; }
  .reply ul { margin: 0 0 8px; padding-left: 20px; }
  .reply h2, .reply h3 { margin: 12px 0 6px; color: #f5f5f5; font-weight: var(--h-weight, 500); }
  .reply h2 { font-size: var(--h-size, 16px); }
  .reply h3 { font-size: var(--h-size, 15px); }
  .tool { font: 13px/1.6 var(--tool-font, ${FONTS.sans}); color: var(--tool-color); background: var(--tool-bg, transparent);
          border-radius: 6px; padding: 1px 4px; margin: 0 -4px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .glyph { opacity: .8; margin-right: 4px; }
  footer { border-top: 1px solid var(--border); padding: 7px 12px; font-size: 11px; color: var(--muted); display: flex; flex-direction: column; gap: 2px; }
  footer code { font-size: 10.5px; }
</style>
</head>
<body>
<div class="top">
  <h1>Row style trial: every project</h1>
  <div class="toggle"><button data-mode="trial" class="on">Trial</button> <button data-mode="now">Now</button></div>
  <p class="note">Colors are unchanged in both. A sketch of shapes, not the app's paint: judge the real look in the app.</p>
</div>
<div class="grid">
${PROJECTS.map(column).join('\n')}
</div>
<script>
  const cols = [...document.querySelectorAll('.col')]
  const base = cols.map(col => col.getAttribute('style'))
  function show(mode) {
    cols.forEach((col, i) => col.setAttribute('style', base[i] + ';' + col.dataset[mode]))
    document.querySelectorAll('.toggle button').forEach(b => b.classList.toggle('on', b.dataset.mode === mode))
  }
  document.querySelectorAll('.toggle button').forEach(b => b.addEventListener('click', () => show(b.dataset.mode)))
  show('trial')
</script>
</body>
</html>
`

const out = process.argv[2] ?? join(here, 'rows.html')
writeFileSync(out, html)
console.log(`wrote ${out}`)
