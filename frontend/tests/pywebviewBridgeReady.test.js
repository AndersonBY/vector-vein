import assert from 'node:assert/strict'
import test from 'node:test'
import baseAPI from '../src/api/base.js'

test('baseAPI calls immediately when pywebview api method is already ready', async () => {
  const originalWindow = globalThis.window
  try {
    let calledWith = null
    globalThis.window = {
      pywebview: {
        api: {
          task_agent__profiles: async (param) => {
            calledWith = param
            return { status: 200, data: { agents: [] } }
          },
        },
      },
    }
    const res = await baseAPI('task_agent__profiles', { ok: true })
    assert.deepEqual(calledWith, { ok: true })
    assert.equal(res.status, 200)
  } finally {
    if (originalWindow === undefined) delete globalThis.window
    else globalThis.window = originalWindow
  }
})

test('baseAPI waits when window.pywebview shell exists before api is injected and resolves on pywebviewready', async () => {
  const originalWindow = globalThis.window
  try {
    const listeners = new Map()
    globalThis.window = {
      pywebview: { token: 'booting' },
      addEventListener(name, fn) {
        listeners.set(name, fn)
      },
      removeEventListener(name) {
        listeners.delete(name)
      },
    }

    const pending = baseAPI('task_agent__profiles', {})
    setTimeout(() => {
      globalThis.window.pywebview.api = {
        task_agent__profiles: async () => ({ status: 200, data: { agents: [{ agent_id: 'general' }] } }),
      }
      listeners.get('pywebviewready')?.()
    }, 180)

    const res = await pending
    assert.equal(res.status, 200)
    assert.equal(res.data.agents[0].agent_id, 'general')
  } finally {
    if (originalWindow === undefined) delete globalThis.window
    else globalThis.window = originalWindow
  }
})

test('baseAPI waits beyond 100ms via polling when pywebviewready is not emitted', async () => {
  const originalWindow = globalThis.window
  try {
    globalThis.window = {}
    const pending = baseAPI('setting__get', {})
    setTimeout(() => {
      globalThis.window.pywebview = {
        api: {
          setting__get: async () => ({ status: 200, data: { id: 1 } }),
        },
      }
    }, 320)

    const res = await pending
    assert.equal(res.status, 200)
    assert.equal(res.data.id, 1)
  } finally {
    if (originalWindow === undefined) delete globalThis.window
    else globalThis.window = originalWindow
  }
})
