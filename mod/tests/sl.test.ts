import type { On } from 'claude-code'
import { expect, test } from 'claude-code/testing'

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
  command?: string // the statusLine setting's command
  isMissing?: boolean // no script there
  exitCode?: number // every run of the script exits so, saying nothing
  onAsk?: (questions: unknown[]) => Promise<void> // while the dialog is up
}

// The engine and a statusline.sh at SCRIPT holding `start`; returns what ran and was asked
function engine(on: On, start: Cfg, { pick, extra = {}, command, isMissing, exitCode, onAsk }: Options = {}) {
  const cfg: Cfg = { ...start, show: { ...start.show } }
  const runs: string[][] = []
  const envs: Record<string, string>[] = [] // what each run was given beside the session's own
  const asked: Question[] = []
  const picks = pick === undefined ? [] : [pick].flat()
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('command.register', () => ({ value: { command: 'sl' } }))
  on('env.get', (_, e) => ({ value: e.name === 'HOME' ? '/home/u' : undefined }))
  on('settings.read', () => ({
    value: { statusLine: { type: 'command', command: command ?? `bash ${SCRIPT}` } },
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
    if (mode === '--json') stdout = json(cfg, extra)
    if (mode === '--list') stdout = 'the full table\n'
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

test('bare /sl offers every level and sets the pick', async ($, on) => {
  const { runs, asked } = engine(on, { show: {} }, { pick: 'lean' })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ran = await $.command.run(typed())

  expect(ran.text).toBe('lean (was full).')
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

test('a dismissed picker, or the level it has, changes nothing', async ($, on) => {
  const { runs } = engine(on, { level: 'standard', show: {} }, { pick: 'standard' })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect((await $.command.run(typed())).text).toBe('unchanged.')
  expect(sets(runs)).toEqual([])
})

test('a dismissed picker changes nothing', async ($, on) => {
  const { runs } = engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect((await $.command.run(typed())).text).toBe('unchanged.')
  expect(sets(runs)).toEqual([])
})

test('words typed under Other are read as arguments', async ($, on) => {
  const { runs } = engine(on, { show: {} }, { pick: 'hide cache' })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ran = await $.command.run(typed())

  expect(sets(runs)).toEqual([['cache=false']])
  expect(ran.text).toBe('full, hiding cache.')
})

test('levels, verbs and signs mix in one command, applied in one --set', async ($, on) => {
  const { runs } = engine(on, { show: { repo: true } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const ran = await $.command.run(typed('lean +cost -today reset repo show version'))

  expect(sets(runs)).toEqual([['level=lean', 'cost=true', 'today=false', 'repo=', 'version=true']])
  expect(ran.text).toBe(
    "lean (was full), showing cost and version, hiding today, repo back to the level's choice.",
  )
})

test('the layout takes a name the script lists, or default, and asks when bare', async ($, on) => {
  const { runs, asked } = engine(on, { layout: 'compact', show: {} }, { pick: 'default' })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('layout lines'))
  await $.command.run(typed('layout'))

  expect(sets(runs)).toEqual([['layout=lines'], ['layout=']])
  expect(asked[0]?.options.map(o => o.label)).toEqual(['lines', 'compact', 'columns', 'default'])
  expect((await $.command.run(typed('layout wide'))).text).toBe(
    'the layout is lines, compact, columns or default, not wide',
  )
})

test('a layout goes by its name alone too, but not after hide or reset', async ($, on) => {
  const { runs } = engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect((await $.command.run(typed('lean compact'))).text).toBe('lean (was full), compact layout (was lines).')
  await $.command.run(typed('show cost lines'))
  expect(sets(runs)).toEqual([['level=lean', 'layout=compact'], ['cost=true', 'layout=lines']])
  expect((await $.command.run(typed('hide columns'))).text).toBe('no columns here (/sl help)')
  expect((await $.command.run(typed('colums'))).text).toBe(
    'no colums here: did you mean columns? (/sl help)',
  )
  expect(sets(runs)).toHaveLength(2)
})

test('columns come with a note where the terminal may be too narrow for them', async ($, on) => {
  engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const wide = { ...typed('columns'), presentation: { ...VIEW, columns: 166 } }
  const note = "This terminal is 100 wide: under about 120, the level's own layout may show instead."

  expect((await $.command.run(typed('columns'))).text).toBe(`full, columns layout (was lines).\n${note}`)
  expect((await $.command.run(typed('columns'))).text).toBe(`full.\n${note}`) // asked again
  expect((await $.command.run(typed('hide cost'))).text).toBe('full, hiding cost.')
  await $.command.run(typed('lines'))
  expect((await $.command.run(wide)).text).toBe('full, columns layout (was lines).')
})

test('a script from before columns is named as such', async ($, on) => {
  const { runs, asked } = engine(on, { show: {} }, { extra: { layouts: undefined } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const outdated =
    'the installed statusline.sh has no columns layout: install a newer one with tools/install.sh'

  expect((await $.command.run(typed('columns'))).text).toBe(outdated)
  expect((await $.command.run(typed('layout columns'))).text).toBe(outdated)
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

  expect((await $.command.run(typed('show repo dir'))).text).toBe(
    'full, showing repo and dir.\nThe split layout has no place for repo.',
  )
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

  expect((await $.command.run(typed('split'))).text).toBe(
    'the installed statusline.sh has no split layout: install a newer one with tools/install.sh',
  )
})

test('the wording goes by its name, alone or after wording, and default takes it out', async ($, on) => {
  const { runs } = engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect((await $.command.run(typed('medium'))).text).toBe('full, medium wording (was long).')
  expect((await $.command.run(typed('lean short +cost'))).text).toBe(
    'lean (was full), short wording (was medium), showing cost.',
  )
  await $.command.run(typed('wording default'))
  expect(sets(runs)).toEqual([['wording=medium'], ['level=lean', 'wording=short', 'cost=true'], ['wording=']])
  expect((await $.command.run(typed('wording loud'))).text).toBe(
    'the wording is short, medium, long or default, not loud',
  )
  expect((await $.command.run(typed('hide short'))).text).toBe('no short here (/sl help)')
  expect((await $.command.run(typed('meduim'))).text).toBe('no meduim here: did you mean medium? (/sl help)')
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

test("a layout of one's own that has a wording's name goes first", async ($, on) => {
  const { runs } = engine(on, { show: {} }, { extra: { layouts: ['lines', 'compact', 'short'] } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('short'))
  await $.command.run(typed('wording short'))

  expect(sets(runs)).toEqual([['layout=short'], ['wording=short']])
})

test('a script from before the wordings is named as such, and listed without one', async ($, on) => {
  const { runs, asked } = engine(on, { show: {} }, { extra: { wording: undefined, wordings: undefined } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const outdated = 'the installed statusline.sh has one wording: install a newer one with tools/install.sh'

  const ways = ['short', 'wording', 'wording long', 'wording loud']
  const answers = await Promise.all(ways.map(args => $.command.run(typed(args))))
  expect(answers.map(({ text }) => text)).toEqual(ways.map(() => outdated))
  expect(asked).toEqual([])
  expect((await $.command.run(typed('hide cost'))).text).toBe('full, hiding cost.')
  expect(sets(runs)).toEqual([['cost=false']])
  const listed = (await $.command.run(typed('list'))).text ?? ''
  expect(listed.split('\n')[0]).toBe('full (the default) · lines layout · Loki off · ~/.config/claude-statusline/config.json')
})

test('a layout set in the file is reported when it changes', async ($, on) => {
  engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect((await $.command.run(typed('layout compact'))).text).toBe(
    'full, compact layout (was lines).',
  )
})

test("reset alone asks first, then clears every show key and the layout, not the wording", async ($, on) => {
  const { runs, asked, cfg } = engine(
    on,
    { layout: 'compact', wording: 'short', show: { cost: true, today: false } },
    { pick: 'Clear them' },
  )
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  await $.command.run(typed('reset'))

  expect(asked[0]?.question).toBe('Clear these, and let full decide? cost=true today=false layout=compact')
  expect(sets(runs)).toEqual([['cost=', 'today=', 'layout=']])
  expect(cfg).toEqual({ wording: 'short', show: {} })
})

test('a misspelling is named, with the nearest name, and nothing is set', async ($, on) => {
  const { runs } = engine(on, { show: {} })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect((await $.command.run(typed('hide cahce'))).text).toBe(
    'no cahce here: did you mean cache? (/sl help)',
  )
  expect((await $.command.run(typed('standrad'))).text).toBe(
    'no standrad here: did you mean standard? (/sl help)',
  )
  expect((await $.command.run(typed('hide'))).text).toBe(
    'hide what? A name follows it: /sl hide cache',
  )
  expect(sets(runs)).toEqual([])
})

test('/sl list names what each line shows and hides, in words', async ($, on) => {
  engine(on, { level: 'standard', show: { cost: false } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })
  const listed = (await $.command.run(typed('list'))).text ?? ''

  expect(listed.split('\n')).toEqual([
    'standard · lines layout · long wording · Loki off · ~/.config/claude-statusline/config.json',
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

  expect(ran.text).toBe(
    "full, showing cost.\nThis session's STATUSLINE_LEVEL decides its level, whatever the file says." +
      "\n⚠ config: unknown name 'cahce'",
  )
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

  expect((await $.command.run(typed('lean'))).text).toBe(
    `no script at ${SCRIPT}. Install it (tools/install.sh), or name it in STATUSLINE_SCRIPT.`,
  )
})

test("another program's answer is not taken for the script's", async ($, on) => {
  const { runs } = engine(on, { show: {} }, { extra: { segments: 'none' } })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect((await $.command.run(typed('lean'))).text).toBe(
    `${SCRIPT} --json printed something other than its config`,
  )
  expect(sets(runs)).toEqual([])
})

test('an old script without --json is named as such', async ($, on) => {
  engine(on, { show: {} }, { exitCode: 2 })
  await $.session.start({ cwd: '/p', surface: 'terminal', isInteractive: true })

  expect((await $.command.run(typed('lean'))).text).toBe(
    `${SCRIPT} predates /sl (it has no --json): install a newer one with tools/install.sh`,
  )
})
