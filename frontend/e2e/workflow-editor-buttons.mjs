import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const cdpUrl = process.env.VECTORVEIN_CDP_URL || 'http://127.0.0.1:9222'
const browser = await chromium.connectOverCDP(cdpUrl)
const page = browser.contexts()
  .flatMap((context) => context.pages())
  .find((candidate) => candidate.url().includes('127.0.0.1:8787'))

if (!page) {
  await browser.close()
  throw new Error('No VectorVein pywebview page is connected to the CDP endpoint')
}

const errors = []
page.on('pageerror', (error) => errors.push(`pageerror: ${error.message}`))
page.on('console', (message) => {
  if (message.type() === 'error') errors.push(`console: ${message.text()}`)
})

const workflows = await page.evaluate(async () => {
  const response = await window.pywebview.api.workflow__list({ need_fast_access: false })
  if (response.status !== 200) throw new Error(`Workflow list failed: ${response.status}`)
  return response.data.workflows
})
const workflow = workflows.find((item) => item.data?.nodes?.length >= 2)
if (!workflow) {
  await browser.close()
  throw new Error('No workflow with at least two nodes is available for the button smoke test')
}

await page.goto(`http://127.0.0.1:8787/#/workflow/editor/${workflow.wid}`)
await page.locator('.vue-flow__node').first().waitFor()
const nodes = page.locator('.vue-flow__node')
const initialCount = await nodes.count()
const firstNode = nodes.nth(0)
const secondNode = nodes.nth(1)

await firstNode.hover()
await firstNode.locator('button[aria-label="克隆节点"]').click()
assert.equal(await nodes.count(), initialCount + 1)

await secondNode.hover()
await secondNode.locator('button[aria-label="忽略节点"]').click()
assert.match(await secondNode.locator('.node').getAttribute('class'), /ignored-node/)
await secondNode.locator('button[aria-label="移除忽略，恢复节点"]').click()
assert.doesNotMatch(await secondNode.locator('.node').getAttribute('class'), /ignored-node/)

const cloneId = await nodes.last().getAttribute('data-id')
if (!cloneId) throw new Error('Cloned node has no data-id')
await page.locator(`.vue-flow__node[data-id="${cloneId}"]`).hover()
await page.locator(`.vue-flow__node[data-id="${cloneId}"] button[aria-label="删除节点"]`).click()
assert.equal(await nodes.count(), initialCount)

if (errors.length > 0) throw new Error(errors.join('\n'))
console.log(JSON.stringify({ workflowId: workflow.wid, initialCount, finalCount: await nodes.count() }))
await browser.close()
