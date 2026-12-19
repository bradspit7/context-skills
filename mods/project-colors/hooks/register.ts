import type { Register, RenderElement, SessionRepo, ThemeColors, ThemeSetArgs, ThemeStyle } from 'claude-code'

import { makeColors } from './make-colors.js'
import { MARKS } from './marks.js'

// ---------------------------------------------------------------------------
// THE PROJECT TABLE. One line per project: adding a project is one line here.
// The three lines below are EXAMPLES: replace them with your own projects.
//
//   name     the label the theme carries
//   folder   the project's own folder under the projects folder (PROJECTS_PARENT)
//   prefixes other folder names that belong to it (sibling worktrees)
//   hue      the project's one hue (OKLCH degrees): 50 orange, 78 gold,
//            145 green, 240 blue, 315 purple
//   text     optional: its own text tone, where the shared one reads wrong
//   code     the desktop app's code highlighting theme for its code blocks, by
//            the name the app gives it (chosen by the user, 2026-12-06)
//
// A session is matched through its git repository's main root first (a
// worktree reports its main checkout), then by its own folder's name.
// Colors chosen by the user, 2026-11-15. The project that handles sensitive
// personal data with live writes is the only blue: no other project's color is
// within 60 degrees of it, so its sessions are the hardest to mistake.
// ---------------------------------------------------------------------------
export const PROJECTS: readonly Project[] = [
  // The central tooling repo; its worktrees are siblings named 'dt-<branch>'.
  { name: 'Dev tools', folder: 'Dev tools', prefixes: ['dt-'], hue: 50, text: 'orange', code: 'ayu-dark' },
  // A website project; its worktrees are siblings named 'website-<branch>'.
  { name: 'Website', folder: 'website-main', prefixes: ['website-'], hue: 315, code: 'rose-pine' },
  // A project that handles sensitive personal data. Example of a renamed folder:
  // it was 'RecordsTool v2', then 'Records App', then 'Records-App', and older
  // worktrees still start with RecordsTool. Names match whatever separates their
  // words (folderKey), so the spaced and hyphened spellings are one name.
  { name: 'Records app', folder: 'Records-App', prefixes: ['Records-App', 'RecordsTool'], hue: 240, code: 'tokyo-night' },
]

export type Project = {
  name: string
  folder: string
  prefixes: readonly string[]
  hue: number
  text?: keyof typeof TEXT_TONES
  code: CodeTheme
}

// The dark code themes the desktop app offers (its code theme picker, read from
// the app's own bundle, Claude 18.44023, 2026-12-06). A name the app does not
// offer is ignored there in silence, so a project may name only one of these.
export const CODE_THEMES = [
  'ayu-dark',
  'catppuccin-mocha',
  'claude-dark',
  'dracula',
  'dracula-soft',
  'github-dark',
  'github-dark-dimmed',
  'github-dark-high-contrast',
  'min-dark',
  'monokai',
  'night-owl',
  'nord',
  'one-dark-pro',
  'pierre-dark',
  'rose-pine',
  'slack-dark',
  'solarized-dark',
  'tokyo-night',
  'vitesse-dark',
  'vscode-dark',
] as const

export type CodeTheme = (typeof CODE_THEMES)[number]

// The parent folder every project lives in, in lower case: a session under
// <anything>/projects/<folder> is matched by <folder>. Set it to your own projects
// folder's name (for example 'code' for ~/code/<project>).
export const PROJECTS_PARENT = 'projects'

// Meaning stays put in every palette: errors red, success green, warnings amber.
// The success text stop is pinned a touch lighter so green text stays 4.5:1 on
// every surface these palettes use.
const ROLES = {
  danger: '#cf6a60',
  success: { seed: '#6fa97a', stops: { 400: '#64a571' } },
  warning: '#cfa24f',
  pro: '#9a8fc6',
}

// Which look sessions get ('colored-text' chosen by the user, 2026-11-15):
//   'tinted-page'   the backgrounds carry the project's color; text is plain white
//   'colored-text'  the backgrounds are plain near-black and body text plain
//                   white; the dimmer text, borders, icons, links and buttons
//                   carry the project's color
export type Style = 'tinted-page' | 'colored-text'
export const STYLE: Style = 'colored-text'

// 'tinted-page': one dark ladder of surfaces for every project, as OKLCH
// lightness and chroma: only the hue changes. About as dark as the app's own
// dark mode (its page is #0b0b0b), a few percent apart, no pure black.
const LADDER = {
  'surface-0': [0.165, 0.022],
  'surface-1': [0.19, 0.023],
  'surface-2': [0.208, 0.024],
  'surface-3': [0.232, 0.025],
} as const

// 'tinted-page': text is plain white and neutral grays, the same in every project.
const TEXT = {
  'text-primary': '#f5f5f5',
  'text-secondary': '#c8c8c8',
  'text-muted': '#8e8e8e',
} as const

// 'colored-text': plain dark grays, darker than the app's own (#0b0b0b,
// #151515, #1a1a19, #20201f), the same in every project; never pure black.
const PLAIN_SURFACES = {
  'surface-0': '#050505',
  'surface-1': '#0b0b0b',
  'surface-2': '#101010',
  'surface-3': '#151515',
} as const

// 'colored-text': body text stays plain white in every project; the secondary
// and dimmer text carry the project's hue (OKLCH lightness and chroma). Orange
// sits next to gold (hue 78), so it takes a stronger tone to stay apart.
const BODY_TEXT = '#f5f5f5'
const TEXT_TONES = {
  shared: {
    'text-secondary': [0.8, 0.085],
    'text-muted': [0.7, 0.085],
  },
  orange: {
    'text-secondary': [0.75, 0.12],
    'text-muted': [0.68, 0.12],
  },
} as const

// The accent (buttons, links, code keywords): the project's hue, muted on a
// tinted page, a little stronger when it is one of the things carrying the color.
const ACCENT = { 'tinted-page': [0.68, 0.06], 'colored-text': [0.7, 0.1] } as const

/** An OKLCH colour as six-digit sRGB hex, clipped into the gamut. */
export function oklchHex(lightness: number, chroma: number, hue: number): string {
  const angle = (hue * Math.PI) / 180
  const a = chroma * Math.cos(angle)
  const b = chroma * Math.sin(angle)
  const l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
  const m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
  const s = (lightness - 0.0894841775 * a - 1.291485548 * b) ** 3
  const linear = [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ]

  return (
    '#' +
    linear
      .map(channel => {
        const c = Math.min(1, Math.max(0, channel))
        const encoded = c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055

        return Math.round(encoded * 255)
          .toString(16)
          .padStart(2, '0')
      })
      .join('')
  )
}

/** The whole dark theme for one project, and what `makeColors` says of it. */
export function paletteFor(project: Project, style: Style = STYLE): { theme: ThemeColors; problems: string[] } {
  const surface = (key: keyof typeof LADDER) => oklchHex(LADDER[key][0], LADDER[key][1], project.hue)
  const tone = TEXT_TONES[project.text ?? 'shared']
  const text = (key: keyof typeof tone) => oklchHex(tone[key][0], tone[key][1], project.hue)
  const anchors =
    style === 'tinted-page'
      ? {
          'surface-0': surface('surface-0'),
          'surface-1': surface('surface-1'),
          'surface-2': surface('surface-2'),
          'surface-3': surface('surface-3'),
          ...TEXT,
        }
      : {
          ...PLAIN_SURFACES,
          'text-primary': BODY_TEXT,
          'text-secondary': text('text-secondary'),
          'text-muted': text('text-muted'),
        }
  const [accentLightness, accentChroma] = ACCENT[style]
  const accentSeed = oklchHex(accentLightness, accentChroma, project.hue)
  // Yellow is light by nature: at the design system's usual button shade it turns
  // olive, so a yellow hue takes a lighter button (with dark text on it).
  const isYellow = project.hue >= 95 && project.hue <= 125
  const accent = isYellow ? { seed: accentSeed, fillShade: 300 } : accentSeed
  // Borders and rings are the lightest gray at low opacity: with colored text that
  // step comes out dim, so 'colored-text' pins it near white in the project's hue.
  const stops = style === 'colored-text' ? { 0: oklchHex(0.985, 0.03, project.hue) } : undefined

  return makeColors({
    label: `${project.name} (dark)`,
    only: 'dark',
    roles: { accent, ...ROLES },
    dark: { gray: stops === undefined ? { anchors } : { anchors, stops } },
    // Code blocks in the project's own highlighting theme: its own colors and
    // background, in place of Claude Dark's colors taken from this palette.
    codeTheme: { dark: project.code },
  })
}

// ---------------------------------------------------------------------------
// THE ROW STYLE (kept by the user, 2026-12-05). How the desktop
// app draws the conversation's own rows, sent beside the colors above, which it
// leaves exactly as they are:
//   1. the user's own messages in a box: a very faint fill of the project's hue and a
//      thin border in its color; Claude's replies stay unboxed
//   2. tool-call rows quieter: the code font and a dimmer tone of the project's
//      color (a tool row takes no font size in this build: color and font only)
//   3. headings semibold and a little larger, still white; a touch more line
//      height in message text
// Over a background a text color draws only on an opaque fill, so every fill is
// solid: the tool row's is the chat area's own color (surface-1, #0b0b0b, read
// off a screenshot of the app), so it shows no box; surface-0 (#050505) drew a black box
// behind every tool row (measured 2026-12-05). Headings and body text set no
// color, so they stay the palette's plain white.
// ---------------------------------------------------------------------------
const ROW = {
  // OKLCH lightness and chroma, in the project's hue. The page is #050505 (L 0.12).
  userFill: [0.175, 0.018],
  userBorder: [0.5, 0.09],
  toolText: [0.6, 0.085],
  // Orange sits next to gold (hue 78), so it keeps its stronger tone here too.
  orange: { userBorder: [0.5, 0.11], toolText: [0.6, 0.11] },
  radius: 12,
  headingSize: 17,
  lineHeight: 24,
} as const

/** The row style for one project: boxes and type only, no palette color changed. */
export function rowStyleFor(project: Project): ThemeStyle {
  const strong = project.text === 'orange'
  const border = strong ? ROW.orange.userBorder : ROW.userBorder
  const tool = strong ? ROW.orange.toolText : ROW.toolText

  return {
    Text: { lineHeight: ROW.lineHeight },
    Heading: { fontWeight: 'semibold', fontSize: ROW.headingSize },
    UserMessage: {
      backgroundColor: oklchHex(ROW.userFill[0], ROW.userFill[1], project.hue) as `#${string}`,
      borderColor: oklchHex(border[0], border[1], project.hue) as `#${string}`,
      borderWidth: 1,
      radius: ROW.radius,
      color: 'text-primary',
    },
    ToolUse: {
      fontFamily: ['code'],
      color: oklchHex(tool[0], tool[1], project.hue) as `#${string}`,
      backgroundColor: 'surface-1',
    },
  }
}

/** Every project's look in one style, by name. */
export function palettesFor(style: Style): Map<string, { theme: ThemeColors; problems: string[] }> {
  return new Map(PROJECTS.map(project => [project.name, paletteFor(project, style)]))
}

// Built once, at load: every project's look, by name.
export const PALETTES = palettesFor(STYLE)

/** The folder directly under the projects folder (PROJECTS_PARENT) that a path sits in. */
export function projectFolderOf(path: string): string | undefined {
  const parts = path.split(/[\\/]+/).filter(part => part !== '')
  const at = parts.findIndex(part => part.toLowerCase() === PROJECTS_PARENT)

  return at >= 0 ? parts[at + 1] : undefined
}

/**
 * A folder name as the table compares it: lower case, and every run of spaces,
 * hyphens and underscores one hyphen. A folder renamed only in how its words are
 * separated ('Records App' to 'Records-App') keeps its project.
 */
export function folderKey(name: string): string {
  return name.toLowerCase().replace(/[\s_-]+/g, '-')
}

/** The project a folder name belongs to, or undefined. */
export function projectNamed(folderName: string): Project | undefined {
  const name = folderKey(folderName)

  return PROJECTS.find(
    project => folderKey(project.folder) === name || project.prefixes.some(prefix => name.startsWith(folderKey(prefix))),
  )
}

/**
 * The project a session belongs to: its repository's main root first (a
 * worktree answers with the main checkout), then the session's own folder.
 */
export function projectFor(repoRoot: string | null, cwd: string): Project | undefined {
  const names: string[] = []

  if (repoRoot !== null) {
    const parts = repoRoot.split(/[\\/]+/).filter(part => part !== '')
    const name = projectFolderOf(repoRoot) ?? parts[parts.length - 1]

    if (name !== undefined) {
      names.push(name)
    }
  }
  const fromCwd = projectFolderOf(cwd)

  if (fromCwd !== undefined) {
    names.push(fromCwd)
  }

  for (const name of names) {
    const project = projectNamed(name)

    if (project !== undefined) {
      return project
    }
  }

  return undefined
}

// ---------------------------------------------------------------------------
// THE CORNER MARK. Each project's background is transparent, so the app's own
// dark shows as it does without a background, with the project's mark
// (hooks/marks.js, built by preview/make-marks.py) small in one corner, away
// from the middle where the words sit and the foot where the message box sits.
// Still: nothing moves. Sizes are CSS pixels of the window.
//   desktop: top-left of the chat area, just right of the session list (about
//            230 px wide) and below the title bar; the right-hand panel
//            (Environment, Context, Outputs) covers the top-right corner
//   mobile:  top-right, below the phone app's header
// ---------------------------------------------------------------------------
const MARK = {
  desktop: { size: 72, left: 258, top: 58 },
  mobile: { size: 52, right: 18, top: 118 },
  opacity: 0.5,
}

// The app's panels stay exactly as they are, solid: no see-through frosting,
// which showed panel edges as lines and shifted the dark tones (the user, 2026-11-15).
const GLASS = false

/** A scene name the engine takes: letters, digits, `-` and `_`. */
export function sceneName(project: Project): string {
  return project.name.toLowerCase().replace(/[^a-z0-9]+/g, '-')
}

/** The background drawing for one project on one surface: transparent, with its corner mark. */
export function sceneFor(project: Project, surface: 'desktop' | 'mobile'): string | undefined {
  const mark = MARKS[project.name]

  if (mark === undefined) {
    return undefined
  }
  const place = MARK[surface]
  const scale = place.size / Math.max(mark.width, mark.height)
  const drawn = `<g opacity="${MARK.opacity}" transform="scale(${scale.toFixed(4)})">${mark.inner}</g>`
  // Desktop pins from the left edge; the phone from the right, through a
  // nested drawing placed at the right edge that the mark hangs back from.
  const pinned =
    surface === 'desktop'
      ? `<g transform="translate(${MARK.desktop.left} ${MARK.desktop.top})">${drawn}</g>`
      : `<svg x="100%" y="${MARK.mobile.top}" overflow="visible">` +
        `<g transform="translate(${-(MARK.mobile.right + mark.width * scale).toFixed(1)} 0)">${drawn}</g></svg>`

  return `<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="100%">${pinned}</svg>`
}

// Built once, at load: every project's background drawings, by scene name.
export const SCENES = new Map(
  PROJECTS.flatMap(project => {
    const desktop = sceneFor(project, 'desktop')
    const mobile = sceneFor(project, 'mobile')

    return desktop === undefined || mobile === undefined ? [] : [[sceneName(project), { desktop, mobile }] as const]
  }),
)

// What a build calls a background's name, the newest first. Builds from 2.1.325
// name it `scene`; 2.1.321 names it `id` and refuses a set that says `scene`,
// colors and all, so no theme showed there at all (measured on one machine, 2026-11-16).
// The engine hands the name back to the drawing hook under the same key.
const BACKDROP_KEYS = ['scene', 'id'] as const

type Backdrop = NonNullable<ThemeSetArgs['backdrop']>

/** A background by name, under the key one build takes. Typed loosely: each build's types know one key only. */
function backdropNamed(key: (typeof BACKDROP_KEYS)[number], scene: string): Backdrop {
  return { [key]: scene, glass: GLASS } as unknown as Backdrop
}

/** What `$.theme.set` gets for a session, or undefined to leave the app's look. */
export function lookFor(repoRoot: string | null, cwd: string): ThemeSetArgs | undefined {
  const project = projectFor(repoRoot, cwd)
  const palette = project === undefined ? undefined : PALETTES.get(project.name)

  if (project === undefined || palette === undefined) {
    return undefined
  }
  const scene = sceneName(project)
  const style = rowStyleFor(project)

  return SCENES.has(scene)
    ? { colors: palette.theme, backdrop: backdropNamed(BACKDROP_KEYS[0], scene), style }
    : { colors: palette.theme, style }
}

/**
 * One look in every shape a build may take, in the order to try them: the
 * background named as each build names it, then the colors alone; each with the
 * row style first, then without it (a build before 2.1.336 refuses a set holding
 * `style`). A build refuses a shape it does not know by throwing, and the first
 * shape it takes stands, so a build that knows the newest shape is sent nothing else.
 */
export function shapesOf(look: ThemeSetArgs): ThemeSetArgs[] {
  const backdrop = look.backdrop as Record<string, unknown> | undefined
  const scene = BACKDROP_KEYS.map(key => backdrop?.[key]).find((name): name is string => typeof name === 'string')

  if (look.colors === undefined || scene === undefined) {
    return look.style === undefined ? [look] : [look, { colors: look.colors }]
  }
  const colors = look.colors
  const plain: ThemeSetArgs[] = [...BACKDROP_KEYS.map(key => ({ colors, backdrop: backdropNamed(key, scene) })), { colors }]
  const style = look.style

  return style === undefined ? plain : [...plain.map(shape => ({ ...shape, style })), ...plain]
}

// The plugin name the engine hands back with this mod's background.
const PLUGIN = 'project-colors'

// Tints each session by the project its folder belongs to, so a message is not
// typed into the wrong project's session. Dark palettes only. A folder of no
// listed project sets nothing, and the session keeps the app's own look.
// Nothing else is drawn: no band, pane, status line, toast or command; the
// background behind the chat is the only drawing.
export const register: Register = on => {
  on('ui.render', { component: 'Backdrop' }, ($, e, next) => {
    // The name comes back under the key this build's set took (BACKDROP_KEYS).
    const props = e.props as unknown as { plugin: string; scene?: string; id?: string }
    const name = props.scene ?? props.id
    const scenes = props.plugin === PLUGIN && name !== undefined ? SCENES.get(name) : undefined

    if (scenes === undefined || (e.surface !== 'desktop' && e.surface !== 'mobile')) {
      return next(e)
    }
    const { Svg } = $.ui.resolve(e)

    // Drawn in its own frame, as the skill's scene example does, so the drawing
    // takes the window's size and the pin lands where it is meant to.
    return h(Svg, { source: scenes[e.surface], alt: `${name} mark`, isInteractive: true }) as RenderElement
  })

  on('session.start', async ($, e, next) => {
    let repo: SessionRepo | null = null

    try {
      repo = await $.session.repo()
    } catch {
      // No git, or no repository: the folder name alone decides.
    }
    const look = lookFor(repo?.root ?? null, e.cwd)

    if (look !== undefined) {
      for (const shape of shapesOf(look)) {
        try {
          await $.theme.set(shape)
          break
        } catch {
          // This build refuses that shape, so the next is tried. With none taken
          // the app's own look stays; the session goes on either way.
        }
      }
    }

    return next(e)
  })
}
