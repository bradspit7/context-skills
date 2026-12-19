import type { On, ThemeSetArgs } from 'claude-code'
import { type Engine, expect, test } from 'claude-code/testing'

import { checkColors } from '../hooks/make-colors.js'

const ROOT = 'C:\\projects'
// The sensitive-data example's folder as it is on disk (renamed twice: see PROJECTS in register.ts).
const RECORDS_DIR = 'Records-App'
const NAMES: readonly string[] = ['Dev tools', 'Website', 'Records app']

// `repo` is what `$.session.repo()` answers for the session's folder: a
// worktree answers with its main checkout's root. `undefined` makes that call
// fail outright; `null` is a folder in no repository.
type Case = { why: string; cwd: string; repo: string | null | undefined; project: string | null }

const CASES: Case[] = [
  // Each project's own folder.
  { why: 'own folder', cwd: `${ROOT}\\Dev tools`, repo: `${ROOT}\\Dev tools`, project: 'Dev tools' },
  { why: 'own folder', cwd: `${ROOT}\\website-main`, repo: `${ROOT}\\website-main`, project: 'Website' },
  { why: 'own folder', cwd: `${ROOT}\\${RECORDS_DIR}`, repo: `${ROOT}\\${RECORDS_DIR}`, project: 'Records app' },
  // A subfolder, and forward slashes as git writes them.
  { why: 'subfolder', cwd: `${ROOT}\\website-main\\site\\pages`, repo: 'C:/projects/website-main', project: 'Website' },

  // Worktrees, through the repository's main root.
  { why: 'sibling worktree via repo', cwd: `${ROOT}\\website-nav6-release-1114`, repo: 'C:/projects/website-main', project: 'Website' },
  { why: 'sibling worktree via repo', cwd: `${ROOT}\\RecordsTool-wt-row183`, repo: `C:/projects/${RECORDS_DIR}`, project: 'Records app' },
  { why: 'sibling worktree via repo', cwd: `${ROOT}\\dt-trial`, repo: 'C:/projects/Dev tools', project: 'Dev tools' },
  { why: 'nested worktree via repo', cwd: `${ROOT}\\website-main\\.claude\\worktrees\\avif-56-cc9112`, repo: 'C:/projects/website-main', project: 'Website' },
  { why: 'nested worktree via repo', cwd: `${ROOT}\\${RECORDS_DIR}\\.claude\\worktrees\\cool-albattani-7d9fda`, repo: `C:/projects/${RECORDS_DIR}`, project: 'Records app' },
  // Only the repository can tell: a worktree whose folder follows no naming rule.
  { why: 'oddly named worktree via repo', cwd: `${ROOT}\\hotfix-checkout`, repo: 'C:/projects/website-main', project: 'Website' },
  { why: 'worktree outside the projects folder via repo', cwd: 'D:\\scratch\\records-copy', repo: `C:/projects/${RECORDS_DIR}`, project: 'Records app' },

  // The same shapes when git gives no answer: the folder name decides.
  { why: 'sibling worktree by name', cwd: `${ROOT}\\website-1114-pricing-pages`, repo: null, project: 'Website' },
  { why: 'sibling worktree by name', cwd: `${ROOT}\\RecordsTool-wt-row183`, repo: undefined, project: 'Records app' },
  { why: 'sibling worktree by name', cwd: `${ROOT}\\dt-trial`, repo: null, project: 'Dev tools' },
  { why: 'nested worktree by name', cwd: `${ROOT}\\website-main\\.claude\\worktrees\\row-109-referrer-722f78`, repo: undefined, project: 'Website' },
  { why: 'nested worktree by name', cwd: `${ROOT}\\Dev tools\\.claude\\worktrees\\hopeful-wing-997361`, repo: null, project: 'Dev tools' },

  // The example's folder before its renames, should a copy still carry the name.
  { why: 'old folder name', cwd: `${ROOT}\\RecordsTool v2`, repo: null, project: 'Records app' },
  { why: 'old folder name', cwd: `${ROOT}\\Records App`, repo: `${ROOT}\\Records App`, project: 'Records app' },
  // A rename that only changes what separates the words keeps the project's color
  // (measured once: a folder renamed from spaces to hyphens lost its sessions' colors, 2026-12-08).
  { why: 'words separated differently', cwd: `${ROOT}\\records_app`, repo: null, project: 'Records app' },
  { why: 'words separated differently', cwd: `${ROOT}\\Dev-tools`, repo: `${ROOT}\\Dev-tools`, project: 'Dev tools' },
  { why: 'words separated differently', cwd: `${ROOT}\\Website Main`, repo: null, project: 'Website' },

  // Folders of no listed project keep the app's own look.
  { why: 'unlisted project', cwd: `${ROOT}\\Sync tool`, repo: null, project: null },
  // Separators still count where a prefix ends in one: 'dt-' is not any folder starting 'dt'.
  { why: 'unlisted project', cwd: `${ROOT}\\dtrace`, repo: null, project: null },
  { why: 'unlisted repository', cwd: `${ROOT}\\Client site`, repo: `${ROOT}\\Client site`, project: null },
  { why: 'unlisted repository', cwd: `${ROOT}\\context-skills`, repo: 'C:/projects/context-skills', project: null },
  { why: 'the projects folder itself', cwd: ROOT, repo: null, project: null },
  { why: 'outside the projects folder', cwd: 'C:\\Users\\someone', repo: null, project: null },
  { why: 'outside the projects folder', cwd: 'C:\\Users\\someone\\Downloads', repo: undefined, project: null },
]

/**
 * Stands in for the engine: answers session.start, session.repo and theme.set, and records each set it takes.
 * With `takesBackdrop` false it is a build that refuses any set holding a background, as a build refuses a
 * shape it does not know: by throwing.
 */
function engine(on: On, repo: string | null | undefined, takesBackdrop = true, takesStyle = true): ThemeSetArgs[] {
  const sets: ThemeSetArgs[] = []

  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('session.repo', () => {
    if (repo === undefined) {
      throw Error('git is not available')
    }

    return { value: repo === null ? null : { root: repo, remote: null, internal: false, name: null } }
  })
  on('theme.set', (_, e) => {
    if (!takesBackdrop && e.backdrop !== undefined) {
      throw Error('this build draws no background')
    }
    if (!takesStyle && e.style !== undefined) {
      throw Error('this build takes no style')
    }
    sets.push(e)

    return { value: { isDrawn: true, requestId: 'theme' } }
  })

  return sets
}

// A build names a background `scene` (2.1.325 on) or `id` (2.1.321), and its own check refuses the other
// before any hook here hears the set. So these tests take whichever key the build running them takes.
const BACKDROP_KEYS = ['scene', 'id'] as const

/** A set's background as plain keys and values. */
function backdropOf(set: ThemeSetArgs | undefined): Record<string, unknown> {
  return (set?.backdrop ?? {}) as Record<string, unknown>
}

for (const c of CASES) {
  test(`${c.why}: ${c.cwd} -> ${c.project ?? 'no theme'}`, async ($, on) => {
    const sets = engine(on, c.repo)

    await $.session.start({ cwd: c.cwd, surface: 'desktop', isInteractive: true })

    if (c.project === null) {
      expect(sets).toHaveLength(0)
    } else {
      expect(sets).toHaveLength(1)
      expect(Object.keys(sets[0] ?? {}).sort()).toEqual(['backdrop', 'colors', 'style'])
      expect(sets[0]?.colors?.label).toBe(`${c.project} (dark)`)

      // The background is named once, under one of the two keys, with the panels left solid, and nothing else.
      const sent = backdropOf(sets[0])
      const named = BACKDROP_KEYS.filter(key => key in sent)

      expect(named).toHaveLength(1)
      expect(sent[named[0] ?? 'scene']).toBe(SCENE[c.project])
      expect(sent.glass).toBe(false)
      // (2.1.321 hands the set on with a `colorScheme` key the mod never sent, holding nothing.)
      expect(Object.keys(sent).filter(key => sent[key] !== undefined).sort()).toEqual(['glass', named[0] ?? 'scene'].sort())
    }
  })
}

// No theme at all showed on a build that refused the one shape the mod knew (2.1.321, 2026-11-16): the
// refusal was caught and nothing else was tried. A refused shape is followed by the next, down to the colors alone.
test('a build that refuses every background still gets the project colors, in one set', async ($, on) => {
  const own = CASES.find(c => c.project === 'Dev tools' && c.why === 'own folder')
  const sets = engine(on, own?.repo, false)

  await $.session.start({ cwd: own?.cwd ?? '', surface: 'desktop', isInteractive: true })

  expect(sets).toHaveLength(1)
  expect(Object.keys(sets[0] ?? {}).sort()).toEqual(['colors', 'style'])
  expect(sets[0]?.colors?.label).toBe('Dev tools (dark)')
})

// Each project's code blocks are drawn in a highlighting theme of its own
// (the user, 2026-12-06), named as the desktop app's code theme picker names it.
const CODE_THEME: Record<string, string> = {
  'Dev tools': 'ayu-dark',
  Website: 'rose-pine',
  'Records app': 'tokyo-night',
}

for (const name of NAMES) {
  test(`${name}'s session sends its own code theme for dark mode, and no other`, async ($, on) => {
    const own = CASES.find(c => c.project === name && c.why === 'own folder')
    const sets = engine(on, own?.repo)

    await $.session.start({ cwd: own?.cwd ?? '', surface: 'desktop', isInteractive: true })

    expect(sets).toHaveLength(1)
    expect(sets[0]?.colors?.label).toBe(`${name} (dark)`)
    expect(sets[0]?.colors?.codeTheme).toEqual({ dark: CODE_THEME[name] ?? 'missing' })
  })
}

test('each project has its own-folder case and a worktree case', () => {
  for (const name of NAMES) {
    expect(CASES.some(c => c.project === name && c.why === 'own folder')).toBe(true)
    expect(CASES.some(c => c.project === name && c.why.includes('worktree'))).toBe(true)
  }
})

// ---- The corner mark behind the chat -------------------------------------------

const SCENE: Record<string, string> = {
  'Dev tools': 'dev-tools',
  Website: 'website',
  'Records app': 'records-app',
}

// What each mark draws, by a piece of its markup: the hub's outer ring (picked by
// the user, 2026-12-06), the lowest of the rising chevrons, and the shield's outline.
// A traced logo would show as '<path fill="#xxxxxx" fill-rule="evenodd" d="M'.
const MARK_PIECE: Record<string, string> = {
  'Dev tools': '<circle cx="32" cy="32" r="29.5" fill="none" stroke="#a45c31"',
  Website: 'M8 52L32 38L56 52V61L32 47L8 61Z',
  'Records app': 'M32 5L55 13V30Q55 49 32 59Q9 49 9 30V13Z',
}

// The app's background drawing "runs no script and loads nothing", and it counts
// a picture written into the drawing as something to load: a mark made of one
// never shows, though a browser draws it (the two logos, 2026-11-15). So no
// background may hold a picture, a link, an outside address or a script.
const LOADS: readonly string[] = ['<image', 'href', 'data:', 'url(', '<use', '<script', '<foreignObject', '@import']

function backdrop(
  surface: 'terminal' | 'desktop' | 'vscode' | 'mobile',
  scene: string,
  plugin = 'project-colors',
  key: (typeof BACKDROP_KEYS)[number] = 'scene',
) {
  return {
    plugin: 'project-colors',
    surface,
    component: 'Backdrop' as const,
    requestId: 'backdrop',
    // The engine hands the name back under the key its build takes.
    props: { [key]: scene, plugin, glass: false as const } as unknown as { scene: string; plugin: string; glass: false },
  }
}

for (const name of NAMES) {
  test(`${name}'s background draws its mark: desktop top-left of the chat, phone top-right, nothing else`, async ($, on) => {
    on('ui.render', ($, e) => {
      const { Text } = $.ui.resolve(e)

      return h(Text, {}, 'engine') as never
    })

    // Desktop: right of the session list, clear of the right-hand panel. Phone: pinned to the right edge.
    const PLACE = { desktop: 'translate(258 58)', mobile: 'x="100%" y="118"' }

    for (const surface of ['desktop', 'mobile'] as const) {
      // Under either key a build hands the name back by.
      for (const key of BACKDROP_KEYS) {
        const ui = await $.ui.mount(backdrop(surface, SCENE[name] ?? '', 'project-colors', key))
        const svg = await ui.find({ type: 'Svg' })
        const source = String(svg?.props.source ?? '')

        expect(source).toContain(MARK_PIECE[name] ?? 'missing')
        expect(source).toContain(PLACE[surface])
        expect(source).not.toContain('<rect')
        // The premise of the check below: this is the drawing, with shapes in it.
        expect(source).toContain('<path')
        expect(LOADS.filter(piece => source.includes(piece))).toEqual([])
        expect(svg?.props.isInteractive).toBe(true)
        expect(source.length).toBeLessThan(131072)
        await ui.unmount()
      }
    }
  })
}

test("another plugin's background and the terminal are left to the engine", async ($, on) => {
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)

    return h(Text, {}, 'engine') as never
  })

  for (const mount of [backdrop('desktop', 'records-app', 'someone-else'), backdrop('desktop', 'no-such-scene'), backdrop('terminal', 'records-app')]) {
    const ui = await $.ui.mount(mount)

    expect(await ui.find({ type: 'Svg' })).toBeUndefined()
    expect((await ui.find({ type: 'Text', text: /engine/ }))?.text).toBe('engine')
    await ui.unmount()
  }
})

// ---- The palettes the hook sends ----------------------------------------------

type Palettes = Map<string, Record<string, string>>

/** Each project's colors exactly as the hook sends them, and the dark stops in them. */
async function sentPalettes($: Engine, on: On) {
  const sets = engine(on, null)
  const stops: Palettes = new Map()

  for (const name of NAMES) {
    const c = CASES.find(k => k.project === name && k.why === 'own folder')

    if (c === undefined) {
      throw Error(`no own-folder case for ${name}`)
    }
    await $.session.start({ cwd: c.cwd, surface: 'desktop', isInteractive: true })
    const colors = sets[sets.length - 1]?.colors

    if (colors === undefined) {
      throw Error(`no colors sent for ${name}`)
    }
    const inputs = colors.inputs as Record<string, Record<string, string> | undefined>
    const dark = inputs.dark

    if (dark === undefined) {
      throw Error(`${name} sent no dark half`)
    }
    stops.set(name, dark)
  }

  return { sets, stops }
}

function stop(stops: Palettes, name: string, key: string): string {
  const value = stops.get(name)?.[key]

  if (value === undefined) {
    throw Error(`${name} has no ${key}`)
  }

  return value
}

function channels(hex: string): [number, number, number] {
  const at = (i: number) => parseInt(hex.slice(i, i + 2), 16) / 255

  return [at(1), at(3), at(5)]
}

function linear(v: number): number {
  return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
}

function luminance(hex: string): number {
  const [r, g, b] = channels(hex).map(linear) as [number, number, number]

  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

function contrast(a: string, b: string): number {
  const x = luminance(a)
  const y = luminance(b)

  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05)
}

/** The OKLCH hue of a colour, in degrees. */
function hueOf(hex: string): number {
  const [r, g, b] = channels(hex).map(linear) as [number, number, number]
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
  const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s
  const bb = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s

  return ((Math.atan2(bb, a) * 180) / Math.PI + 360) % 360
}

// The design system's dark-mode stops for the tokens checked (make-colors.js THEME_GRAPH).
const SURFACES = ['gray-900', 'gray-850', 'gray-830', 'gray-800'] as const
const TEXT_PRIMARY = 'gray-50'
const TEXT_MUTED = 'gray-400'

test("Desktop paints every palette: no line starts Desktop won't paint", async ($, on) => {
  const { sets } = await sentPalettes($, on)

  expect(sets).toHaveLength(NAMES.length)

  for (const set of sets) {
    const stoppers = checkColors(set.colors).filter(line => line.startsWith("Desktop won't paint this theme"))

    expect(stoppers).toEqual([])
  }
})

test('every palette is dark only', async ($, on) => {
  const { sets } = await sentPalettes($, on)

  for (const set of sets) {
    expect(Object.keys(set.colors?.inputs ?? {})).toEqual(['dark'])
  }
})

test('primary text is 7:1 or better on every surface, muted text 4.5:1 on page and panel', async ($, on) => {
  const { stops } = await sentPalettes($, on)

  for (const name of NAMES) {
    for (const surface of SURFACES) {
      expect(contrast(stop(stops, name, TEXT_PRIMARY), stop(stops, name, surface))).toBeGreaterThanOrEqual(7)
    }
    expect(contrast(stop(stops, name, TEXT_MUTED), stop(stops, name, 'gray-900'))).toBeGreaterThanOrEqual(4.5)
    expect(contrast(stop(stops, name, TEXT_MUTED), stop(stops, name, 'gray-830'))).toBeGreaterThanOrEqual(4.5)
  }
})

const isNeutral = (hex: string) => hex.slice(1, 3) === hex.slice(3, 5) && hex.slice(3, 5) === hex.slice(5, 7)

test('body text is plain white in every project; the dimmer text carries each project its own color', async ($, on) => {
  const { stops } = await sentPalettes($, on)
  const body = NAMES.map(name => stop(stops, name, TEXT_PRIMARY))
  const secondary = NAMES.map(name => stop(stops, name, 'gray-200'))

  expect(new Set(body).size).toBe(1)
  expect(isNeutral(body[0] ?? '')).toBe(true)
  expect(luminance(body[0] ?? '#000000')).toBeGreaterThan(0.85)

  expect(new Set(secondary).size).toBe(NAMES.length)

  for (const hex of secondary) {
    expect(isNeutral(hex)).toBe(false)
  }
})

test('backgrounds are the same plain near-black in every project, never pure black, stepping up gently', async ($, on) => {
  const { stops } = await sentPalettes($, on)
  const first = SURFACES.map(surface => stop(stops, NAMES[0] ?? '', surface))

  for (const name of NAMES) {
    const own = SURFACES.map(surface => stop(stops, name, surface))
    const lums = own.map(luminance)

    expect(own).toEqual(first)

    for (const hex of own) {
      expect(isNeutral(hex)).toBe(true)
      expect(hex === '#000000').toBe(false)
    }
    expect(lums[3] ?? 1).toBeLessThan(0.04)

    for (let i = 1; i < lums.length; i++) {
      expect(lums[i] ?? 0).toBeGreaterThan(lums[i - 1] ?? 1)
    }
  }
})

test('errors, success and warnings keep the same colors in every palette (text drawn on their buttons follows the page)', async ($, on) => {
  const { stops } = await sentPalettes($, on)
  const roles = (name: string) =>
    Object.fromEntries(
      Object.entries(stops.get(name) ?? {}).filter(([key]) => /^role-(danger|success|warning)-/.test(key) && !key.endsWith('-on')),
    )
  const first = roles(NAMES[0] ?? '')

  expect(Object.keys(first).length).toBeGreaterThan(10)

  for (const name of NAMES) {
    expect(roles(name)).toEqual(first)
  }
})

test('the sensitive-data project is the only blue: no other color within 60 degrees, and every pair of projects at least 20 apart', async ($, on) => {
  const { stops } = await sentPalettes($, on)
  const hues = new Map(NAMES.map(name => [name, hueOf(stop(stops, name, 'gray-200'))] as const))
  const gap = (a: string, b: string) => {
    const d = Math.abs((hues.get(a) ?? 0) - (hues.get(b) ?? 0)) % 360

    return Math.min(d, 360 - d)
  }
  const recordsHue = hues.get('Records app') ?? 0

  expect(recordsHue).toBeGreaterThan(210)
  expect(recordsHue).toBeLessThan(270)

  for (const name of NAMES) {
    for (const other of NAMES) {
      if (name === other) {
        continue
      }
      expect(gap(name, other)).toBeGreaterThanOrEqual(name === 'Records app' || other === 'Records app' ? 60 : 20)
    }
  }
})

// ---- The row style ------------------------------------------------------

type Box = { backgroundColor?: string; borderColor?: string; borderWidth?: number; color?: string }

/** Each project's style exactly as the hook sends it, beside its dark stops. */
async function sentStyles($: Engine, on: On) {
  const { sets, stops } = await sentPalettes($, on)
  const styles = new Map(NAMES.map((name, i) => [name, sets[i]?.style] as const))

  return { styles, stops }
}

test('an older build that refuses a style still gets the whole look, background included', async ($, on) => {
  const own = CASES.find(c => c.project === 'Website' && c.why === 'own folder')
  const sets = engine(on, own?.repo, true, false)

  await $.session.start({ cwd: own?.cwd ?? '', surface: 'desktop', isInteractive: true })

  expect(sets).toHaveLength(1)
  expect(Object.keys(sets[0] ?? {}).sort()).toEqual(['backdrop', 'colors'])
  expect(sets[0]?.colors?.label).toBe('Website (dark)')
})

test("the style names only the four parts asked for: Claude's replies stay unboxed", async ($, on) => {
  const { styles } = await sentStyles($, on)

  for (const name of NAMES) {
    expect(Object.keys(styles.get(name) ?? {}).sort()).toEqual(['Heading', 'Text', 'ToolUse', 'UserMessage'])
  }
})

test("the user's message: a solid faint fill of the project hue, a thin border in its color, plain white words", async ($, on) => {
  const { styles, stops } = await sentStyles($, on)

  for (const name of NAMES) {
    const user = styles.get(name)?.UserMessage as Box | undefined
    const fill = user?.backgroundColor ?? ''
    const border = user?.borderColor ?? ''
    const page = stop(stops, name, 'gray-900')
    const hue = hueOf(stop(stops, name, 'gray-200'))
    const near = (hex: string) => {
      const d = Math.abs(hueOf(hex) - hue) % 360

      return Math.min(d, 360 - d)
    }

    // Solid six-digit colors: over a background a see-through fill drops the words to the app's colors.
    expect(fill).toMatch(/^#[0-9a-f]{6}$/)
    expect(border).toMatch(/^#[0-9a-f]{6}$/)
    expect(user?.borderWidth).toBe(1)
    expect(user?.color).toBe('text-primary')
    // Faint: a step above the page, no brighter than about the app's menu surface.
    expect(luminance(fill)).toBeGreaterThan(luminance(page))
    expect(luminance(fill)).toBeLessThan(luminance(stop(stops, name, 'gray-800')) * 1.6)
    expect(contrast(stop(stops, name, TEXT_PRIMARY), fill)).toBeGreaterThanOrEqual(7)
    expect(near(fill)).toBeLessThan(25)
    expect(near(border)).toBeLessThan(15)
  }
})

test("tool rows: the code font, a dimmer tone of the project color, on the chat area's own solid color (no box)", async ($, on) => {
  const { styles, stops } = await sentStyles($, on)

  for (const name of NAMES) {
    const tool = styles.get(name)?.ToolUse as (Box & { fontFamily?: readonly string[] }) | undefined
    const color = tool?.color ?? ''

    expect(tool?.fontFamily).toEqual(['code'])
    expect(tool?.backgroundColor).toBe('surface-1')
    expect(color).toMatch(/^#[0-9a-f]{6}$/)
    // Dimmer than the palette's own dimmest text, still readable on the page.
    expect(luminance(color)).toBeLessThan(luminance(stop(stops, name, TEXT_MUTED)))
    expect(contrast(color, stop(stops, name, 'gray-850'))).toBeGreaterThanOrEqual(4.5)
    expect(isNeutral(color)).toBe(false)
  }
})

test('headings semibold and a little larger, message text a touch taller, neither given a color (they stay white)', async ($, on) => {
  const { styles } = await sentStyles($, on)

  for (const name of NAMES) {
    const style = styles.get(name)

    expect(style?.Heading).toEqual({ fontWeight: 'semibold', fontSize: 17 })
    expect(style?.Text).toEqual({ lineHeight: 24 })
  }
})
