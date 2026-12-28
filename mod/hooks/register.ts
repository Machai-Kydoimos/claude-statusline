import type { EngineInterface, Register } from 'claude-code'

import { agentRow } from './agent-row'

// /sl: how much the claude-statusline status line shows, changed with no model turn and
// nothing sent to the model. Bare, it opens Claude Code's own picker over the four
// levels; with arguments it sets the level, the layout, the wording and show keys directly.
// The statusline script owns its config file: this runs its --json and --set, so the names,
// the checks and the file's format live in one place.

const LEVELS = ['minimal', 'lean', 'standard', 'full'] as const
type Level = (typeof LEVELS)[number]

// What takes one value. The answers name each as /sl takes it: /sl layout split
const SETTINGS = ['level', 'layout', 'wording'] as const
type Setting = (typeof SETTINGS)[number]
const isSetting = (word: string): word is Setting => (SETTINGS as readonly string[]).includes(word)

const ABOUT: Record<Level, string> = {
  minimal: 'One line: the model, the context, the rate limits and any warning.',
  lean: 'The essentials of all four lines, packed into one or two.',
  standard: 'All four lines without the extras, about 100 columns wide.',
  full: 'Everything, on all four lines.',
}

// The layouts are the script's to name and to describe (--json has both, and the files of
// one's own with them). These are the ones it had when this was written: any other is a file,
// or newer. The descriptions are for a script from before 1.2.0, which gives none.
const LAYOUT_ABOUT: Record<string, string> = {
  lines: 'One line per question: where, session, usage, account.',
  compact: 'The lines packed into as few as fit, ┃ between them.',
  columns: 'The lines side by side, a segment to a row; for wide terminals.',
  split: '',
  single: '',
  panel: '',
  budget: '',
}
const isKnown = (layout: string) => Object.hasOwn(LAYOUT_ABOUT, layout)
const COLUMNS_FROM = 120 // terminal columns; with fewer, a session's essentials may not fit

// The wordings, each with the same limit put its way
const WORDING_ABOUT: Record<string, string> = {
  long: '5-hour limit 31% · resets in 4h20m, and shorter where a row has no room for that.',
  medium: '5h limit 31% · resets 4h20m, and shorter where a row has no room for that.',
  short: '5h:31%(4h20m), however wide the terminal.',
}
const NO_WORDINGS = 'the installed statusline.sh has one wording: install a newer one with tools/install.sh'

// What `statusline.sh --json` prints
type Segment = {
  name: string
  line: string
  tier: number
  at: string
  shown: boolean
  placed?: boolean // whether the layout has a place for it; since 1.2.0
  by: string | null
  note: string | null
}
type Config = {
  config: string
  exists: boolean
  level: Level
  level_from: 'config' | 'default' | 'STATUSLINE_LEVEL'
  layout: string
  layout_from: 'config' | 'level'
  wording?: string // since 1.4.0
  loki: string | null
  show: Record<string, boolean>
  levels: string[]
  layouts?: string[] // since 1.1.0
  layouts_about?: Record<string, string> // since 1.2.0
  wordings?: string[] // since 1.4.0
  lines: string[]
  groups: Record<string, string[]>
  segments: Segment[]
  problems: string[]
}
type Answer = { text: string; isTextDisplayOnly: true }
type View = { columns: number; isColorless?: true }

const HELP = [
  'ways to use /sl:',
  '  /sl                     pick a level with the arrow keys',
  '  /sl lean                set the level: minimal, lean, standard or full',
  '  /sl show cost version   show names, whatever the level (or: +cost +version)',
  '  /sl hide today money    hide names (or: -today -money)',
  "  /sl reset cost          back to the level's choice; /sl reset alone: all of them",
  "  /sl split               set the layout, by its name: the script's or your own",
  "  /sl layout              pick the layout; /sl layout default: back to the level's own",
  '  /sl medium              set the wording: long, medium or short (/sl wording: pick it)',
  '  /sl list                what each line shows and hides; /sl list all: the full table',
  'A name is a line (where, session, usage, account), a group (money, limits), a segment',
  "(cache) or a segment's detail (5h.spend). Several at once: /sl lean +cost -today",
].join('\n')

const answer = (text: string): Answer => ({ text, isTextDisplayOnly: true })

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

let projectDir = '' // the session's folder, for $CLAUDE_PROJECT_DIR in a statusLine command

// The question being asked, with a description per option: $.ui.ask takes bare labels,
// so the dialog's drawing gets them (the ui.render hook below)
let describing: { question: string; about: Record<string, string> } | undefined
type Question = {
  question: string
  options: { label: string; description?: string }[]
  [more: string]: unknown
}
function isQuestion(value: unknown): value is Question {
  return (
    isRecord(value) &&
    typeof value.question === 'string' &&
    Array.isArray(value.options) &&
    value.options.every(option => isRecord(option) && typeof option.label === 'string')
  )
}

export const register: Register = (on, { agent_rows: hasAgentRows }) => {
  // The rows of the agent panel, in the terminal. One that comes with a body is drawn already:
  // by the subagentStatusLine setting's command, or by a plugin before this one.
  if (hasAgentRows !== false) {
    on('ui.render', { component: 'AgentRow', surface: 'terminal' }, async ($, e, next) => {
      if (e.props.body !== undefined) return next(e)
      const body = agentRow(e.props, await $.clock.now())

      return next({ ...e, props: { ...e.props, body } })
    })
  }

  on('session.start', async ($, e, next) => {
    projectDir = e.cwd
    await $.command.register({
      name: 'sl',
      description: 'Status line: how much it shows (bare: pick a level)',
      argumentHint: '[level | layout | wording | show|hide|reset <name>... | list | help]',
      immediate: true,
    })

    return next(e)
  })

  // Claude Code's question dialog, drawn for one of /sl's questions: each option gets its
  // description. Any other question is drawn as it came.
  on('ui.render', { component: 'AskUserQuestion', plugin: '*' }, async ($, e, next) => {
    const asking = describing
    const [first, ...rest] = e.props.questions
    if (asking === undefined || !isQuestion(first) || first.question !== asking.question) return next(e)
    const options = first.options.map(o => ({ ...o, description: asking.about[o.label] ?? o.description ?? '' }))

    return next({ ...e, props: { ...e.props, questions: [{ ...first, options }, ...rest] } })
  })

  on('command.run', { command: 'sl' }, async ($, e) => {
    try {
      // A plugin's $.command.run may leave out the arguments, and a host the presentation
      return await sl($, (e.args ?? '').trim(), e.presentation ?? { columns: 80 })
    } catch (error) {
      return answer(`✘ ${error instanceof Error ? error.message : String(error)}`)
    }
  })
}

async function sl($: EngineInterface, args: string, view: View): Promise<Answer> {
  const script = await findScript($)
  const isThere = await $.fs.stat(script.path).then(
    found => found.kind === 'file',
    () => false,
  )
  if (!isThere) {
    return answer(
      `✘ no script at ${script.path}. Install it (tools/install.sh), or name it in STATUSLINE_SCRIPT.`,
    )
  }
  const words = args.split(/\s+/).filter(Boolean)
  const first = words[0]?.toLowerCase() ?? ''
  if (first === 'help' || first === '?') return answer(HELP)

  const before = await read($, script)
  if (first === 'list') {
    if (words[1]?.toLowerCase() !== 'all') return answer(overview(before, view, (await $.env.get('HOME')) ?? ''))
    const listed = await run($, script, ['--list'])

    return answer(listed.out.trimEnd())
  }

  const asked: Plan = words.length === 0 ? { ask: 'level', ops: [] } : plan(words, before)
  const planned = 'ask' in asked ? await decide($, asked, before) : asked
  if ('error' in planned) return answer(`✘ Nothing changed: ${planned.error}`)
  const { ops, why } = planned
  if (ops.length === 0) {
    return answer(`Nothing changed${why ? `: ${why}` : ''}.\n${standing(before, script, false)}`)
  }

  const set = await run($, script, ['--set', ...ops])
  if (set.code !== 0) return answer(`✘ Nothing changed: ${set.err || `--set exited ${set.code}`}`)

  return answer(outcome(ops, before, await read($, script), script, view))
}

// ── Reading the arguments ────────────────────────────────────────────────────

// What to give --set; with nothing to give it, why not, unless the person called it off
type Settled = { ops: string[]; why?: string } | { error: string }
// A question to put first, and what the words before it asked for
type Asking = { ask: 'reset' | Setting; ops: string[] }
type Plan = Settled | Asking

function names(config: Config): string[] {
  return [...config.lines, ...Object.keys(config.groups), ...config.segments.map(s => s.name)]
}

function layouts(config: Config): string[] {
  return config.layouts ?? ['lines', 'compact']
}

// Levels, layouts and wordings (by name, or after the setting's: layout <how>), verbs that apply
// to the names after them (show, hide, reset), +name and -name, in any mix: /sl lean columns,
// /sl lean show cost hide today, /sl lean short +cost -today. All of it is carried out, or none:
// a word that would be left out is an error.
function plan(words: readonly string[], config: Config): Plan {
  const known = new Set(names(config))
  const choices: Record<Setting, readonly string[]> = {
    level: LEVELS,
    layout: layouts(config),
    wording: config.wordings ?? [],
  }
  const ops: string[] = []
  let verb = ''
  let isWaiting = false // the verb has no name yet
  let setting: Setting | '' = '' // the one that the next word is for
  for (const word of words.map(w => w.toLowerCase())) {
    if (setting) {
      const hows = choices[setting]
      if (word !== 'default' && !hows.includes(word)) {
        return { error: outdated(word, config) ?? `the ${setting} is ${hows.join(', ')} or default, not ${word}` }
      }
      ops.push(`${setting}=${word === 'default' ? '' : word}`)
      setting = ''
      continue
    }
    if (word === 'show' || word === 'hide' || word === 'reset') {
      if (isWaiting) break
      verb = word
      isWaiting = true
      continue
    }
    // Not right after hide or reset, which would ask for the opposite. A layout goes first, since
    // one of one's own may have a level's or a wording's name.
    const named = (['layout', 'level', 'wording'] as const).find(key => choices[key].includes(word))
    if (named && !(isWaiting && verb !== 'show')) {
      ops.push(`${named}=${word}`)
      verb = ''
      isWaiting = false
      continue
    }
    if (isSetting(word) && !(isWaiting && verb === 'hide')) {
      if (word === 'wording' && !config.wordings) return { error: NO_WORDINGS }
      if (verb === 'reset') ops.push(`${word}=`)
      else setting = word
      isWaiting = false
      continue
    }
    const sign = word[0] === '+' ? 'show' : word[0] === '-' || word[0] === '−' ? 'hide' : ''
    const name = sign ? word.slice(1) : word
    const how = sign || verb
    if (!how) {
      const others = ['show', 'hide', 'reset', ...SETTINGS, 'list', 'help']

      return {
        error: outdated(word, config) ?? unknown(word, [...LEVELS, ...choices.layout, ...choices.wording, ...others]),
      }
    }
    if (!known.has(name)) return { error: unknown(name, [...known]) }
    ops.push(`${name}=${how === 'show' ? 'true' : how === 'hide' ? 'false' : ''}`)
    if (!sign) isWaiting = false
  }
  if (isWaiting) {
    if (verb === 'reset' && words.length === 1) return { ask: 'reset', ops }

    return { error: `${verb} what? A name follows it: /sl ${verb} cache` }
  }

  return setting ? { ask: setting, ops } : { ops }
}

function isLevel(word: string): word is Level {
  return (LEVELS as readonly string[]).includes(word)
}

// A layout or a wording this plugin knows and the installed script does not: the plugin updated
// first
function outdated(word: string, config: Config): string | undefined {
  if (Object.hasOwn(WORDING_ABOUT, word) && !config.wordings) return NO_WORDINGS
  if (!isKnown(word) || layouts(config).includes(word)) return undefined

  return `the installed statusline.sh has no ${word} layout: install a newer one with tools/install.sh`
}

function unknown(word: string, candidates: readonly string[]): string {
  const near = candidates
    .map(candidate => ({ candidate, d: distance(word, candidate) }))
    .filter(({ d }) => d <= (word.length > 4 ? 2 : 1))
    .toSorted((a, b) => a.d - b.d)[0]

  return `no ${word} here${near ? `, did you mean ${near.candidate}?` : ''} (/sl help)`
}

function distance(a: string, b: string): number {
  const row = Array.from({ length: b.length + 1 }, (_, i) => i)
  for (let i = 1; i <= a.length; i++) {
    let diagonal = row[0] ?? 0
    row[0] = i
    for (let j = 1; j <= b.length; j++) {
      const above = row[j] ?? 0
      row[j] = Math.min(above + 1, (row[j - 1] ?? 0) + 1, diagonal + (a[i - 1] === b[j - 1] ? 0 : 1))
      diagonal = above
    }
  }

  return row[b.length] ?? 0
}

// ── The pickers: Claude Code's own question dialog, its options described ───

type Option = { label: string; description: string }

// The pick's label, the words typed under Other, or nothing when dismissed (or with
// nobody to ask, as in a -p run)
async function ask(
  $: EngineInterface,
  question: string,
  options: readonly Option[],
): Promise<string | undefined> {
  describing = { question, about: Object.fromEntries(options.map(o => [o.label, o.description])) }
  try {
    const picked = await $.ui.ask(question, { options: options.map(o => o.label), header: 'Status line' })

    return picked.trim() || undefined
  } catch {
    return undefined
  } finally {
    describing = undefined
  }
}

// The question's answer, after what the words before it asked for; called off, none of it
async function decide($: EngineInterface, { ask: on, ops }: Asking, config: Config): Promise<Settled> {
  const picked = await pick($, on, config)
  const settled = 'ask' in picked ? await decide($, picked, config) : picked
  if ('error' in settled || settled.ops.length === 0) return settled

  return { ops: [...ops, ...settled.ops] }
}

function pick($: EngineInterface, on: Asking['ask'], config: Config): Promise<Plan> {
  if (on === 'level') return pickLevel($, config)
  if (on === 'layout') return pickLayout($, config)
  if (on === 'wording') return pickWording($, config)

  return confirmReset($, config)
}

async function pickLevel($: EngineInterface, config: Config): Promise<Plan> {
  const picked = await ask(
    $,
    `How much should the status line show? It shows ${config.level} now.`,
    LEVELS.map(level => ({
      label: level,
      description: `${ABOUT[level]}${level === config.level ? ' (now)' : ''}`,
    })),
  )
  if (picked === undefined) return { ops: [] }

  return isLevel(picked) ? { ops: [`level=${picked}`] } : plan(picked.split(/\s+/), config) // typed under Other
}

// One's own files first, then the script's. The dialog takes four options, so more than that
// come in pages; a name can also be typed under Other on any of them.
const PAGE = 4
const MORE = 'more…'

async function pickLayout($: EngineInterface, config: Config): Promise<Settled> {
  const own = config.level === 'lean' || config.level === 'minimal' ? 'compact' : 'lines'
  const all = layouts(config)
  const options = [...all.filter(name => !isKnown(name)), ...all.filter(isKnown)].map(label => {
    const about = config.layouts_about?.[label] ?? LAYOUT_ABOUT[label] ?? ''

    return { label, description: label === config.layout ? `${about} (now)`.trim() : about }
  })
  options.push({ label: 'default', description: `The level's own: ${own} for ${config.level}.` })
  const picked = await askInPages($, `How should the status line stand? Now: ${config.layout}.`, options)

  return settle('layout', picked, config)
}

async function pickWording($: EngineInterface, config: Config): Promise<Settled> {
  const options = (config.wordings ?? []).toReversed().map(label => {
    const about = WORDING_ABOUT[label] ?? ''

    return { label, description: label === config.wording ? `${about} (now)`.trim() : about }
  })
  const picked = await askInPages($, `How should the status line be worded? Now: ${config.wording ?? ''}.`, options)

  return settle('wording', picked, config)
}

// A pick, or the words typed under Other, as an argument of that name
function settle(setting: 'layout' | 'wording', picked: string | undefined, config: Config): Settled {
  if (picked === undefined) return { ops: [] }
  const planned = plan([setting, picked], config)

  return 'ask' in planned ? { ops: [] } : planned
}

async function askInPages(
  $: EngineInterface,
  question: string,
  options: readonly Option[],
): Promise<string | undefined> {
  if (options.length <= PAGE) return ask($, question, options)
  const rest = options.slice(PAGE - 1)
  const others = rest.map(option => option.label).join(', ')
  const page = [...options.slice(0, PAGE - 1), { label: MORE, description: `${others}.` }]
  const picked = await ask($, question, page)

  return picked === MORE ? askInPages($, question, rest) : picked
}

async function confirmReset($: EngineInterface, config: Config): Promise<Settled> {
  const keys = Object.keys(config.show).map(k => `${k}=${config.show[k]}`)
  if (config.layout_from === 'config') keys.push(`layout=${config.layout}`)
  if (keys.length === 0) return { ops: [], why: `nothing to reset, ${config.level} decides everything` }
  const picked = await ask($, `Clear these, and let ${config.level} decide? ${keys.join(' ')}`, [
    { label: 'Clear them', description: `Every show key, and the layout, back to the level's choice.` },
    { label: 'Keep them', description: 'No change.' },
  ])
  if (picked !== 'Clear them') return { ops: [] }

  return {
    ops: [
      ...Object.keys(config.show).map(k => `${k}=`),
      ...(config.layout_from === 'config' ? ['layout='] : []),
    ],
  }
}

// ── Saying what happened ─────────────────────────────────────────────────────

// The answer to a command that set something: what it set and what that was before, then how it
// all stands. Both are read back from the script, so a ✔ is not an echo of what was typed.
function outcome(ops: readonly string[], before: Config, after: Config, script: Script, view: View): string {
  // As --set does, by the last word on each
  const asked: Record<string, string> = Object.fromEntries(ops.map(op => op.split('=')))
  const done: string[] = []
  const wrong: string[] = []
  for (const key of SETTINGS) {
    const now = after[key]
    if (key === 'level' && asked[key] !== undefined && after.level_from === 'STATUSLINE_LEVEL') {
      wrong.push(`level ${asked[key] || 'default'} is saved, but STATUSLINE_LEVEL keeps this session at ${now}`)
    } else if (asked[key] && asked[key] !== now) wrong.push(`${key} ${asked[key]} did not take: it is ${now}`)
    else if (before[key] !== now) done.push(`${key} ${now} (was ${before[key]})`)
    else if (asked[key] !== undefined) done.push(`${key} ${now} (as before)`)
  }
  const keys = Object.keys(asked).filter(key => !isSetting(key))
  const isTaken = (key: string) => asked[key] === '' || shows(after, key) === asked[key]
  const isNewly = (key: string) => shows(before, key) !== shows(after, key)
  const said = (value: string, isNew: boolean) =>
    and(keys.filter(key => asked[key] === value && isTaken(key) && isNewly(key) === isNew))
  for (const key of keys) {
    if (!isTaken(key)) wrong.push(`${asked[key] === 'true' ? 'show' : 'hide'} ${key} did not take`)
  }
  if (said('true', true)) done.push(`showing ${said('true', true)}`)
  if (said('true', false)) done.push(`still showing ${said('true', false)}`)
  if (said('false', true)) done.push(`hiding ${said('false', true)}`)
  if (said('false', false)) done.push(`still hiding ${said('false', false)}`)
  if (said('', true)) done.push(`${said('', true)} back to the level's choice`)
  if (said('', false)) done.push(`${said('', false)} still the level's choice`)

  // A layout file with a mistake in it is taken, and then not drawn as it says
  const isFlawed = after.problems.some(problem => !before.problems.includes(problem))
  const lines = done.length ? [`${isFlawed ? '⚠' : '✔'} ${done.join(', ')}`] : []
  lines.push(...wrong.map(text => `⚠ ${text}`))
  const isChanged = SETTINGS.some(key => before[key] !== after[key]) || keys.some(isNewly)
  lines.push(standing(after, script, isChanged))
  const homeless = Object.keys(after.show).filter(
    name => after.show[name] && after.segments.some(s => s.name === name && s.placed === false),
  )
  if (homeless.length) lines.push(`The ${after.layout} layout has no place for ${and(homeless)}.`)
  if (asked.layout === 'columns' && view.columns < COLUMNS_FROM) {
    lines.push(
      `This terminal is ${view.columns} wide: under about ${COLUMNS_FROM}, the level's own layout may show instead.`,
    )
  }
  for (const problem of after.problems) lines.push(`⚠ ${problem}`)

  return lines.join('\n')
}

// A show key as --set takes it: true, false, or nothing where the level decides
function shows(config: Config, name: string): string {
  return String(config.show[name] ?? '')
}

function settings(config: Config, from: string): string {
  return SETTINGS.filter(key => config[key] !== undefined)
    .map(key => `${key} ${config[key]}${key === 'level' ? from : ''}`)
    .join(' · ')
}

// Everything /sl can set, as it is. Claude Code draws the status line again only at its next
// refresh, and nothing here can make it: so after a change, this says when that comes.
function standing(config: Config, { redrawn }: Script, isChanged: boolean): string {
  const what = redrawn === undefined ? 'Settings now' : `Status line ${isChanged ? redrawn : 'now'}`
  const parts = [settings(config, config.level_from === 'STATUSLINE_LEVEL' ? ' (from STATUSLINE_LEVEL)' : '')]
  const shown = names(config).filter(name => config.show[name] === true)
  const hidden = names(config).filter(name => config.show[name] === false)
  if (shown.length) parts.push(`showing ${and(shown)}`)
  if (hidden.length) parts.push(`hiding ${and(hidden)}`)

  return `${what}: ${parts.join(' · ')}`
}

function and(words: readonly string[]): string {
  return words.length < 2 ? words.join('') : `${words.slice(0, -1).join(', ')} and ${words.at(-1)}`
}

// A segment's name, starred where a show key decided it
function starred(s: Segment): { width: number; text: string } {
  const text = `${s.name}${s.by ? '*' : ''}`

  return { width: text.length, text }
}

// /sl list: each line's names, shown then hidden, in the order the levels add them. A
// command's answer is drawn without styles, so the words say it, not a color. What the layout
// has no place for comes last, whatever line it is of.
function overview(config: Config, view: View, home: string): string {
  const from = { config: '', default: ' (the default)', STATUSLINE_LEVEL: ' (from STATUSLINE_LEVEL)' }[
    config.level_from
  ]
  const where = config.exists
    ? home && config.config.startsWith(`${home}/`)
      ? `~${config.config.slice(home.length)}`
      : config.config
    : 'no config file yet'
  const out = [`${settings(config, from)} · Loki ${config.loki ? 'on' : 'off'} · ${where}`]
  const placed = config.segments.filter(s => s.placed !== false)
  for (const line of config.lines) {
    const segments = placed.filter(s => s.line === line).toSorted((a, b) => a.tier - b.tier)
    const shown = segments.filter(s => s.shown).map(starred)
    const hidden = segments.filter(s => !s.shown).map(starred)
    out.push(...wrap(line.padEnd(9), shown.length ? shown : [{ width: 6, text: '(none)' }], view.columns))
    if (hidden.length) out.push(...wrap(`${' '.repeat(9)}hidden: `, hidden, view.columns))
  }
  const homeless = config.segments.filter(s => s.placed === false && !s.name.includes('.'))
  if (homeless.length) {
    const words = homeless.map(({ name }) => ({ width: name.length, text: name }))
    out.push(...wrap(`not in ${config.layout}: `, words, view.columns))
  }
  const groups = Object.entries(config.groups).map(([name, members]) => `${name}: ${members.join(' ')}`)
  out.push(...wrap('groups'.padEnd(9), [{ width: 0, text: groups.join(' · ') }], view.columns))
  const marks = config.segments.some(s => s.by) ? '*: a show key decided · ' : ''
  out.push(`${marks}/sl show <name> · /sl hide <name> · /sl help`)
  for (const problem of config.problems) out.push(`⚠ ${problem}`)

  return out.join('\n')
}

// Rows that fit the transcript, which draws a command's answer 5 columns in ("  ⎿  ")
function wrap(label: string, words: readonly { width: number; text: string }[], columns: number): string[] {
  const room = columns - 7
  const rows: string[] = []
  let row = label
  let used = label.length
  for (const word of words) {
    if (used > label.length && used + 1 + word.width > room) {
      rows.push(row)
      row = ' '.repeat(label.length)
      used = label.length
    }
    row += `${used > label.length ? ' ' : ''}${word.text}`
    used += (used > label.length ? 1 : 0) + word.width
  }
  rows.push(row)

  return rows
}

// ── The script ───────────────────────────────────────────────────────────────

type Script = {
  path: string
  env: Record<string, string>
  redrawn?: string // when Claude Code next draws the status line; absent if no setting runs one
}

// The script is STATUSLINE_SCRIPT, else the statusline.sh the statusLine setting runs
// (here, a project's own copy), else the one tools/install.sh installs. It runs with the
// variables that setting's command gives it: were a STATUSLINE_CONFIG there left out, /sl
// would change a file the status line doesn't read.
async function findScript($: EngineInterface): Promise<Script> {
  const home = (await $.env.get('HOME')) ?? ''
  const project = (await $.env.get('CLAUDE_PROJECT_DIR')) || projectDir
  const expand = (word: string) =>
    word
      .replace(/^~(?=\/)/, () => home)
      .replace(/\$(?:HOME\b|\{HOME\})/g, () => home)
      .replace(/\$(?:CLAUDE_PROJECT_DIR\b|\{CLAUDE_PROJECT_DIR\})/g, () => project)
  const setting = await $.settings.read({ key: 'statusLine' }).catch(() => undefined)
  const words = shellWords(isRecord(setting) && typeof setting.command === 'string' ? setting.command : '')
  const every = isRecord(setting) && typeof setting.refreshInterval === 'number' ? setting.refreshInterval : 0
  const redrawn = words.length === 0 ? undefined : every > 0 ? `within ${every} s` : 'after the next reply'

  const env: Record<string, string> = {}
  for (const word of words) {
    const [, name, text = ''] = /^(STATUSLINE_\w+|XDG_CONFIG_HOME)=(.*)$/s.exec(word) ?? []
    if (name === undefined) continue
    const value = expand(text)
    // --set makes the folders its file needs, so a path half worked out would leave a stray one
    if (/[$`]/.test(value)) {
      throw new Error(
        `the statusLine command sets ${name} to ${text}, but /sl knows only ~, $HOME and` +
          ' $CLAUDE_PROJECT_DIR. Write the rest of it out there.',
      )
    }
    env[name] = value
  }

  const named = await $.env.get('STATUSLINE_SCRIPT')
  if (named) return { path: named, env, redrawn }
  const word = words.find(w => /(^|\/)statusline\.sh$/.test(w))
  if (word !== undefined) return { path: expand(word), env, redrawn }
  const configDir = (await $.env.get('CLAUDE_CONFIG_DIR')) || `${home}/.claude`

  return { path: `${configDir}/statusline.sh`, env, redrawn }
}

// A command's words, its quotes taken off: enough to find a script and its variables in it.
// The marks between two commands end a word, as a space does.
function shellWords(command: string): string[] {
  const words: string[] = []
  let word = ''
  let quote = ''
  let isInWord = false
  for (let i = 0; i < command.length; i++) {
    const c = command[i] ?? ''
    if (quote) {
      if (c === quote) quote = ''
      else if (c === '\\' && quote === '"' && i + 1 < command.length) word += command[++i]
      else word += c
    } else if (c === '"' || c === "'") {
      quote = c
      isInWord = true
    } else if (c === '\\' && i + 1 < command.length) {
      word += command[++i]
      isInWord = true
    } else if (/[\s;&|]/.test(c)) {
      if (isInWord) words.push(word)
      word = ''
      isInWord = false
    } else {
      word += c
      isInWord = true
    }
  }
  if (isInWord) words.push(word)

  return words
}

async function run($: EngineInterface, { path, env }: Script, args: readonly string[]) {
  const ran = await $.process.run(['bash', path, ...args], { env, timeoutMs: 15_000 })

  return { code: ran.exitCode, out: ran.stdout, err: ran.stderr.trim() }
}

async function read($: EngineInterface, script: Script): Promise<Config> {
  const listed = await run($, script, ['--json'])
  if (listed.code === 2) {
    throw new Error(`${script.path} predates /sl (it has no --json): install a newer one with tools/install.sh`)
  }
  if (listed.code !== 0) throw new Error(listed.err || `${script.path} --json exited ${listed.code}`)

  const config: unknown = JSON.parse(listed.out)
  if (!isConfig(config)) throw new Error(`${script.path} --json printed something other than its config`)

  return config
}

// Enough of it to tell the script's answer from another program's
function isConfig(value: unknown): value is Config {
  return (
    isRecord(value) &&
    typeof value.level === 'string' &&
    typeof value.layout === 'string' &&
    isRecord(value.show) &&
    isRecord(value.groups) &&
    [value.lines, value.segments, value.problems].every(list => Array.isArray(list))
  )
}
