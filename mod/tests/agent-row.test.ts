import type { On, RenderPropsOf, RenderSurface } from 'claude-code'
import type { Engine } from 'claude-code/testing'
import { expect, mock, test } from 'claude-code/testing'

type Row = RenderPropsOf['AgentRow']

const NOW = Date.UTC(2026, 11, 25, 12)

// An agent as Claude Code 2.1.358 hands it over, 65 seconds into its work
const AGENT: Row = {
  id: 'a1',
  name: 'scout',
  type: 'Explore',
  kind: 'local_agent',
  description: 'Find the retry logic',
  label: 'Reading the tests',
  status: 'running',
  taskStatus: 'running',
  startTime: NOW - 65_000,
  cwd: '/p',
  model: 'claude-haiku-5-5',
  contextWindowSize: 1_000_000,
  tokenCount: 33_100,
  tokenSamples: [0, 20_000, 25_000, 33_100],
  lastRequest: { at: NOW - 5_000, model: 'claude-haiku-5-5', effort: 'medium', cacheTtl: '5m' },
  cost: { usd: 0.0412 },
  hasRow: true,
  rowIds: ['a1'],
  isHidden: false,
}
// The README shows this row, and tests/test_readme.py looks for it here
const SHOWN =
  'scout · Haiku 5.5 medium · ↓33k tok (ctx ≤4% of 1M) · +1.3k/s · $0.04 · 1m05s │ Reading the tests'

// What the plugin hands Claude Code to draw as the row, if it hands it anything
async function body($: Engine, on: On, agent: Partial<Row> = {}, surface: RenderSurface = 'terminal') {
  const bodies: (string | undefined)[] = []
  mock.clock(on, { now: NOW })
  on('ui.render', { component: 'AgentRow' }, (_, e, next) => {
    bodies.push(e.props.body)

    return next(e)
  })
  const draw = async (props: Row) => {
    const ui = await $.ui.mount({ plugin: 'statusline-levels', surface, component: 'AgentRow', props })
    await ui.unmount()

    return bodies.at(-1)
  }

  return { first: await draw({ ...AGENT, ...agent }), draw: (more: Partial<Row>) => draw({ ...AGENT, ...more }) }
}
// Its words, without the styles
const plain = (text = '(none)') => text.replaceAll(/\p{Cc}\[\d+m/gu, '')

test('a running agent shows its figures, then what it is doing', async ($, on) => {
  const { first } = await body($, on)

  expect(plain(first)).toBe(SHOWN)
})

test('an agent that has just started shows what there is', async ($, on) => {
  const { first } = await body($, on, {
    name: undefined,
    startTime: NOW,
    tokenCount: 0,
    tokenSamples: [0],
    lastRequest: undefined,
    cost: { usd: 0 },
    label: AGENT.description,
  })

  expect(plain(first)).toBe('Explore · Haiku 5.5 · 0s │ Find the retry logic')
})

test('one that is not running says what it is instead, and no longer grows', async ($, on) => {
  const { first, draw } = await body($, on, { status: 'waiting', taskStatus: 'completed' })

  expect(plain(first)).toBe(
    'scout · Haiku 5.5 medium · ↓33k tok (ctx ≤4% of 1M) · $0.04 · 1m05s · waiting │ Reading the tests',
  )
  expect(plain(await draw({ status: 'idle' }))).toContain(' · 1m05s · idle │ ')
})

test('the effort is the one that was sent, not the one that was set', async ($, on) => {
  const sent = { at: NOW, model: 'claude-opus-5-6' }
  const { first, draw } = await body($, on, { effort: 'max', lastRequest: { ...sent, effort: 'high' } })

  expect(plain(first)).toContain(' · Haiku 5.5 high · ')
  expect(plain(await draw({ effort: 'max', lastRequest: sent }))).toContain(' · Haiku 5.5 · ')
  expect(plain(await draw({ effort: 'max', lastRequest: undefined }))).toContain(' · Haiku 5.5 max · ')
  expect(plain(await draw({ effort: 42, lastRequest: undefined }))).toContain(' · Haiku 5.5 42 · ')
})

const MODELS = {
  'claude-opus-5-6': 'Opus 5.6',
  'claude-sonnet-4-20250514': 'Sonnet 4',
  'claude-haiku-4-5-20251001': 'Haiku 4.5',
  'us.anthropic.claude-opus-5-6-v1:0': 'Opus 5.6',
  'llama-9': 'llama-9', // a gateway's own
}
for (const [model, name] of Object.entries(MODELS)) {
  test(`the model ${model} goes by ${name}`, async ($, on) => {
    const { first } = await body($, on, { model })

    expect(plain(first)).toStartWith(`scout · ${name} medium · `)
  })
}

test('an agent whose model is not known shows the rest', async ($, on) => {
  const { first } = await body($, on, { model: undefined, contextWindowSize: undefined })

  expect(plain(first)).toStartWith('scout · ↓33k tok · +1.3k/s')
})

test('the context is said to be no emptier than it may be, and no fuller than full', async ($, on) => {
  const { first, draw } = await body($, on, { tokenCount: 1 })

  expect(plain(first)).toContain(' · ↓1 tok (ctx ≤1% of 1M) · ')
  expect(plain(await draw({ tokenCount: 50_000 }))).toContain(' · ↓50k tok (ctx ≤5% of 1M) · ')
  expect(plain(await draw({ tokenCount: 50_001 }))).toContain(' · ↓50k tok (ctx ≤6% of 1M) · ')
  expect(plain(await draw({ tokenCount: 1_250_000, contextWindowSize: 200_000 }))).toContain(
    ' · ↓1.2M tok (ctx ≤100% of 200k) · ',
  )
  expect(plain(await draw({ tokenCount: 4_390, contextWindowSize: undefined }))).toContain(' · ↓4.3k tok · ')
})

test('the rate starts at the first answer, and a figure too small to show is left out', async ($, on) => {
  const { first, draw } = await body($, on, { tokenSamples: [0, 33_100] })

  expect(plain(first)).not.toContain('/s')
  expect(plain(await draw({ tokenSamples: [33_100, 33_104] }))).not.toContain('/s')
  expect(plain(await draw({ tokenSamples: [33_100, 33_105] }))).toContain(' · +1/s · ')
  expect(plain(await draw({ tokenSamples: [90_000, 33_100] }))).not.toContain('/s') // compacted
  expect(plain(await draw({ cost: { usd: 0.0049 } }))).not.toContain('$')
  expect(plain(await draw({ cost: { usd: 0.005 } }))).toContain(' · $0.01 · ')
  expect(plain(await draw({ cost: undefined }))).not.toContain('$')
})

// From the widest panel that leaves a part out to the narrowest that still shows the next
const NARROW = {
  110: 'scout · Haiku 5.5 medium · ↓33k tok (ctx ≤4% of 1M) · +1.3k/s · $0.04 · 1m05s',
  109: 'scout · Haiku 5.5 medium · ↓33k tok (ctx ≤4% of 1M) · $0.04 · 1m05s',
  100: 'scout · Haiku 5.5 medium · ↓33k tok (ctx ≤4% of 1M) · $0.04 · 1m05s',
  99: 'scout · Haiku 5.5 medium · ↓33k tok · $0.04 · 1m05s',
  84: 'scout · Haiku 5.5 medium · ↓33k tok · $0.04 · 1m05s',
  83: 'scout · Haiku 5.5 · ↓33k tok · $0.04 · 1m05s',
  77: 'scout · Haiku 5.5 · ↓33k tok · $0.04 · 1m05s',
  76: 'scout · Haiku 5.5 · ↓33k tok · 1m05s',
  20: 'scout · Haiku 5.5 · ↓33k tok · 1m05s',
}
for (const [columns, figures] of Object.entries(NARROW)) {
  test(`with ${columns} columns, 30 are for what the agent is doing`, async ($, on) => {
    const label = 'Searching the tests for retry logic'
    const { first } = await body($, on, { columns: Number(columns), label })

    expect(plain(first)).toBe(`${figures} │ ${label}`)
  })
}

test('a short label leaves the figures more room', async ($, on) => {
  const { first, draw } = await body($, on, { label: 'Testing', columns: 87 })

  expect(plain(first)).toContain(' · +1.3k/s · ')
  expect(plain(await draw({ label: 'Testing', columns: 86 }))).not.toContain('/s')
})

test('time is given in its two largest units', async ($, on) => {
  const { first, draw } = await body($, on, { startTime: NOW - 59_900 })

  expect(plain(first)).toContain(' · 59s │ ')
  expect(plain(await draw({ startTime: NOW - 60_000 }))).toContain(' · 1m00s │ ')
  expect(plain(await draw({ startTime: NOW - 3_599_000 }))).toContain(' · 59m59s │ ')
  expect(plain(await draw({ startTime: NOW - 3_600_000 }))).toContain(' · 1h00m │ ')
  expect(plain(await draw({ startTime: NOW - 3_725_000 }))).toContain(' · 1h02m │ ')
  expect(plain(await draw({ startTime: NOW + 2_000 }))).toContain(' · 0s │ ') // the clock was set back
})

test('the text of others is one line, and brings no escapes', async ($, on) => {
  const { first } = await body($, on, {
    name: 'sc\u001bout',
    model: 'll\u0007ama',
    label: ' Reading\r\nthe\tlog \u001b[31mred\u009b0m\u0000 ',
  })

  expect(plain(first)).toStartWith('scout · llama medium · ')
  expect(plain(first)).toEndWith(' │ Reading the log [31mred0m')
})

test('each part has its color', async ($, on) => {
  const { first, draw } = await body($, on, { status: 'idle', lastRequest: { at: NOW, model: '', effort: 'max' } })
  const dot = ' \u001b[2m·\u001b[0m '

  expect(first).toBe(
    [
      '\u001b[1mscout\u001b[0m',
      '\u001b[34mHaiku 5.5\u001b[0m \u001b[31mmax\u001b[0m',
      '↓33k tok (ctx ≤4% of 1M)',
      '$0.04',
      '\u001b[36m1m05s\u001b[0m',
      '\u001b[2midle\u001b[0m \u001b[2m│\u001b[0m Reading the tests',
    ].join(dot),
  )
  // High has none, like the cost: white could not be read on a light background
  expect(await draw({ lastRequest: { at: NOW, model: '', effort: 'high' } })).toContain(
    '\u001b[34mHaiku 5.5\u001b[0m high \u001b[2m·\u001b[0m',
  )
})

test('a row that the subagentStatusLine setting draws, or hides, is left to it', async ($, on) => {
  const { first, draw } = await body($, on, { body: 'theirs' })

  expect(first).toBe('theirs')
  expect(await draw({ body: '' })).toBe('')
})

for (const surface of ['desktop', 'vscode', 'mobile'] as const) {
  test(`the rows of ${surface} are left as they are`, async ($, on) => {
    const { first } = await body($, on, {}, surface)

    expect(first).toBeUndefined()
  })
}

test('turned off, every row is left as it is', { options: { agent_rows: false } }, async ($, on) => {
  const { first } = await body($, on)

  expect(first).toBeUndefined()
})
