import type { On } from 'claude-code'
import { expect, test, type TestBody } from 'claude-code/testing'

// Nothing sits beneath the mod in a test: these hooks stand for the engine. A fake
// statusline.sh answers --json, --list and --set from a config held here, and the
// question dialog answers with a pick.

type Cfg = { level?: string; layout?: string; wording?: string; show: Record<string, boolean> }

const SEGMENTS = [
  { name: 'dir', line: 'where', tier: 0 },
  { name: 'repo', line: 'where', tier: 2 },
  { name: 'model', line: 'session', tier: 0 },
  { name: 'version', line: 'session', tier: 1 },
  { name: 'context', line: 'usage', tier: 0 },
  { name: 'cost', line: 'usage', tier: 1 },
  { name: 'cache', line: 'usage', tier: 1 },
  { name: 'today', line: 'account', tier: 0 },
  { name: '5h', line: 'account', tier: 0 },
  { name: '5h.spend', line: 'account', tier: 1 },
]
const TIER: Record<string, number> = { minimal: 0, lean: 0, standard: 1, full: 3 }
const SCRIPT = '/home/u/.claude/statusline.sh'

function json(cfg: Cfg, extra: Record<string, unknown> = {}): string {
  const level = cfg.level ?? 'full'
  const top = TIER[level] ?? 3

  return JSON.stringify({
    config: '/home/u/.config/claude-statusline/config.json',
    exists: true,
    level,
    level_from: cfg.level ? 'config' : 'default',
    layout: cfg.layout ?? (top === 0 ? 'compact' : 'lines'),
    layout_from: cfg.layout ? 'config' : 'level',
    wording: cfg.wording ?? 'long',
    loki: null,
    show: cfg.show,
    levels: ['minimal', 'lean', 'standard', 'full'],
    layouts: ['lines', 'compact', 'columns'],
    wordings: ['short', 'medium', 'long'],
    lines: ['where', 'session', 'usage', 'account'],
    groups: { money: ['cost', 'today', '5h.spend'], limits: ['5h'] },
    segments: SEGMENTS.map(s => {
      const own = cfg.show[s.name]
      const at = s.tier === 0 ? 'lean' : s.tier === 1 ? 'standard' : 'full'

      return {
        name: s.name,
        line: s.line,
        tier: s.tier,
        at,
        shown: own ?? s.tier <= top,
        by: own === undefined ? null : s.name,
        note: null,
      }
    }),
    problems: [],
    ...extra,
  })
}

type Ran = { exitCode: number; stdout: string; stderr: string }
type Question = { question: string; options: { label: string; description: string }[] }
function isQuestion(value: unknown): value is Question {
  return typeof value === 'object' && value !== null && 'question' in value && 'options' in value
}
type Options = {
  pick?: string | string[] // what the question dialog answers, each time it is asked
  extra?: Record<string, unknown> // fields over --json's
  flaws?: Record<string, string[]> // the problems that come with a layout
  command?: string // the statusLine setting's command
  statusLine?: { refreshInterval?: number } | 'none' // the rest of that setting, or none at all
  refusal?: string // what --set says instead of setting anything
  script?: string // STATUSLINE_SCRIPT
  isMissing?: boolean // no script there
  exitCode?: number // every run of the script exits so, saying nothing
  onAsk?: (questions: unknown[]) => Promise<void> // while the dialog is up
}

// The engine and a statusline.sh at SCRIPT holding `start`; returns what ran and was asked
function engine(on: On, start: Cfg, options: Options = {}) {
  const { pick, extra = {}, flaws = {}, command, isMissing, exitCode, refusal, onAsk } = options
  const { statusLine = { refreshInterval: 10 }, script } = options
  const env: Record<string, string | undefined> = { HOME: '/home/u', STATUSLINE_SCRIPT: script }
  const cfg: Cfg = { ...start, show: { ...start.show } }
  const runs: string[][] = []
  const envs: Record<string, string>[] = [] // what each run was given beside the session's own
  const asked: Question[] = []
  const picks = pick === undefined ? [] : [pick].flat()
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('command.register', () => ({ value: { command: 'sl' } }))
  on('env.get', (_, e) => ({ value: env[e.name] }))
  on('settings.read', () => ({
    value:
      statusLine === 'none'
        ? {}
        : { statusLine: { type: 'command', command: command ?? `bash ${SCRIPT}`, ...statusLine } },
  }))
  on('fs.stat', () => {
    if (isMissing) throw new Error('stat failed: ENOENT')

    return { value: { kind: 'file' as const, size: 1, mtimeMs: 0, isLink: false } }
  })
  on('process.run', (_, e) => {
    const argv = [...e.argv]
    runs.push(argv)
    envs.push({ ...e.init?.env })
    if (exitCode !== undefined) return { value: done({ exitCode, stdout: '', stderr: '' }) }
    const [, , mode, ...ops] = argv
    let stdout = ''
    if (mode === '--json') stdout = json(cfg, { problems: flaws[cfg.layout ?? ''] ?? [], ...extra })
    if (mode === '--list') stdout = 'the full table\n'
    if (mode === '--set' && refusal) return { value: done({ exitCode: 1, stdout: '', stderr: `${refusal}\n` }) }
    if (mode === '--set') {
      for (const op of ops) {
        const [key = '', value = ''] = op.split('=')
        if (key === 'level' || key === 'layout' || key === 'wording') {
          if (value) cfg[key] = value
          else delete cfg[key]
        } else if (value) cfg.show[key] = value === 'true'
        else delete cfg.show[key]
      }
    }

    return { value: done({ exitCode: 0, stdout, stderr: '' }) }
  })
  // $.ui.ask raises a call of the AskUserQuestion tool: answered here, as the person
  on('tool.call', async (_, e) => {
    if (e.tool !== 'AskUserQuestion') return { deny: 'only questions here' }
    // The types CI checks with, from GitHub, leave out what each tool takes
    const questions = Array.isArray(e.questions) ? e.questions.filter(isQuestion) : []
    const [question] = questions
    if (question) asked.push(question)
    if (onAsk) await onAsk(questions)
    const answer = picks.length > 1 ? picks.shift() : picks[0]
    if (answer === undefined || !question) return { deny: 'dismissed' }

    return { result: { questions: e.questions, answers: { [question.question]: answer } } }
  })

  return { runs, envs, asked, cfg }
}

// /sl as typed at the prompt of a 100-column terminal
const VIEW = { isFullscreen: false, columns: 100 }
const typed = (args = '') => ({ command: 'sl', args, origin: { kind: 'composer' as const }, presentation: VIEW })
const done = (ran: Ran) => ({ ...ran, isStdoutTruncated: false, isStderrTruncated: false })
const sets = (runs: string[][]) => runs.filter(r => r[2] === '--set').map(r => r.slice(3))
const dialog = (questions: unknown[]) => ({ tool: 'AskUserQuestion', questions })
type Engine = Parameters<TestBody>[0]
const say = async ($: Engine, args = '') => (await $.command.run(typed(args))).text ?? ''
// The first line of the answer: what the command did
const did = async ($: Engine, args = '') => (await say($, args)).split('\n')[0]

test('bare /sl offers every level and sets the pick', async ($, on) => {
  const { runs, asked } = engine(on, { show: {} }, { pick: 'lean' })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ran = await $.command.run(typed())

  expect(ran.text).toBe(
    '✔ level lean (was full), layout compact (was lines)\n' +
      'Status line within 10 s: level lean · layout compact · wording long',
  )
  expect(ran.isTextDisplayOnly).toBe(true)
  expect(sets(runs)).toEqual([['level=lean']])
  const [question] = asked
  expect(question?.question).toBe('How much should the status line show? It shows full now.')
  expect(question?.options.map(o => o.label)).toEqual(['minimal', 'lean', 'standard', 'full'])
  expect(runs.every(r => r[0] === 'bash' && r[1] === SCRIPT)).toBe(true)
})

test('the dialog is drawn with each level described, its own questions alone', async ($, on) => {
  const drawn: unknown[][] = []
  on('ui.render', (_, e, next) => {
    if (e.component === 'AskUserQuestion') drawn.push(e.props.questions)

    return next(e)
  })
  const draw = async (questions: unknown[]) => {
    const ui = await $.ui.mount({
      plugin: 'statusline-levels',
      surface: 'terminal',
      component: 'AskUserQuestion',
      props: dialog(questions),
    })
    await ui.unmount()
  }
  engine(on, { show: {} }, { pick: 'lean', onAsk: draw })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(typed())
  const other = [{ question: 'Which one?', header: 'Other', multiSelect: false,
                   options: [{ label: 'lean', description: 'theirs' }, { label: 'b', description: '' }] }]
  await draw(other)

  const [ours, theirs] = drawn
  expect(ours).toHaveLength(1)
  expect(ours?.[0]).toMatchObject({
    options: [
      { description: 'One line: the model, the context, the rate limits and any warning.' },
      { description: 'The essentials of all four lines, packed into one or two.' },
      { description: 'All four lines without the extras, about 100 columns wide.' },
      { description: 'Everything, on all four lines. (now)' },
    ],
  })
  expect(theirs).toEqual(other)
})

test('picking the level it has confirms it', async ($, on) => {
  const { cfg } = engine(on, { level: 'standard', show: {} }, { pick: 'standard' })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($)).toBe(
    '✔ level standard (as before)\nStatus line now: level standard · layout lines · wording long',
  )
  expect(cfg).toEqual({ level: 'standard', show: {} })
})

test('a dismissed picker changes nothing', async ($, on) => {
  const { runs } = engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($)).toBe('Nothing changed.\nStatus line now: level full · layout lines · wording long')
  expect(sets(runs)).toEqual([])
})

test('words typed under Other are read as arguments', async ($, on) => {
  const { runs } = engine(on, { show: {} }, { pick: 'hide cache' })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ran = await $.command.run(typed())

  expect(sets(runs)).toEqual([['cache=false']])
  expect(ran.text).toBe('✔ hiding cache\nStatus line within 10 s: level full · layout lines · wording long · hiding cache')
})

test('levels, verbs and signs mix in one command, applied in one --set', async ($, on) => {
  const { runs } = engine(on, { show: { repo: true } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ran = await $.command.run(typed('lean +cost -today reset repo show version'))

  expect(sets(runs)).toEqual([['level=lean', 'cost=true', 'today=false', 'repo=', 'version=true']])
  expect(ran.text).toBe(
    '✔ level lean (was full), layout compact (was lines), showing cost and version, hiding today, ' +
      "repo back to the level's choice\n" +
      'Status line within 10 s: level lean · layout compact · wording long · showing version and cost · hiding today',
  )
})

test('the layout takes a name the script lists, or default, and asks when bare', async ($, on) => {
  const { runs, asked } = engine(on, { layout: 'compact', show: {} }, { pick: 'default' })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('layout lines'))
  await $.command.run(typed('layout'))

  expect(sets(runs)).toEqual([['layout=lines'], ['layout=']])
  expect(asked[0]?.options.map(o => o.label)).toEqual(['lines', 'compact', 'columns', 'default'])
  expect(await say($, 'layout wide')).toBe(
    '✘ Nothing changed: the layout is lines, compact, columns or default, not wide',
  )
})

test('a layout goes by its name alone too, but not after hide or reset', async ($, on) => {
  const { runs } = engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await did($, 'lean compact')).toBe('✔ level lean (was full), layout compact (was lines)')
  await $.command.run(typed('show cost lines'))
  expect(sets(runs)).toEqual([['level=lean', 'layout=compact'], ['cost=true', 'layout=lines']])
  expect(await say($, 'hide columns')).toBe('✘ Nothing changed: no columns here (/sl help)')
  expect(await say($, 'colums')).toBe('✘ Nothing changed: no colums here, did you mean columns? (/sl help)')
  expect(sets(runs)).toHaveLength(2)
})

test('columns come with a note where the terminal may be too narrow for them', async ($, on) => {
  engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const wide = { ...typed('columns'), presentation: { ...VIEW, columns: 166 } }
  const note = "This terminal is 100 wide: under about 120, the level's own layout may show instead."

  const now = 'level full · layout columns · wording long'

  expect(await say($, 'columns')).toBe(`✔ layout columns (was lines)\nStatus line within 10 s: ${now}\n${note}`)
  expect(await say($, 'columns')).toBe(`✔ layout columns (as before)\nStatus line now: ${now}\n${note}`)
  expect(await say($, 'hide cost')).toBe(`✔ hiding cost\nStatus line within 10 s: ${now} · hiding cost`)
  await $.command.run(typed('lines reset cost'))
  expect((await $.command.run(wide)).text).toBe(`✔ layout columns (was lines)\nStatus line within 10 s: ${now}`)
})

test('a script from before columns is named as such', async ($, on) => {
  const { runs, asked } = engine(on, { show: {} }, { extra: { layouts: undefined } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const outdated =
    '✘ Nothing changed: the installed statusline.sh has no columns layout: install a newer one with tools/install.sh'

  expect(await say($, 'columns')).toBe(outdated)
  expect(await say($, 'layout columns')).toBe(outdated)
  await $.command.run(typed('layout'))
  expect(asked[0]?.options.map(o => o.label)).toEqual(['lines', 'compact', 'default'])
  expect(sets(runs)).toEqual([])
})

// What a script from 1.2.0 on says, with a file of one's own beside its layouts
const NEWER = {
  layouts: ['lines', 'compact', 'columns', 'split', 'single', 'panel', 'budget', 'mine'],
  layouts_about: { lines: 'Four lines.', split: 'Two rows.', mine: 'Just what I need.' },
}

test('the layout picker comes in pages, with files of one\'s own first', async ($, on) => {
  const { runs, asked } = engine(
    on,
    { layout: 'split', show: {} },
    { pick: ['more…', 'more…', 'default'], extra: NEWER },
  )
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('layout'))

  expect(asked.map(({ options }) => options.map(o => o.label))).toEqual([
    ['mine', 'lines', 'compact', 'more…'],
    ['columns', 'split', 'single', 'more…'],
    ['panel', 'budget', 'default'],
  ])
  expect(asked.every(({ question }) => question === asked[0]?.question)).toBe(true)
  expect(sets(runs)).toEqual([['layout=']])
})

test('each layout is described as the script does, and the one it has marked', async ($, on) => {
  const drawn: unknown[] = []
  on('ui.render', (_, e, next) => {
    if (e.component === 'AskUserQuestion') drawn.push(...e.props.questions)

    return next(e)
  })
  const draw = async (questions: unknown[]) => {
    const ui = await $.ui.mount({
      plugin: 'statusline-levels',
      surface: 'terminal',
      component: 'AskUserQuestion',
      props: dialog(questions),
    })
    await ui.unmount()
  }
  engine(on, { layout: 'lines', show: {} }, { pick: 'mine', extra: NEWER, onAsk: draw })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('layout'))

  expect(drawn[0]).toMatchObject({
    question: 'How should the status line stand? Now: lines.',
    options: [
      { label: 'mine', description: 'Just what I need.' },
      { label: 'lines', description: 'Four lines. (now)' },
      { label: 'compact', description: 'The lines packed into as few as fit, ┃ between them.' },
      { label: 'more…', description: 'columns, split, single, panel, budget, default.' },
    ],
  })
})

test('a file of one\'s own goes by its name, as the script\'s layouts do', async ($, on) => {
  const { runs } = engine(on, { show: {} }, { extra: NEWER })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('mine'))
  await $.command.run(typed('lean split'))

  expect(sets(runs)).toEqual([['layout=mine'], ['level=lean', 'layout=split']])
})

test('says when the layout has no place for a name it now shows', async ($, on) => {
  const segments = [
    { name: 'dir', line: 'where', tier: 0, at: 'lean', shown: true, placed: true, by: null, note: null },
    { name: 'repo', line: 'where', tier: 2, at: 'full', shown: false, placed: false, by: null, note: null },
    { name: 'cost', line: 'usage', tier: 1, at: 'standard', shown: false, placed: true, by: 'cost', note: null },
    { name: '5h', line: 'account', tier: 0, at: 'lean', shown: false, placed: false, by: null, note: null },
    { name: '5h.spend', line: 'account', tier: 1, at: 'standard', shown: false, placed: false, by: null, note: null },
  ]
  engine(on, { layout: 'split', show: {} }, { extra: { ...NEWER, segments } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  const now = 'level full · layout split · wording long · showing dir and repo'
  const note = 'The split layout has no place for repo.'
  expect(await say($, 'show repo dir')).toBe(`✔ showing repo and dir\nStatus line within 10 s: ${now}\n${note}`)
  // Still so after a command about something else, since the answer says again that repo shows
  expect(await say($, 'layout split')).toBe(`✔ layout split (as before)\nStatus line now: ${now}\n${note}`)
  const listed = (await $.command.run(typed('list'))).text ?? ''
  expect(listed.split('\n').slice(1, -2)).toEqual([
    'where    dir',
    'session  (none)',
    'usage    (none)',
    '         hidden: cost*',
    'account  (none)',
    'not in split: repo 5h',
  ])
})

test('a script from before split is named as such', async ($, on) => {
  engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'split')).toBe(
    '✘ Nothing changed: the installed statusline.sh has no split layout: install a newer one with tools/install.sh',
  )
})

test('the wording goes by its name, alone or after wording, and default takes it out', async ($, on) => {
  const { runs } = engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await did($, 'medium')).toBe('✔ wording medium (was long)')
  expect(await did($, 'lean short +cost')).toBe(
    '✔ level lean (was full), layout compact (was lines), wording short (was medium), showing cost',
  )
  await $.command.run(typed('wording default'))
  expect(sets(runs)).toEqual([['wording=medium'], ['level=lean', 'wording=short', 'cost=true'], ['wording=']])
  expect(await say($, 'wording loud')).toBe(
    '✘ Nothing changed: the wording is short, medium, long or default, not loud',
  )
  expect(await say($, 'hide short')).toBe('✘ Nothing changed: no short here (/sl help)')
  expect(await say($, 'meduim')).toBe('✘ Nothing changed: no meduim here, did you mean medium? (/sl help)')
  expect(sets(runs)).toHaveLength(3)
})

test('the wording is asked for when bare, each with an example', async ($, on) => {
  const drawn: unknown[] = []
  on('ui.render', (_, e, next) => {
    if (e.component === 'AskUserQuestion') drawn.push(...e.props.questions)

    return next(e)
  })
  const draw = async (questions: unknown[]) => {
    const ui = await $.ui.mount({
      plugin: 'statusline-levels',
      surface: 'terminal',
      component: 'AskUserQuestion',
      props: dialog(questions),
    })
    await ui.unmount()
  }
  const { runs } = engine(on, { wording: 'medium', show: {} }, { pick: 'short', onAsk: draw })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('wording'))

  expect(sets(runs)).toEqual([['wording=short']])
  expect(drawn[0]).toMatchObject({
    question: 'How should the status line be worded? Now: medium.',
    options: [
      { label: 'long', description: '5-hour limit 31% · resets in 4h20m, and shorter where a row has no room for that.' },
      { label: 'medium', description: '5h limit 31% · resets 4h20m, and shorter where a row has no room for that. (now)' },
      { label: 'short', description: '5h:31%(4h20m), however wide the terminal.' },
    ],
  })
})

test("a layout of one's own that has a level's or a wording's name goes first", async ($, on) => {
  const { runs } = engine(on, { show: {} }, { extra: { layouts: ['lines', 'compact', 'short', 'lean'] } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('short'))
  await $.command.run(typed('wording short'))
  await $.command.run(typed('lean'))
  await $.command.run(typed('level lean'))

  expect(sets(runs)).toEqual([['layout=short'], ['wording=short'], ['layout=lean'], ['level=lean']])
})

test('a script from before the wordings is named as such, and listed without one', async ($, on) => {
  const { runs, asked } = engine(on, { show: {} }, { extra: { wording: undefined, wordings: undefined } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const outdated =
    '✘ Nothing changed: the installed statusline.sh has one wording: install a newer one with tools/install.sh'

  const ways = ['short', 'wording', 'wording long', 'wording loud']
  const answers = await Promise.all(ways.map(args => $.command.run(typed(args))))
  expect(answers.map(({ text }) => text)).toEqual(ways.map(() => outdated))
  expect(asked).toEqual([])
  expect(await say($, 'hide cost')).toBe(
    '✔ hiding cost\nStatus line within 10 s: level full · layout lines · hiding cost',
  )
  expect(sets(runs)).toEqual([['cost=false']])
  const listed = (await $.command.run(typed('list'))).text ?? ''
  expect(listed.split('\n')[0]).toBe(
    'level full (the default) · layout lines · Loki off · ~/.config/claude-statusline/config.json',
  )
})

test('a layout set in the file is reported when it changes', async ($, on) => {
  engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await did($, 'layout compact')).toBe('✔ layout compact (was lines)')
})

test("reset alone asks first, then clears every show key and the layout, not the wording", async ($, on) => {
  const { runs, asked, cfg } = engine(
    on,
    { layout: 'compact', wording: 'short', show: { cost: true, today: false } },
    { pick: 'Clear them' },
  )
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  expect(await say($, 'reset')).toBe(
    "✔ layout lines (was compact), cost and today back to the level's choice\n" +
      'Status line within 10 s: level full · layout lines · wording short',
  )

  expect(asked[0]?.question).toBe('Clear these, and let full decide? cost=true today=false layout=compact')
  expect(sets(runs)).toEqual([['cost=', 'today=', 'layout=']])
  expect(cfg).toEqual({ wording: 'short', show: {} })
})

test('a misspelling is named, with the nearest name, and nothing is set', async ($, on) => {
  const { runs } = engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'hide cahce')).toBe('✘ Nothing changed: no cahce here, did you mean cache? (/sl help)')
  expect(await say($, 'standrad')).toBe('✘ Nothing changed: no standrad here, did you mean standard? (/sl help)')
  expect(await say($, 'hide')).toBe('✘ Nothing changed: hide what? A name follows it: /sl hide cache')
  expect(sets(runs)).toEqual([])
})

test('/sl list names what each line shows and hides, in words', async ($, on) => {
  engine(on, { level: 'standard', show: { cost: false } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const listed = (await $.command.run(typed('list'))).text ?? ''

  expect(listed.split('\n')).toEqual([
    'level standard · layout lines · wording long · Loki off · ~/.config/claude-statusline/config.json',
    'where    dir',
    '         hidden: repo',
    'session  model version',
    'usage    context cache',
    '         hidden: cost*',
    'account  today 5h 5h.spend',
    'groups   money: cost today 5h.spend · limits: 5h',
    '*: a show key decided · /sl show <name> · /sl hide <name> · /sl help',
  ])
  expect((await $.command.run(typed('list all'))).text).toBe('the full table')
})

test('notes what overrides the file, and what is wrong in it', async ($, on) => {
  engine(on, { show: {} }, {
    extra: { level_from: 'STATUSLINE_LEVEL', problems: ["config: unknown name 'cahce'"] },
  })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ran = await $.command.run(typed('show cost'))

  const now = 'level full (from STATUSLINE_LEVEL) · layout lines · wording long · showing cost'
  expect(ran.text).toBe(`✔ showing cost\nStatus line within 10 s: ${now}\n⚠ config: unknown name 'cahce'`)
})

test('finds the project copy the statusLine setting runs', async ($, on) => {
  const { runs } = engine(on, { show: {} }, { command: 'bash "$CLAUDE_PROJECT_DIR/statusline.sh"' })
  await $.session.start({ cwd: '/work/repo', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('lean'))

  expect([...new Set(runs.map(r => r[1]))]).toEqual(['/work/repo/statusline.sh'])
})

// Each command with what it gives the script. A variable that isn't the script's is left
// out, as PATH is here: /sl finds bash on Claude Code's own PATH.
const GIVES: [command: string, script: string, env: Record<string, string>][] = [
  [`STATUSLINE_CONFIG=~/alt.json bash ${SCRIPT}`, SCRIPT, { STATUSLINE_CONFIG: '/home/u/alt.json' }],
  [
    'export STATUSLINE_CONFIG="$HOME/my config.json"; bash ~/.claude/statusline.sh',
    SCRIPT,
    { STATUSLINE_CONFIG: '/home/u/my config.json' },
  ],
  [
    'env STATUSLINE_LEVEL=lean XDG_CONFIG_HOME=${CLAUDE_PROJECT_DIR}/.config bash $CLAUDE_PROJECT_DIR/statusline.sh',
    '/work/repo/statusline.sh',
    { STATUSLINE_LEVEL: 'lean', XDG_CONFIG_HOME: '/work/repo/.config' },
  ],
  ['PATH=/opt/homebrew/bin:$PATH bash ~/.claude/statusline.sh', SCRIPT, {}],
]
for (const [command, script, env] of GIVES) {
  test(`runs the script as the status line does: ${command}`, async ($, on) => {
    const { runs, envs } = engine(on, { show: {} }, { command })
    await $.session.start({ cwd: '/work/repo', surface: 'terminal', isInteractive: true })
    await $.command.run(typed('lean'))

    expect(runs.map(r => r.slice(1, 3))).toEqual([[script, '--json'], [script, '--set'], [script, '--json']])
    expect(envs).toEqual([env, env, env])
  })
}

// --set makes the folders its file needs, so a path half worked out would leave a stray one
for (const value of ['$HOMEBREW_PREFIX/sl.json', '$(dirname "$0")/sl.json', '`pwd`/sl.json']) {
  test(`a config path /sl can't work out stops it: ${value}`, async ($, on) => {
    const { runs } = engine(on, { show: {} }, { command: `STATUSLINE_CONFIG=${value} bash ${SCRIPT}` })
    await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
    const said = (await $.command.run(typed('lean'))).text ?? ''

    expect(said).toContain(`sets STATUSLINE_CONFIG to ${value.split(' ')[0]}, `)
    expect(runs).toEqual([])
  })
}

test('says how to fix a missing or too old script', async ($, on) => {
  engine(on, { show: {} }, { isMissing: true })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'lean')).toBe(
    `✘ no script at ${SCRIPT}. Install it (tools/install.sh), or name it in STATUSLINE_SCRIPT.`,
  )
})

test("another program's answer is not taken for the script's", async ($, on) => {
  const { runs } = engine(on, { show: {} }, { extra: { segments: 'none' } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'lean')).toBe(`✘ ${SCRIPT} --json printed something other than its config`)
  expect(sets(runs)).toEqual([])
})

test('an old script without --json is named as such', async ($, on) => {
  engine(on, { show: {} }, { exitCode: 2 })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'lean')).toBe(
    `✘ ${SCRIPT} predates /sl (it has no --json): install a newer one with tools/install.sh`,
  )
})

// ── Being sure of a command: the answer says what was asked for, what is so now, and when it shows

test('what was so already is confirmed as well', async ($, on) => {
  engine(on, { layout: 'columns', show: { today: false } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const now = 'Status line now: level full · layout columns · wording long · hiding today'

  expect(await say($, 'wording long')).toBe(`✔ wording long (as before)\n${now}`)
  expect(await say($, 'full')).toBe(`✔ level full (as before)\n${now}`)
  expect(await say($, 'hide today')).toBe(`✔ still hiding today\n${now}`)
  expect(await say($, 'reset cost')).toBe(`✔ cost still the level's choice\n${now}`)
  // Asked for twice in one command, the last word on it counts, as it does for --set
  expect(await did($, 'medium long +cost')).toBe('✔ wording long (as before), showing cost')
  expect(await did($, '+cost -today +version')).toBe('✔ showing version, still showing cost, still hiding today')
})

test('how everything stands comes in the same order each time, names as on the status line', async ($, on) => {
  engine(on, { show: { '5h': false, money: true, usage: false } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  const answer = await say($, 'short show version repo hide cache')
  expect(answer.split('\n')).toEqual([
    '✔ wording short (was long), showing version and repo, hiding cache',
    'Status line within 10 s: level full · layout lines · wording short · ' +
      'showing money, repo and version · hiding usage, cache and 5h',
  ])
})

test('says when the status line follows, as its setting has it drawn again', async ($, on) => {
  engine(on, { show: {} }, { statusLine: { refreshInterval: 3 } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'short')).toContain('\nStatus line within 3 s: ')
  expect(await say($, 'short')).toContain('\nStatus line now: ')
})

test('without a refreshInterval, the status line follows after the next reply', async ($, on) => {
  engine(on, { show: {} }, { statusLine: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'short')).toContain('\nStatus line after the next reply: ')
})

// The script that STATUSLINE_SCRIPT names, and the installed one behind a command of one's own
const ELSEWHERE: Options[] = [{ script: '/work/new.sh' }, { command: 'bash ~/bin/line.sh' }]
for (const options of ELSEWHERE) {
  test(`the time is the setting's, wherever the script is: ${JSON.stringify(options)}`, async ($, on) => {
    const { runs } = engine(on, { show: {} }, options)
    await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

    expect(await say($, 'short')).toContain('\nStatus line within 10 s: ')
    expect(runs[0]?.[1]).toBe(options.script ?? SCRIPT)
  })
}

test('with no status line set up, says nothing of one', async ($, on) => {
  engine(on, { show: {} }, { statusLine: 'none' })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'short')).toBe(
    '✔ wording short (was long)\nSettings now: level full · layout lines · wording short',
  )
})

test('a level that STATUSLINE_LEVEL overrides gets no ✔', async ($, on) => {
  const { runs } = engine(on, { show: {} }, {
    extra: { level: 'full', level_from: 'STATUSLINE_LEVEL', layout: 'lines' },
  })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const saved = '⚠ level lean is saved, but STATUSLINE_LEVEL keeps this session at full'

  expect(await did($, 'lean')).toBe(saved)
  expect((await say($, 'lean -cost')).split('\n').slice(0, 2)).toEqual(['✔ hiding cost', saved])
  expect(await did($, 'level default')).toBe(
    '⚠ level default is saved, but STATUSLINE_LEVEL keeps this session at full',
  )
  expect(sets(runs)).toHaveLength(3)
})

test('a layout with a mistake in its file gets no ✔', async ($, on) => {
  const flaw = 'layout mine: not valid JSON'
  engine(on, { show: {} }, { extra: { layouts: NEWER.layouts }, flaws: { mine: [flaw] } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'mine')).toBe(
    `⚠ layout mine (was lines)\nStatus line within 10 s: level full · layout mine · wording long\n⚠ ${flaw}`,
  )
  // Still named after the next command, whose own ✔ it doesn't take
  expect(await say($, 'short')).toBe(
    `✔ wording short (was long)\nStatus line within 10 s: level full · layout mine · wording short\n⚠ ${flaw}`,
  )
})

test('what the script does not report back as set gets no ✔', async ($, on) => {
  engine(on, { show: {} }, { extra: { layout: 'lines' } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'compact')).toBe(
    '⚠ layout compact did not take: it is lines\nStatus line now: level full · layout lines · wording long',
  )
})

test('nor does a name', async ($, on) => {
  engine(on, { show: {} }, { extra: { show: { cost: true } } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const now = 'Status line now: level full · layout lines · wording long · showing cost'

  expect(await say($, 'show today hide cost')).toBe(`⚠ show today did not take\n⚠ hide cost did not take\n${now}`)
})

test('when --set refuses, says that nothing changed, and why', async ($, on) => {
  const refusal = 'statusline.sh: /c.json: not valid JSON; fix or remove it first'
  engine(on, { show: {} }, { refusal })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'lean')).toBe(`✘ Nothing changed: ${refusal}`)
})

// Each would once set something else than it says, or only a part of it
const REFUSED: [args: string, why: string][] = [
  ['hide lean', 'no lean here (/sl help)'],
  ['reset full', 'no full here (/sl help)'],
  ['hide layout', 'no layout here (/sl help)'],
  ['lean show', 'show what? A name follows it: /sl show cache'],
  ['lean reset', 'reset what? A name follows it: /sl reset cache'],
  ['show hide cost', 'show what? A name follows it: /sl show cache'],
  ['hide +cost', 'hide what? A name follows it: /sl hide cache'],
]
for (const [args, why] of REFUSED) {
  test(`passes over no word of a command: /sl ${args}`, async ($, on) => {
    const { runs } = engine(on, { show: {} })
    await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

    expect(await say($, args)).toBe(`✘ Nothing changed: ${why}`)
    expect(sets(runs)).toEqual([])
  })
}

test('a level, a layout and a wording can follow the names of a verb', async ($, on) => {
  const { runs } = engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('hide today lean'))
  await $.command.run(typed('reset today columns short'))
  await $.command.run(typed('show lean'))

  expect(sets(runs)).toEqual([['today=false', 'level=lean'], ['today=', 'layout=columns', 'wording=short'], ['level=lean']])
})

test('what comes before a question is set together with its answer', async ($, on) => {
  const { runs } = engine(on, { show: {} }, { pick: 'compact' })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await did($, 'short layout')).toBe('✔ layout compact (was lines), wording short (was long)')
  expect(sets(runs)).toEqual([['wording=short', 'layout=compact']])
})

test('a question called off calls off what came before it too', async ($, on) => {
  const { runs } = engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await did($, 'short layout')).toBe('Nothing changed.')
  expect(sets(runs)).toEqual([])
})

test('level goes before a level, as layout and wording do before theirs', async ($, on) => {
  const { runs, asked } = engine(on, { level: 'lean', show: {} }, { pick: 'standard' })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await did($, 'level full')).toBe('✔ level full (was lean), layout lines (was compact)')
  expect(await did($, 'level')).toBe('✔ level standard (was full)')
  expect(asked.map(({ question }) => question)).toEqual(['How much should the status line show? It shows full now.'])
  expect(await did($, 'level default')).toBe('✔ level full (was standard)')
  expect(await say($, 'level wide')).toBe(
    '✘ Nothing changed: the level is minimal, lean, standard, full or default, not wide',
  )
  expect(sets(runs)).toEqual([['level=full'], ['level=standard'], ['level=']])
})

test('reset takes the settings as well as names', async ($, on) => {
  const { cfg } = engine(on, { level: 'lean', layout: 'columns', wording: 'short', show: { cost: true } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await did($, 'reset cost layout wording level')).toBe(
    "✔ level full (was lean), layout lines (was columns), wording long (was short), cost back to the level's choice",
  )
  expect(cfg).toEqual({ show: {} })
})

test('with nothing to reset, says so', async ($, on) => {
  const { runs, asked } = engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect(await say($, 'reset')).toBe(
    'Nothing changed: nothing to reset, full decides everything.\n' +
      'Status line now: level full · layout lines · wording long',
  )
  expect(asked).toEqual([])
  expect(sets(runs)).toEqual([])
})
