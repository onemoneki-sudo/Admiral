import { expect, test } from 'claude-code/testing'

// The sidebar drawn from a board with one commander's plan: what the engine would answer beneath the plugin (the
// state directory, the board file, the clock, the pane) is answered here.

const now = Math.floor(Date.now() / 1000)
const row = (name: string, status: string, tty: string) => ({
  name, sessionId: name, tty, done: false, stage: 2, milestone: 2, leadFrom: 'registration', lead: 'Commander-Mail', status, run: status,
  statusSince: now - 60, waitingFor: '', registered: true, phase: 'working', note: '', pr: null, ci: '', ciLevel: 'none' })
const owner = row('Fix-Mail', 'busy', 'ttys042')
const board = {
  generated: now, dist: [0, 1, 0, 0, 0, 0], milestones: [0, 1, 0, 0, 0, 0, 0], pct: 50, count: 2, waiting: [], unassigned: [], hints: [], health: [],
  words: {}, closable: { close: [], wrapup: [], confirm: [] },
  groups: [{
    lead: 'Commander-Mail', leadRow: row('Commander-Mail', 'idle', 'ttys041'), members: [owner],
    batch: { items: [
      { branch: 'fix/mail', title: 'Send mail with CRLF line endings', owner: 'Fix-Mail', stage: 2, milestone: 2,
        pr: { number: 12, state: 'OPEN', label: '#12 in review' }, ci: '', ciLevel: 'none' },
      { branch: 'fix/gone', title: 'A PR whose session closed', owner: 'Gone', stage: 1, milestone: 1, pr: null, ci: '', ciLevel: 'none' }] },
    summary: { total: 2, done: 0, dist: [0, 1, 0, 0, 0, 0], milestones: [0, 1, 0, 0, 0, 0, 0], pct: 50, prs: 1, prsMerged: 0, progressFrom: 'plan', items: 2, itemsDone: 0, busy: 1, waiting: 0, ciFail: 0 },
  }],
}

// Mounts the sidebar on a board; the engine's answers beneath the plugin come from here, and every process it runs is
// recorded.
async function mount($: any, on: any, b: unknown, files: Record<string, { size: number; mtimeMs: number }> = {}) {
  const runs: string[][] = []
  on('session.start', async (_$: any, e: any) => ({ cwd: e.cwd }) as any)
  on('fs.stat', async (_$: any, e: any) => ({ value: { realPath: '/opt/admiral-cache/plugin', isFile: false,
    isDirectory: true, size: 0, mtimeMs: 0, ...files[String(e.path ?? e).split('/').pop() ?? ''] } }) as any)
  on('fs.exists', async () => ({ value: false }) as any)
  on('process.run', async (_$: any, e: any) => {
    runs.push(e)
    return { value: { exitCode: 0, stdout: '/state\n', stderr: '' } } as any
  })
  on('fs.read', async () => ({ value: JSON.stringify(b) }) as any)
  on('command.register', async () => ({ value: undefined }) as any)
  on('clock.every', async () => ({ value: undefined }) as any)
  on('ui.open', async () => ({ value: { isPlaced: true } }) as any)
  on('clock.now', async () => ({ value: Date.now() }) as any)
  on('ui.panes', async () => ({ value: [] }) as any)
  await $.session.start({ cwd: '/w', surface: 'terminal', isInteractive: true } as any)
  const ui = await $.ui.mount({ plugin: 'admiral', surface: 'terminal', component: 'Pane', requestId: 'admiral',
    props: { title: 'Admiral', isFocused: true, bodyColumns: 50, placement: 'dock' } as any })
  return { ui: ui as any, runs, shown: JSON.stringify(await (ui as any).findAll({})) }
}

test('a planned PR is led by its owner, and a click brings the owner forward', async ($, on) => {
  const { ui, runs, shown } = await mount($, on, board)
  expect(shown).toContain('Fix-Mail')
  expect(shown).toContain('Send mail with CRLF')
  expect(shown).toContain('A PR whose session closed')
  await ui.press({ key: 'fo-fix/mail' })
  expect(JSON.stringify(runs.at(-1))).toContain('ttys042')
})

test('a milestone has as many pips as the board has milestones after not started', async ($, on) => {
  const { shown } = await mount($, on, board)  // seven milestones: develop is one pip lit, five left
  expect(shown).toContain('{"type":"Text","props":{"dimColor":true},"children":["▱▱▱▱▱"]}')
  expect(shown).not.toContain('▱▱▱▱▱▱')
})

test('a board from before check had a milestone is drawn on its own scale', async ($, on) => {
  const { milestones, ...old } = board as any
  const { shown } = await mount($, on, old)  // only dist and stage: six milestones, develop one pip of five
  expect(shown).toContain('{"type":"Text","props":{"dimColor":true},"children":["▱▱▱▱"]}')
  expect(shown).not.toContain('▱▱▱▱▱')
})

test('a deliverable only reported done says so, and is not drawn as merged', async ($, on) => {
  const reported = { ...owner, stage: 5, milestone: 6, done: true, reportedDone: true, status: 'idle', run: 'idle' }
  const g = board.groups[0]
  const b = {
    ...board, words: { reported_done: 'reported done', prs_merged: 'PRs merged {done}/{n}' },
    groups: [{ ...g, members: [reported], batch: { items: [
      { branch: 'fix/mail', title: 'Send mail with CRLF line endings', owner: 'Fix-Mail', stage: 5, milestone: 6, reportedDone: true,
        pr: null, ci: '', ciLevel: 'none' }] },
      summary: { ...g.summary, dist: [0, 0, 0, 0, 0, 1], milestones: [0, 0, 0, 0, 0, 0, 1], pct: 100, reported: 1, prs: 1, prsMerged: 0 } }],
  }
  const { shown } = await mount($, on, b)
  expect(shown).toContain('reported done')
  expect(shown).toContain('PRs merged 0/1')
  expect(shown).toContain('{"type":"Text","props":{"dimColor":true},"children":["▰"]}')  // the last milestone dim
})

test('a late board whose refresh is under way says the job is slow, not stopped', async ($, on) => {
  const late = { ...board, generated: now - 600, words: {
    min_ago: '{n} min ago', stale: 'data {age} old: may have stopped', slow: 'data {age} old: still refreshing' } }
  const begun = (size: number) => ({ 'board.json': { size: 1, mtimeMs: (now - 590) * 1000 },
    'last-error.txt': { size, mtimeMs: (now - 120) * 1000 } })
  expect((await mount($, on, late, begun(0))).shown).toContain('still refreshing')
})

test('a late board whose last refresh wrote an error says the job may have stopped', async ($, on) => {
  const late = { ...board, generated: now - 600, words: {
    min_ago: '{n} min ago', stale: 'data {age} old: may have stopped', slow: 'data {age} old: still refreshing' } }
  const begun = { 'board.json': { size: 1, mtimeMs: (now - 590) * 1000 },
    'last-error.txt': { size: 40, mtimeMs: (now - 120) * 1000 } }
  const { shown } = await mount($, on, late, begun)
  expect(shown).toContain('may have stopped')
  expect(shown).not.toContain('still refreshing')
})

test('a refresh begun in the future (the clock was put back) is not taken for one under way', async ($, on) => {
  const late = { ...board, generated: now - 600, words: {
    min_ago: '{n} min ago', stale: 'data {age} old: may have stopped', slow: 'data {age} old: still refreshing' } }
  const begun = { 'board.json': { size: 1, mtimeMs: (now - 590) * 1000 },
    'last-error.txt': { size: 0, mtimeMs: (now + 3600) * 1000 } }
  expect((await mount($, on, late, begun)).shown).toContain('may have stopped')
})

test('to tidy shows a line per kind, and each hint under it once opened', async ($, on) => {
  const hints = ['registered but the session has ended: Gone-1', 'registered but the session has ended: Gone-2']
  const tidy = [{ kind: 'gone_open', n: 2, head: '2 ended sessions with no merged PR to show: have one session sort them out', items: hints }]
  const { ui, shown } = await mount($, on, { ...board, hints, tidy })
  expect(shown).toContain('2 ended sessions with no merged PR to show')
  expect(shown).toContain('"show"')  // two to open: the button is there
  expect(shown).not.toContain('Gone-1')
  await ui.press({ key: 'hints' })
  const opened = JSON.stringify(await ui.findAll({}))
  expect(opened).toContain('Gone-1')
  expect(opened).toContain('Gone-2')
})

test('a board written before the groups opens its hints as they are', async ($, on) => {
  const { ui } = await mount($, on, { ...board, hints: ['running but not registered: Loose'] })
  await ui.press({ key: 'hints' })
  expect(JSON.stringify(await ui.findAll({}))).toContain('running but not registered: Loose')
})

test('a kind with one hint shows that hint without opening, and a long line is kept whole', async ($, on) => {
  const head = '1 running session is not registered: each should register (admiral register), the step at its very end'
  const { shown } = await mount($, on, { ...board, hints: ['running but not registered: Loose'],
    tidy: [{ kind: 'unregistered', n: 1, head, items: ['running but not registered: Loose'] }] })
  expect(shown).toContain('running but not registered: Loose')
  expect(shown).toContain('{"wrap":"wrap"}'.slice(1, -1))
  expect(shown).not.toContain('"show"')  // nothing more to open: no button for it
})
