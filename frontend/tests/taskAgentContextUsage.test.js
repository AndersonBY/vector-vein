import { iconButtonFixture } from './taskAgentButtonFixture.js'
import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { createRenderer, h, nextTick, reactive } from 'vue'
import { createI18n } from 'vue-i18n'
import { createServer } from 'vite'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

const flush = async () => {
  for (let i = 0; i < 6; i++) await new Promise(resolve => setImmediate(resolve))
  await nextTick()
}
const deferred = () => {
  let resolve
  const promise = new Promise(yes => {
    resolve = yes
  })
  return { promise, resolve }
}

const VER_A = 'a'.repeat(64)
const VER_B = 'b'.repeat(64)

async function componentSource(path, id) {
  const filename = fileURLToPath(new URL(path, import.meta.url))
  const { descriptor } = parse(await readFile(filename, 'utf8'), { filename })
  const script = compileScript(descriptor, { id })
  const source = script.content.replace('export default', 'const component =')
  const template = compileTemplate({
    source: descriptor.template.content,
    filename,
    id,
    compilerOptions: { bindingMetadata: script.bindings },
  }).code.replace('export function render', 'function render')
  return `${source}\n${template}\ncomponent.render = render; export default component`
}

const createTreeRenderer = () =>
  createRenderer({
    patchProp: (node, key, _old, value) => {
      node.props[key] = value
    },
    insert: (node, parent, anchor) => {
      if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1)
      node.parent = parent
      const index = anchor ? parent.children.indexOf(anchor) : -1
      if (index < 0) parent.children.push(node)
      else parent.children.splice(index, 0, node)
    },
    remove: node => {
      if (node?.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1)
    },
    createElement: type => ({ type, props: {}, children: [], parent: null }),
    createText: text => ({ text }),
    createComment: text => ({ text }),
    setText: (node, text) => {
      node.text = text
    },
    setElementText: (node, text) => {
      node.text = text
    },
    parentNode: node => node.parent,
    nextSibling: node => node.parent?.children[node.parent.children.indexOf(node) + 1] || null,
  })

const textOf = node => [node?.text || '', ...(node?.children || []).map(textOf)].join(' ')

async function withContextUsage(run, initialProps = {}) {
  const previous = globalThis.__ctxUsageTest
  const timers = new Map()
  let nextTimerId = 1
  const realSetTimeout = globalThis.setTimeout
  const realClearTimeout = globalThis.clearTimeout

  globalThis.setTimeout = (fn, delay) => {
    if (delay === 3000) {
      const id = nextTimerId++
      timers.set(id, fn)
      return id
    }
    return realSetTimeout(fn, delay)
  }
  globalThis.clearTimeout = id => {
    if (timers.has(id)) {
      timers.delete(id)
      return
    }
    realClearTimeout(id)
  }

  const state = {
    props: reactive({
      taskId: 'task_ctx_1',
      tokenUsage: null,
      contextWindow: null,
      disabled: false,
      ...initialProps,
    }),
    calls: [],
    refreshes: 0,
    timers,
    runNextPoll: async () => {
      const first = timers.entries().next().value
      if (!first) return false
      const [id, fn] = first
      timers.delete(id)
      fn()
      await flush()
      return true
    },
    request: async () => ({ status: 200, data: {} }),
  }
  globalThis.__ctxUsageTest = state

  const modules = {
    '@/components/IconButton.vue': iconButtonFixture,
    '@/icons': 'export const Refresh={render:()=>null},OffScreenOne=Refresh',
    '/context-usage-test.js': await componentSource('../src/views/Workspace/TaskAgent/TaskAgentContextUsage.vue', 'ctx-usage'),
    '@/api/taskAgent': 'export const taskAgentAPI=(a,p={})=>{const s=globalThis.__ctxUsageTest;s.calls.push({action:a,payload:JSON.parse(JSON.stringify(p))});return s.request(a,p)}',
  }

  const server = await createServer({
    configFile: false,
    root: fileURLToPath(new URL('..', import.meta.url)),
    plugins: [
      {
        name: 'ctx-usage-fixture',
        resolveId: id => (Object.hasOwn(modules, id) ? id : undefined),
        load: id => modules[id],
      },
    ],
    server: { middlewareMode: true, hmr: false, ws: false },
    optimizeDeps: { noDiscovery: true },
    appType: 'custom',
  })

  let app
  let vm
  const root = { type: 'root', props: {}, children: [], parent: null }
  try {
    const Component = (await server.ssrLoadModule('/context-usage-test.js')).default
    const renderer = createTreeRenderer()
    const Host = {
      setup() {
        return () =>
          h(Component, {
            ref: instance => {
              if (instance) vm = instance
            },
            taskId: state.props.taskId,
            tokenUsage: state.props.tokenUsage,
            contextWindow: state.props.contextWindow,
            disabled: state.props.disabled,
            onRefresh: () => {
              state.refreshes++
            },
          })
      },
    }
    app = renderer.createApp(Host)
    app.component('APopover', {
      props: ['open'],
      emits: ['update:open'],
      setup(props, { slots }) {
        return () => h('div', { class: 'a-popover-stub', open: props.open }, [slots.default?.(), slots.content?.()])
      },
    })
    app.component('AButton', {
      props: ['type', 'size', 'disabled', 'loading'],
      setup(props, { slots, attrs }) {
        return () => h('button', { ...props, ...attrs }, slots.default?.())
      },
    })
    app.component('AProgress', {
      props: ['type', 'size', 'strokeWidth', 'percent', 'showInfo'],
      setup(props) {
        return () => h('div', { class: 'a-progress-stub', percent: props.percent })
      },
    })
    const messages = JSON.parse(await readFile(new URL('../src/locales/zh-CN.json', import.meta.url), 'utf8'))
    app.use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': messages } }))
    app.mount(root)
    await flush()
    await run(vm, state, root)
  } finally {
    app?.unmount()
    await server.close()
    globalThis.setTimeout = realSetTimeout
    globalThis.clearTimeout = realClearTimeout
    globalThis.__ctxUsageTest = previous
  }
}

test('TaskAgentContextUsage does not fetch on mount, initializes honestly from latest_input_tokens, clamps percent at 100 and reports unknown/partial cache rates without NaN', async () => {
  await withContextUsage(async (vm, state, root) => {
    // 1. No API call on mount, unknown counts display '—' without inventing 0
    assert.equal(state.calls.length, 0)
    assert.equal(vm.usedTokens, null)
    assert.equal(vm.contextPercent, null)
    assert.equal(vm.cacheHitRate, '—')
    assert.match(textOf(root), /暂无使用数据/)

    // 2. Props provide latest_input_tokens and contextWindow: shows 'last request' source and clamps ring at 100 while preserving actual counts
    state.props.tokenUsage = {
      input_tokens: 150000,
      output_tokens: 4000,
      latest_input_tokens: 150000,
      cache_read_tokens: 45000,
      cache_input_tokens: 100000,
      reported_calls: 2,
      cache_missing_calls: 1,
    }
    state.props.contextWindow = 128000
    await flush()
    assert.equal(vm.usedTokens, 150000)
    assert.equal(vm.totalWindow, 128000)
    assert.equal(vm.contextPercent, 117)
    assert.equal(vm.clampedPercent, 100)
    assert.equal(vm.sourceNote, '最近请求（含缓存）')
    assert.equal(vm.cacheHitRate, '45%')
    assert.equal(vm.cacheMissingCalls, 1)
    assert.match(textOf(root), /部分请求未返回缓存数据/)

    // 3. Zero/invalid cache_input_tokens or reported_calls=0 never produces NaN
    state.props.tokenUsage = {
      latest_input_tokens: 2000,
      cache_read_tokens: 0,
      cache_input_tokens: 0,
      reported_calls: 0,
      cache_missing_calls: 0,
    }
    state.props.contextWindow = 0
    await flush()
    assert.equal(vm.contextPercent, null)
    assert.equal(vm.clampedPercent, null)
    assert.equal(vm.cacheHitRate, '—')
  })
})

test('TaskAgentContextUsage fetches on open, prefers native estimates and limits, polls every 3s while open, and preserves last good data on 503 failure', async () => {
  await withContextUsage(
    async (vm, state, root) => {
      state.request = async action => {
        if (action === 'task_context') {
          return {
            status: 200,
            data: {
              context: {
                contextVersion: VER_A,
                estimates: { total: 32000 },
                limits: { contextWindow: 128000, compactionThreshold: 100000 },
                lastCompaction: null,
              },
              token_usage: {
                input_tokens: 60000,
                output_tokens: 2000,
                latest_input_tokens: 28000,
                cache_read_tokens: 30000,
                cache_input_tokens: 60000,
                reported_calls: 3,
                cache_missing_calls: 0,
              },
              compaction: null,
            },
          }
        }
        return { status: 200, data: {} }
      }

      // Open popover triggers fetchContext and schedules 3s poll
      vm.open = true
      await flush()
      assert.equal(state.calls.length, 1)
      assert.deepEqual(state.calls[0], { action: 'task_context', payload: { task_id: 'task_ctx_1' } })
      assert.equal(vm.usedTokens, 32000)
      assert.equal(vm.totalWindow, 128000)
      assert.equal(vm.compactionThreshold, 100000)
      assert.equal(vm.contextPercent, 25)
      assert.equal(vm.sourceNote, '当前上下文估算')
      assert.equal(vm.cacheHitRate, '50%')
      assert.equal(state.timers.size, 1)

      // Next poll fails with 503: last good data is preserved and loadFailed surfaces Retry
      state.request = async () => ({ status: 503, data: {} })
      await state.runNextPoll()
      assert.equal(vm.loadFailed, true)
      assert.equal(vm.usedTokens, 32000)
      assert.equal(vm.totalWindow, 128000)
      assert.equal(vm.cacheHitRate, '50%')
      assert.match(textOf(root), /无法读取上下文使用情况，请重试。/)

      // Closing popover stops polling when no compaction is pending
      vm.open = false
      await flush()
      assert.equal(state.timers.size, 0)
      // Subsequent task polling replaces a stale popup estimate without background RPCs.
      state.props.tokenUsage = { latest_input_tokens: 42000, reported_calls: 4, cache_read_tokens: 40000, cache_input_tokens: 80000 }
      state.props.contextWindow = 200000
      await flush()
      assert.equal(vm.usedTokens, 42000)
      assert.equal(vm.totalWindow, 200000)
      assert.equal(vm.contextPercent, 21)
      assert.equal(vm.sourceNote, '最近请求（含缓存）')
      assert.equal(state.timers.size, 0)
    },
    {
      tokenUsage: { latest_input_tokens: 10000, cache_read_tokens: 0, cache_input_tokens: 0, reported_calls: 0, cache_missing_calls: 0 },
      contextWindow: 64000,
    },
  )
})

test('TaskAgentContextUsage handles manual compaction queued -> running -> completed, keeps polling when closed until terminal, and respects disabled prop', async () => {
  await withContextUsage(async (vm, state) => {
    let serverCompaction = null
    let estimateTotal = 90000
    state.request = async (action, payload) => {
      if (action === 'task_context') {
        return {
          status: 200,
          data: {
            context: {
              contextVersion: VER_A,
              estimates: { total: estimateTotal },
              limits: { contextWindow: 100000, compactionThreshold: 80000 },
              lastCompaction: null,
            },
            token_usage: { latest_input_tokens: 90000, cache_read_tokens: 10000, cache_input_tokens: 50000, reported_calls: 1, cache_missing_calls: 0 },
            compaction: serverCompaction,
          },
        }
      }
      if (action === 'compact_context') {
        serverCompaction = { request_id: 'req_compact_1', status: 'queued' }
        return {
          status: 200,
          data: {
            compaction: {
              accepted: true,
              requestId: 'req_compact_1',
              actionId: payload.action_id,
            },
          },
        }
      }
      return { status: 200, data: {} }
    }

    vm.open = true
    await flush()
    assert.equal(vm.canCompact, true)

    // Parent busy (disabled=true) disables compaction while still allowing reading usage
    state.props.disabled = true
    await flush()
    assert.equal(vm.canCompact, false)
    state.props.disabled = false
    await flush()
    assert.equal(vm.canCompact, true)

    // Trigger compaction -> accepted means queued, not completed; emits refresh
    await vm.requestCompact()
    const compactCall = state.calls.find(c => c.action === 'compact_context')
    assert.ok(compactCall)
    assert.equal(compactCall.payload.task_id, 'task_ctx_1')
    assert.equal(compactCall.payload.expected_context_version, VER_A)
    assert.match(compactCall.payload.action_id, /^[0-9a-f]{32}$/i)
    assert.equal(vm.compactionState, 'queued')
    assert.equal(vm.canCompact, false, 'Competing compaction must be disabled while queued')
    assert.equal(state.refreshes, 1)

    // Close popover while queued: polling continues until terminal
    vm.open = false
    await flush()
    assert.equal(state.timers.size, 1, 'Polling must continue while compaction is pending even when popover is closed')

    // Poll transitions to running
    serverCompaction = { request_id: 'req_compact_1', status: 'running' }
    await state.runNextPoll()
    assert.equal(vm.compactionState, 'running')
    assert.equal(state.timers.size, 1)

    // Poll transitions to completed: emits refresh and stops background polling since popover is closed
    serverCompaction = { request_id: 'req_compact_1', status: 'completed' }
    estimateTotal = 42000
    await state.runNextPoll()
    assert.equal(vm.compactionState, 'completed')
    assert.equal(vm.usedTokens, 42000)
    assert.equal(state.refreshes, 2)
    assert.equal(state.timers.size, 0, 'Polling must stop once compaction reaches terminal state and popover is closed')
  })
})

test('TaskAgentContextUsage preserves exact action_id and expected_context_version on 503 uncertain retry, and clears attempt on 409 context_changed', async () => {
  await withContextUsage(async (vm, state) => {
    let currentVer = VER_A
    let compactStatus = 503
    let compactData = {}

    state.request = async action => {
      if (action === 'task_context') {
        return {
          status: 200,
          data: {
            context: {
              contextVersion: currentVer,
              estimates: { total: 50000 },
              limits: { contextWindow: 100000, compactionThreshold: 80000 },
              lastCompaction: null,
            },
            token_usage: { latest_input_tokens: 50000, cache_read_tokens: 0, cache_input_tokens: 0, reported_calls: 0, cache_missing_calls: 0 },
            compaction: null,
          },
        }
      }
      if (action === 'compact_context') {
        return { status: compactStatus, data: compactData }
      }
      return { status: 200, data: {} }
    }

    vm.open = true
    await flush()

    // 1. 503 uncertain failure preserves exact action_id + expected_context_version
    await vm.requestCompact()
    assert.equal(vm.compactionState, 'uncertain')
    assert.ok(vm.pendingAttempt)
    const firstCompactPayload = state.calls.filter(c => c.action === 'compact_context')[0].payload

    // Even if contextVersion updates in background before user retries, retry of uncertain attempt reuses exact identity
    currentVer = VER_B
    compactStatus = 409
    compactData = { context_error: 'context_changed' }
    await vm.requestCompact()
    const secondCompactPayload = state.calls.filter(c => c.action === 'compact_context')[1].payload
    assert.deepEqual(secondCompactPayload, firstCompactPayload, 'Uncertain retry must reuse exact action_id and expected_context_version')

    // 2. 409 context_changed clears pendingAttempt, refreshes context to VER_B, and shows changed status
    assert.equal(vm.compactionState, 'changed')
    assert.equal(vm.pendingAttempt, null)
    assert.equal(vm.contextData.contextVersion, VER_B)

    // 3. Subsequent deliberate compact uses new action_id and new VER_B
    compactStatus = 200
    compactData = { compaction: { accepted: true, requestId: 'req_after_409' } }
    await vm.requestCompact()
    const thirdCompactPayload = state.calls.filter(c => c.action === 'compact_context')[2].payload
    assert.notEqual(thirdCompactPayload.action_id, firstCompactPayload.action_id)
    assert.equal(thirdCompactPayload.expected_context_version, VER_B)
    assert.equal(vm.compactionState, 'queued')
  })
})

test('TaskAgentContextUsage ignores stale responses across taskId switches and cleans up timers on unmount', async () => {
  let activeTimersRef
  await withContextUsage(async (vm, state) => {
    activeTimersRef = state.timers
    const slowTask1 = deferred()

    state.request = async (action, payload) => {
      if (action === 'task_context' && payload.task_id === 'task_ctx_1') {
        return slowTask1.promise
      }
      return {
        status: 200,
        data: {
          context: {
            contextVersion: VER_B,
            estimates: { total: 12000 },
            limits: { contextWindow: 64000, compactionThreshold: 50000 },
            lastCompaction: null,
          },
          token_usage: { latest_input_tokens: 12000, cache_read_tokens: 6000, cache_input_tokens: 12000, reported_calls: 1, cache_missing_calls: 0 },
          compaction: null,
        },
      }
    }

    vm.open = true
    await flush()

    // Switch taskId while task_ctx_1 request is in flight
    state.props.taskId = 'task_ctx_2'
    await flush()
    assert.equal(vm.usedTokens, 12000)

    // Resolve stale task_ctx_1 response: must be ignored
    slowTask1.resolve({
      status: 200,
      data: {
        context: {
          contextVersion: VER_A,
          estimates: { total: 99999 },
          limits: { contextWindow: 128000, compactionThreshold: 100000 },
          lastCompaction: null,
        },
      },
    })
    await flush()
    assert.equal(vm.usedTokens, 12000)
    assert.equal(vm.contextData.contextVersion, VER_B)
    assert.equal(state.timers.size, 1)
  })
  assert.equal(activeTimersRef.size, 0, 'Unmounting component must clear all poll timers')
})

// ---------------------------------------------------------------------------
// Task Inspector overview.js & chartTooltip.js unit tests
// ---------------------------------------------------------------------------

test('allocateProviderInput distributes provider input with largest-remainder exact sum and handles missing/null inputs honestly', async () => {
  const {
    CONTEXT_CATEGORIES,
    CONTEXT_COLORS,
    allocateProviderInput,
  } = await import('../src/views/Workspace/TaskAgent/inspector/overview.js')

  assert.deepEqual(CONTEXT_CATEGORIES, ['system', 'tools', 'user', 'assistant', 'results', 'summary'])
  assert.deepEqual(CONTEXT_COLORS, {
    system: '#647587',
    tools: '#469ab5',
    user: '#d1a456',
    assistant: '#8c80ac',
    results: '#6aab9c',
    summary: '#bd8693',
    unclassified: '#9099a2',
  })

  // Largest-remainder tie breaking: 1:1:1 into 10 -> 4, 3, 3 (exact sum = 10, no mutation)
  const equalComp = { system: 1, tools: 1, user: 1, estimated_total: 3 }
  const snapshot = JSON.stringify(equalComp)
  const equalAlloc = allocateProviderInput(equalComp, 10)
  assert.equal(JSON.stringify(equalComp), snapshot)
  assert.equal(equalAlloc.allocated, true)
  assert.equal(equalAlloc.reported, true)
  assert.equal(equalAlloc.total, 10)
  assert.equal(equalAlloc.parts.system, 4)
  assert.equal(equalAlloc.parts.tools, 3)
  assert.equal(equalAlloc.parts.user, 3)
  assert.equal(Object.values(equalAlloc.parts).reduce((s, n) => s + n, 0), 10)

  // Exact sum invariant across 100 varied category mixes and totals
  for (let sample = 1; sample <= 100; sample++) {
    const comp = {
      system: sample * 17,
      tools: sample % 7,
      user: sample % 11,
      assistant: sample % 13,
      results: sample * sample,
      summary: 0,
    }
    const target = sample * 2377
    const res = allocateProviderInput(comp, target)
    const sum = Object.values(res.parts).reduce((s, n) => s + n, 0)
    assert.equal(sum, target)
    assert.ok(Object.values(res.parts).every(n => Number.isInteger(n) && n >= 0))
    assert.equal(res.parts.summary, 0)
  }

  // Missing / invalid inputTokens -> raw composition estimates (allocated: false)
  const rawComp = { system: 120, tools: 420, results: 520, estimated_total: 1100 }
  const unallocated = allocateProviderInput(rawComp, null)
  assert.equal(unallocated.allocated, false)
  assert.equal(unallocated.reported, false)
  assert.equal(unallocated.total, 1100)
  assert.equal(unallocated.parts.system, 120)
  assert.equal(unallocated.parts.tools, 420)
  assert.equal(unallocated.parts.results, 520)
  assert.equal(unallocated.parts.unclassified, 40)

  // Invalid negative / NaN inputTokens treated as missing
  const invalidInput = allocateProviderInput({ system: -5, tools: NaN, results: 50, estimated_total: 50 }, -10)
  assert.equal(invalidInput.allocated, false)
  assert.equal(invalidInput.total, 50)
  assert.equal(invalidInput.parts.results, 50)

  // Measured zero inputTokens -> reported: true, total: 0
  const zeroMeasured = allocateProviderInput({ results: 100, estimated_total: 100 }, 0)
  assert.equal(zeroMeasured.allocated, true)
  assert.equal(zeroMeasured.reported, true)
  assert.equal(zeroMeasured.total, 0)
  assert.equal(zeroMeasured.parts.results, 0)

  // Null composition with positive inputTokens -> placed cleanly in unclassified
  const compNull = allocateProviderInput(null, 2450)
  assert.equal(compNull.allocated, true)
  assert.equal(compNull.total, 2450)
  assert.equal(compNull.parts.unclassified, 2450)
  assert.ok(compNull.categories.includes('unclassified'))
  assert.equal(Object.values(compNull.parts).reduce((s, n) => s + n, 0), 2450)
})

test('computeRequestDeltas skips auxiliary calls, prefers provider input, and falls back to estimated_total cleanly', async () => {
  const { computeRequestDeltas } = await import('../src/views/Workspace/TaskAgent/inspector/overview.js')

  const requests = [
    { key: 't1:m1:1', seq: 1, purpose: 'primary', usage: { input_tokens: 1800, cached_tokens: 600 }, composition: { system: 200, results: 1400, estimated_total: 1600 } },
    { key: 't1:cmp:1', seq: 2, purpose: 'compaction', usage: { input_tokens: 9000 }, composition: { summary: 500, estimated_total: 500 } },
    { key: 't1:m2:1', seq: 3, purpose: 'primary', usage: { input_tokens: 1100, cached_tokens: 200 }, composition: { system: 200, summary: 400, estimated_total: 600 } },
    { key: 't1:m3:1', seq: 4, purpose: 'primary', usage: null, composition: { system: 200, results: 1500, estimated_total: 1700 } },
    { key: 't1:m4:1', seq: 5, purpose: 'primary', usage: null, composition: { system: 200, results: 1900, estimated_total: 2100 } },
    { key: 't1:mem:1', seq: 6, purpose: 'session_memory', usage: { input_tokens: 3000 } },
  ]

  const rows = computeRequestDeltas(requests)
  assert.equal(rows.length, 4)
  assert.deepEqual(rows.map(r => r.key), ['t1:m1:1', 't1:m2:1', 't1:m3:1', 't1:m4:1'])
  assert.equal(rows[0].delta, null)
  assert.equal(rows[1].delta, -700)
  assert.equal(rows[1].providerDelta, -700)
  assert.equal(rows[1].deltaSource, 'provider')
  assert.equal(rows[2].inputTokens, null)
  assert.equal(rows[2].providerDelta, null)
  assert.equal(rows[2].delta, 600) // 1700 est - 1100 prev provider
  assert.equal(rows[3].delta, 400) // 2100 est - 1700 prev est
  assert.equal(rows[3].deltaSource, 'estimated')
})

test('buildCompactionComparisons and computeCategoryDiff pair before/after requests and compute exact savings', async () => {
  const { buildCompactionComparisons, computeCategoryDiff } = await import('../src/views/Workspace/TaskAgent/inspector/overview.js')

  const beforeReq = {
    key: 't1:m1:1',
    seq: 1,
    purpose: 'primary',
    usage: { input_tokens: 10000, cached_tokens: 4000 },
    composition: { system: 1000, tools: 2000, user: 500, assistant: 1500, results: 5000, summary: 0, estimated_total: 10000 },
  }
  const afterReq = {
    key: 't1:m2:1',
    seq: 2,
    purpose: 'primary',
    usage: { input_tokens: 4000, cached_tokens: 1000 },
    composition: { system: 1000, tools: 2000, user: 200, assistant: 200, results: 100, summary: 500, estimated_total: 4000 },
  }

  const diff = computeCategoryDiff(beforeReq, afterReq)
  const resultsRow = diff.find(d => d.category === 'results')
  const summaryRow = diff.find(d => d.category === 'summary')
  assert.equal(resultsRow.before, 5000)
  assert.equal(resultsRow.after, 100)
  assert.equal(resultsRow.delta, -4900)
  assert.equal(summaryRow.before, 0)
  assert.equal(summaryRow.after, 500)
  assert.equal(summaryRow.delta, 500)

  const comparisons = buildCompactionComparisons(
    [beforeReq, afterReq],
    [
      {
        id: 'cmp_1',
        turn_id: 't1',
        cycle: 2,
        status: 'completed',
        before_request_key: 't1:m1:1',
        after_request_key: 't1:m2:1',
        replaced_message_count: 6,
      },
      {
        id: 'cmp_incomplete',
        turn_id: 't1',
        cycle: 3,
        status: 'completed',
        before_request_key: 't1:m2:1',
        after_request_key: null,
        replaced_message_count: null,
      },
    ],
  )

  assert.equal(comparisons.length, 2)
  assert.equal(comparisons[0].comparable, true)
  assert.equal(comparisons[0].beforeTokens, 10000)
  assert.equal(comparisons[0].afterTokens, 4000)
  assert.equal(comparisons[0].savedTokens, 6000)
  assert.equal(comparisons[0].deltaTokens, -6000)
  assert.equal(comparisons[0].savedPercent, 60)
  assert.equal(comparisons[0].categoryDiff.find(d => d.category === 'results').delta, -4900)

  assert.equal(comparisons[1].comparable, false)
  assert.equal(comparisons[1].savedTokens, null)
  assert.equal(comparisons[1].savedPercent, null)
})

test('buildFallbackRequestsFromDetail synthesizes requests from detail.timeline without fabricating composition', async () => {
  const { buildFallbackRequestsFromDetail } = await import('../src/views/Workspace/TaskAgent/inspector/overview.js')

  const requests = buildFallbackRequestsFromDetail({
    task: { model: 'gpt-4o' },
    timeline: [
      { id: 's1', kind: 'model_started', turn_id: 't1', call_id: 'c1', attempt: 1, cycle: 1, created_at: '2026-12-20T00:00:00Z' },
      { id: 'e1', kind: 'model_success', turn_id: 't1', call_id: 'c1', attempt: 1, cycle: 1, usage: { input_tokens: 2400, output_tokens: 300, cache_read_tokens: 800 }, created_at: '2026-12-20T00:00:02Z' },
      { id: 'e2', kind: 'model_failure', turn_id: 't1', call_id: 'c2', attempt: 1, cycle: 2, error_code: 'rate_limit', created_at: '2026-12-20T00:00:05Z' },
    ],
  })

  assert.equal(requests.length, 2)
  assert.equal(requests[0].outcome, 'completed')
  assert.equal(requests[0].duration_ms, 2000)
  assert.equal(requests[0].usage.input_tokens, 2400)
  assert.equal(requests[0].usage.cached_tokens, 800)
  assert.equal(requests[0].usage.uncached_input_tokens, 1600)
  assert.equal(requests[0].composition, null)
  assert.equal(requests[0].estimated, false)
  assert.equal(requests[1].outcome, 'failed')
  assert.equal(requests[1].error_code, 'rate_limit')
  assert.equal(requests[1].usage, null)
})

test('chartTooltip HTML-escapes dynamic strings, highlights hovered category, renders table metrics, and clamps viewport position', async () => {
  const { contextTooltip, escapeHtml, viewportTooltipPosition } = await import('../src/views/Workspace/TaskAgent/inspector/chartTooltip.js')

  assert.equal(escapeHtml('<script>"a"&\'b\'</script>'), '&lt;script&gt;&quot;a&quot;&amp;&#39;b&#39;&lt;/script&gt;')

  const xssRow = {
    seq: 1,
    model: '<img src=x onerror=alert(1)>',
    composition: { system: 100, tools: 200, user: 300, assistant: 0, results: 400, summary: 0, estimated_total: 1000 },
    usage: { input_tokens: 2000, cached_tokens: 1500, uncached_input_tokens: 500 },
  }
  const html = contextTooltip(xssRow, 'results', key => key, 'en-US')
  assert.ok(!html.includes('<img'))
  assert.ok(html.includes('&lt;img src=x onerror=alert(1)&gt;'))
  assert.ok(html.includes('class="inspector-chart-tooltip"'))
  assert.ok(html.includes('data-tooltip-part="results" class="hovered-part"'))
  assert.ok(html.includes('allocated_tokens'))
  assert.ok(html.includes('<td>800</td>'))
  assert.ok(html.includes('40.0%'))
  assert.ok(html.includes('provider_input</span><b>2,000</b>'))
  assert.ok(html.includes('estimated_context</span><b>1,000</b>'))
  assert.ok(html.includes('cached_input</span><b>1,500</b>'))
  assert.ok(html.includes('uncached_input</span><b>500</b>'))
  assert.ok(html.includes('allocation_note'))

  // Missing usage renders honest estimate table and 'usage_not_recorded' without NaN
  const estOnly = contextTooltip({ seq: 2, model: 'm', composition: { user: 0, estimated_total: 0 }, usage: null }, 'user', key => key, 'en-US')
  assert.ok(!/NaN|Infinity/.test(estOnly))
  assert.ok(estOnly.includes('0.0%'))
  assert.ok(estOnly.includes('provider_input</span><b>usage_not_recorded</b>'))
  assert.ok(estOnly.includes('estimate_note'))

  // Viewport positioning guards SSR when window is undefined and clamps inside viewport when defined
  assert.deepEqual(viewportTooltipPosition(null, [50, 60], { contentSize: [270, 200] }), [50, 60])
  const prevWindow = globalThis.window
  try {
    globalThis.window = { innerWidth: 900, innerHeight: 700 }
    const fakeEl = { getBoundingClientRect: () => ({ left: 700, top: 620 }) }
    const [left, top] = viewportTooltipPosition(fakeEl, [80, 60], { contentSize: [280, 300] })
    assert.ok(left + 700 >= 12)
    assert.ok(left + 700 + 280 <= 900 - 12)
    assert.ok(top + 620 >= 12)
    assert.ok(top + 620 + 300 <= 700 - 12)
  } finally {
    if (prevWindow === undefined) delete globalThis.window
    else globalThis.window = prevWindow
  }
})
