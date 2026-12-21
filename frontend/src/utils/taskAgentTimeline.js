export const interactionTarget = question => Object.fromEntries(
  ['sessionId', 'turnId', 'generation', 'interactionId', 'operationId', 'attempt', 'requestDigest'].map(key => [key, question[key]])
)

export function interactionAnswer(question, selected, text) {
  if (text.trim()) return { kind: 'text', text: text.trim() }
  const spec = question?.answerSpec
  if (!spec || spec.kind === 'text' || !selected.length) return null
  if (spec.kind === 'single' && selected.length !== 1) return null
  if (selected.some(value => !spec.options.includes(value))) return null
  return { kind: spec.kind, selected: [...selected], custom: [] }
}

export function mergeTaskTimeline(messages = [], timeline = [], live = null) {
  const answeredTurns = new Set(timeline.filter(item => item.kind === 'assistant').map(item => item.turn_id))
  const result = [...timeline, ...messages.filter(item => item.role === 'user' || !answeredTurns.has(item.turn_id)).map(item => ({
    ...item, id: item.mid, kind: item.role, text: item.content, final: item.role === 'assistant',
  }))]
  if (live && typeof live.turn_id === 'string') {
    const updatedAt = Number(live.updated_at)
    const updatedAtMs = Number.isFinite(updatedAt) ? (updatedAt > 1e12 ? updatedAt : updatedAt * 1000) : Date.now()
    const current = result.filter(item => item.turn_id === live.turn_id)
    const latestCurrentAt = current.reduce((latest, item) => {
      const timestamp = Date.parse(item.created_at)
      return Number.isFinite(timestamp) && timestamp > latest ? timestamp : latest
    }, Number.NEGATIVE_INFINITY)
    const createdAt = new Date(Math.max(updatedAtMs, Number.isFinite(latestCurrentAt) ? latestCurrentAt + 1 : updatedAtMs)).toISOString()
    const cycleValue = live.cycle_index ?? live.cycleIndex ?? live.active_cycle_index ?? live.activeCycleIndex ?? live.cycle
    const liveCycle = cycleValue === null || cycleValue === undefined || cycleValue === ''
      ? null
      : Number.isFinite(Number(cycleValue)) ? Number(cycleValue) : null
    const knownCycles = current
      .map(item => item.cycle_index ?? item.cycle)
      .filter(value => value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value)))
      .map(Number)
    const activeCycle = liveCycle ?? (knownCycles.length ? Math.max(...knownCycles) : null)
    const sameCycle = item => {
      if (activeCycle === null) return true
      const value = item.cycle_index ?? item.cycle
      return value !== null && value !== undefined && value !== '' && Number(value) === activeCycle
    }
    const appendPreview = (kind, text, existing, isStreaming = true) => {
      if (typeof text !== 'string' || !text) return
      if (existing) {
        existing.isStreaming = isStreaming
        if (existing.text === text) return
        if (text.startsWith(existing.text || '')) {
          existing.text = text
        }
        return
      }
      result.push({
        id: `live:${kind}:${live.turn_id}:${activeCycle ?? 'none'}`,
        kind,
        turn_id: live.turn_id,
        cycle: activeCycle,
        text,
        created_at: createdAt,
        final: false,
        isStreaming,
      })
    }
    // A live snapshot belongs to the unfinished item in the current turn.
    // Completed reasoning and assistant messages are immutable history. Reusing
    // them here makes an older thought reappear as the current stream.
    const activeReasoning = current.findLast(item => item.kind === 'reasoning' && !item.final && sameCycle(item))
    const activeAssistant = current.findLast(item => item.kind === 'assistant' && !item.final && sameCycle(item))
    const durableCycleReasoning = current.findLast(item => (
      item.kind === 'reasoning'
      && item.final
      && sameCycle(item)
      && (activeCycle !== null || item.text === live.reasoning || (typeof live.reasoning === 'string' && live.reasoning.startsWith(item.text || '')))
    ))
    const activeReasoningAt = activeReasoning ? Date.parse(activeReasoning.created_at) : NaN
    const latestToolAt = current.reduce((latest, item) => {
      if ((item.kind !== 'tool' && item.kind !== 'sub_agent') || !sameCycle(item)) return latest
      const timestamp = Date.parse(item.created_at)
      return Number.isFinite(timestamp) && timestamp > latest ? timestamp : latest
    }, Number.NEGATIVE_INFINITY)
    // A turn can contain several cycles. A tool from an earlier cycle must not
    // suppress the next cycle's live reasoning, and a new live snapshot must
    // not append into that earlier reasoning row.
    const liveUpdatedAt = Number(live.updated_at)
    const liveAt = Number.isFinite(liveUpdatedAt)
      ? (liveUpdatedAt > 1e12 ? liveUpdatedAt : liveUpdatedAt * 1000)
      : NaN
    const reasoningFollowsTool = activeReasoning
      && Number.isFinite(activeReasoningAt)
      && latestToolAt >= activeReasoningAt
    const newReasoningAfterTool = liveCycle === null
      && Number.isFinite(latestToolAt)
      && Number.isFinite(liveAt)
      && liveAt > latestToolAt
      && live.reasoning_complete !== true
      && live.reasoning_active !== false
    const currentReasoning = (reasoningFollowsTool && newReasoningAfterTool) ? null : activeReasoning
    const hasSameCycleTool = Number.isFinite(latestToolAt) && !newReasoningAfterTool
    const hasSameCycleAssistant = Boolean(live.text) || current.some(item => (
      item.kind === 'assistant'
      && sameCycle(item)
      && typeof item.text === 'string'
      && Boolean(item.text.trim())
      && (liveCycle !== null || !newReasoningAfterTool)
    ))
    // Reasoning is only rendered as live while reasoning tokens are actively
    // streaming. Once reasoning completes, a tool starts, or assistant text
    // begins, stop streaming immediately so "Thinking..." does not linger.
    const reasoningIsCurrent = live.reasoning_complete !== true
      && live.reasoning_active !== false
      && !hasSameCycleTool
      && !hasSameCycleAssistant
    if (reasoningIsCurrent || currentReasoning || !durableCycleReasoning) {
      appendPreview('reasoning', live.reasoning, currentReasoning, reasoningIsCurrent)
    }
    appendPreview('assistant', live.text, activeAssistant, live.reasoning_active === false)
    const liveEntries = result.filter(item => item.id.startsWith(`live:`) && item.turn_id === live.turn_id)
    for (const item of liveEntries) {
      if (activeCycle !== null) item.cycle = activeCycle
    }
  }
  return result.sort((a, b) => (Date.parse(a.created_at) - Date.parse(b.created_at)) || ((a.kind === 'user' ? 0 : 1) - (b.kind === 'user' ? 0 : 1)))
}

export const taskIsActive = status => ['PENDING', 'PROCESSING', 'WAITING_FOR_WORKFLOW'].includes(status)
export const taskNeedsPolling = (status, disconnected = false) => disconnected || [
  'PENDING', 'PROCESSING', 'WAITING_FOR_USER', 'WAITING_FOR_APPROVAL', 'WAITING_FOR_WORKFLOW', 'PAUSED',
].includes(status)

export const fileSize = bytes => bytes < 1024 ? `${bytes} B` : bytes < 1024 * 1024 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`

export function commandStatus(entry) {
  if (!['bash', 'check_background_command', 'stop_background_command'].includes(entry.tool_name)) return null
  if (['running', 'stopping', 'unknown', 'completed', 'failed', 'timeout', 'stopped'].includes(entry.command_status)) return entry.command_status
  if (entry.result?.truncated) return null
  try {
    const status = JSON.parse(entry.result.preview).status
    return ['running', 'stopping', 'unknown', 'completed', 'failed', 'timeout', 'stopped'].includes(status) ? status : null
  } catch { return null }
}

export const isMcpUnknown = entry => Boolean(
  entry?.status === 'unknown' || entry?.mcp_run?.status === 'UNKNOWN' || entry?.mcp_run?.dispatch_uncertain
)

export const isParkedMcpWait = (task, state, mcpRuns = []) => {
  if (!task || !['FAILED', 'PROCESSING'].includes(task.status) || state?.waitKind !== 'provider') return false
  if (!Array.isArray(mcpRuns) || !mcpRuns.length) return false
  const activeTurn = typeof task.current_turn_id === 'string' ? task.current_turn_id.trim() : ''
  if (!activeTurn) return false
  const turnRuns = mcpRuns.filter(run => run?.turn_id === activeTurn)
  if (!turnRuns.length) return false
  return turnRuns.some(run => run?.status === 'UNKNOWN' || Boolean(run?.dispatch_uncertain))
    && !turnRuns.some(run => ['ADMITTED', 'DISPATCHING'].includes(run?.status))
}

const mapMcpRunStatus = (entry, parsed = null) => {
  const mcpRun = entry?.mcp_run || null
  if (isMcpUnknown(entry) || parsed?.status === 'unknown') return 'unknown'
  const runStatus = mcpRun?.status
  if (runStatus === 'FINISHED') {
    return (parsed?.is_error || entry?.status === 'error') ? 'error' : 'success'
  }
  if (runStatus === 'FAILED') return 'error'
  if (runStatus === 'CANCELLED') return 'cancelled'
  if (runStatus === 'ADMITTED') return 'pending'
  if (runStatus === 'DISPATCHING') return 'running'
  if (parsed?.is_error || entry?.status === 'error') return 'error'
  if (entry?.status === 'cancelled') return 'cancelled'
  if (entry?.status === 'running') return 'running'
  if (entry?.status === 'pending') return 'pending'
  if (entry?.status === 'success' && parsed && typeof parsed === 'object') return 'success'
  return 'pending'
}

export const toolStatusKey = entry => entry?.status === 'error' && entry.tool_name === 'check_background_command'
  ? 'command_query_failed'
  : isMcpUnknown(entry)
    ? 'tool_status_unknown'
    : entry?.mcp_run
      ? 'tool_status_' + mapMcpRunStatus(entry)
      : 'tool_status_' + (entry?.status || 'pending')


export function taskActivityRows(entries) {
  const visible = entries.filter(entry => ['user', 'assistant', 'reasoning', 'tool', 'sub_agent', 'question', 'error', 'memory_compact_completed', 'run_cancelled'].includes(entry.kind))
  const rows = []
  let pending = []
  const flush = () => {
    if (!pending.length) return
    const tools = pending.filter(entry => entry.kind === 'tool')
    if (tools.length) {
      const first = tools[0]
      rows.push({ id: `activity:${first.id}`, kind: 'activity', turn_id: first.turn_id, entries: [...pending], created_at: pending[0].created_at })
    } else {
      rows.push(...pending)
    }
    pending = []
  }
  for (const entry of visible) {
    const groupable = entry.kind === 'tool' || (entry.kind === 'reasoning' && !entry.isStreaming)
    if (groupable && (!pending.length || pending[0].turn_id === entry.turn_id)) {
      pending.push(entry)
      continue
    }
    flush()
    if (groupable) pending.push(entry)
    else rows.push(entry)
  }
  flush()
  return rows
}

export const toolDisplaySummary = entry => {
  const args = entry.arguments || {}
  const value = args.skill_name || args.path || args.file_path || args.command || args.task_description || args.query || args.pattern || (entry?.tool_name === 'activate_skill' ? args.name : '') || ''
  return typeof value === 'string' ? value.replace(/\s+/g, ' ').slice(0, 160) : ''
}

const COMMAND_TOOL_NAMES = new Set(['bash', 'check_background_command', 'stop_background_command', 'run_python_file'])
const READ_TOOL_NAMES = new Set(['read_file', 'view_file', 'skill_preview_file', 'read_image', 'file_info'])
const SEARCH_TOOL_NAMES = new Set(['grep', 'glob', 'web_search', 'find_files', 'search_files', 'file_content_search', 'semantic_search'])
const EDIT_TOOL_NAMES = new Set(['write_file', 'edit_file', 'apply_patch', 'file_apply_patch', 'file_apply_diff', 'delete_file', 'append_content', 'todo_write'])

export function classifyToolOperation(entry) {
  const rawName = typeof entry === 'string'
    ? entry
    : (entry?.tool_name || entry?.toolName || '')
  const name = String(rawName).trim().toLowerCase()
  if (!name) return 'tool'
  if (COMMAND_TOOL_NAMES.has(name)) return 'command'
  if (READ_TOOL_NAMES.has(name) || name.startsWith('list_')) return 'read'
  if (SEARCH_TOOL_NAMES.has(name) || name.startsWith('search_') || name.startsWith('knowledge_')) return 'search'
  if (EDIT_TOOL_NAMES.has(name)) return 'edit'
  return 'tool'
}

export function summarizeActivityGroup(items = []) {
  const list = Array.isArray(items) ? items : []
  const counts = { command: 0, read: 0, search: 0, edit: 0, tool: 0 }
  let errorCount = 0
  let runningCount = 0
  let activeItem = null
  let toolCount = 0
  let reasoningCount = 0
  let measuredDuration = 0
  let hasMeasuredDuration = false
  let minStartMs = null
  let maxEndMs = null

  for (const item of list) {
    if (!item || typeof item !== 'object') continue
    if (item.kind === 'reasoning') {
      reasoningCount++
      continue
    }
    if (item.kind !== 'tool' && !item.tool_name) continue
    toolCount++
    const category = classifyToolOperation(item)
    counts[category] = (counts[category] || 0) + 1
    const failed = isToolEntryFailed(item)
    const running = !failed && isToolEntryRunning(item)
    if (failed) errorCount++
    if (running) {
      runningCount++
      activeItem = item
    }
    const duration = validDuration(item.duration_ms)
    if (duration !== null) {
      measuredDuration += duration
      hasMeasuredDuration = true
    }
    const startMs = parseStamp(item.started_at ?? item.created_at)
    const endMs = parseStamp(item.completed_at ?? item.finished_at)
    if (startMs !== null) minStartMs = minStartMs === null ? startMs : Math.min(minStartMs, startMs)
    if (endMs !== null) maxEndMs = maxEndMs === null ? endMs : Math.max(maxEndMs, endMs)
  }

  const totalDurationMs = hasMeasuredDuration
    ? measuredDuration
    : (minStartMs !== null && maxEndMs !== null && maxEndMs >= minStartMs ? maxEndMs - minStartMs : null)

  return {
    counts,
    errorCount,
    runningCount,
    activeItem,
    totalDurationMs,
    toolCount,
    reasoningCount,
  }
}

// A retained final response closes a segment. A later turn or terminal task
// status also closes stale projections that predate the final marker.
export function taskConversationRows(entries, options = {}) {
  const rows = []
  const closedTurns = new Set(entries.filter(entry => entry.kind === 'assistant' && entry.final).map(entry => entry.turn_id))
  const terminalTask = ['COMPLETED', 'FAILED', 'INTERRUPTED', 'CANCELLED'].includes(String(options.taskStatus || '').toUpperCase())
  let steps = []
  const flush = (endTime, turnClosed = false) => {
    if (!steps.length) return
    const details = taskActivityRows(steps)
    const turnId = steps[0].turn_id
    // A durable final response is the strongest signal. Older projections can
    // miss it, so a later turn or a terminal task status closes the preceding
    // turn as well. The still-running tail remains expanded and visible.
    const closed = closedTurns.has(turnId) || turnClosed || terminalTask
    // Reasoning is part of the turn's intermediate steps. If a polling race
    // leaves a completed reasoning item without a final assistant marker, do
    // not render it as a standalone message in the conversation column.
    const reasoningOnly = details.length > 0
      && details.every(item => item.kind === 'reasoning' && !item.isStreaming)
    const standaloneHistoricalReasoning = details.filter(item => item.kind === 'reasoning' && !item.isStreaming)
    const hasActivity = details.some(item => item.kind === 'activity')
    if (details.length && (closed || reasoningOnly)) {
      const attention = steps.some(item => item.kind === 'error' || item.kind === 'run_cancelled'
        || item.status === 'error' || item.status === 'cancelled' || item.mcp_run?.status === 'FAILED' || item.mcp_run?.status === 'CANCELLED'
        || isMcpUnknown(item) || ['unknown', 'running', 'stopping', 'failed', 'timeout'].includes(commandStatus(item))
        || (item.kind === 'sub_agent' && item.status !== 'completed'))
      const duration = Date.parse(endTime || steps.at(-1).created_at) - Date.parse(steps[0].created_at)
      rows.push({ id: `history:${steps[0].id}`, kind: 'history', entries: [...steps], attention,
        cycles: new Set(steps.map(item => item.cycle).filter(Number.isFinite)).size,
        duration: Number.isFinite(duration) ? Math.max(0, Math.floor(duration / 1000)) : 0 })
    } else if (standaloneHistoricalReasoning.length && !hasActivity) {
      const historyEntries = steps.filter(item => item.kind === 'reasoning' && !item.isStreaming)
      const historyDuration = Date.parse(endTime || historyEntries.at(-1)?.created_at) - Date.parse(historyEntries[0]?.created_at)
      rows.push({ id: `history:${historyEntries[0].id}`, kind: 'history', entries: historyEntries,
        attention: false, cycles: new Set(historyEntries.map(item => item.cycle).filter(Number.isFinite)).size,
        duration: Number.isFinite(historyDuration) ? Math.max(0, Math.floor(historyDuration / 1000)) : 0 })
      for (const detail of details) {
        if (!standaloneHistoricalReasoning.includes(detail)) rows.push(detail)
      }
    } else {
      let compactDetails = details
      // Historical reasoning separated from tools by intermediate assistant text
      // must still fold into the turn's activity group instead of leaking out.
      if (standaloneHistoricalReasoning.length && hasActivity) {
        const folded = []
        let leadingReasoning = []
        let lastActivity = null
        for (const item of details) {
          if (item.kind === 'reasoning' && !item.isStreaming) {
            leadingReasoning.push(item)
            continue
          }
          if (item.kind === 'activity') {
            const nextActivity = leadingReasoning.length
              ? { ...item, entries: [...leadingReasoning, ...item.entries] }
              : { ...item, entries: [...item.entries] }
            leadingReasoning = []
            lastActivity = nextActivity
            folded.push(nextActivity)
            continue
          }
          folded.push(item)
        }
        if (leadingReasoning.length && lastActivity) {
          lastActivity.entries = [...lastActivity.entries, ...leadingReasoning]
        }
        compactDetails = folded
      }
      // The simplified task view presents the activity summary before the
      // live reasoning preview, matching the VectorVein task timeline.
      const hasReasoning = compactDetails.some(item => item.kind === 'reasoning')
      if (hasActivity && hasReasoning) {
        compactDetails.sort((left, right) => (
          (left.kind === 'activity' ? 0 : 1) - (right.kind === 'activity' ? 0 : 1)
        ))
      }
      rows.push(...compactDetails)
    }
    steps = []
  }
  for (const entry of entries) {
    const crossedTurn = steps.length && steps[0].turn_id !== entry.turn_id
    if (entry.kind === 'user' || entry.kind === 'question' || crossedTurn) flush(entry.created_at, Boolean(crossedTurn))
    if (entry.kind === 'user' || entry.kind === 'question') { rows.push(entry); continue }
    if (entry.kind === 'assistant' && entry.final) {
      flush(entry.created_at, true)
      rows.push(entry)
    } else if (entry.kind === 'error' || entry.kind === 'run_cancelled') {
      steps.push(entry)
      flush(entry.created_at, true)
    } else steps.push(entry)
  }
  flush(undefined, terminalTask)
  return rows
}

// Full mode keeps the durable cycle boundary visible. Compact mode intentionally
// folds completed reasoning into an intermediate-steps row, while the full view
// must let a reviewer inspect the reasoning that produced every tool call.
export function taskFullTimelineRows(entries = []) {
  const rows = []
  let current = null
  const occurrences = new Map()
  const flush = () => {
    if (!current || !current.entries.length) return
    rows.push(current)
    current = null
  }
  for (const entry of entries) {
    if (!entry || ['model_success'].includes(entry.kind)) continue
    if (entry.kind === 'user' || entry.kind === 'question') {
      flush()
      rows.push(entry)
      continue
    }
    const cycleValue = entry.cycle_index ?? entry.cycle
    const cycle = cycleValue === null || cycleValue === undefined || cycleValue === ''
      ? null
      : Number.isFinite(Number(cycleValue)) ? Number(cycleValue) : null
    const turn = entry.turn_id || 'turn:unknown'
    const groupKey = `${turn}::${cycle === null ? 'none' : cycle}`
    if (!current || current.groupKey !== groupKey) {
      flush()
      const occurrence = occurrences.get(groupKey) || 0
      occurrences.set(groupKey, occurrence + 1)
      const key = `${groupKey}::${occurrence}`
      current = {
        id: `cycle-detail:${key}`,
        key,
        groupKey,
        kind: 'cycle',
        turn_id: entry.turn_id,
        cycle,
        entries: [],
      }
    }
    current.entries.push(entry)
  }
  flush()
  return rows
}

const buildMcpFallbackPresentation = (entry, rawText = '') => {
  const mcpRun = entry?.mcp_run || null
  if (!mcpRun) return null
  const status = mapMcpRunStatus(entry)
  const isErr = status === 'error' || status === 'cancelled'
  return {
    text: rawText,
    mcp: {
      server_id: mcpRun.server_id || '',
      server_name: mcpRun.server_name || mcpRun.server_id || '',
      tool_name: mcpRun.tool_name || entry?.tool_name || '',
      namespaced_name: mcpRun.namespaced_name || entry?.tool_name || '',
      status,
      is_error: isErr,
      error_code: entry?.error_code || mcpRun.error_code || mcpRun.unknown_code || '',
      error_message: mcpRun.unknown_reason || '',
      text: rawText,
      structured_content: null,
      artifacts: Array.isArray(mcpRun.artifacts) ? mcpRun.artifacts : [],
      truncated: Boolean(entry?.result?.truncated),
    },
  }
}

export function toolResultPresentation(entry, text) {
  const mcpRun = entry?.mcp_run || null
  if (typeof text !== 'string' || !text.trim()) {
    if (mcpRun) return buildMcpFallbackPresentation(entry, '')
    return { text: typeof text === 'string' ? text : '' }
  }
  let parsed
  try {
    parsed = JSON.parse(text)
  } catch {
    if (mcpRun) return buildMcpFallbackPresentation(entry, text)
    return { text }
  }
  if (!parsed || typeof parsed !== 'object') {
    if (mcpRun) return buildMcpFallbackPresentation(entry, text)
    return { text }
  }
  if (['bash', 'check_background_command', 'stop_background_command'].includes(entry?.tool_name)
      && ['running', 'stopping', 'unknown', 'completed', 'failed', 'timeout', 'stopped'].includes(parsed.status) && typeof parsed.output === 'string') {
    return { text: parsed.output, command: parsed, raw: JSON.stringify(parsed, null, 2) }
  }
  if (parsed.untrusted_mcp_output === true || parsed.trust_boundary === 'untrusted_external_mcp_tool_output' || mcpRun) {
    const artifacts = Array.isArray(parsed.artifacts) && parsed.artifacts.length
      ? parsed.artifacts
      : (Array.isArray(mcpRun?.artifacts) ? mcpRun.artifacts : [])
    const status = mapMcpRunStatus(entry, parsed)
    const isErr = status === 'error' || status === 'cancelled'
    const bodyText = typeof parsed.text === 'string' ? parsed.text : (typeof parsed.error === 'string' ? parsed.error : '')
    const structured = parsed.structured_content !== undefined ? parsed.structured_content : null
    return {
      text: bodyText,
      mcp: {
        server_id: parsed.server_id || mcpRun?.server_id || '',
        server_name: parsed.server_name || mcpRun?.server_name || parsed.server_id || mcpRun?.server_id || '',
        tool_name: parsed.tool_name || mcpRun?.tool_name || entry?.tool_name || '',
        namespaced_name: parsed.namespaced_name || mcpRun?.namespaced_name || entry?.tool_name || '',
        status,
        is_error: isErr,
        error_code: parsed.error_code || entry?.error_code || mcpRun?.error_code || mcpRun?.unknown_code || '',
        error_message: typeof parsed.error === 'string' ? parsed.error : (mcpRun?.unknown_reason || ''),
        text: bodyText,
        structured_content: structured,
        artifacts,
        truncated: Boolean(parsed.truncated || entry?.result?.truncated),
      },
      raw: JSON.stringify(parsed, null, 2),
    }
  }
  return { text: JSON.stringify(parsed, null, 2) }
}

export function taskFileLink(href, project = false) {
  const path = href.startsWith('./') ? href.slice(2) : href
  let decoded
  try { decoded = decodeURIComponent(path) } catch { return null }
  if (decoded.replaceAll('\\', '/').split('/').some(part => part.toLowerCase() === '.knowledge')) {
    if (!path.startsWith('.knowledge/') || /%(?:2f|5c|2e|25)/i.test(path) || /[%\\:\0?#]/.test(decoded) || decoded.split('/').some(part => !part || part === '.' || part === '..')) return null
    return path
  }
  if (path.startsWith('inputs/') || path.startsWith('outputs/') || (project && path.startsWith('project-files/'))) return path
  if (project && path && !path.startsWith('#') && !path.startsWith('//') && (!/^[a-z][a-z0-9+.-]*:/i.test(path) || /^[a-z]:[/\\]/i.test(path))) return path
  return null
}

export const INSPECTOR_CONTEXT_PARTS = ['instructions', 'tools', 'history', 'summary', 'pendingInput']

export const INSPECTOR_CONTEXT_COLORS = {
  instructions: '#647587',
  tools: '#469ab5',
  history: '#6aab9c',
  summary: '#bd8693',
  pendingInput: '#d1a456',
  unclassified: '#9099a2',
  toolSuccess: '#6aab9c',
  toolError: '#b4453c',
  subAgent: '#8c80ac',
  compaction: '#bd8693',
  modelInput: '#469ab5',
  modelDeltaPositive: '#469ab5',
  modelDeltaNegative: '#bd8693',
}

const validCount = value => (Number.isSafeInteger(value) && value >= 0 ? value : null)
const validLimit = value => (Number.isSafeInteger(value) && value > 0 ? value : null)
const validDuration = value => (typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value : null)
const parseStamp = value => {
  if (typeof value === 'number' && Number.isFinite(value)) return value > 1e12 ? value : value * 1000
  if (typeof value === 'string' && value) {
    const parsed = Date.parse(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

const mapMcpRunToToolStatus = run => {
  if (!run || typeof run !== 'object') return 'pending'
  if (run.status === 'UNKNOWN' || run.dispatch_uncertain) return 'unknown'
  if (run.status === 'FINISHED') return 'success'
  if (run.status === 'FAILED') return 'error'
  if (run.status === 'CANCELLED') return 'cancelled'
  if (run.status === 'DISPATCHING') return 'running'
  return 'pending'
}

const isToolEntryRunning = entry => (
  ['pending', 'running'].includes(entry?.status)
  || ['ADMITTED', 'DISPATCHING'].includes(entry?.mcp_run?.status)
  || ['running', 'stopping'].includes(commandStatus(entry))
)

const isToolEntryFailed = entry => (
  ['error', 'cancelled', 'unknown'].includes(entry?.status)
  || ['FAILED', 'CANCELLED'].includes(entry?.mcp_run?.status)
  || isMcpUnknown(entry)
  || ['unknown', 'failed', 'timeout'].includes(commandStatus(entry))
)

export function formatInspectorCompact(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  if (Math.abs(value) >= 1000000) return `${(value / 1000000).toFixed(2)}M`
  if (Math.abs(value) >= 1000) return `${(value / 1000).toFixed(1)}k`
  return String(value)
}

export function formatInspectorDuration(ms) {
  if (typeof ms !== 'number' || !Number.isFinite(ms) || ms < 0) return '—'
  if (ms < 1000) return `${Math.round(ms)} ms`
  const totalSeconds = Math.floor(ms / 1000)
  if (totalSeconds < 60) return `${(ms / 1000).toFixed(1)}s`
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  if (minutes < 60) return `${minutes}m ${seconds}s`
  const hours = Math.floor(minutes / 60)
  return `${hours}h ${minutes % 60}m`
}

export function buildTaskInsightSummary(detail, task, contextPayload = null, options = {}) {
  const nowMs = typeof options.nowMs === 'number' && Number.isFinite(options.nowMs) ? options.nowMs : Date.now()
  const activeTask = task || detail?.task || null
  const taskId = activeTask?.tid || ''
  const timeline = Array.isArray(detail?.timeline) ? detail.timeline : []
  const mcpRuns = Array.isArray(detail?.mcp_runs) ? detail.mcp_runs : []
  const mcpTools = Array.isArray(activeTask?.config_snapshot?.mcp_tools) ? activeTask.config_snapshot.mcp_tools : []

  // Merge timeline tools with extra MCP runs (including child-session MCP runs).
  const rootTools = timeline.filter(entry => entry?.kind === 'tool')
  const matchedCallKeys = new Set(rootTools.map(entry => `${entry.turn_id || ''}::${entry.tool_call_id || ''}`))
  const extraMcpTools = mcpRuns
    .filter(run => {
      if (!run?.job_id) return false
      const isChild = Boolean(taskId && run.session_id && run.session_id !== taskId)
      const key = `${run.turn_id || ''}::${run.tool_call_id || ''}`
      return isChild || !matchedCallKeys.has(key)
    })
    .map(run => {
      const isChild = Boolean(taskId && run.session_id && run.session_id !== taskId)
      const matchedTool = mcpTools.find(item => item.namespaced_name === run.namespaced_name || (item.server_id === run.server_id && item.name === run.tool_name))
      const serverLabel = run.server_name || matchedTool?.server_name || run.server_id || 'MCP'
      const toolLabel = matchedTool?.title || run.tool_name || run.namespaced_name || ''
      return {
        id: `mcp_job:${run.job_id}`,
        kind: 'tool',
        turn_id: run.turn_id || '',
        session_id: run.session_id || '',
        is_child_session: isChild,
        tool_call_id: run.tool_call_id || '',
        tool_name: run.namespaced_name || run.tool_name || '',
        display_name: `${serverLabel}: ${toolLabel}`,
        status: mapMcpRunToToolStatus(run),
        error_code: run.error_code || run.unknown_code || '',
        mcp_run: run,
        arguments: {},
        created_at: run.updated_at || run.created_at || null,
      }
    })

  const tools = [...rootTools, ...extraMcpTools].map(entry => {
    const cmdStatus = commandStatus(entry)
    const durationMs = validDuration(entry.duration_ms)
    const failed = isToolEntryFailed(entry)
    const running = !failed && isToolEntryRunning(entry)
    return {
      ...entry,
      commandStatus: cmdStatus,
      durationMs,
      isFailed: failed,
      isRunning: running,
      isUnknown: isMcpUnknown(entry) || cmdStatus === 'unknown' || entry.status === 'unknown',
      summary: toolDisplaySummary(entry),
    }
  })

  const subtasks = timeline
    .filter(entry => entry?.kind === 'sub_agent')
    .map(entry => {
      const normalizedStatus = String(entry.status || '').toLowerCase()
      return {
        ...entry,
        isFailed: ['failed', 'error', 'cancelled'].includes(normalizedStatus) || Boolean(entry.error),
        isRunning: ['running', 'pending'].includes(normalizedStatus),
      }
    })

  // Deduplicate per-request model calls if present in timeline (forward-compatible).
  const seenModelCalls = new Set()
  const rawModelRequests = []
  for (const entry of timeline) {
    if (entry?.kind !== 'model_success' && entry?.kind !== 'model_failure') continue
    const callKey = entry.call_id ? `${entry.turn_id || ''}::${entry.call_id}::${entry.attempt ?? 1}` : entry.id
    if (callKey && seenModelCalls.has(callKey)) continue
    if (callKey) seenModelCalls.add(callKey)
    rawModelRequests.push(entry)
  }
  const modelRequests = rawModelRequests.map((entry, index) => {
    const u = entry.usage && typeof entry.usage === 'object' ? entry.usage : {}
    const inputTokens = validCount(u.input_tokens)
    const outputTokens = validCount(u.output_tokens)
    const reasoningTokens = validCount(u.reasoning_tokens)
    const cacheReadTokens = validCount(u.cache_read_tokens)
    const prevInput = index > 0 ? validCount(rawModelRequests[index - 1]?.usage?.input_tokens) : null
    return {
      ...entry,
      id: entry.id || `req:${index + 1}`,
      seq: index + 1,
      inputTokens,
      outputTokens,
      reasoningTokens,
      cacheReadTokens,
      delta: inputTokens !== null && prevInput !== null ? inputTokens - prevInput : null,
      failed: entry.kind === 'model_failure',
      durationMs: validDuration(entry.duration_ms ?? entry.metadata?.duration_ms),
    }
  })

  // Choose freshest valid token_usage between detail and task_context response.
  const detailUsage = detail?.token_usage && typeof detail.token_usage === 'object' ? detail.token_usage : null
  const liveUsage = contextPayload?.token_usage && typeof contextPayload.token_usage === 'object' ? contextPayload.token_usage : null
  const rawUsage = (liveUsage && ((validCount(liveUsage.reported_calls) ?? 0) >= (validCount(detailUsage?.reported_calls) ?? 0)))
    ? liveUsage
    : (detailUsage || liveUsage || {})

  const inputTokens = validCount(rawUsage.input_tokens)
  const outputTokens = validCount(rawUsage.output_tokens)
  const reasoningTokens = validCount(rawUsage.reasoning_tokens)
  const latestInputTokens = validCount(rawUsage.latest_input_tokens)
  const cacheReadTokens = validCount(rawUsage.cache_read_tokens)
  const cacheInputTokens = validLimit(rawUsage.cache_input_tokens)
  const reportedCalls = validCount(rawUsage.reported_calls)
  const cacheMissingCalls = validCount(rawUsage.cache_missing_calls) ?? 0
  const totalTokens = (inputTokens !== null || outputTokens !== null)
    ? (inputTokens ?? 0) + (outputTokens ?? 0)
    : null
  const cacheHitRate = (
    cacheReadTokens !== null
    && cacheInputTokens !== null
    && cacheReadTokens <= cacheInputTokens
  )
    ? cacheReadTokens / cacheInputTokens
    : null

  const usage = {
    inputTokens,
    outputTokens,
    reasoningTokens,
    latestInputTokens,
    cacheReadTokens,
    cacheInputTokens,
    reportedCalls,
    cacheMissingCalls,
    totalTokens,
    cacheHitRate,
  }

  const requestCount = modelRequests.length > 0 ? modelRequests.length : reportedCalls

  // Build per-cycle execution series directly from real timeline entries.
  const cycleMap = new Map()
  for (const entry of timeline) {
    if (!Number.isFinite(entry?.cycle)) continue
    const cycle = entry.cycle
    let bucket = cycleMap.get(cycle)
    if (!bucket) {
      bucket = {
        id: `cycle:${cycle}`,
        cycle,
        entries: [],
        turnIds: new Set(),
        firstMs: null,
        lastMs: null,
        startedAt: null,
        endedAt: null,
        toolCount: 0,
        toolSuccessCount: 0,
        toolErrorCount: 0,
        toolRunningCount: 0,
        subAgentCount: 0,
        errorCount: 0,
        compactionCount: 0,
        hasReasoning: false,
        hasAssistant: false,
        measuredToolCount: 0,
        toolDurationSum: 0,
      }
      cycleMap.set(cycle, bucket)
    }
    bucket.entries.push(entry)
    if (entry.turn_id) bucket.turnIds.add(entry.turn_id)
    const ts = parseStamp(entry.created_at)
    if (ts !== null) {
      if (bucket.firstMs === null || ts < bucket.firstMs) {
        bucket.firstMs = ts
        bucket.startedAt = entry.created_at
      }
      if (bucket.lastMs === null || ts > bucket.lastMs) {
        bucket.lastMs = ts
        bucket.endedAt = entry.created_at
      }
    }
    if (entry.kind === 'tool') {
      bucket.toolCount++
      if (isToolEntryFailed(entry)) {
        bucket.toolErrorCount++
        bucket.errorCount++
      } else if (isToolEntryRunning(entry)) {
        bucket.toolRunningCount++
      } else {
        bucket.toolSuccessCount++
      }
      const d = validDuration(entry.duration_ms)
      if (d !== null) {
        bucket.measuredToolCount++
        bucket.toolDurationSum += d
      }
    } else if (entry.kind === 'sub_agent') {
      bucket.subAgentCount++
      const subStatus = String(entry.status || '').toLowerCase()
      if (['failed', 'error', 'cancelled'].includes(subStatus) || entry.error) bucket.errorCount++
    } else if (entry.kind === 'error' || entry.kind === 'model_failure' || entry.kind === 'context_compaction_failed' || entry.kind === 'run_cancelled') {
      bucket.errorCount++
    } else if (entry.kind === 'memory_compact_completed') {
      if (entry.compaction_failed) bucket.errorCount++
      else bucket.compactionCount++
    } else if (entry.kind === 'reasoning') {
      bucket.hasReasoning = true
    } else if (entry.kind === 'assistant') {
      bucket.hasAssistant = true
    }
  }

  const cycleRows = [...cycleMap.values()]
    .sort((a, b) => a.cycle - b.cycle)
    .map(bucket => ({
      id: bucket.id,
      cycle: bucket.cycle,
      turnIds: [...bucket.turnIds],
      startedAt: bucket.startedAt,
      endedAt: bucket.endedAt,
      spanMs: bucket.firstMs !== null && bucket.lastMs !== null ? Math.max(0, bucket.lastMs - bucket.firstMs) : null,
      toolCount: bucket.toolCount,
      toolSuccessCount: bucket.toolSuccessCount,
      toolErrorCount: bucket.toolErrorCount,
      toolRunningCount: bucket.toolRunningCount,
      subAgentCount: bucket.subAgentCount,
      errorCount: bucket.errorCount,
      compactionCount: bucket.compactionCount,
      hasReasoning: bucket.hasReasoning,
      hasAssistant: bucket.hasAssistant,
      measuredToolCount: bucket.measuredToolCount,
      toolDurationMs: bucket.measuredToolCount > 0 ? bucket.toolDurationSum : null,
      entries: bucket.entries,
    }))

  // Context snapshot & real category composition from task_context.
  const rawContext = contextPayload?.context && typeof contextPayload.context === 'object' ? contextPayload.context : null
  const rawParts = rawContext?.estimates?.parts && typeof rawContext.estimates.parts === 'object' ? rawContext.estimates.parts : null
  const estimatedTotal = validCount(rawContext?.estimates?.total)
  const latestTokens = estimatedTotal ?? latestInputTokens
  const latestSource = estimatedTotal !== null ? 'estimate' : latestInputTokens !== null ? 'last_request' : 'none'
  const contextWindow = (
    validLimit(rawContext?.limits?.contextWindow)
    ?? validLimit(rawContext?.limits?.runtimeContextWindow)
    ?? validLimit(detail?.runtime_settings?.context_length)
    ?? validLimit(activeTask?.config_snapshot?.context_length)
  )
  const compactionThreshold = validLimit(rawContext?.limits?.compactionThreshold)
  const maxOutputTokens = validLimit(rawContext?.limits?.maxOutputTokens) ?? validLimit(activeTask?.config_snapshot?.max_output_tokens)
  const outputReserve = validLimit(rawContext?.limits?.outputReserve)

  const partsList = []
  let knownPartsSum = 0
  if (rawParts) {
    for (const key of INSPECTOR_CONTEXT_PARTS) {
      const value = validCount(rawParts[key])
      if (value !== null) {
        knownPartsSum += value
        partsList.push({ key, value, color: INSPECTOR_CONTEXT_COLORS[key] })
      }
    }
  }
  const compositionTotal = estimatedTotal !== null ? Math.max(estimatedTotal, knownPartsSum) : (partsList.length ? knownPartsSum : null)
  if (partsList.length && compositionTotal !== null && compositionTotal > knownPartsSum) {
    partsList.push({ key: 'unclassified', value: compositionTotal - knownPartsSum, color: INSPECTOR_CONTEXT_COLORS.unclassified })
  }
  const normalizedParts = partsList.map(part => ({
    ...part,
    share: compositionTotal && compositionTotal > 0 ? part.value / compositionTotal : 0,
  }))
  const hasComposition = normalizedParts.length > 0 && (compositionTotal ?? 0) > 0
  const usageRatio = latestTokens !== null && contextWindow !== null ? latestTokens / contextWindow : null
  const clampedPercent = usageRatio !== null ? Math.max(0, Math.min(100, usageRatio * 100)) : null

  const compactionEvents = timeline.filter(entry => (
    entry?.kind === 'memory_compact_started'
    || entry?.kind === 'memory_compact_completed'
    || entry?.kind === 'context_compaction_failed'
  ))
  const completedTimelineCompactions = compactionEvents.filter(entry => entry.kind === 'memory_compact_completed' && !entry.compaction_failed).length
  const lastCompaction = rawContext?.lastCompaction && typeof rawContext.lastCompaction === 'object' ? rawContext.lastCompaction : null
  const completedCompactionCount = completedTimelineCompactions > 0 ? completedTimelineCompactions : (lastCompaction ? 1 : 0)

  const context = {
    available: Boolean(rawContext),
    contextVersion: typeof rawContext?.contextVersion === 'string' ? rawContext.contextVersion : null,
    projectionStage: rawContext?.projectionStage || null,
    estimator: rawContext?.estimates?.estimator || null,
    estimatedTotal,
    latestTokens,
    latestSource,
    window: contextWindow,
    compactionThreshold,
    maxOutputTokens,
    outputReserve,
    usageRatio,
    clampedPercent,
    parts: normalizedParts,
    compositionTotal,
    hasComposition,
    counts: rawContext?.counts && typeof rawContext.counts === 'object' ? rawContext.counts : null,
    lastCompaction,
    compactionStatus: contextPayload?.compaction && typeof contextPayload.compaction === 'object' ? contextPayload.compaction : null,
    compactionEvents,
    completedCompactionCount,
  }

  // Noteworthy events: concrete titles/details for failures, issues, and compactions.
  const noteworthy = []
  for (const entry of timeline) {
    if (!entry) continue
    if (entry.kind === 'error' || entry.kind === 'model_failure') {
      noteworthy.push({
        id: entry.id || `err:${noteworthy.length}`,
        kind: entry.kind,
        category: 'error',
        severity: 'danger',
        created_at: entry.created_at,
        cycle: Number.isFinite(entry.cycle) ? entry.cycle : null,
        errorCode: entry.error_code || entry.model_failure?.category || '',
        modelFailure: entry.model_failure || null,
        text: entry.text || '',
        status: entry.status || 'failed',
        entry,
      })
    } else if (entry.kind === 'run_cancelled') {
      noteworthy.push({
        id: entry.id || `cancel:${noteworthy.length}`,
        kind: entry.kind,
        category: 'cancelled',
        severity: 'danger',
        created_at: entry.created_at,
        cycle: Number.isFinite(entry.cycle) ? entry.cycle : null,
        status: 'cancelled',
        entry,
      })
    } else if (entry.kind === 'context_compaction_failed' || (entry.kind === 'memory_compact_completed' && entry.compaction_failed)) {
      noteworthy.push({
        id: entry.id || `compact-fail:${noteworthy.length}`,
        kind: entry.kind,
        category: 'compaction',
        severity: 'danger',
        created_at: entry.created_at,
        cycle: Number.isFinite(entry.cycle) ? entry.cycle : null,
        status: 'failed',
        entry,
      })
    } else if (entry.kind === 'memory_compact_completed') {
      noteworthy.push({
        id: entry.id || `compact:${noteworthy.length}`,
        kind: entry.kind,
        category: 'compaction',
        severity: 'info',
        created_at: entry.created_at,
        cycle: Number.isFinite(entry.cycle) ? entry.cycle : null,
        status: 'completed',
        entry,
      })
    } else if (entry.kind === 'tool' && isToolEntryFailed(entry)) {
      noteworthy.push({
        id: entry.id || `tool-fail:${noteworthy.length}`,
        kind: 'tool',
        category: 'tool',
        severity: 'danger',
        created_at: entry.created_at,
        cycle: Number.isFinite(entry.cycle) ? entry.cycle : null,
        toolName: entry.tool_name || '',
        displayName: entry.display_name || '',
        summary: toolDisplaySummary(entry),
        errorCode: entry.error_code || entry.mcp_run?.error_code || entry.mcp_run?.unknown_code || '',
        commandStatus: commandStatus(entry),
        status: isMcpUnknown(entry) ? 'unknown' : (entry.status || 'error'),
        entry,
      })
    } else if (entry.kind === 'sub_agent') {
      const subStatus = String(entry.status || '').toLowerCase()
      if (['failed', 'error', 'cancelled'].includes(subStatus) || entry.error) {
        noteworthy.push({
          id: entry.id || `sub-fail:${noteworthy.length}`,
          kind: 'sub_agent',
          category: 'sub_agent',
          severity: 'danger',
          created_at: entry.created_at,
          cycle: Number.isFinite(entry.cycle) ? entry.cycle : null,
          childSessionId: entry.child_session_id || '',
          text: entry.error || '',
          status: subStatus || 'failed',
          entry,
        })
      }
    }
  }
  for (const extra of extraMcpTools) {
    if (!isToolEntryFailed(extra)) continue
    noteworthy.push({
      id: extra.id,
      kind: 'tool',
      category: 'tool',
      severity: 'danger',
      created_at: extra.created_at,
      cycle: null,
      toolName: extra.tool_name,
      displayName: extra.display_name,
      summary: extra.mcp_run?.unknown_reason || '',
      errorCode: extra.error_code || '',
      status: extra.status,
      entry: extra,
    })
  }
  noteworthy.reverse()
  const failureCount = noteworthy.filter(item => item.severity === 'danger').length

  // Wall clock & timing breakdown.
  const startMs = parseStamp(activeTask?.created_at)
  const isTerminal = ['COMPLETED', 'FAILED', 'INTERRUPTED', 'CANCELLED'].includes(String(activeTask?.status || '').toUpperCase())
  const endMs = isTerminal ? parseStamp(activeTask?.updated_at) : nowMs
  const wallMs = startMs !== null && endMs !== null ? Math.max(0, endMs - startMs) : null

  const measuredTools = tools.filter(tool => tool.durationMs !== null)
  const toolDurationTotalMs = measuredTools.length > 0
    ? measuredTools.reduce((sum, tool) => sum + tool.durationMs, 0)
    : null
  const measuredModels = modelRequests.filter(req => req.durationMs !== null)
  const modelDurationTotalMs = measuredModels.length > 0
    ? measuredModels.reduce((sum, req) => sum + req.durationMs, 0)
    : null

  const toolGroupMap = new Map()
  for (const tool of tools) {
    const key = tool.tool_name || tool.display_name || 'unknown'
    let group = toolGroupMap.get(key)
    if (!group) {
      group = {
        key,
        toolName: tool.tool_name || '',
        displayName: tool.display_name || '',
        count: 0,
        measuredCount: 0,
        totalMs: 0,
        maxMs: null,
        errorCount: 0,
      }
      toolGroupMap.set(key, group)
    }
    group.count++
    if (tool.isFailed) group.errorCount++
    if (tool.durationMs !== null) {
      group.measuredCount++
      group.totalMs += tool.durationMs
      group.maxMs = group.maxMs === null ? tool.durationMs : Math.max(group.maxMs, tool.durationMs)
    }
  }
  const toolBreakdown = [...toolGroupMap.values()]
    .map(group => ({
      ...group,
      totalMs: group.measuredCount > 0 ? group.totalMs : null,
      share: toolDurationTotalMs && toolDurationTotalMs > 0 && group.measuredCount > 0 ? group.totalMs / toolDurationTotalMs : 0,
    }))
    .sort((a, b) => (b.totalMs ?? -1) - (a.totalMs ?? -1) || b.count - a.count)

  const slowestTools = [...measuredTools]
    .sort((a, b) => b.durationMs - a.durationMs)
    .slice(0, 8)

  // Execution lanes for parent + child agents (matching WSL familyLanes).
  const agentLanes = []
  if (activeTask) {
    const laneStart = startMs ?? parseStamp(timeline[0]?.created_at)
    const laneEnd = Math.max((laneStart ?? 0) + 1, endMs ?? parseStamp(timeline.at(-1)?.created_at) ?? (laneStart ?? 0) + 1)
    const span = Math.max(1, laneEnd - (laneStart ?? 0))
    agentLanes.push({
      id: activeTask.tid || 'parent',
      isParent: true,
      title: activeTask.title || '',
      agentName: activeTask.config_snapshot?.agent_profile?.name || '',
      model: detail?.runtime_settings?.model || activeTask.model || '',
      status: activeTask.status || '',
      createdAt: activeTask.created_at || null,
      endedAt: isTerminal ? activeTask.updated_at || null : null,
      left: 0,
      width: 100,
      inputTokens,
      outputTokens,
      requestCount,
    })
    for (const [index, child] of subtasks.entries()) {
      const childStart = parseStamp(child.created_at)
      const left = laneStart !== null && childStart !== null
        ? Math.max(0, Math.min(98, ((childStart - laneStart) / span) * 100))
        : 0
      const width = child.isRunning
        ? Math.max(2, 100 - left)
        : Math.max(2, Math.min(100 - left, 14))
      agentLanes.push({
        id: child.child_session_id || child.id || `child:${index + 1}`,
        isParent: false,
        index: index + 1,
        childSessionId: child.child_session_id || '',
        status: child.status || '',
        createdAt: child.created_at || null,
        endedAt: child.isRunning ? null : (child.updated_at || child.created_at || null),
        finalOutput: child.final_output || '',
        error: child.error || '',
        cycle: Number.isFinite(child.cycle) ? child.cycle : null,
        left,
        width,
        entry: child,
      })
    }
  }

  return {
    timeline,
    tools,
    subtasks,
    childMcpRuns: extraMcpTools.filter(item => item.is_child_session),
    modelRequests,
    hasPerRequestSeries: modelRequests.length > 0,
    requestCount,
    cycleRows,
    cycleCount: cycleRows.length,
    usage,
    context,
    noteworthy,
    failureCount,
    timing: {
      wallMs,
      toolDurationTotalMs,
      measuredToolCount: measuredTools.length,
      modelDurationTotalMs,
      measuredModelCount: measuredModels.length,
      toolBreakdown,
      slowestTools,
    },
    agentLanes,
  }
}
