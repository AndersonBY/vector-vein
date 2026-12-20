import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { createRenderer, h, nextTick } from 'vue'
import { createI18n } from 'vue-i18n'
import { createServer } from 'vite'
import { compileScript, compileTemplate, parse } from 'vue/compiler-sfc'

async function componentSource(path, id) {
  const filename = fileURLToPath(new URL(path, import.meta.url))
  const { descriptor } = parse(await readFile(filename, 'utf8'), { filename })
  const script = compileScript(descriptor, { id })
  const source = script.content
    .replace('export default', 'const component =')
    .replace("'ant-design-vue'", "'virtual:ant'")
    .replace("'@/icons'", "'virtual:icons'")
    .replace("'@/api/user'", "'virtual:api'")
  const template = compileTemplate({
    source: descriptor.template.content,
    filename,
    id,
    compilerOptions: { bindingMetadata: script.bindings },
  }).code.replace('export function render', 'function render')
  return `${source}\n${template}\ncomponent.render = render; export default component`
}

const renderer = () => createRenderer({
  patchProp: (node, key, _old, value) => { node.props[key] = value },
  insert: (node, parent, anchor) => {
    if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1)
    node.parent = parent
    const index = anchor ? parent.children.indexOf(anchor) : -1
    if (index < 0) parent.children.push(node)
    else parent.children.splice(index, 0, node)
  },
  remove: node => { if (node?.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1) },
  createElement: type => ({ type, props: {}, children: [], parent: null }),
  createText: text => ({ text }),
  createComment: text => ({ text }),
  setText: (node, text) => { node.text = text },
  setElementText: (node, text) => { node.text = text },
  parentNode: node => node.parent,
  nextSibling: node => node.parent?.children[node.parent.children.indexOf(node) + 1] || null,
})

const flush = async () => { await new Promise(resolve => setImmediate(resolve)); await nextTick() }
const textOf = node => [node?.text || '', ...(node?.children || []).map(textOf)].join(' ')
const findAll = (node, predicate, results = []) => {
  if (predicate(node)) results.push(node)
  for (const child of node.children || []) findAll(child, predicate, results)
  return results
}

test('DesktopCloseModal handles tray, exit, cancel, remember flag, 503 recovery and cleanup', async () => {
  const state = {
    calls: [],
    errors: [],
    dispatched: [],
    handler: async (_action, payload) => ({ status: 200, data: { action: payload.action, close_action: payload.remember ? payload.action : 'ask', tray_available: true } }),
  }
  globalThis.__closeModalTest = state
  const modules = {
    '/desktop-close-modal.js': await componentSource('../src/components/DesktopCloseModal.vue', 'desktop-close-modal'),
    'virtual:ant': 'import {ref} from "vue"; export const theme={useToken:()=>({token:ref({colorText:"#111",colorTextSecondary:"#666",colorFillQuaternary:"#f5f5f5",colorBorderSecondary:"#ddd"})})}, message={error:msg=>globalThis.__closeModalTest.errors.push(msg)}',
    'virtual:icons': 'export const InboxOut={render:()=>null}',
    'virtual:api': 'export const settingAPI=(action,payload)=>{globalThis.__closeModalTest.calls.push({action,payload:structuredClone(payload)}); return globalThis.__closeModalTest.handler(action,payload)}',
  }
  const server = await createServer({
    configFile: false,
    root: fileURLToPath(new URL('..', import.meta.url)),
    plugins: [{ name: 'close-modal-test', resolveId: id => Object.hasOwn(modules, id) ? id : undefined, load: id => modules[id] }],
    server: { middlewareMode: true, hmr: false, ws: false },
    optimizeDeps: { noDiscovery: true },
    appType: 'custom',
  })
  const originalWindow = globalThis.window
  let app
  try {
    globalThis.window = {
      dispatchEvent: event => state.dispatched.push(event?.type),
    }
    const component = (await server.ssrLoadModule('/desktop-close-modal.js')).default
    const messages = JSON.parse(await readFile(new URL('../src/locales/zh-CN.json', import.meta.url), 'utf8'))
    app = renderer().createApp({ render: () => h(component) })
    app.use(createI18n({ legacy: false, locale: 'zh-CN', messages: { 'zh-CN': messages } }))
    app.component('AModal', { inheritAttrs: false, setup: (_, { attrs, slots }) => () => h('AModal', attrs, attrs.open ? slots.default?.() : []) })
    app.component('ACheckbox', { props: ['checked', 'disabled'], emits: ['update:checked'], setup: (props, { emit, attrs, slots }) => () => h('ACheckbox', { ...attrs, checked: props.checked, disabled: props.disabled, 'onUpdate:checked': v => emit('update:checked', v) }, slots.default?.()) })
    app.component('AButton', { inheritAttrs: false, setup: (_, { attrs, slots }) => () => h('AButton', attrs, [slots.icon?.(), slots.default?.()]) })

    const root = { children: [] }
    app.mount(root)
    await flush()

    assert.equal(typeof globalThis.window.__vectorveinRequestClose, 'function')
    const modal = () => findAll(root, n => n.type === 'AModal')[0]
    assert.equal(modal().props.open, false)

    // 1. Trigger with tray available -> open modal, check remember, choose tray
    assert.equal(globalThis.window.__vectorveinRequestClose({ tray_available: true }), true)
    await flush()
    assert.equal(modal().props.open, true)
    assert.match(textOf(root), /缩小到托盘后/)
    const checkbox = () => findAll(root, n => n.type === 'ACheckbox')[0]
    assert.equal(checkbox().props.checked, false)
    checkbox().props['onUpdate:checked'](true)
    await flush()
    const trayBtn = () => findAll(root, n => n.type === 'AButton' && textOf(n).includes('缩小到托盘'))[0]
    await trayBtn().props.onClick()
    await flush()
    assert.deepEqual(state.calls.at(-1), { action: 'resolve_close_prompt', payload: { action: 'tray', remember: true } })
    assert.equal(modal().props.open, false)
    assert.deepEqual(state.dispatched, ['vectorvein:window-setting-changed'])

    // 2. Re-open resets remember to false; cancel never passes remember=true
    globalThis.window.__vectorveinRequestClose({ tray_available: true })
    await flush()
    assert.equal(checkbox().props.checked, false)
    checkbox().props['onUpdate:checked'](true)
    await flush()
    const cancelBtn = () => findAll(root, n => n.type === 'AButton' && textOf(n).includes('取消'))[0]
    await cancelBtn().props.onClick()
    await flush()
    assert.deepEqual(state.calls.at(-1), { action: 'resolve_close_prompt', payload: { action: 'cancel', remember: false } })
    assert.equal(modal().props.open, false)

    // 3. 503 on tray keeps modal open and updates tray_available to false, enabling direct exit
    globalThis.window.__vectorveinRequestClose({ tray_available: true })
    await flush()
    state.handler = async () => ({ status: 503, data: { close_action: 'ask', tray_available: false } })
    await trayBtn().props.onClick()
    await flush()
    assert.equal(modal().props.open, true)
    assert.equal(state.errors.length, 1)
    assert.equal(findAll(root, n => n.type === 'AButton' && textOf(n).includes('缩小到托盘')).length, 0)
    assert.match(textOf(root), /系统托盘暂不可用/)
    const exitBtn = () => findAll(root, n => n.type === 'AButton' && textOf(n).includes('直接退出'))[0]
    assert.equal(exitBtn().props.type, 'primary')
    state.handler = async (_a, payload) => ({ status: 200, data: { action: payload.action, close_action: 'ask', tray_available: false } })
    await exitBtn().props.onClick()
    await flush()
    assert.deepEqual(state.calls.at(-1), { action: 'resolve_close_prompt', payload: { action: 'exit', remember: false } })
    assert.equal(modal().props.open, false)

    // 4. Unmount cleans up global bridge handler
    app.unmount(); app = null
    assert.equal(globalThis.window.__vectorveinRequestClose, undefined)
  } finally {
    app?.unmount()
    await server.close()
    globalThis.window = originalWindow
    delete globalThis.__closeModalTest
  }
})
