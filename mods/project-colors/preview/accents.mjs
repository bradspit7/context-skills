// Builds the comparison site for new corner marks, other project accents and a
// widget pane, as pages compare-choices.py serves: a base folder holding the
// current look, and one fragment per option that swaps the page's #stage.
// Run with Node 24 or newer:  node preview/accents.mjs <out dir>
//
// A sketch of the app's layout, not its paint: the window is drawn at the real
// size (1440 x 900 CSS px) with each mark where hooks/register.ts pins it, from
// the same palettes and row style the mod sends. Judge the real look in the app.

import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const hooks = join(here, '..', 'hooks')
const { PROJECTS, PALETTES, rowStyleFor, oklchHex } = await import(pathToFileURL(join(hooks, 'register.ts')).href)
const { MARKS } = await import(pathToFileURL(join(hooks, 'marks.js')).href)

// The same numbers as MARK in hooks/register.ts (not exported there).
const PLACE = { desktop: { size: 72, left: 258, top: 58 }, mobile: { size: 52, right: 18, top: 118 }, opacity: 0.5 }

// ---------------------------------------------------------------------------
// Palette tokens, read the way preview/rows.mjs reads them.
// ---------------------------------------------------------------------------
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

function colorsOf(project) {
  const stops = PALETTES.get(project.name).theme.inputs.dark
  const t = name => (name.startsWith('#') ? name : resolve(name, stops))
  const s = rowStyleFor(project)
  return {
    page: t('surface-0'),
    chat: t('surface-1'),
    panel: t('surface-2'),
    menu: t('surface-3'),
    text: t('text-primary'),
    secondary: t('text-secondary'),
    muted: t('text-muted'),
    accent: t('text-accent'),
    border: t('border'),
    success: t('text-success'),
    warning: t('text-warning'),
    danger: t('text-danger'),
    pro: t('text-pro'),
    userBg: t(s.UserMessage.backgroundColor),
    userBorder: t(s.UserMessage.borderColor),
    tool: t(s.ToolUse.color),
  }
}

const byName = Object.fromEntries(PROJECTS.map(p => [p.name, p]))
const tone = (project, l, c) => oklchHex(l, c, project.hue)
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;')

// ---------------------------------------------------------------------------
// THE NEW MARKS. Each is SVG markup in a 64 x 64 box, pure vector: paths,
// circles and (for a moving one) a <style>; no picture, link or url().
// ---------------------------------------------------------------------------
const n = v => Number(v.toFixed(2))
const polar = (r, deg) => [n(32 + r * Math.cos((deg * Math.PI) / 180)), n(32 + r * Math.sin((deg * Math.PI) / 180))]

function gearPath(teeth, outer, root, hole) {
  const step = 360 / teeth
  let d = ''
  for (let i = 0; i < teeth; i++) {
    const c = i * step - 90
    const pts = [polar(root, c - 13), polar(outer, c - 7.5), polar(outer, c + 7.5), polar(root, c + 13)]
    d += (i === 0 ? `M${pts[0]}` : `A${root} ${root} 0 0 1 ${pts[0]}`) + `L${pts[1]}L${pts[2]}L${pts[3]}`
  }
  const first = polar(root, -90 - 13)
  d += `A${root} ${root} 0 0 1 ${first}Z`
  // The hole, a counter-wound circle: even-odd leaves it open.
  d += `M${32 + hole} 32A${hole} ${hole} 0 1 0 ${32 - hole} 32A${hole} ${hole} 0 1 0 ${32 + hole} 32Z`
  return d.replace(/,/g, ' ')
}

function toolingMarks(p) {
  const hi = tone(p, 0.8, 0.13)
  const mid = tone(p, 0.67, 0.13)
  const lo = tone(p, 0.55, 0.11)
  const chevron = y => `M8 ${y + 14}L32 ${y}L56 ${y + 14}V${y + 23}L32 ${y + 9}L8 ${y + 23}Z`
  const spokes = [0, 1, 2, 3, 4].map(i => -90 + i * 72)

  return {
    chevrons: {
      name: 'Rising chevrons',
      thesis: 'Solid and heavy: three stacked chevrons, brightest on top. Says upgrade at a glance.',
      inner:
        `<g stroke-linejoin="round" stroke-width="2.2">` +
        `<path d="${chevron(38)}" fill="${lo}" stroke="${lo}"/>` +
        `<path d="${chevron(21)}" fill="${mid}" stroke="${mid}"/>` +
        `<path d="${chevron(4)}" fill="${hi}" stroke="${hi}"/>` +
        `</g>`,
    },
    gear: {
      name: 'Gear and arrow',
      thesis: 'An emblem: a solid gear with an arrow rising through its middle. The tools that lift the rest.',
      inner:
        `<path fill="${mid}" fill-rule="evenodd" d="${gearPath(9, 30.5, 24, 15.5)}"/>` +
        `<path fill="${hi}" d="M32 19.5L42.5 30.5H35.5V43H28.5V30.5H21.5Z"/>`,
    },
    hub: {
      name: 'The hub',
      thesis: 'A light line drawing: one bright centre wired to five rings, the repo every project leans on.',
      inner:
        `<circle cx="32" cy="32" r="29.5" fill="none" stroke="${lo}" stroke-width="1.4"/>` +
        spokes
          .map(a => {
            const [x1, y1] = polar(10, a)
            const [x2, y2] = polar(16.2, a)
            const [cx, cy] = polar(21, a)
            return (
              `<path d="M${x1} ${y1}L${x2} ${y2}" stroke="${mid}" stroke-width="2.4" stroke-linecap="round"/>` +
              `<circle cx="${cx}" cy="${cy}" r="4.6" fill="none" stroke="${mid}" stroke-width="2.4"/>`
            )
          })
          .join('') +
        `<circle cx="32" cy="32" r="6.8" fill="${hi}"/>`,
    },
    spark: {
      name: 'Spark (moves)',
      thesis: 'The bold one: a large four-point spark, and a small one beside it that slowly fades and returns every 8 seconds.',
      inner:
        `<style>@keyframes mark-twinkle{0%,100%{opacity:1}50%{opacity:.2}}.mark-twinkle{animation:mark-twinkle 8s ease-in-out infinite}</style>` +
        `<path fill="${hi}" d="M27 9Q30.5 33.5 55 37Q30.5 40.5 27 63Q23.5 40.5 0 37Q23.5 33.5 27 9Z"/>` +
        `<path class="mark-twinkle" fill="${mid}" d="M51 2Q52.2 10.8 61 12Q52.2 13.2 51 22Q49.8 13.2 41 12Q49.8 10.8 51 2Z"/>` +
        `<circle class="mark-twinkle" cx="59" cy="27" r="1.9" fill="${lo}"/>`,
    },
  }
}

// The first project in the table (in the examples, the central tooling repo) is the one whose
// mark the first decision compares candidates for.
const TOOLS = PROJECTS[0]
const TOOL_MARKS = toolingMarks(TOOLS)

/** A project's mark as one inline SVG at a size: the current one unless `inner` is given. */
function markSvg(projectName, size, inner) {
  const mark = inner === undefined ? MARKS[projectName] : { width: 64, height: 64, inner }
  if (mark === undefined) return ''
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${n((size * mark.width) / Math.max(mark.width, mark.height))}" height="${n((size * mark.height) / Math.max(mark.width, mark.height))}" viewBox="0 0 ${mark.width} ${mark.height}">${mark.inner}</svg>`
}

// ---------------------------------------------------------------------------
// THE WINDOW. One project's session at 1440 x 900, drawn plainly.
// ---------------------------------------------------------------------------
// Fake example values for the three example projects, keyed by name; a project with no
// entry here gets a neutral placeholder.
const GIT_EXAMPLES = {
  'Dev tools': { branch: 'main', dirty: 2, ahead: 2, sha: 'a1b2c3d4', when: '13 min ago', subject: 'project-colors 0.4.1: a renamed folder keeps its color', waiting: 16, tier: { red: true, text: 'red: 1 of 168 suites (wrap completeness)', when: 'today 22:49' } },
  Website: { branch: 'main', dirty: 53, ahead: 0, sha: 'e5f6a7b8', when: '1 hr ago', subject: 'Wrap fold: the handoff records the release push', waiting: 12 },
  'Records app': { branch: 'master', dirty: 3, ahead: 35, sha: 'c9d0e1f2', when: '18 min ago', subject: 'Correct the stale install notes', waiting: 41 },
}
const GIT = Object.fromEntries(PROJECTS.map(p => [p.name, GIT_EXAMPLES[p.name] ?? { branch: 'main', dirty: 0, ahead: 0, sha: '0000000', when: 'just now', subject: 'Example commit', waiting: 0 }]))

const SESSION_EXAMPLES = {
  'Dev tools': ['12/5 11:06pm Project accents', '12/5 9:20pm Device sync', '12/5 9:27pm Look trial preview'],
  Website: ['12/5 7:40pm Pricing pages'],
  'Records app': ['12/5 10:10pm Nightly review'],
}
const SESSIONS = Object.fromEntries(PROJECTS.map(p => [p.name, SESSION_EXAMPLES[p.name] ?? ['12/5 9:00pm Example session']]))

/** The code sample, as tokens: [kind, text]. */
const CODE = [
  [['kw', 'export'], ['plain', ' '], ['kw', 'const'], ['plain', ' '], ['var', 'MARK'], ['plain', ' = {']],
  [['plain', '  desktop: { size: '], ['num', '72'], ['plain', ', left: '], ['num', '258'], ['plain', ' },']],
  [['plain', '  label: '], ['str', "'top-left of the chat'"], ['plain', ',']],
  [['plain', '}']],
  [['com', '// placed once, at load']],
  [['kw', 'return'], ['plain', ' '], ['fn', 'sceneFor'], ['plain', '(project, '], ['str', "'desktop'"], ['plain', ')']],
]

// Code themes, by name, as the themes publish them (approximate: the app's own
// highlighter decides the exact tokens).
const CODE_THEMES = {
  now: null,
  'ayu-dark': { label: 'Ayu Dark', bg: '#0b0e14', plain: '#bfbdb6', kw: '#ff8f40', str: '#aad94c', num: '#d2a6ff', fn: '#ffb454', var: '#bfbdb6', com: '#5c6773' },
  'rose-pine': { label: 'Rosé Pine', bg: '#191724', plain: '#e0def4', kw: '#31748f', str: '#f6c177', num: '#ebbcba', fn: '#ebbcba', var: '#e0def4', com: '#6e6a86' },
  'vitesse-dark': { label: 'Vitesse Dark', bg: '#121212', plain: '#dbd7ca', kw: '#4d9375', str: '#c98a7d', num: '#4c9a91', fn: '#80a665', var: '#bd976a', com: '#758575' },
  'tokyo-night': { label: 'Tokyo Night', bg: '#1a1b26', plain: '#a9b1d6', kw: '#bb9af7', str: '#9ece6a', num: '#ff9e64', fn: '#7aa2f7', var: '#c0caf5', com: '#51597d' },
}
const THEME_FOR = Object.fromEntries(PROJECTS.map(p => [p.name, p.code]))

function codeBlock(c, theme) {
  // Now: the app's own Claude Dark, colored from the look's roles (keywords from
  // the accent, strings success, literals pro, names danger, variables warning).
  const col = theme === null
    ? { bg: c.page, plain: c.text, kw: c.accent, str: c.success, num: c.pro, fn: c.danger, var: c.warning, com: c.muted }
    : theme
  const lines = CODE.map(line => line.map(([kind, text]) => `<span style="color:${col[kind]}">${esc(text)}</span>`).join('')).join('\n')
  return `<pre class="code" style="background:${col.bg}">${lines}</pre>`
}

function userBox(c, ornament, text) {
  const extra =
    ornament === 'fold' ? ' fold' : ornament === 'rail' ? ' rail' : ''
  return `<div class="user${extra}" style="--ubg:${c.userBg};--ub:${c.userBorder};--orn:${c.userBorder};--rail:${c.secondary}">${esc(text)}</div>`
}

function toolRows(c, card, git) {
  const row = (verb, rest) => `<div class="tool" style="color:${c.tool}"><span class="glyph">&#9656;</span> ${verb} ${esc(rest)}</div>`
  const commitCard = card
    ? `<div class="toolcard" style="border-color:${c.userBorder};background:${c.page}">` +
      `<span style="color:${c.secondary}">Committed</span> <code style="color:${c.accent}">${git.sha}</code>` +
      ` <span style="color:${c.muted}">to ${git.branch} &middot; ${git.ahead} not pushed &middot; 3 files</span></div>`
    : ''
  return (
    row('Read', 'project-colors/hooks/register.ts') +
    row('Edit', 'project-colors/hooks/marks.js') +
    row('Bash', 'git commit -m "project-colors 0.5.0" -- project-colors/') +
    commitCard
  )
}

function paneBody(project, c, level) {
  const g = GIT[project.name]
  const fact = (label, value, color) =>
    `<div class="fact"><div class="flabel" style="color:${c.muted}">${label}</div><div class="fval" style="color:${color ?? c.text}">${value}</div></div>`
  let html =
    fact('Branch', `${esc(g.branch)} <span style="color:${g.dirty ? c.secondary : c.muted}">&middot; ${g.dirty} uncommitted</span>`) +
    fact('Not pushed', g.ahead === 0 ? 'nothing' : `${g.ahead} commit${g.ahead === 1 ? '' : 's'}`, g.ahead === 0 ? c.muted : c.text) +
    fact('Last commit', `<code style="color:${c.accent}">${g.sha}</code> <span style="color:${c.muted}">${g.when}</span><div class="subj" style="color:${c.secondary}">${esc(g.subject)}</div>`)
  if (level === 'full') {
    html +=
      fact('Waiting on you', `${g.waiting} <span style="color:${c.muted}">in HANDOFF.md</span>`) +
      fact('Last test run', g.tier ? `<span style="color:${c.warning}">${esc(g.tier.text)}</span> <span style="color:${c.muted}">${g.tier.when}</span>` : `<span style="color:${c.muted}">no record for this project</span>`)
  }
  return html
}

/**
 * The whole window for one project.
 * opts: mark (inner SVG, or undefined for the current), breathe, ornament,
 *       codeTheme (null = now), toolCard, pane ('none' | 'git' | 'full').
 */
function windowFor(project, opts = {}) {
  const c = colorsOf(project)
  const g = GIT[project.name]
  const dm = PLACE.desktop
  const sessions = SESSIONS[project.name]
  const pane = opts.pane ?? 'none'
  const tabs = ['Environment', 'Context', 'Outputs', ...(pane === 'none' ? [] : [project.name])]
  const active = pane === 'none' ? 'Environment' : project.name
  const theme = opts.codeTheme === undefined ? null : opts.codeTheme

  return `
<div class="win" style="background:${c.chat};color:${c.text}">
  <div class="scene${opts.breathe ? ' breathe' : ''}" style="left:${dm.left}px;top:${dm.top}px;opacity:${PLACE.opacity}">${markSvg(project.name, dm.size, opts.mark)}</div>
  <aside class="side" style="background:${c.page};border-color:${c.border}">
    <div class="sidehead" style="color:${c.secondary}">+ New session</div>
    ${PROJECTS.map(
      other => `<div class="proj" style="color:${c.text}">${esc(other.name)}</div>` +
        (SESSIONS[other.name] ?? []).slice(0, other.name === project.name ? 3 : 1)
          .map((title, i) => `<div class="sess${other.name === project.name && i === 0 ? ' on' : ''}" style="color:${c.text};${other.name === project.name && i === 0 ? `background:${c.menu}` : ''}">${esc(title)}</div>`).join(''),
    ).join('')}
  </aside>
  <div class="titlebar" style="border-color:${c.border}"><span style="color:${c.text}">${esc(sessions[0])}</span><span class="tb-right" style="color:${c.muted}">${esc(project.name)} &middot; ${esc(g.branch)}</span></div>
  <main class="chat">
    ${userBox(c, opts.ornament, 'Make the corner marks less bland, and show me what else can carry each project’s color.')}
    <div class="reply">
      <p>Here are four new marks for this project and the accent options, side by side.</p>
      ${toolRows(c, opts.toolCard, g)}
      <h2>Where the mark sits</h2>
      <p>The mark is pinned where the code puts it today. Nothing else in the colors <a style="color:${c.accent}">changes</a>.</p>
      ${codeBlock(c, theme)}
    </div>
    ${userBox(c, opts.ornament, 'Good. Build the one I pick.')}
  </main>
  <aside class="panel" style="background:${c.panel};border-color:${c.border}">
    <div class="tabs">${tabs.map(tab => `<span class="tab${tab === active ? ' on' : ''}" style="color:${tab === active ? c.text : c.muted};border-color:${tab === active ? c.accent : 'transparent'}">${esc(tab)}</span>`).join('')}</div>
    <div class="panelbody">${
      pane === 'none'
        ? `<div class="fact"><div class="flabel" style="color:${c.muted}">Folder</div><div class="fval">~/projects/${esc(project.folder)}</div></div>` +
          `<div class="fact"><div class="flabel" style="color:${c.muted}">Model</div><div class="fval">Opus 5.5</div></div>`
        : paneBody(project, c, pane)
    }</div>
  </aside>
  <div class="prompt" style="background:${c.panel};border-color:${c.border};color:${c.muted}">Reply to Claude…</div>
</div>`
}

/** The phone, 392 wide, with the mark top-right below its header. */
function phoneFor(project, opts = {}) {
  const c = colorsOf(project)
  const mm = PLACE.mobile
  return `
<div class="phone" style="background:${c.chat};color:${c.text}">
  <div class="phonehead" style="background:${c.page};border-color:${c.border}">${esc(SESSIONS[project.name][0])}</div>
  <div class="scene${opts.breathe ? ' breathe' : ''}" style="right:${mm.right}px;top:${mm.top}px;opacity:${PLACE.opacity}">${markSvg(project.name, mm.size, opts.mark)}</div>
  <div class="phonechat">
    ${userBox(c, opts.ornament, 'Show me the marks.')}
    <p>Each project has its own, in its own color.</p>
  </div>
</div>`
}

/** Every project's mark at window size on its own chat color, one swapped. */
function markRow(swap) {
  return `<div class="markrow">${PROJECTS.map(p => {
    const c = colorsOf(p)
    const inner = swap && swap[p.name]
    return `<div class="markcell" style="background:${c.chat}"><div style="opacity:${PLACE.opacity}">${markSvg(p.name, PLACE.desktop.size, inner)}</div><span style="color:${c.muted}">${esc(p.name)}</span></div>`
  }).join('')}</div>`
}

function closeUp(projectName, inner) {
  const c = colorsOf(byName[projectName])
  return `<div class="closeup" style="background:${c.chat}">
    <div><div style="opacity:${PLACE.opacity}">${markSvg(projectName, 216, inner)}</div><span style="color:${c.muted}">3&times; size, as faint as in the app</span></div>
    <div><div>${markSvg(projectName, 216, inner)}</div><span style="color:${c.muted}">3&times; size, full strength</span></div>
  </div>`
}

const label = (letter, name) => `<!-- dv-label --><div class="dvlabel">${esc(letter)} &middot; ${esc(name)}</div><!-- /dv-label -->`

function stage(inner) {
  return `<div id="stage">${inner}</div>`
}

// ---------------------------------------------------------------------------
// The pages: one per decision, the current look, and a fragment per option.
// ---------------------------------------------------------------------------

function toolsMarkStage(letter, key) {
  const m = key === undefined ? undefined : TOOL_MARKS[key]
  const inner = m?.inner
  return stage(
    label(letter, m?.name ?? 'Keep as is') +
      windowFor(TOOLS, { mark: inner }) +
      `<div class="below"><h3>Close up</h3>${closeUp(TOOLS.name, inner)}` +
      `<h3>Beside the others, at window size</h3>${markRow(inner ? { [TOOLS.name]: inner } : undefined)}` +
      `<h3>On the phone (top-right, below the header)</h3><div class="phones">${phoneFor(TOOLS, { mark: inner })}</div></div>`,
  )
}

function strip(render) {
  return `<div class="strip">${PROJECTS.map(p => `<div class="stripcell"><div class="striphead" style="color:${colorsOf(p).muted}">${esc(p.name)}</div>${render(p)}</div>`).join('')}</div>`
}

function messageStage(letter, name, ornament) {
  return stage(
    label(letter, name) +
      windowFor(TOOLS, { ornament }) +
      `<div class="below"><h3>Your messages in every project</h3>${strip(p => `<div class="stripchat" style="background:${colorsOf(p).chat}">${userBox(colorsOf(p), ornament, 'Ship it, then show me the pane.')}</div>`)}</div>`,
  )
}

function motionStage(letter, name, breathe) {
  return stage(
    label(letter, name) +
      windowFor(TOOLS, { breathe }) +
      `<div class="below"><h3>Every project’s mark${breathe ? ', breathing (a 14-second cycle, out of step with each other)' : ''}</h3>` +
      `<div class="markrow">${PROJECTS.map((p, i) => `<div class="markcell" style="background:${colorsOf(p).chat}"><div class="scene-inline${breathe ? ' breathe' : ''}" style="opacity:${PLACE.opacity};animation-delay:-${i * 2.8}s">${markSvg(p.name, PLACE.desktop.size)}</div><span style="color:${colorsOf(p).muted}">${esc(p.name)}</span></div>`).join('')}</div></div>`,
  )
}

function codeStage(letter, name, perProject) {
  const theme = p => (perProject ? CODE_THEMES[THEME_FOR[p.name]] : null)
  return stage(
    label(letter, name) +
      windowFor(TOOLS, { codeTheme: theme(TOOLS) }) +
      `<div class="below"><h3>A code block in every project${perProject ? ' (approximate theme colors)' : ''}</h3>` +
      strip(p => `${perProject ? `<div class="themename" style="color:${colorsOf(p).secondary}">${esc(CODE_THEMES[THEME_FOR[p.name]].label)}</div>` : `<div class="themename" style="color:${colorsOf(p).secondary}">Claude Dark, from the project’s colors</div>`}<div class="stripchat" style="background:${colorsOf(p).chat}">${codeBlock(colorsOf(p), theme(p))}</div>`) +
      `</div>`,
  )
}

function toolStage(letter, name, card) {
  return stage(
    label(letter, name) +
      windowFor(TOOLS, { toolCard: card }) +
      `<div class="below"><h3>Tool rows in every project</h3>${strip(p => `<div class="stripchat" style="background:${colorsOf(p).chat}">${toolRows(colorsOf(p), card, GIT[p.name])}</div>`)}</div>`,
  )
}

function paneStage(letter, name, pane) {
  return stage(
    label(letter, name) +
      windowFor(TOOLS, { pane }) +
      `<div class="below"><h3>${pane === 'none' ? 'No pane: the side panel as it is' : 'The pane in every project, with example values'}</h3>` +
      (pane === 'none'
        ? ''
        : strip(p => `<div class="panecard" style="background:${colorsOf(p).panel};border-color:${colorsOf(p).border}">${paneBody(p, colorsOf(p), pane)}</div>`)) +
      `</div>`,
  )
}

const CSS = `
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  html, body { margin: 0; background: #000; }
  body { font: 14px/1.5 system-ui, 'Segoe UI', sans-serif; color: #f5f5f5; width: 1440px; }
  .dvlabel { position: absolute; z-index: 20; right: 12px; bottom: 12px; font: 600 12px system-ui; background: #1d1d1d; color: #ddd; border: 1px solid #444; border-radius: 6px; padding: 3px 9px; }
  #stage { position: relative; }
  .win { position: relative; width: 1440px; height: 900px; overflow: hidden; }
  .scene { position: absolute; z-index: 0; pointer-events: none; }
  .scene svg, .scene-inline svg { display: block; }
  .breathe { animation: breathe 14s ease-in-out infinite; }
  @keyframes breathe { 0%, 100% { opacity: .5; } 50% { opacity: .22; } }
  @media (prefers-reduced-motion: reduce) { .breathe, .mark-twinkle { animation: none !important; } }
  .side { position: absolute; z-index: 2; left: 0; top: 0; bottom: 0; width: 225px; border-right: 1px solid; padding: 46px 10px 10px; font-size: 13px; }
  .sidehead { padding: 6px 8px 12px; }
  .proj { font-weight: 600; padding: 8px 8px 3px; font-size: 12.5px; }
  .sess { padding: 5px 8px 5px 14px; border-radius: 7px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-size: 12.5px; }
  .titlebar { position: absolute; z-index: 2; left: 225px; right: 0; top: 0; height: 44px; border-bottom: 1px solid; display: flex; align-items: center; justify-content: space-between; padding: 0 16px; font-size: 13px; }
  .chat { position: absolute; z-index: 1; left: 332px; width: 680px; top: 70px; bottom: 120px; overflow: hidden; display: flex; flex-direction: column; gap: 12px; line-height: 24px; }
  .user { position: relative; align-self: flex-end; max-width: 86%; padding: 9px 14px; background: var(--ubg); border: 1px solid var(--ub); border-radius: 12px; }
  .user.fold { border-top-right-radius: 0; clip-path: polygon(0 0, calc(100% - 15px) 0, 100% 15px, 100% 100%, 0 100%); }
  .user.fold::after { content: ''; position: absolute; top: -1px; right: -1px; width: 16px; height: 16px; background: linear-gradient(to bottom left, transparent 50%, var(--orn) 50%); border-bottom-left-radius: 3px; }
  .user.rail { padding-left: 22px; }
  .user.rail::before { content: ''; position: absolute; left: 8px; top: 9px; bottom: 9px; width: 3px; border-radius: 2px; background: var(--rail); }
  .reply p { margin: 0 0 10px; }
  .reply a { text-decoration: underline; }
  .reply h2 { font-size: 17px; font-weight: 600; margin: 14px 0 6px; }
  .tool { font: 13px/1.7 'Cascadia Code', Consolas, monospace; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .glyph { opacity: .8; margin-right: 4px; }
  .toolcard { margin: 4px 0 8px 18px; border: 1px solid; border-radius: 8px; padding: 6px 10px; font-size: 12.5px; }
  .toolcard code, .fval code { font: 12px 'Cascadia Code', Consolas, monospace; }
  .code { margin: 8px 0; padding: 12px 14px; border-radius: 8px; font: 13px/1.6 'Cascadia Code', Consolas, monospace; white-space: pre; overflow: hidden; }
  .panel { position: absolute; z-index: 2; right: 0; top: 44px; bottom: 0; width: 320px; border-left: 1px solid; }
  .tabs { display: flex; gap: 2px; padding: 8px 10px 0; border-bottom: 1px solid rgba(255,255,255,.08); font-size: 12.5px; flex-wrap: nowrap; overflow: hidden; }
  .tab { padding: 6px 8px; border-bottom: 2px solid; white-space: nowrap; }
  .panelbody { padding: 12px 14px; display: flex; flex-direction: column; gap: 12px; }
  .fact .flabel { font-size: 11.5px; letter-spacing: .02em; }
  .fact .fval { font-size: 13.5px; }
  .subj { font-size: 12.5px; margin-top: 2px; }
  .prompt { position: absolute; z-index: 2; left: 332px; width: 680px; bottom: 24px; height: 84px; border: 1px solid; border-radius: 14px; padding: 12px 16px; font-size: 14px; }
  .below { padding: 18px 24px 40px; background: #000; }
  .below h3 { font-size: 13px; font-weight: 600; color: #bbb; margin: 18px 0 8px; }
  .closeup { display: flex; gap: 0; border-radius: 10px; overflow: hidden; width: fit-content; }
  .closeup > div { padding: 22px 34px; display: flex; flex-direction: column; align-items: center; gap: 10px; font-size: 12px; }
  .markrow { display: flex; gap: 10px; }
  .markcell { width: 150px; height: 130px; border-radius: 10px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px; font-size: 12px; }
  .phones { display: flex; gap: 16px; }
  .phone { position: relative; width: 392px; height: 420px; border-radius: 22px; overflow: hidden; border: 1px solid #333; }
  .phonehead { position: absolute; left: 0; right: 0; top: 0; height: 100px; border-bottom: 1px solid; padding: 58px 16px 0; font-size: 13px; z-index: 2; }
  .phonechat { position: absolute; z-index: 1; left: 14px; right: 14px; top: 190px; display: flex; flex-direction: column; gap: 10px; }
  .strip { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; }
  .striphead { font-size: 12px; margin-bottom: 6px; }
  .stripchat { border-radius: 10px; padding: 14px; display: flex; flex-direction: column; line-height: 22px; }
  .stripchat .user { max-width: 100%; }
  .stripchat .code { font-size: 11px; }
  .themename { font-size: 12px; margin-bottom: 4px; }
  .panecard { border: 1px solid; border-radius: 10px; padding: 12px; display: flex; flex-direction: column; gap: 10px; }
`

function page(title, stageHtml) {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>${esc(title)}</title>
<style>${CSS}</style>
</head>
<body>
${stageHtml}
</body>
</html>
`
}

// ---------------------------------------------------------------------------
// Write the base folder, the fragments and the manifest.
// ---------------------------------------------------------------------------
const out = process.argv[2]
if (!out) throw Error('usage: node preview/accents.mjs <out dir>')
const baseDir = join(out, 'base')
const fragDir = join(out, 'fragments')
mkdirSync(baseDir, { recursive: true })
mkdirSync(fragDir, { recursive: true })

const DESKTOP = [{ name: 'Window', w: 1440, h: 900 }]
const decisions = []

function decision(id, title, why, pageTitle, keepStage, options) {
  writeFileSync(join(baseDir, `${id}.html`), page(pageTitle, keepStage))
  const choices = [{ c: '1', kind: 'keep', name: 'Keep as is', text: options.keepText ?? 'No change.' }]
  options.list.forEach((option, i) => {
    const file = join(fragDir, `${id}-${i + 2}.html`)
    writeFileSync(file, option.stage)
    choices.push({
      c: String(i + 2),
      kind: 'fragment',
      name: option.name,
      text: option.text,
      fragment_file: file,
      replace_id: 'stage',
      ...(option.recommended ? { recommended: true } : {}),
    })
  })
  decisions.push({ id, title, why, pages: [{ name: pageTitle, path: `/${id}` }], widths: DESKTOP, choices })
}

const toolKeys = ['chevrons', 'gear', 'hub', 'spark']
decision(
  'tools-mark',
  `${TOOLS.name}: the corner mark`,
  'The current mark beside four candidates, each a different idea. Scroll inside the window for a close-up, the row of every project’s mark, and the phone.',
  `${TOOLS.name} mark`,
  toolsMarkStage('A', undefined),
  {
    keepText: 'The current mark, as now.',
    list: toolKeys.map((key, i) => ({ name: TOOL_MARKS[key].name, text: TOOL_MARKS[key].thesis, stage: toolsMarkStage('BCDE'[i], key), recommended: key === 'chevrons' })),
  },
)

decision(
  'message',
  'Your messages: a small ornament in the box',
  'Your messages already sit in a faint box with a thin border in the project’s color. The app can draw a shape into that box that fits any message length. Two small ones.',
  'Message ornament',
  messageStage('A', 'Keep as is', undefined),
  {
    keepText: 'The faint box with a thin border, as now.',
    list: [
      { name: 'Folded corner', text: 'The top-right corner folds down, the fold in the border’s color. Small, and in every project.', stage: messageStage('B', 'Folded corner', 'fold'), recommended: true },
      { name: 'Side rail', text: 'A short bar in the project’s color down the left edge inside the box, like a quote.', stage: messageStage('C', 'Side rail', 'rail') },
    ],
  },
)

decision(
  'motion',
  'A slow, quiet motion on the mark',
  'The background can move, slowly. The mark fades a little and back over 14 seconds; nothing else moves. If your system asks for reduced motion, the app shows it still.',
  'Mark motion',
  motionStage('A', 'Keep as is', false),
  {
    keepText: 'The mark stays still.',
    list: [{ name: 'Breathing mark', text: 'The mark fades to about half its strength and back, once every 14 seconds.', stage: motionStage('B', 'Breathing mark', true) }],
  },
)

decision(
  'code',
  'Code blocks: a code theme per project',
  'Code blocks today use the app’s Claude Dark highlighting, which takes its keyword color from the project’s own color. A mod can name another theme per project instead. Those themes bring their own background, which is not your plain near-black, and their own colors, which no longer follow the project.',
  'Code theme',
  codeStage('A', 'Keep as is', false),
  {
    keepText: 'Claude Dark, colored from each project’s palette, as now.',
    list: [{ name: 'A theme per project', text: PROJECTS.map(p => `${CODE_THEMES[p.code]?.label ?? p.code} for ${p.name}`).join(', ') + '.', stage: codeStage('B', 'A theme per project', true) }],
  },
)

decision(
  'toolcard',
  'A card under tool rows',
  'A mod can draw something under a tool row. As an accent, the one place it earns its room is a commit: a small card in the project’s color saying what was committed and how many commits are not pushed.',
  'Tool card',
  toolStage('A', 'Keep as is', false),
  {
    keepText: 'Tool rows only, as now.',
    list: [{ name: 'Commit card', text: 'Under each git commit row: the short sha, the branch and how many commits are not pushed, in a card with the project’s border color.', stage: toolStage('B', 'Commit card', true) }],
  },
)

decision(
  'pane',
  'The project pane',
  'A pane of facts about the project, as one more tab in the panel on the right of the chat. It opens by itself in every session of a listed project and refreshes after each reply and every minute; the facts come from git and the project’s own HANDOFF.md, and nothing it shows reaches Claude. Pick a set; say in the comment box if a project should differ.',
  'Project pane',
  paneStage('A', 'Keep as is', 'none'),
  {
    keepText: 'No pane.',
    list: [
      { name: 'Git facts', text: 'Branch and uncommitted files, commits not pushed, the last commit.', stage: paneStage('B', 'Git facts', 'git'), recommended: true },
      { name: 'Git facts, what waits on you, tests', text: 'Adds how many items HANDOFF.md lists as waiting on you, and the last test run where a project records one (only the first project does, in the example data).', stage: paneStage('C', 'Git facts, what waits on you, tests', 'full') },
    ],
  },
)

const manifest = {
  title: 'Project accents: new marks, ornaments and a pane',
  lede: 'One decision per tab. Each window is the real size, with the mark where the code pins it today; scroll inside it for close-ups and every project. A sketch of shapes, not the app’s paint.',
  id: 'project-accents',
  base: { snapshot_dir: baseDir },
  port: 8803,
  decisions,
}
writeFileSync(join(out, 'compare.json'), JSON.stringify(manifest, null, 2))
console.log(`wrote ${decisions.length} decisions to ${out}`)
