export const CONTEXT_CATEGORIES = ['system', 'tools', 'user', 'assistant', 'results', 'summary']
export const ALL_CONTEXT_CATEGORIES = [...CONTEXT_CATEGORIES, 'unclassified']

export const CONTEXT_COLORS = {
  system: '#647587',
  tools: '#469ab5',
  user: '#d1a456',
  assistant: '#8c80ac',
  results: '#6aab9c',
  summary: '#bd8693',
  unclassified: '#9099a2',
}

export const DELTA_COLORS = {
  growth: '#469ab5',
  reduction: '#6aab9c',
}

// WSL-compatible aliases
export const contextCategories = CONTEXT_CATEGORIES
export const contextColors = CONTEXT_COLORS

export const validCount = value => (Number.isSafeInteger(value) && value >= 0 ? value : null)
export const validPositive = value => (typeof value === 'number' && Number.isFinite(value) && value > 0 ? value : null)

const parseTimestampMs = value => {
  if (typeof value === 'number' && Number.isFinite(value)) return value > 1e12 ? value : value * 1000
  if (typeof value === 'string' && value.trim()) {
    const parsed = Date.parse(value)
    return Number.isFinite(parsed) ? parsed : null
  }
  return null
}

export function formatCompactTokens(value) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  if (Math.abs(value) >= 1_000_000) return `${(value / 1_000_000).toFixed(2)}M`
  if (Math.abs(value) >= 1_000) return `${(value / 1_000).toFixed(1)}k`
  return String(Math.round(value))
}

export function formatDurationMs(ms) {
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

export function requestKeyOf(row) {
  return String(row?.key ?? row?.request_id ?? row?.id ?? '')
}

export function inputUsage(row) {
  const usage = (row?.usage && typeof row.usage === 'object')
    ? row.usage
    : (row?.outcome?.usage && typeof row.outcome.usage === 'object' ? row.outcome.usage : null)
  if (!usage) {
    return { input: null, output: null, cached: null, uncached: null, reasoning: null, total: null }
  }
  const input = validCount(usage.input_tokens)
  const output = validCount(usage.output_tokens)
  const reasoning = validCount(usage.reasoning_tokens)
  const rawCached = usage.cached_tokens !== undefined ? usage.cached_tokens : usage.cache_read_tokens
  const cachedCandidate = validCount(rawCached)
  const cached = input !== null && cachedCandidate !== null && cachedCandidate <= input ? cachedCandidate : null
  const uncached = input !== null && cached !== null ? input - cached : null
  const total = validCount(usage.total_tokens) ?? (input !== null && output !== null ? input + output : null)
  return { input, output, cached, uncached, reasoning, total }
}

export function estimatedInput(row) {
  if (!row || typeof row !== 'object') return null
  const comp = row.composition && typeof row.composition === 'object' ? row.composition : null
  if (comp) {
    const explicit = validCount(comp.estimated_total) ?? validCount(comp.total)
    let known = 0
    let hasAnyPart = false
    for (const key of ALL_CONTEXT_CATEGORIES) {
      const value = validCount(comp[key])
      if (value !== null) {
        known += value
        hasAnyPart = true
      }
    }
    if (explicit !== null) return Math.max(explicit, known)
    if (hasAnyPart) return known
  }
  const direct = validCount(row.estimated_tokens)
  if (direct !== null) return direct
  if (row.parts && typeof row.parts === 'object') {
    let known = 0
    let hasAnyPart = false
    for (const key of ALL_CONTEXT_CATEGORIES) {
      const value = validCount(row.parts[key])
      if (value !== null) {
        known += value
        hasAnyPart = true
      }
    }
    if (hasAnyPart) return known
  }
  return null
}

/**
 * Proportionally allocates provider `inputTokens` across the 6+1 canonical context categories
 * using largest-remainder (Hamilton) rounding so stacked slices sum to EXACT `inputTokens`.
 *
 * - When `inputTokens` is null/missing/invalid: returns raw `composition` estimated values (`allocated: false`).
 * - When `composition` is null/missing but `inputTokens` is present: places `inputTokens` cleanly in `unclassified`.
 * - Never mutates input objects and never produces NaN or negative counts.
 */
export function allocateProviderInput(composition, inputTokens) {
  const reported = validCount(inputTokens)
  const comp = composition && typeof composition === 'object' ? composition : null
  const weights = {}
  let knownSum = 0

  for (const key of CONTEXT_CATEGORIES) {
    const val = comp ? (validCount(comp[key]) ?? 0) : 0
    weights[key] = val
    knownSum += val
  }

  const explicitUnclassified = comp ? (validCount(comp.unclassified) ?? 0) : 0
  knownSum += explicitUnclassified
  const rawEstimatedTotal = comp ? (validCount(comp.estimated_total) ?? validCount(comp.total)) : null
  const estimatedTotal = Math.max(knownSum, rawEstimatedTotal ?? 0)
  const unclassifiedWeight = explicitUnclassified + Math.max(0, estimatedTotal - knownSum)
  if (unclassifiedWeight > 0) {
    weights.unclassified = unclassifiedWeight
  }

  if (reported === null) {
    const categories = Object.keys(weights)
    return {
      total: estimatedTotal,
      estimatedTotal: comp ? estimatedTotal : null,
      reported: false,
      allocated: false,
      hasComposition: comp !== null && estimatedTotal > 0,
      parts: { ...weights },
      categories,
    }
  }

  const total = reported
  let denominator = Object.values(weights).reduce((sum, value) => sum + value, 0)
  if (denominator === 0 && total > 0) {
    weights.unclassified = total
    denominator = total
  }

  const entries = Object.entries(weights).map(([key, weight], order) => {
    const exact = denominator > 0 ? (weight / denominator) * total : 0
    const floor = Math.floor(exact)
    return { key, weight, order, value: floor, fraction: exact - floor }
  })

  const remainder = total - entries.reduce((sum, item) => sum + item.value, 0)
  if (remainder > 0) {
    const ranked = [...entries].sort((a, b) => (b.fraction - a.fraction) || (a.order - b.order))
    for (let index = 0; index < remainder; index++) {
      ranked[index % ranked.length].value += 1
    }
  }

  const parts = Object.fromEntries(entries.map(item => [item.key, item.value]))
  return {
    total,
    estimatedTotal: comp ? estimatedTotal : null,
    reported: true,
    allocated: true,
    hasComposition: comp !== null && estimatedTotal > 0,
    parts,
    categories: entries.map(item => item.key),
  }
}

export function contextDistribution(row) {
  if (!row || typeof row !== 'object') {
    return allocateProviderInput(null, null)
  }
  const comp = row.composition && typeof row.composition === 'object'
    ? row.composition
    : (row.parts && typeof row.parts === 'object'
        ? { ...row.parts, estimated_total: row.estimated_tokens }
        : (validCount(row.estimated_tokens) !== null ? { estimated_total: row.estimated_tokens } : null))
  return allocateProviderInput(comp, inputUsage(row).input)
}

/**
 * Computes signed token delta vs the previous primary request.
 * Prefers `provider_input` (`usage.input_tokens`), falling back to `estimated_total`
 * when provider usage is absent. Auxiliary requests (`compaction`, `session_memory`, etc.)
 * are excluded from the primary sequence.
 */
export function computeRequestDeltas(requests = []) {
  const primary = (Array.isArray(requests) ? requests : []).filter(row => !row?.purpose || row.purpose === 'primary')
  return primary.map((row, index) => {
    const previous = index > 0 ? primary[index - 1] : null
    const usage = inputUsage(row)
    const prevUsage = previous ? inputUsage(previous) : { input: null }
    const estimatedTokens = estimatedInput(row)
    const prevEstimated = previous ? estimatedInput(previous) : null
    const effectiveTokens = usage.input !== null ? usage.input : estimatedTokens
    const prevEffective = prevUsage.input !== null ? prevUsage.input : prevEstimated

    const providerDelta = usage.input !== null && prevUsage.input !== null
      ? usage.input - prevUsage.input
      : null

    let delta = null
    let deltaSource = null
    if (providerDelta !== null) {
      delta = providerDelta
      deltaSource = 'provider'
    } else if (effectiveTokens !== null && prevEffective !== null) {
      delta = effectiveTokens - prevEffective
      deltaSource = (usage.input !== null || prevUsage.input !== null) ? 'mixed' : 'estimated'
    }

    return {
      ...row,
      key: requestKeyOf(row),
      previous,
      previousKey: previous ? requestKeyOf(previous) : null,
      inputTokens: usage.input,
      outputTokens: usage.output,
      cachedTokens: usage.cached,
      uncachedTokens: usage.uncached,
      estimatedTokens,
      effectiveTokens,
      delta,
      providerDelta,
      deltaSource,
      distribution: contextDistribution(row),
    }
  })
}

export function trendRows(requests = [], limit = requests.length) {
  const rows = computeRequestDeltas(requests)
  if (!Number.isFinite(limit) || limit >= rows.length) return rows
  return rows.slice(-Math.max(0, limit))
}

/**
 * Per-category diff table between a previous (baseline) request and current request
 * for "与上一条对比" and compaction before/after comparisons.
 */
export function computeCategoryDiff(prevRequest, currRequest) {
  const prevDist = contextDistribution(prevRequest)
  const currDist = contextDistribution(currRequest)
  const hasUnclassified = (prevDist.parts.unclassified || 0) > 0 || (currDist.parts.unclassified || 0) > 0
  const categories = hasUnclassified ? ALL_CONTEXT_CATEGORIES : CONTEXT_CATEGORIES
  return categories.map(category => {
    const before = prevDist.parts[category] || 0
    const after = currDist.parts[category] || 0
    const delta = after - before
    const percentChange = before > 0 ? (delta / before) * 100 : null
    return {
      category,
      color: CONTEXT_COLORS[category],
      before,
      after,
      delta,
      percentChange,
    }
  })
}

/**
 * Pairs compaction records' `before_request_key` and `after_request_key` against loaded requests
 * to compute before/after tokens, saved tokens, saved percent, and per-category diff.
 */
export function buildCompactionComparisons(requests = [], compactions = []) {
  const byKey = new Map()
  for (const req of Array.isArray(requests) ? requests : []) {
    const key = requestKeyOf(req)
    if (key) byKey.set(key, req)
  }

  return (Array.isArray(compactions) ? compactions : []).map((comp, index) => {
    const beforeKey = comp?.before_request_key || null
    const afterKey = comp?.after_request_key || null
    const beforeRequest = beforeKey ? (byKey.get(beforeKey) || null) : null
    const afterRequest = afterKey ? (byKey.get(afterKey) || null) : null
    const beforeDistribution = beforeRequest ? contextDistribution(beforeRequest) : null
    const afterDistribution = afterRequest ? contextDistribution(afterRequest) : null
    const beforeUsage = beforeRequest ? inputUsage(beforeRequest) : null
    const afterUsage = afterRequest ? inputUsage(afterRequest) : null
    const beforeEst = beforeRequest ? estimatedInput(beforeRequest) : null
    const afterEst = afterRequest ? estimatedInput(afterRequest) : null

    const beforeTokens = beforeUsage?.input ?? beforeEst ?? null
    const afterTokens = afterUsage?.input ?? afterEst ?? null

    let basis = 'none'
    if (beforeUsage?.input != null && afterUsage?.input != null) basis = 'provider'
    else if (beforeTokens !== null && afterTokens !== null) {
      basis = (beforeUsage?.input != null || afterUsage?.input != null) ? 'mixed' : 'estimated'
    }

    const savedTokens = beforeTokens !== null && afterTokens !== null ? beforeTokens - afterTokens : null
    const deltaTokens = beforeTokens !== null && afterTokens !== null ? afterTokens - beforeTokens : null
    const savedRatio = beforeTokens !== null && beforeTokens > 0 && savedTokens !== null
      ? savedTokens / beforeTokens
      : null
    const savedPercent = savedRatio !== null ? savedRatio * 100 : null
    const categoryDiff = beforeRequest && afterRequest
      ? computeCategoryDiff(beforeRequest, afterRequest)
      : []

    return {
      id: comp?.id || `compaction:${index + 1}`,
      compaction: comp,
      status: comp?.status || 'completed',
      cycle: comp?.cycle ?? null,
      createdAt: comp?.created_at || null,
      replacedMessageCount: validCount(comp?.replaced_message_count),
      beforeKey,
      afterKey,
      beforeRequest,
      afterRequest,
      beforeDistribution,
      afterDistribution,
      beforeTokens,
      afterTokens,
      savedTokens,
      deltaTokens,
      savedRatio,
      savedPercent,
      basis,
      comparable: Boolean(beforeRequest && afterRequest),
      categoryDiff,
    }
  })
}

/**
 * Synthesizes per-request records from `detail.timeline` (`model_started`, `model_success`, `model_failure`)
 * when backend `task_inspector` has not returned yet or in unit tests passing only `:detail`.
 * Always keeps `composition: null` and `items: []` — never fabricates category counts.
 */
export function buildFallbackRequestsFromDetail(detail) {
  const timeline = Array.isArray(detail?.timeline) ? detail.timeline : []
  const byCall = new Map()
  const order = []

  for (const ev of timeline) {
    if (!ev || !['model_started', 'model_success', 'model_failure'].includes(ev.kind)) continue
    const turnId = ev.turn_id ?? null
    const opOrCall = ev.call_id || ev.operation_id || ev.id || `seq_${order.length + 1}`
    const attempt = Number.isSafeInteger(ev.attempt) && ev.attempt > 0 ? ev.attempt : 1
    const dedupeKey = `${turnId ?? ''}::${opOrCall}::${attempt}`
    const rkey = `${turnId ?? ''}:${ev.operation_id || ev.call_id || opOrCall}:${attempt}`
    const operation = String(ev.operation || 'agent_cycle')
    const purpose = operation.includes('compact')
      ? 'compaction'
      : operation.includes('memory')
        ? 'session_memory'
        : 'primary'

    if (!byCall.has(dedupeKey)) {
      const entry = {
        key: rkey,
        seq: order.length + 1,
        turn_id: turnId,
        operation_id: ev.operation_id ?? null,
        call_id: ev.call_id ?? null,
        attempt,
        cycle: Number.isFinite(ev.cycle) ? ev.cycle : null,
        purpose,
        model: ev.model || detail?.runtime_settings?.model || detail?.task?.model || null,
        backend: ev.backend || null,
        outcome: 'running',
        started_at: ev.created_at || null,
        completed_at: null,
        duration_ms: null,
        usage: null,
        error_code: null,
        composition: null,
        items: [],
        estimated: false,
      }
      byCall.set(dedupeKey, entry)
      order.push(dedupeKey)
    }

    const entry = byCall.get(dedupeKey)
    if (ev.model) entry.model = ev.model
    if (ev.backend) entry.backend = ev.backend
    if (Number.isFinite(ev.cycle)) entry.cycle = ev.cycle

    if (ev.kind === 'model_started') {
      entry.started_at = ev.created_at || entry.started_at
    } else {
      entry.completed_at = ev.created_at || entry.completed_at
      entry.outcome = ev.kind === 'model_success' ? 'completed' : 'failed'
      entry.error_code = ev.error_code || ev.model_failure?.category || null
      const explicitDuration = validPositive(ev.duration_ms ?? ev.metadata?.duration_ms)
      if (explicitDuration !== null) {
        entry.duration_ms = explicitDuration
      } else {
        const startMs = parseTimestampMs(entry.started_at)
        const endMs = parseTimestampMs(entry.completed_at)
        if (startMs !== null && endMs !== null && endMs >= startMs) {
          entry.duration_ms = endMs - startMs
        }
      }
      if (ev.usage && typeof ev.usage === 'object') {
        const norm = inputUsage({ usage: ev.usage })
        if (norm.input !== null || norm.output !== null || norm.cached !== null || norm.reasoning !== null) {
          entry.usage = {
            input_tokens: norm.input,
            output_tokens: norm.output,
            cached_tokens: norm.cached,
            uncached_input_tokens: norm.uncached,
            reasoning_tokens: norm.reasoning,
            total_tokens: norm.total,
          }
        }
      }
    }
  }

  return order.map(k => byCall.get(k))
}

export function buildFallbackCompactionsFromDetail(detail, requests = []) {
  const timeline = Array.isArray(detail?.timeline) ? detail.timeline : []
  const primary = (Array.isArray(requests) ? requests : []).filter(r => !r?.purpose || r.purpose === 'primary')
  const compactions = []

  for (const ev of timeline) {
    if (!ev || ev.kind !== 'memory_compact_completed') continue
    const evMs = parseTimestampMs(ev.created_at)
    let beforeReq = null
    let afterReq = null
    if (evMs !== null) {
      for (const req of primary) {
        const reqMs = parseTimestampMs(req.started_at || req.completed_at)
        if (reqMs === null) continue
        if (reqMs <= evMs) beforeReq = req
        else if (!afterReq) afterReq = req
      }
    }
    compactions.push({
      id: ev.id || `ev:compaction:${compactions.length + 1}`,
      turn_id: ev.turn_id ?? null,
      cycle: Number.isFinite(ev.cycle) ? ev.cycle : null,
      created_at: ev.created_at || null,
      status: ev.compaction_failed ? 'failed' : 'completed',
      before_request_key: beforeReq ? requestKeyOf(beforeReq) : null,
      after_request_key: afterReq ? requestKeyOf(afterReq) : null,
      replaced_message_count: validCount(ev.replaced_message_count),
    })
  }
  return compactions
}

export function compactionThresholds(limits = {}) {
  if (!limits || typeof limits !== 'object') return []
  const lines = []
  const compactionThreshold = validPositive(limits.compactionThreshold ?? limits.compaction_threshold ?? limits.auto_threshold)
  const effectiveWindow = validPositive(limits.effectiveWindow ?? limits.effective_window)
  const contextWindow = validPositive(limits.contextWindow ?? limits.context_window)

  if (compactionThreshold !== null) {
    lines.push({ value: compactionThreshold, key: 'threshold_compaction_label', type: 'dashed', color: CONTEXT_COLORS.summary })
  }
  if (effectiveWindow !== null && effectiveWindow !== compactionThreshold && effectiveWindow !== contextWindow) {
    lines.push({ value: effectiveWindow, key: 'threshold_effective_label', type: 'dotted', color: CONTEXT_COLORS.user })
  }
  if (contextWindow !== null) {
    lines.push({ value: contextWindow, key: 'threshold_window_label', type: 'solid', color: CONTEXT_COLORS.system })
  }
  return lines
}

export function chartRangeIndices(rows = [], range = null) {
  const last = Math.max(0, rows.length - 1)
  if (!range || !rows.length) return [0, last]
  const start = rows.findIndex(row => requestKeyOf(row) === range.start)
  const end = rows.findIndex(row => requestKeyOf(row) === range.end)
  return start >= 0 && end >= start ? [start, end] : [0, last]
}

export function locateChartRequest(rows = [], range = null, key = '') {
  if (!rows.length || !key) return range
  const [start, end] = chartRangeIndices(rows, range)
  const index = rows.findIndex(row => requestKeyOf(row) === key)
  if (index < 0 || (index >= start && index <= end)) return range
  const width = end - start
  const next = Math.max(0, Math.min(index - Math.floor(width / 2), rows.length - 1 - width))
  return { start: requestKeyOf(rows[next]), end: requestKeyOf(rows[next + width]) }
}

export function compactionMarkers(comparisons = [], visibleRows = []) {
  const keyToIndex = new Map()
  visibleRows.forEach((row, index) => {
    keyToIndex.set(requestKeyOf(row), index)
  })
  const markers = []
  for (const item of Array.isArray(comparisons) ? comparisons : []) {
    if (item.status !== 'completed') continue
    const targetKey = item.afterKey || item.beforeKey
    if (!targetKey || !keyToIndex.has(targetKey)) continue
    markers.push({
      id: item.id,
      index: keyToIndex.get(targetKey),
      requestKey: targetKey,
      requestSeq: item.afterRequest?.seq ?? item.beforeRequest?.seq ?? null,
      comparison: item,
    })
  }
  return markers
}

/**
 * Single source of truth for new Task Inspector i18n keys (zh-CN / en-US).
 * Used as fallback until merged into `frontend/src/locales/{zh-CN,en-US}.json`.
 */
export const INSPECTOR_NEW_I18N = {
  'zh-CN': {
    category_system: '系统提示词',
    category_tools: '工具定义',
    category_user: '用户输入',
    category_assistant: '模型回复',
    category_results: '工具结果',
    category_summary: '压缩摘要',
    category_unclassified: '未分类',
    purpose_primary: '主对话',
    purpose_compaction: '上下文压缩',
    purpose_session_memory: '记忆处理',
    purpose_output_repair: '格式修复',
    category: '类别',
    allocated_tokens: 'Token（按占比分配）',
    estimated_tokens: 'Token（估算）',
    context_share: '占比',
    provider_input: '模型输入',
    estimated_context: '上下文估算',
    cached_input: '缓存命中',
    uncached_input: '未缓存输入',
    usage_not_recorded: '未记录',
    allocation_note: '总量来自模型输入用量，分类按上下文占比分配。',
    estimate_note: 'Token 数量按文本长度估算。',
    input_usage_missing: '未返回输入用量',
    change_from_previous: '相对前一请求',
    delta_description: '蓝色表示输入增长，青绿色表示输入减少；缺少统计的请求留空。',
    estimated_only_note: '当前未记录服务商输入用量，图表展示本地估算分布。',
    all_loaded: '全部已加载',
    recent_requests: '最近 {count} 次',
    locate_selected: '定位选中项',
    window_help: '滚轮缩放或拖动下方滑块调整范围，拖动中间区域平移。',
    loaded_requests: '共 {loaded} 次请求',
    threshold_window_label: '上下文窗口 {tokens}',
    threshold_effective_label: '有效窗口 {tokens}',
    threshold_compaction_label: '压缩阈值 {tokens}',
    trend_activity: '轮次活动',
    settings_title: '洞察显示设置',
    show_threshold: '显示窗口与压缩阈值线',
    show_compactions: '显示压缩标记与对比入口',
    settings_scope: '设置保存在本地，切换任务与刷新后保持生效。',
    reset_settings: '恢复默认设置',
    source_s1_ledger: 'S1 账本',
    source_events: '事件记录',
    inspect_compaction: '压缩前后对比',
    compaction_before: '压缩前请求',
    compaction_after: '压缩后请求',
    compaction_saved: '节省 {tokens} ({percent})',
    compare_context_details: '在上下文中对比详情',
    adjacent_request_delta: '前后请求输入变化',
    adjacent_request_note: '相邻请求还包含当轮新增消息与工具定义，差值反映实际发送规模变化。',
    compare_previous: '与上一条对比',
    view_raw_messages: '查看原始消息',
    raw_messages_title: '原始请求消息与工具定义',
    raw_messages_note: '展示发送给模型适配器的消息、工具定义与响应摘要，敏感凭据已脱敏。',
    raw_messages_truncated: '部分超长字段已截断展示。',
    raw_messages_unavailable: '该请求未保留完整原始消息快照。',
    copy_json: '复制 JSON',
    copied: '已复制到剪贴板',
    copy_failed: '复制失败，请重试',
    all_categories: '全部类别',
    search_context_items: '搜索消息预览、角色或工具名…',
    context_items_count: '共 {count} 条上下文条目',
    tool_calls_count: '{count} 项调用',
    compact_context_btn: '压缩上下文',
    compacting_context: '正在提交压缩…',
    context_diff_summary: '相对 #{before} 变化',
    no_context_items: '当前请求没有可展示的上下文条目。',
    context_item_preview_empty: '此条目没有文本预览。',
    child_created: '子任务创建',
    child_finished: '子任务结束',
    parent_observed: '主任务观察结果',
    parent_unobserved: '主任务等待结果',
    inspect_parent_input: '查看主任务输入',
    search_subtasks: '搜索子任务名称、状态或会话 ID…',
    expand_subtask: '展开 {title}',
    collapse_subtask: '收起 {title}',
    no_matching_subtasks: '没有匹配的子任务',
    timing_parallel_help: '墙钟总耗时中并行重叠只计算一次；累计调用耗时按每次调用单独相加。',
    timing_ttft_help: '从发起模型请求到收到首个有效输出（推理、正文或工具调用）的耗时。',
    timing_ttfc_help: '从发起模型请求到收到首个流数据块（可能为空块）的耗时。',
    timing_response_help: '从首输出或首块到请求结束的流式生成与接收耗时。',
    timing_gap_help: '已记录该区间的起止时间，但区间内部未细分具体步骤。',
    timing_queue_ms: '排队耗时',
  },
  'en-US': {
    category_system: 'System prompt',
    category_tools: 'Tool definitions',
    category_user: 'User input',
    category_assistant: 'Assistant',
    category_results: 'Tool results',
    category_summary: 'Compaction summary',
    category_unclassified: 'Unclassified',
    purpose_primary: 'Primary',
    purpose_compaction: 'Compaction',
    purpose_session_memory: 'Memory',
    purpose_output_repair: 'Repair',
    category: 'Category',
    allocated_tokens: 'Allocated tokens',
    estimated_tokens: 'Estimated tokens',
    context_share: 'Share',
    provider_input: 'Provider input',
    estimated_context: 'Estimated context',
    cached_input: 'Cached input',
    uncached_input: 'Uncached input',
    usage_not_recorded: 'Not recorded',
    allocation_note: 'Total from provider input usage; categories split proportionally by context share.',
    estimate_note: 'Token counts are estimated from message and tool text length.',
    input_usage_missing: 'Input usage not reported',
    change_from_previous: 'Change from previous',
    delta_description: 'Blue indicates input growth; teal indicates reduction. Requests without metrics stay blank.',
    estimated_only_note: 'Provider input usage not recorded; displaying local context estimates.',
    all_loaded: 'All loaded',
    recent_requests: 'Last {count}',
    locate_selected: 'Locate selected',
    window_help: 'Scroll to zoom or drag the slider handles to adjust the range; drag the center to pan.',
    loaded_requests: '{loaded} requests',
    threshold_window_label: 'Context window {tokens}',
    threshold_effective_label: 'Effective window {tokens}',
    threshold_compaction_label: 'Compaction threshold {tokens}',
    trend_activity: 'Cycle activity',
    settings_title: 'Inspector display settings',
    show_threshold: 'Show window & compaction thresholds',
    show_compactions: 'Show compaction markers & comparison',
    settings_scope: 'Saved locally in this browser across tasks and reloads.',
    reset_settings: 'Reset defaults',
    source_s1_ledger: 'S1 ledger',
    source_events: 'Event log',
    inspect_compaction: 'Compaction before vs after',
    compaction_before: 'Before compaction',
    compaction_after: 'After compaction',
    compaction_saved: 'Saved {tokens} ({percent})',
    compare_context_details: 'Compare in Context tab',
    adjacent_request_delta: 'Adjacent request input change',
    adjacent_request_note: 'Adjacent requests also include new messages and tool schemas sent on that turn.',
    compare_previous: 'Compare with previous',
    view_raw_messages: 'View raw messages',
    raw_messages_title: 'Raw request messages & tool schemas',
    raw_messages_note: 'Messages, tool schemas, and response payload captured for this model call. Secrets are redacted.',
    raw_messages_truncated: 'Some oversized fields were truncated for display.',
    raw_messages_unavailable: 'No raw message snapshot was retained for this request.',
    copy_json: 'Copy JSON',
    copied: 'Copied to clipboard',
    copy_failed: 'Copy failed, please retry',
    all_categories: 'All categories',
    search_context_items: 'Search preview, role, or tool name…',
    context_items_count: '{count} context items',
    tool_calls_count: '{count} calls',
    compact_context_btn: 'Compact context',
    compacting_context: 'Requesting compaction…',
    context_diff_summary: 'Change vs #{before}',
    no_context_items: 'No context items captured for this request.',
    context_item_preview_empty: 'No text preview for this item.',
    child_created: 'Subtask created',
    child_finished: 'Subtask finished',
    parent_observed: 'Parent observed result',
    parent_unobserved: 'Awaiting parent observation',
    inspect_parent_input: 'Inspect parent input',
    search_subtasks: 'Search subtask title, status, or session ID…',
    expand_subtask: 'Expand {title}',
    collapse_subtask: 'Collapse {title}',
    no_matching_subtasks: 'No matching subtasks',
    timing_parallel_help: 'Wall clock counts overlapping parallel work once; cumulative work adds each call separately.',
    timing_ttft_help: 'Time from request start to first meaningful output (reasoning, text, or tool call).',
    timing_ttfc_help: 'Time from request start to first stream chunk (which may be empty).',
    timing_response_help: 'Streaming generation and receive time from first output/chunk to request end.',
    timing_gap_help: 'Start and end timestamps are recorded, but individual sub-steps inside this interval are not.',
    timing_queue_ms: 'Queue wait',
  },
}

const interpolate = (template, values) => {
  if (!values || typeof template !== 'string') return template
  return template.replace(/\{(\w+)\}/g, (_, name) => (values[name] !== undefined && values[name] !== null ? String(values[name]) : ''))
}

export function createInspectorTranslator(t, te, localeRef) {
  return (key, values = {}) => {
    const primaryKey = `workspace.taskAgentSpace.task_insight_${key}`
    if (typeof te === 'function' && te(primaryKey)) {
      return t(primaryKey, values)
    }
    const secondaryKey = `views.workspace.taskAgent.inspector.${key}`
    if (typeof te === 'function' && te(secondaryKey)) {
      return t(secondaryKey, values)
    }
    const activeLocale = String(localeRef?.value || 'zh-CN')
    const table = activeLocale.toLowerCase().startsWith('zh')
      ? INSPECTOR_NEW_I18N['zh-CN']
      : INSPECTOR_NEW_I18N['en-US']
    if (Object.hasOwn(table, key)) {
      return interpolate(table[key], values)
    }
    return t(secondaryKey, values)
  }
}
