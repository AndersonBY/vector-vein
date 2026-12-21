/**
 * @Author: Bi Ying
 * @Date:   2023-07-06 17:21:20
 * @Last Modified by:   Bi Ying
 * @Last Modified time: 2023-07-06 17:29:06
 */
const DEFAULT_BRIDGE_TIMEOUT_MS = 15000
const PARTIAL_API_TIMEOUT_MS = 200
const POLL_INTERVAL_MS = 25

function getPywebviewMethod(path) {
  if (typeof window === 'undefined') return null
  const fn = window.pywebview?.api?.[path]
  return typeof fn === 'function' ? fn : null
}

function waitForPywebviewMethod(path, timeoutMs = DEFAULT_BRIDGE_TIMEOUT_MS) {
  const existing = getPywebviewMethod(path)
  if (existing) return Promise.resolve(existing)

  return new Promise((resolve) => {
    const start = Date.now()
    let settled = false
    let timer = null

    const finish = (fn) => {
      if (settled) return
      settled = true
      if (timer !== null) clearTimeout(timer)
      if (typeof window !== 'undefined' && typeof window.removeEventListener === 'function') {
        window.removeEventListener('pywebviewready', onReady)
      }
      resolve(fn)
    }

    const check = () => {
      const fn = getPywebviewMethod(path)
      if (fn) {
        finish(fn)
        return
      }
      const apiObj = typeof window !== 'undefined' ? window.pywebview?.api : null
      const hasBoundMethods = Boolean(apiObj && typeof apiObj === 'object' && Object.keys(apiObj).length > 0)
      const effectiveTimeout = hasBoundMethods ? Math.min(timeoutMs, PARTIAL_API_TIMEOUT_MS) : timeoutMs
      if (Date.now() - start >= effectiveTimeout) {
        finish(null)
        return
      }
      timer = setTimeout(check, POLL_INTERVAL_MS)
    }

    const onReady = () => check()

    if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
      window.addEventListener('pywebviewready', onReady, { once: true })
    }
    timer = setTimeout(check, 15)
  })
}

export default async function baseAPI(path, parameter) {
  const fn = getPywebviewMethod(path) || await waitForPywebviewMethod(path)
  if (!fn) {
    throw new Error(`PyWebView API method unavailable: ${path}`)
  }
  return await fn.call(window.pywebview.api, parameter)
}