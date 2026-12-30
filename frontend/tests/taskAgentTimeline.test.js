import test from 'node:test'
import assert from 'node:assert/strict'
import { interactionAnswer, interactionTarget, mergeTaskTimeline, taskFullTimelineRows, taskNeedsPolling } from '../src/utils/taskAgentTimeline.js'

test('question responses preserve the displayed identity and distinguish free text from selections', () => {
  const question = { kind: 'user', sessionId: 'root', turnId: 'turn', generation: 3, interactionId: 'q1', operationId: 'op', attempt: 1, requestDigest: 'digest', answerSpec: { kind: 'single', options: ['Markdown', 'Text'], allowCustomOptions: false } }
  assert.deepEqual(interactionTarget(question), { sessionId: 'root', turnId: 'turn', generation: 3, interactionId: 'q1', operationId: 'op', attempt: 1, requestDigest: 'digest' })
  assert.deepEqual(interactionAnswer(question, ['Markdown'], ''), { kind: 'single', selected: ['Markdown'], custom: [] })
  assert.deepEqual(interactionAnswer(question, ['Markdown'], ' explain '), { kind: 'text', text: 'explain' })
  assert.equal(interactionAnswer(question, ['unlisted'], ''), null)
  assert.equal(interactionAnswer(question, ['Markdown', 'Text'], ''), null)
  assert.equal(interactionAnswer(question, [], ''), null)
  assert.deepEqual(interactionAnswer({ ...question, answerSpec: { ...question.answerSpec, kind: 'multi' } }, ['Markdown', 'Text'], ''), { kind: 'multi', selected: ['Markdown', 'Text'], custom: [] })
})

test('task history keeps intermediate replies and legacy replies without repeating the final message', () => {
  const messages = [{ mid: 'u', turn_id: 'turn', role: 'user', content: 'Goal', created_at: '2026-11-04T00:00:00Z' }, { mid: 'a', turn_id: 'turn', role: 'assistant', content: 'Result', created_at: '2026-11-04T00:00:03Z' }, { mid: 'old', turn_id: 'legacy', role: 'assistant', content: 'Older', created_at: '2026-11-03T00:00:00Z' }]
  const timeline = [{ id: 'p', turn_id: 'turn', kind: 'assistant', text: 'Working', created_at: '2026-11-04T00:00:01Z' }, { id: 'r', turn_id: 'turn', kind: 'assistant', text: 'Result', created_at: '2026-11-04T00:00:02Z' }]
  assert.deepEqual(mergeTaskTimeline(messages, timeline).map(item => item.text), ['Older', 'Goal', 'Working', 'Result'])
  assert.equal(messages.length, 3)
})

test('waiting, paused and disconnected tasks stay refreshable', () => {
  for (const status of ['PROCESSING', 'WAITING_FOR_USER', 'WAITING_FOR_APPROVAL', 'PAUSED']) assert.equal(taskNeedsPolling(status), true)
  assert.equal(taskNeedsPolling('COMPLETED'), false)
  assert.equal(taskNeedsPolling('COMPLETED', true), true)
})

test('full timeline keeps each cycle reasoning with the cycle that produced its tools', () => {
  const entries = [
    { id: 'u', kind: 'user', turn_id: 'turn', text: 'Goal', created_at: '2026-11-05T01:00:00Z' },
    { id: 'r1', kind: 'reasoning', turn_id: 'turn', cycle: 1, text: 'Plan one', created_at: '2026-11-05T01:00:01Z' },
    { id: 't1', kind: 'tool', turn_id: 'turn', cycle: 1, tool_name: 'read_file', created_at: '2026-11-05T01:00:02Z' },
    { id: 'r2', kind: 'reasoning', turn_id: 'turn', cycle: 2, text: 'Plan two', created_at: '2026-11-05T01:00:03Z' },
    { id: 'a2', kind: 'assistant', turn_id: 'turn', cycle: 2, text: 'Done', final: true, created_at: '2026-11-05T01:00:04Z' },
  ]
  const rows = taskFullTimelineRows(entries)
  assert.deepEqual(rows.map(row => row.kind), ['user', 'cycle', 'cycle'])
  assert.deepEqual(rows[1].entries.map(entry => entry.id), ['r1', 't1'])
  assert.deepEqual(rows[2].entries.map(entry => entry.id), ['r2', 'a2'])
})

test('full timeline preserves an absent cycle index instead of inventing cycle zero', () => {
  const rows = taskFullTimelineRows([
    { id: 'r', kind: 'reasoning', turn_id: 'turn', text: 'legacy thought', created_at: '2026-11-05T01:00:00Z' },
    { id: 'a', kind: 'assistant', turn_id: 'turn', text: 'legacy reply', final: true, created_at: '2026-11-05T01:00:01Z' },
  ])
  assert.equal(rows[0].kind, 'cycle')
  assert.equal(rows[0].cycle, null)
  assert.equal(rows[0].id, 'cycle-detail:turn::none::0')
})

test('full timeline cycle keys remain unique when a cycle key reappears', () => {
  const rows = taskFullTimelineRows([
    { id: 'r1', kind: 'reasoning', turn_id: 'turn', cycle: 1, text: 'one', created_at: '2026-11-05T01:00:00Z' },
    { id: 'r2', kind: 'reasoning', turn_id: 'turn', cycle: 2, text: 'two', created_at: '2026-11-05T01:00:01Z' },
    { id: 'r3', kind: 'reasoning', turn_id: 'turn', cycle: 1, text: 'one again', created_at: '2026-11-05T01:00:02Z' },
  ])
  assert.equal(new Set(rows.filter(row => row.kind === 'cycle').map(row => row.id)).size, 3)
})


test('command status preserves uncertain process outcomes instead of showing tool success', async () => {
  const { commandStatus, toolStatusKey } = await import('../src/utils/taskAgentTimeline.js')
  assert.equal(commandStatus({ tool_name: 'bash', status: 'success', result: { preview: '{"status":"unknown"}' } }), 'unknown')
  assert.equal(commandStatus({ tool_name: 'check_background_command', result: { preview: '{"status":"running"}' } }), 'running')
  assert.equal(commandStatus({ tool_name: 'bash', result: { preview: '{"status":"completed"}', truncated: true } }), null)
  assert.equal(commandStatus({ tool_name: 'bash', command_status: 'unknown', result: { preview: '{"status":"running"}' } }), 'unknown')
  assert.equal(commandStatus({ tool_name: 'write_file', result: { preview: '{"status":"unknown"}' } }), null)
  assert.equal(toolStatusKey({ tool_name: 'check_background_command', status: 'error' }), 'command_query_failed')
  assert.equal(toolStatusKey({ tool_name: 'bash', status: 'error' }), 'tool_status_error')
  assert.equal(toolStatusKey({ tool_name: 'check_background_command', status: 'success' }), 'tool_status_success')
})


test('compact activities preserve replies, turn boundaries, failures and stable group keys', async () => {
  const { taskActivityRows } = await import('../src/utils/taskAgentTimeline.js')
  const entries = [{ id: 'user', kind: 'user', turn_id: 'one' }, { id: 'a', kind: 'tool', turn_id: 'one', status: 'success' },
    { id: 'b', kind: 'tool', turn_id: 'one', status: 'error' }, { id: 'reply', kind: 'assistant', turn_id: 'one' },
    { id: 'c', kind: 'tool', turn_id: 'one' }, { id: 'd', kind: 'tool', turn_id: 'two' }, { id: 'child', kind: 'sub_agent', turn_id: 'two' }]
  const rows = taskActivityRows(entries)
  assert.deepEqual(rows.map(row => row.kind), ['user', 'activity', 'assistant', 'activity', 'activity', 'sub_agent'])
  assert.deepEqual(rows[1].entries.map(item => item.id), ['a', 'b'])
  assert.equal(rows[1].entries[1].status, 'error')
  assert.equal(taskActivityRows([...entries, { id: 'e', kind: 'tool', turn_id: 'two' }])[1].id, rows[1].id)
})

test('completed reasoning joins the tool activity while the live reasoning remains a standalone row', async () => {
  const { taskActivityRows } = await import('../src/utils/taskAgentTimeline.js')
  const rows = taskActivityRows([
    { id: 'old-thought', kind: 'reasoning', turn_id: 'one', text: 'finished thought', final: true },
    { id: 'tool', kind: 'tool', turn_id: 'one', status: 'success' },
    { id: 'live-thought', kind: 'reasoning', turn_id: 'one', text: 'current thought', isStreaming: true, final: false },
  ])
  assert.deepEqual(rows.map(row => row.kind), ['activity', 'reasoning'])
  assert.deepEqual(rows[0].entries.map(entry => entry.id), ['old-thought', 'tool'])
})

test('live snapshots never mutate a completed reasoning item in the same turn', async () => {
  const { mergeTaskTimeline } = await import('../src/utils/taskAgentTimeline.js')
  const timeline = [{ id: 'old', kind: 'reasoning', turn_id: 'turn', text: 'old thought', final: true, created_at: '2026-11-05T01:00:00Z' }]
  const merged = mergeTaskTimeline([], timeline, { turn_id: 'turn', reasoning: 'new thought', reasoning_complete: false, updated_at: 1762304400 })
  assert.equal(merged.filter(item => item.kind === 'reasoning').length, 2)
  assert.equal(merged.find(item => item.id === 'old').text, 'old thought')
  assert.equal(merged.find(item => item.id === 'live:reasoning:turn:none').text, 'new thought')
})

test('live reasoning switches cycle without mutating the previous cycle', async () => {
  const { mergeTaskTimeline } = await import('../src/utils/taskAgentTimeline.js')
  const timeline = [
    { id: 'old', kind: 'reasoning', turn_id: 'turn', cycle: 1, text: 'cycle one', final: true, created_at: '2026-11-05T01:00:00Z' },
    { id: 'tool-one', kind: 'tool', turn_id: 'turn', cycle: 1, created_at: '2026-11-05T01:00:01Z' },
  ]
  const merged = mergeTaskTimeline([], timeline, {
    turn_id: 'turn', cycle_index: 2, reasoning: 'cycle two', reasoning_complete: false, reasoning_active: true, updated_at: 1762304402,
  })
  assert.equal(merged.find(item => item.id === 'old').text, 'cycle one')
  assert.equal(merged.find(item => item.id === 'live:reasoning:turn:2').text, 'cycle two')
  assert.equal(merged.find(item => item.id === 'live:reasoning:turn:2').cycle, 2)
})

test('reasoning item completion stops streaming so Thinking does not stay stuck', async () => {
  const { mergeTaskTimeline, taskConversationRows } = await import('../src/utils/taskAgentTimeline.js')
  const merged = mergeTaskTimeline([], [], {
    turn_id: 'turn',
    reasoning: 'still planning',
    reasoning_complete: true,
    text: '',
    updated_at: 1762304400,
  })
  assert.equal(merged.find(item => item.kind === 'reasoning')?.isStreaming, false)

  // Durable final reasoning + running tools + completed live reasoning must not
  // append a duplicate live reasoning row or leave "Thinking..." visible.
  const withTools = mergeTaskTimeline([], [
    { id: 'u1', kind: 'user', turn_id: 'turn', text: '介绍这个专利', created_at: '2026-11-05T01:00:00Z' },
    { id: 'r5', kind: 'reasoning', turn_id: 'turn', cycle: 5, text: 'dump paragraphs, tables, headings', final: true, created_at: '2026-11-05T01:00:01Z' },
    { id: 'a5', kind: 'assistant', turn_id: 'turn', cycle: 5, text: '我会先查看工作区。', final: false, created_at: '2026-11-05T01:00:02Z' },
    { id: 't5', kind: 'tool', turn_id: 'turn', cycle: 5, tool_name: 'bash', status: 'running', created_at: '2026-11-05T01:00:03Z' },
  ], {
    turn_id: 'turn',
    cycle_index: 5,
    reasoning: 'dump paragraphs, tables, headings',
    reasoning_complete: true,
    reasoning_active: false,
    text: '',
    updated_at: 1762304404,
  })
  assert.equal(withTools.filter(item => item.kind === 'reasoning').length, 1)
  assert.equal(withTools.some(item => item.kind === 'reasoning' && item.isStreaming), false)
  const rows = taskConversationRows(withTools, { taskStatus: 'PROCESSING' })
  assert.equal(rows.some(row => row.kind === 'reasoning'), false)
})


test('user messages with equal timestamps keep submission order ahead of their responses', () => {
  const created_at = '2026-11-04T10:00:00Z'
  const messages = [{ mid: 'first', role: 'user', content: 'First', created_at }, { mid: 'second', role: 'user', content: 'Second', created_at }]
  const result = mergeTaskTimeline(messages, [{ id: 'reply', kind: 'assistant', text: 'Answer', created_at }])
  assert.deepEqual(result.map(entry => entry.id), ['first', 'second', 'reply'])
})


test('only finished turns collapse; questions, replies and failures stay inspectable', async () => {
  const { taskConversationRows } = await import('../src/utils/taskAgentTimeline.js')
  const item = (id, kind, extra = {}) => ({ id, kind, turn_id: 'one', created_at: '2026-11-05T01:00:00Z', ...extra })
  const entries = [item('goal', 'user'), item('working', 'assistant'), item('tool', 'tool', { status: 'success', cycle: 1 }),
    item('question', 'question'), item('answer', 'user', { turn_id: 'reply/answer' }), item('write', 'tool', { status: 'success', cycle: 2 }),
    item('final', 'assistant', { final: true, created_at: '2026-11-05T01:00:10Z' }), item('next', 'user', { turn_id: 'two' }),
    item('pending', 'tool', { turn_id: 'two', status: 'running' })]
  const rows = taskConversationRows(entries)
  assert.deepEqual(rows.map(r => r.kind), ['user', 'history', 'question', 'user', 'history', 'assistant', 'user', 'activity'])
  assert.equal(rows[1].attention, false)
  assert.equal(rows[4].duration, 10)
  assert.equal(rows[4].cycles, 1)
  assert.deepEqual(rows[1].entries.map(r => r.id), ['working', 'tool'])
  assert.equal(taskConversationRows(entries.slice(0, 6)).some(r => r.kind === 'history'), false)
  const uncertain = taskConversationRows([item('bad', 'tool', { tool_name: 'bash', status: 'success', command_status: 'unknown' }), item('done', 'assistant', { final: true })])
  assert.equal(uncertain[0].attention, true)
  assert.equal(entries[1].kind, 'assistant')
})

test('reasoning from an older turn is kept inside a collapsed history row without a final marker', async () => {
  const { taskConversationRows } = await import('../src/utils/taskAgentTimeline.js')
  const item = (id, kind, turn_id, extra = {}) => ({ id, kind, turn_id, created_at: `2026-11-05T01:00:0${turn_id === 'one' ? 1 : 2}Z`, ...extra })
  const rows = taskConversationRows([
    item('old-reasoning', 'reasoning', 'one', { text: 'old thought' }),
    item('old-tool', 'tool', 'one', { status: 'success' }),
    item('next-user', 'user', 'two', { text: 'continue' }),
    item('current-reasoning', 'reasoning', 'two', { text: 'live thought', isStreaming: true }),
  ])
  assert.deepEqual(rows.map(row => row.kind), ['history', 'user', 'reasoning'])
  assert.equal(rows[0].entries[0].id, 'old-reasoning')
})

test('a non-streaming reasoning-only tail stays inside intermediate steps', async () => {
  const { taskConversationRows } = await import('../src/utils/taskAgentTimeline.js')
  const rows = taskConversationRows([
    { id: 'thought', kind: 'reasoning', turn_id: 'one', text: 'completed thought', isStreaming: false, created_at: '2026-11-05T01:00:00Z' },
  ], { taskStatus: 'PROCESSING' })
  assert.deepEqual(rows.map(row => row.kind), ['history'])
  assert.equal(rows[0].entries[0].id, 'thought')
})

test('non-streaming reasoning never renders as a standalone compact row', async () => {
  const { taskConversationRows } = await import('../src/utils/taskAgentTimeline.js')
  const rows = taskConversationRows([
    { id: 'thought', kind: 'reasoning', turn_id: 'one', text: 'completed thought', isStreaming: false, created_at: '2026-11-05T01:00:00Z' },
    { id: 'child', kind: 'sub_agent', turn_id: 'one', status: 'completed', created_at: '2026-11-05T01:00:01Z' },
  ], { taskStatus: 'PROCESSING' })
  assert.equal(rows.some(row => row.kind === 'reasoning'), false)
  assert.equal(rows.find(row => row.kind === 'history')?.entries[0].id, 'thought')
})

test('completed reasoning separated from tools by intermediate assistant text folds into activity instead of leaking', async () => {
  const { taskConversationRows } = await import('../src/utils/taskAgentTimeline.js')
  const rows = taskConversationRows([
    { id: 'u1', kind: 'user', turn_id: 'one', text: '介绍这个专利', created_at: '2026-11-05T01:00:00Z' },
    { id: 'r1', kind: 'reasoning', turn_id: 'one', cycle: 1, text: 'We need respond in Chinese', final: true, created_at: '2026-11-05T01:00:01Z' },
    { id: 'a1', kind: 'assistant', turn_id: 'one', cycle: 1, text: '我先读取技术交底书。', final: false, created_at: '2026-11-05T01:00:02Z' },
    { id: 't1', kind: 'tool', turn_id: 'one', cycle: 1, status: 'success', created_at: '2026-11-05T01:00:03Z' },
    { id: 'r2', kind: 'reasoning', turn_id: 'one', cycle: 2, text: 'Next step', final: true, created_at: '2026-11-05T01:00:04Z' },
    { id: 't2', kind: 'tool', turn_id: 'one', cycle: 2, status: 'success', created_at: '2026-11-05T01:00:05Z' },
    { id: 'r3', kind: 'reasoning', turn_id: 'one', cycle: 3, text: 'live thought', isStreaming: true, final: false, created_at: '2026-11-05T01:00:06Z' },
  ], { taskStatus: 'PROCESSING' })
  assert.equal(rows.some(row => row.kind === 'reasoning' && !row.isStreaming), false)
  assert.deepEqual(rows.map(row => row.kind), ['user', 'assistant', 'activity', 'reasoning'])
  assert.equal(rows[2].id, 'activity:t1')
  assert.deepEqual(rows[2].entries.map(item => item.id), ['r1', 't1', 'r2', 't2'])
  assert.equal(rows[3].id, 'r3')
  assert.equal(rows[3].isStreaming, true)
})

test('streaming conversation keeps each assistant message before its following activity', async () => {
  const { taskConversationRows } = await import('../src/utils/taskAgentTimeline.js')
  const rows = taskConversationRows([
    { id: 'u1', kind: 'user', turn_id: 'one', text: '分析工作区', created_at: '2026-11-05T01:00:00Z' },
    { id: 'a1', kind: 'assistant', turn_id: 'one', text: '我先查看项目结构。', final: false, created_at: '2026-11-05T01:00:01Z' },
    { id: 't1', kind: 'tool', turn_id: 'one', tool_name: 'list_directory', status: 'success', created_at: '2026-11-05T01:00:02Z' },
    { id: 'a2', kind: 'assistant', turn_id: 'one', text: '接着读取配置文件。', final: false, created_at: '2026-11-05T01:00:03Z' },
    { id: 't2', kind: 'tool', turn_id: 'one', tool_name: 'read_file', status: 'success', created_at: '2026-11-05T01:00:04Z' },
    { id: 'a3', kind: 'assistant', turn_id: 'one', text: '最后检查入口。', final: false, created_at: '2026-11-05T01:00:05Z' },
    { id: 't3', kind: 'tool', turn_id: 'one', tool_name: 'grep', status: 'success', created_at: '2026-11-05T01:00:06Z' },
    { id: 'r1', kind: 'reasoning', turn_id: 'one', text: '整理结果', isStreaming: true, final: false, created_at: '2026-11-05T01:00:07Z' },
  ], { taskStatus: 'PROCESSING' })

  assert.deepEqual(rows.map(row => row.kind), [
    'user', 'assistant', 'activity', 'assistant', 'activity', 'assistant', 'activity', 'reasoning',
  ])
  assert.deepEqual(rows.map(row => row.id), [
    'u1', 'a1', 'activity:t1', 'a2', 'activity:t2', 'a3', 'activity:t3', 'r1',
  ])
})

test('completed reasoning trailing after activity folds into the preceding activity while streaming final text', async () => {
  const { taskConversationRows } = await import('../src/utils/taskAgentTimeline.js')
  const rows = taskConversationRows([
    { id: 't1', kind: 'tool', turn_id: 'one', cycle: 1, status: 'success', created_at: '2026-11-05T01:00:01Z' },
    { id: 'a1', kind: 'assistant', turn_id: 'one', cycle: 1, text: '中间说明', final: false, created_at: '2026-11-05T01:00:02Z' },
    { id: 'r2', kind: 'reasoning', turn_id: 'one', cycle: 2, text: 'finished final thought', isStreaming: false, created_at: '2026-11-05T01:00:03Z' },
    { id: 'a2', kind: 'assistant', turn_id: 'one', cycle: 2, text: '正在输出最终内容', final: false, isStreaming: true, created_at: '2026-11-05T01:00:04Z' },
  ], { taskStatus: 'PROCESSING' })
  assert.equal(rows.some(row => row.kind === 'reasoning'), false)
  const activity = rows.find(row => row.kind === 'activity')
  assert.deepEqual(activity.entries.map(item => item.id), ['t1', 'r2'])
})

test('terminal tasks collapse an incomplete tail while an active task keeps it visible', async () => {
  const { taskConversationRows } = await import('../src/utils/taskAgentTimeline.js')
  const entries = [
    { id: 'reasoning', kind: 'reasoning', turn_id: 'one', text: 'thought', isStreaming: true, created_at: '2026-11-05T01:00:00Z' },
    { id: 'tool', kind: 'tool', turn_id: 'one', status: 'success', created_at: '2026-11-05T01:00:01Z' },
  ]
  assert.equal(taskConversationRows(entries, { taskStatus: 'COMPLETED' })[0].kind, 'history')
  assert.equal(taskConversationRows(entries, { taskStatus: 'PROCESSING' }).some(row => row.kind === 'reasoning'), true)
})

test('command presentation separates stdout from the original receipt without inventing success', async () => {
  const { toolResultPresentation } = await import('../src/utils/taskAgentTimeline.js')
  const receipt = { status: 'completed', exit_code: 0, output: '', elapsed_seconds: 2 }
  const result = toolResultPresentation({ tool_name: 'bash' }, JSON.stringify(receipt))
  assert.deepEqual(result.command, receipt)
  assert.equal(result.text, '')
  assert.deepEqual(JSON.parse(result.raw), receipt)
  const unknown = toolResultPresentation({ tool_name: 'check_background_command' }, '{"status":"unknown","output":"partial"}')
  assert.equal(unknown.command.status, 'unknown')
  assert.equal(unknown.command.exit_code, undefined)
  assert.equal(toolResultPresentation({ tool_name: 'bash' }, '{"status":').command, undefined)
  assert.equal(toolResultPresentation({ tool_name: 'write_file' }, JSON.stringify(receipt)).command, undefined)
})


test('Project file links stay local while external links remain external', async () => {
  const { taskFileLink } = await import('../src/utils/taskAgentTimeline.js')
  assert.equal(taskFileLink('project-files/1/src/test.py', true), 'project-files/1/src/test.py')
  assert.equal(taskFileLink('README.md', true), 'README.md')
  assert.equal(taskFileLink('README.md'), null)
  assert.equal(taskFileLink('https://example.com/report.md', true), null)
  assert.equal(taskFileLink('//example.com/report.md', true), null)
  assert.equal(taskFileLink('#heading', true), null)
  assert.equal(taskFileLink('./outputs/report.md'), 'outputs/report.md')
  for (const project of [false, true]) {
    assert.equal(taskFileLink('.knowledge/Notes/report.pdf', project), '.knowledge/Notes/report.pdf')
    assert.equal(taskFileLink('./.knowledge/Notes/report.pdf', project), '.knowledge/Notes/report.pdf')
    assert.equal(taskFileLink('.knowledge/Notes/My%20report.pdf', project), '.knowledge/Notes/My%20report.pdf')
    for (const path of ['.knowledge/../secret', '.knowledge\\Notes\\a.pdf', '%2eknowledge/Notes/a.pdf',
      '.knowledge/Notes/%2e%2e/a.pdf', 'project-files/1/.knowledge/Notes/a.pdf', '.knowledge//a.pdf']) {
      assert.equal(taskFileLink(path, project), null, path)
    }
  }
})

test('buildTaskInsightSummary maps real desktop detail, token_usage, task_context, failures, tools, and sub-agents without fabricating zeros', async () => {
  const { buildTaskInsightSummary, formatInspectorCompact, formatInspectorDuration } = await import('../src/utils/taskAgentTimeline.js')
  const task = {
    tid: 'task_1',
    title: 'Analyze workspace',
    status: 'COMPLETED',
    model: 'gpt-4.1',
    created_at: '2026-12-19T08:00:00Z',
    updated_at: '2026-12-19T08:00:36Z',
    config_snapshot: {
      context_length: 128000,
      agent_profile: { name: 'Researcher' },
      mcp_tools: [{ server_id: 'srv1', server_name: 'DB', name: 'query', namespaced_name: 'mcp__srv1__query', title: 'Query DB' }],
    },
  }
  const detail = {
    task,
    token_usage: {
      input_tokens: 37963,
      output_tokens: 3506,
      reasoning_tokens: 1297,
      latest_input_tokens: 9000,
      cache_read_tokens: 33920,
      cache_input_tokens: 37963,
      reported_calls: 7,
      cache_missing_calls: 0,
    },
    timeline: [
      { id: 't1', kind: 'tool', turn_id: 'turn1', cycle: 1, tool_call_id: 'c1', tool_name: 'read_file', status: 'success', duration_ms: 120, arguments: { path: 'README.md' }, created_at: '2026-12-19T08:00:02Z' },
      { id: 't2', kind: 'tool', turn_id: 'turn1', cycle: 1, tool_call_id: 'c2', tool_name: 'bash', status: 'error', error_code: 'exit_nonzero', duration_ms: 850, arguments: { command: 'pytest' }, created_at: '2026-12-19T08:00:05Z' },
      { id: 'cmp1', kind: 'memory_compact_completed', turn_id: 'turn1', cycle: 2, compaction_failed: false, created_at: '2026-12-19T08:00:15Z' },
      { id: 'sub1', kind: 'sub_agent', turn_id: 'turn1', cycle: 2, child_session_id: 'child_a', status: 'failed', error: 'Child timed out', created_at: '2026-12-19T08:00:18Z' },
      { id: 'err1', kind: 'error', turn_id: 'turn1', cycle: 3, text: 'Rate limit exceeded', status: 'failed', model_failure: { category: 'rate_limit', http_status: 429 }, created_at: '2026-12-19T08:00:25Z' },
    ],
    mcp_runs: [
      { job_id: 'j1', session_id: 'child_a', turn_id: 'turn1', tool_call_id: 'mc1', server_id: 'srv1', server_name: 'DB', tool_name: 'query', namespaced_name: 'mcp__srv1__query', status: 'UNKNOWN', dispatch_uncertain: true, unknown_code: 'timeout', unknown_reason: 'Timed out' },
    ],
  }
  const contextPayload = {
    context: {
      contextVersion: 'a'.repeat(64),
      projectionStage: 'durable_pre_hooks',
      estimates: {
        estimated: true,
        estimator: 'local_cjk_character_estimate_v1',
        parts: { instructions: 1500, tools: 2500, history: 4500, summary: 500, pendingInput: 0 },
        total: 9200,
      },
      limits: { contextWindow: 128000, compactionThreshold: 100000, maxOutputTokens: 8192, outputReserve: 4096 },
      lastCompaction: { seq: 14, createdAt: 1797667215000, replacedMessageCount: 8 },
      counts: { rawRecordCount: 22, rawHistoryMessages: 10, modelVisibleMessages: 11, modelVisibleHistoryMessages: 10, pendingInputs: 0 },
    },
    token_usage: detail.token_usage,
    compaction: { request_id: 'compaction/req1', status: 'completed' },
  }

  const summary = buildTaskInsightSummary(detail, task, contextPayload)
  assert.equal(summary.hasPerRequestSeries, false)
  assert.equal(summary.requestCount, 7)
  assert.equal(summary.cycleCount, 3)
  assert.equal(summary.cycleRows[0].toolCount, 2)
  assert.equal(summary.cycleRows[0].toolSuccessCount, 1)
  assert.equal(summary.cycleRows[0].toolErrorCount, 1)
  assert.equal(summary.cycleRows[0].toolDurationMs, 970)
  assert.equal(summary.cycleRows[1].compactionCount, 1)
  assert.equal(summary.cycleRows[1].subAgentCount, 1)
  assert.equal(summary.usage.inputTokens, 37963)
  assert.equal(summary.usage.outputTokens, 3506)
  assert.equal(summary.usage.totalTokens, 41469)
  assert.ok(Math.abs(summary.usage.cacheHitRate - (33920 / 37963)) < 1e-6)
  assert.equal(summary.context.hasComposition, true)
  assert.equal(summary.context.latestSource, 'estimate')
  assert.equal(summary.context.latestTokens, 9200)
  assert.equal(summary.context.window, 128000)
  assert.equal(summary.context.compactionThreshold, 100000)
  assert.equal(summary.context.parts.find(p => p.key === 'unclassified').value, 200)
  assert.equal(summary.context.completedCompactionCount, 1)
  assert.equal(summary.failureCount, 4) // bash error, child failed, rate limit error, unknown child MCP run
  assert.equal(summary.noteworthy.length, 5) // + memory_compact_completed (severity: info)
  assert.equal(summary.noteworthy.find(item => item.category === 'tool' && item.toolName === 'bash').summary, 'pytest')
  assert.equal(summary.timing.wallMs, 36000)
  assert.equal(summary.timing.toolDurationTotalMs, 970)
  assert.equal(summary.timing.slowestTools[0].tool_name, 'bash')
  assert.equal(summary.childMcpRuns.length, 1)
  assert.equal(summary.agentLanes.length, 2)
  assert.equal(formatInspectorCompact(37963), '38.0k')
  assert.equal(formatInspectorDuration(36000), '36.0s')
  assert.equal(formatInspectorDuration(95000), '1m 35s')
})

test('buildTaskInsightSummary supports per-request model call events with deduplication and delta calculation', async () => {
  const { buildTaskInsightSummary } = await import('../src/utils/taskAgentTimeline.js')
  const detail = {
    timeline: [
      { id: 'm1', kind: 'model_success', turn_id: 't1', call_id: 'c1', attempt: 1, operation: 'agent_cycle', cycle: 1, usage: { input_tokens: 4000, output_tokens: 300 }, created_at: '2026-12-19T08:00:01Z' },
      { id: 'm1-dup', kind: 'model_success', turn_id: 't1', call_id: 'c1', attempt: 1, operation: 'agent_cycle', cycle: 1, usage: { input_tokens: 4000, output_tokens: 300 }, created_at: '2026-12-19T08:00:01Z' },
      { id: 'm2', kind: 'model_failure', turn_id: 't1', call_id: 'c2', attempt: 1, operation: 'agent_cycle', cycle: 2, usage: { input_tokens: 6500, output_tokens: 0 }, error_code: 'rate_limit', created_at: '2026-12-19T08:00:05Z' },
    ],
  }
  const summary = buildTaskInsightSummary(detail, { tid: 'task_req', status: 'FAILED' }, null)
  assert.equal(summary.hasPerRequestSeries, true)
  assert.equal(summary.requestCount, 2)
  assert.equal(summary.modelRequests.length, 2)
  assert.equal(summary.modelRequests[0].delta, null)
  assert.equal(summary.modelRequests[1].delta, 2500)
  assert.equal(summary.modelRequests[1].failed, true)
})

test('buildTaskInsightSummary handles empty, null, and invalid metrics honestly without NaN or fake zeros', async () => {
  const { buildTaskInsightSummary, formatInspectorCompact, formatInspectorDuration } = await import('../src/utils/taskAgentTimeline.js')
  const summary = buildTaskInsightSummary(
    {
      timeline: [],
      token_usage: { input_tokens: null, output_tokens: null, cache_read_tokens: 500, cache_input_tokens: 100, reported_calls: null },
      runtime_settings: { context_length: 0 },
    },
    { tid: 'empty', status: 'PENDING' },
    null,
  )
  assert.equal(summary.requestCount, null)
  assert.equal(summary.cycleCount, 0)
  assert.deepEqual(summary.cycleRows, [])
  assert.equal(summary.usage.inputTokens, null)
  assert.equal(summary.usage.totalTokens, null)
  assert.equal(summary.usage.cacheHitRate, null)
  assert.equal(summary.context.hasComposition, false)
  assert.equal(summary.context.latestSource, 'none')
  assert.equal(summary.context.window, null)
  assert.equal(summary.context.usageRatio, null)
  assert.equal(summary.timing.wallMs, null)
  assert.equal(summary.timing.toolDurationTotalMs, null)
  assert.equal(summary.failureCount, 0)
  assert.equal(formatInspectorCompact(null), '—')
  assert.equal(formatInspectorDuration(null), '—')
})

test('classifyToolOperation categorizes command, read, search, edit, and fallback tool operations accurately', async () => {
  const { classifyToolOperation } = await import('../src/utils/taskAgentTimeline.js')
  assert.equal(classifyToolOperation({ tool_name: 'bash' }), 'command')
  assert.equal(classifyToolOperation({ tool_name: 'check_background_command' }), 'command')
  assert.equal(classifyToolOperation({ tool_name: 'stop_background_command' }), 'command')
  assert.equal(classifyToolOperation({ tool_name: 'read_file' }), 'read')
  assert.equal(classifyToolOperation({ tool_name: 'view_file' }), 'read')
  assert.equal(classifyToolOperation({ tool_name: 'skill_preview_file' }), 'read')
  assert.equal(classifyToolOperation({ tool_name: 'list_directory' }), 'read')
  assert.equal(classifyToolOperation({ tool_name: 'grep' }), 'search')
  assert.equal(classifyToolOperation({ tool_name: 'glob' }), 'search')
  assert.equal(classifyToolOperation({ tool_name: 'search_files' }), 'search')
  assert.equal(classifyToolOperation({ tool_name: 'knowledge_search' }), 'search')
  assert.equal(classifyToolOperation({ tool_name: 'web_search' }), 'search')
  assert.equal(classifyToolOperation({ tool_name: 'write_file' }), 'edit')
  assert.equal(classifyToolOperation({ tool_name: 'edit_file' }), 'edit')
  assert.equal(classifyToolOperation({ tool_name: 'apply_patch' }), 'edit')
  assert.equal(classifyToolOperation({ tool_name: 'todo_write' }), 'edit')
  assert.equal(classifyToolOperation({ tool_name: 'activate_skill' }), 'tool')
  assert.equal(classifyToolOperation({ tool_name: 'mcp__srv__query' }), 'tool')
  assert.equal(classifyToolOperation(null), 'tool')
})

test('summarizeActivityGroup aggregates category counts, errors, active running tool, reasoning count, and honest duration', async () => {
  const { summarizeActivityGroup } = await import('../src/utils/taskAgentTimeline.js')
  const items = [
    { id: 'r1', kind: 'reasoning', text: 'Plan steps' },
    { id: 't1', kind: 'tool', tool_name: 'read_file', status: 'success', duration_ms: 140 },
    { id: 't2', kind: 'tool', tool_name: 'grep', status: 'success', duration_ms: 60 },
    { id: 't3', kind: 'tool', tool_name: 'bash', status: 'error', duration_ms: 800 },
    { id: 't4', kind: 'tool', tool_name: 'edit_file', status: 'running', arguments: { path: 'src/app.js' } },
    { id: 't5', kind: 'tool', tool_name: 'mcp__srv__run', status: 'unknown', mcp_run: { status: 'UNKNOWN', dispatch_uncertain: true } },
  ]
  const summary = summarizeActivityGroup(items)
  assert.deepEqual(summary.counts, { command: 1, read: 1, search: 1, edit: 1, tool: 1 })
  assert.equal(summary.errorCount, 2)
  assert.equal(summary.runningCount, 1)
  assert.equal(summary.activeItem?.id, 't4')
  assert.equal(summary.totalDurationMs, 1000)
  assert.equal(summary.toolCount, 5)
  assert.equal(summary.reasoningCount, 1)

  const unmeasured = summarizeActivityGroup([
    { id: 'u1', kind: 'tool', tool_name: 'read_file', status: 'success' },
  ])
  assert.equal(unmeasured.totalDurationMs, null)
  assert.equal(unmeasured.toolCount, 1)
  assert.equal(unmeasured.errorCount, 0)
  assert.equal(unmeasured.activeItem, null)
})
