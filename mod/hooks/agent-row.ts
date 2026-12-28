import type { RenderPropsOf } from 'claude-code'

type Agent = RenderPropsOf['AgentRow']

// An agent's row in the agent panel, as the text that stands after Claude Code's own bullet:
//   name · model effort · ↓tokens (ctx ≤N% of window) · +rate/s · cost · elapsed · status │ doing
// A part with nothing to say is left out. Claude Code cuts a row too long for the panel at its
// right edge, with an … of its own.

// What gives way in a narrow panel, from the first to the last, for DOING columns of what the
// agent is doing
const SPARE = ['rate', 'share', 'effort', 'cost'] as const
type Shown = ReadonlySet<(typeof SPARE)[number]>
const DOING = 30

const BOLD = 1
const DIM = 2
const RED = 31
const GREEN = 32
const YELLOW = 33
const BLUE = 34
const CYAN = 36
const EFFORT: Record<string, number> = { max: RED, xhigh: YELLOW, medium: GREEN, low: GREEN }

const SAMPLE_SECONDS = 5 // from one of tokenSamples' readings to the next

// Without a code, text takes the color around it. There is no white, which a light background
// swallows.
const ansi = (code: number | undefined, text: string) =>
  code === undefined ? text : `\u001b[${code}m${text}\u001b[0m`
const width = (text: string) => text.replace(/\p{Cc}\[\d+m/gu, '').length
const twoDigits = (n: number) => `${n}`.padStart(2, '0')

export function agentRow(agent: Agent, now: number): string {
  const doing = clean(agent.label || agent.description)
  const room = (agent.columns ?? Infinity) - ' │ '.length - Math.min(doing.length, DOING)
  const shown = new Set(SPARE)
  for (const spare of SPARE) {
    if (width(figures(agent, now, shown)) <= room) break
    shown.delete(spare)
  }
  const row = figures(agent, now, shown)

  return doing ? `${row} ${ansi(DIM, '│')} ${doing}` : row
}

function figures(agent: Agent, now: number, shown: Shown): string {
  const isRunning = agent.status === 'running'
  const rate = isRunning && shown.has('rate') ? growth(agent.tokenSamples) : 0
  const usd = shown.has('cost') ? (agent.cost?.usd ?? 0) : 0
  const parts = [
    ansi(BOLD, clean(agent.name || agent.type)),
    model(agent, shown),
    tokens(agent, shown),
    rate >= 1 ? ansi(YELLOW, `+${short(rate)}/s`) : '',
    usd >= 0.005 ? `$${usd.toFixed(2)}` : '',
    ansi(CYAN, duration(now - agent.startTime)),
    isRunning ? '' : ansi(DIM, agent.status),
  ]

  return parts.filter(Boolean).join(` ${ansi(DIM, '·')} `)
}

// "claude-opus-5-6" is Opus 5.6; any other id is shown as it is. The effort is the one its last
// request was sent with, since a model may cap what was set for the agent, or take none.
function model({ model: id = '', effort, lastRequest }: Agent, shown: Shown): string {
  if (!id) return ''
  const [, family = '', version = ''] = /claude-([a-z]+)-(\d+(?:-\d(?!\d))?)/.exec(id) ?? []
  const name = family ? `${family.charAt(0).toUpperCase()}${family.slice(1)} ${version.replace('-', '.')}` : clean(id)
  const sent = lastRequest ? lastRequest.effort : effort
  if (sent === undefined || !shown.has('effort')) return ansi(BLUE, name)

  return `${ansi(BLUE, name)} ${ansi(EFFORT[sent], `${sent}`)}`
}

// tokenCount is the latest request's input and all of the agent's output so far, part of which
// that input holds already. So its share of the window is the most the context can be.
function tokens({ contextWindowSize: size = 0, tokenCount: count }: Agent, shown: Shown): string {
  if (count <= 0) return ''
  if (size <= 0 || !shown.has('share')) return `↓${short(count)} tok`
  const share = Math.min(100, Math.ceil((count * 100) / size))

  return `↓${short(count)} tok (ctx ≤${share}% of ${short(size)})`
}

// Tokens per second over the readings kept, a minute or so. The first readings are 0, before a
// request is answered: from there, the agent's whole opening prompt would count as growth.
function growth(samples: readonly number[]): number {
  const read = samples.filter(count => count > 0)
  const [first = 0] = read

  return read.length < 2 ? 0 : ((read.at(-1) ?? 0) - first) / ((read.length - 1) * SAMPLE_SECONDS)
}

// A name, a label or a model's id is someone else's text: one line of it, with no escapes
function clean(text: string): string {
  return text.replace(/\s+/g, ' ').replace(/\p{Cc}/gu, '').trim()
}

function short(count: number): string {
  if (count >= 1_000_000) return `${Math.floor(count / 100_000) / 10}M`
  if (count >= 10_000) return `${Math.floor(count / 1000)}k`
  if (count >= 1000) return `${Math.floor(count / 100) / 10}k`

  return `${Math.floor(count)}`
}

function duration(ms: number): string {
  const seconds = Math.max(0, Math.floor(ms / 1000))
  if (seconds >= 3600) return `${Math.floor(seconds / 3600)}h${twoDigits(Math.floor((seconds % 3600) / 60))}m`
  if (seconds >= 60) return `${Math.floor(seconds / 60)}m${twoDigits(seconds % 60)}s`

  return `${seconds}s`
}
