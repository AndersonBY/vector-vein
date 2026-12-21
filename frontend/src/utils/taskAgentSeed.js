const SEED_TTL_MS = 10000
const seededTaskDetails = new Map()

export function seedTaskDetail(taskId, data) {
  if (!taskId || !data) return
  seededTaskDetails.set(String(taskId), {
    data,
    expiresAt: Date.now() + SEED_TTL_MS,
  })
}

export function consumeSeededTaskDetail(taskId) {
  const key = String(taskId || '')
  const entry = seededTaskDetails.get(key)
  if (!entry) return null
  seededTaskDetails.delete(key)
  return entry.expiresAt >= Date.now() ? entry.data : null
}
