// Builds preview/palettes.html: every project palette side by side, from the
// same palette data the mod sends (hooks/register.ts through makeColors).
// Run from anywhere with Node 24 or newer:  node preview/build.mjs [out.html]
//
// Token names are resolved through make-colors.js's own THEME_GRAPH (dark side),
// so the page shows the colors the design system derives, not the raw seeds.
// The page is an approximation of the app's layout, not its paint.

import { readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const hooks = join(here, '..', 'hooks')
const { PROJECTS, palettesFor } = await import(pathToFileURL(join(hooks, 'register.ts')).href)

// Each style the mod can send, one row of the page each.
const STYLES = [
  ['tinted-page', 'Tinted backgrounds, plain white text'],
  ['colored-text', 'Plain dark backgrounds, colored text and details'],
]

// make-colors.js keeps its token graph private; read it from the file itself.
const source = readFileSync(join(hooks, 'make-colors.js'), 'utf8')
const start = source.indexOf('var THEME_GRAPH = {')
const end = source.indexOf('\n};', start)
if (start < 0 || end < 0) throw Error('THEME_GRAPH not found in make-colors.js')
const GRAPH = new Function(`return ${source.slice(start + 'var THEME_GRAPH = '.length, end + 2)}`)()

function hexToRgb(hex) {
  return [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16))
}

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

function luminance(hex) {
  const c = hexToRgb(hex)
    .map(v => v / 255)
    .map(v => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
}

function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')

function column(project, palettes) {
  const { theme } = palettes.get(project.name)
  const stops = theme.inputs.dark
  const t = name => resolve(name, stops)
  const c = {
    page: t('surface-0'),
    card: t('surface-1'),
    panel: t('surface-2'),
    menu: t('surface-3'),
    text: t('text-primary'),
    secondary: t('text-secondary'),
    muted: t('text-muted'),
    accent: t('text-accent'),
    fill: t('fill-accent'),
    onFill: t('on-accent'),
    danger: t('text-danger'),
    success: t('text-success'),
    warning: t('text-warning'),
    border: t('border'),
    user: t('bg-user-message'),
    pro: stops['role-pro-300'],
  }
  const ratio = (fg, bg) => contrast(fg, bg).toFixed(1)
  const swatch = (label, hex) =>
    `<div class="sw"><span class="chip" style="background:${hex}"></span><span>${label}</span><code>${hex}</code></div>`

  return `
<section class="col" style="background:${c.page};color:${c.text};border-color:${c.border}">
  <header style="background:${c.card};border-color:${c.border}">
    <span class="dot" style="background:${c.fill}"></span>
    <strong>${esc(project.name)}</strong>
    <span style="color:${c.muted}">session</span>
  </header>
  <div class="body">
    <div class="user" style="background:${c.user};border-color:${c.border}">Run the tests and fix what fails.</div>
    <p>Body text: I ran the suite. Two tests failed in the matcher, and I fixed both.</p>
    <p style="color:${c.secondary}">Secondary text: the change touches one file.</p>
    <p style="color:${c.muted}">Muted text: 3 files read, 1 edited, 42s.</p>
    <div class="card" style="background:${c.card};border-color:${c.border}">
      <div><strong>A card</strong></div>
      <div style="color:${c.secondary}">Cards sit on the page like paper on paper.</div>
      <a style="color:${c.accent}">A link in the accent</a>
    </div>
<pre style="background:${c.panel};border-color:${c.border}"><span style="color:${c.accent}">export function</span> <span style="color:${c.danger}">projectFor</span>(root, cwd) {
  <span style="color:${c.accent}">const</span> <span style="color:${c.warning}">names</span> = [<span style="color:${c.success}">'website-main'</span>]
  <span style="color:${c.accent}">return</span> <span style="color:${c.warning}">names</span>.length &gt; <span style="color:${c.pro}">0</span>
}</pre>
    <div class="line" style="color:${c.danger}">&#10007; Error: 2 tests failed</div>
    <div class="line" style="color:${c.success}">&#10003; All 18 tests passed</div>
    <div class="line" style="color:${c.warning}">&#9888; Warning: uncommitted changes</div>
    <div class="menu" style="background:${c.menu};border-color:${c.border}">Menu surface</div>
    <div class="prompt" style="background:${c.card};border-color:${c.border}">
      <span style="color:${c.muted}">Reply to Claude...</span>
      <span class="send" style="background:${c.fill};color:${c.onFill}">Send</span>
    </div>
  </div>
  <footer style="border-color:${c.border};color:${c.muted}">
    ${swatch('page', c.page)}${swatch('card', c.card)}${swatch('panel', c.panel)}${swatch('menu', c.menu)}
    ${swatch('text', c.text)}${swatch('muted', c.muted)}${swatch('accent', c.fill)}
    <div class="ratios">text ${ratio(c.text, c.page)}:1 to ${ratio(c.text, c.menu)}:1 &middot; muted ${ratio(c.muted, c.page)}:1 on page, ${ratio(c.muted, c.panel)}:1 on panel</div>
  </footer>
</section>`
}

const html = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Project colors preview</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin: 0; padding: 16px; background: #121212; color: #ddd;
         font: 14px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
  h1 { font-size: 16px; font-weight: 600; margin: 0 0 4px; }
  h2 { font-size: 14px; font-weight: 600; margin: 18px 0 8px; color: #cfcfcf; }
  h2 code { font-size: 11px; color: #8a8a8a; font-weight: 400; margin-left: 6px; }
  .note { color: #9a9a9a; margin: 0 0 14px; font-size: 13px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
  .col { border: 1px solid; border-radius: 10px; overflow: hidden; display: flex; flex-direction: column; }
  header { display: flex; align-items: center; gap: 8px; padding: 10px 12px; border-bottom: 1px solid; }
  .dot { width: 10px; height: 10px; border-radius: 50%; }
  .body { padding: 12px; display: flex; flex-direction: column; gap: 8px; flex: 1; }
  .body p { margin: 0; }
  .user { align-self: flex-end; border: 1px solid; border-radius: 10px; padding: 6px 10px; max-width: 85%; }
  .card { border: 1px solid; border-radius: 8px; padding: 8px 10px; display: flex; flex-direction: column; gap: 2px; }
  .card a { text-decoration: underline; }
  pre { margin: 0; border: 1px solid; border-radius: 8px; padding: 8px 10px; overflow-x: auto;
        font: 12px/1.5 ui-monospace, "Cascadia Code", Consolas, monospace; }
  .line { font: 12.5px/1.4 ui-monospace, "Cascadia Code", Consolas, monospace; }
  .menu { border: 1px solid; border-radius: 6px; padding: 6px 10px; font-size: 13px; }
  .prompt { margin-top: 4px; border: 1px solid; border-radius: 12px; padding: 8px 8px 8px 12px;
            display: flex; justify-content: space-between; align-items: center; }
  .send { border-radius: 8px; padding: 3px 10px; font-weight: 600; font-size: 13px; }
  footer { border-top: 1px solid; padding: 8px 12px; font-size: 11.5px; display: grid;
           grid-template-columns: 1fr 1fr; gap: 3px 8px; }
  .sw { display: flex; align-items: center; gap: 5px; }
  .chip { width: 12px; height: 12px; border-radius: 3px; outline: 1px solid rgba(255,255,255,.15); }
  .sw code { margin-left: auto; font-size: 10.5px; }
  .ratios { grid-column: 1 / -1; }
</style>
</head>
<body>
<h1>Project colors: one dark look per project</h1>
<p class="note">Built from the palettes the mod sends. A sketch of the app's layout, not its exact paint: the real app may place these colors differently.</p>
${STYLES.map(([style, title]) => {
  const palettes = palettesFor(style)
  return `<h2>${esc(title)} <code>${style}</code></h2>
<div class="grid">
${PROJECTS.map(project => column(project, palettes)).join('\n')}
</div>`
}).join('\n')}
</body>
</html>
`

const out = process.argv[2] ?? join(here, 'palettes.html')
writeFileSync(out, html)
console.log(`wrote ${out}`)
