<script setup>
import IconButton from '@/components/IconButton.vue'
import { knowledgeBaseAPI } from '@/api/knowledgeBase'
import { ref, reactive, markRaw, onMounted, onUnmounted, watch, computed, nextTick } from 'vue'
import { useI18n } from 'vue-i18n'
import { v4 as uuidv4 } from 'uuid'
import { message } from 'ant-design-vue'
import { Left, Caution, Save, Code, Bug, LayoutFive, MenuFoldOne, MenuUnfoldOne, ConnectionPoint, Connection, Robot, Undo, Redo } from '@/icons'
import { cloneDeep } from 'lodash-es'
import { VueFlow, setupVueFlow, storeToRefs as flowStoreToRefs, useVueFlowStore } from '@xyflow/vue'
import { MiniMap } from '@xyflow/vue'
import { Background } from '@xyflow/vue'
import { Controls } from '@xyflow/vue'
import { useRoute, useRouter } from "vue-router"
import { storeToRefs } from 'pinia'
import { useUserDatabasesStore } from "@/stores/userDatabase"
import { useUserWorkflowsStore } from "@/stores/userWorkflows"
import { useUserSettingsStore } from "@/stores/userSettings"
import { useNodeMessagesStore } from '@/stores/nodeMessages'
import { useUserRelationalDatabasesStore } from "@/stores/userRelationalDatabase"
import TagInput from '@/components/workspace/TagInput.vue'
import MarkdownEditor from '@/components/MarkdownEditor.vue'
import CodeEditorModal from '@/components/CodeEditorModal.vue'
import UploaderFieldUse from '@/components/workspace/UploaderFieldUse.vue'
import ImageCarousel from '@/components/ImageCarousel.vue'
import UIDesign from '@/components/workspace/UIDesign.vue'
import VueFlowStyleSettings from '@/components/workspace/VueFlowStyleSettings.vue'
import TagManage from '@/components/workspace/TagManage.vue'
import WorkflowUse from '@/components/workspace/WorkflowUse.vue'
import { ObjectHasher, formatTime, deepCopy } from '@/utils/util'
import { nodeCategoryOptions, plannedNodeManifest } from "@/config/nodeManifest"
import { isFeatureEnabled } from '@/config/featureFlags'
import { getUIDesignFromWorkflow, nonFormItemsTypes, checkWorkflowDAG } from '@/utils/workflow'
import { useLayout } from '@/utils/useLayout'
import { createWorkflowHistory, workflowSnapshot, isHistoryTextTarget } from '@/utils/workflowHistory'
import { workflowAPI, workflowTemplateAPI, workflowRunRecordAPI } from "@/api/workflow"
import { relationalDatabaseAPI } from "@/api/database"
import '@xyflow/vue/dist/style.css'
import '@xyflow/vue/dist/xy-theme.css'

const { t, te } = useI18n()
const loading = ref(true)
const route = useRoute()
const router = useRouter()
const workflowId = ref('')
const activeTab = ref('canvas')
const tabs = reactive([
  {
    label: t('workspace.workflowEditor.workflow_info'),
    value: 'info',
  },
  {
    label: t('workspace.workflowEditor.workflow_canvas'),
    value: 'canvas',
  },
  {
    label: t('workspace.workflowEditor.workflow_ui_design'),
    value: 'ui_design',
  },
])

const collapsed = ref(false)
const sidebarHover = ref(false)
const onCollapse = (switchToCollapsed) => {
  collapsed.value = switchToCollapsed
}

let workflowOrTemplate = 'workflow'
let workflowOrTemplateAPI = null
let queryParam = {}

const userDatabasesStore = useUserDatabasesStore()
const { userDatabases } = storeToRefs(userDatabasesStore)
const userRelationalDatabasesStore = useUserRelationalDatabasesStore()
const userWorkflowsStore = useUserWorkflowsStore()
const userSettingsStore = useUserSettingsStore()
const { vueFlowStyleSettings, theme } = storeToRefs(userSettingsStore)
const useNodeMessages = useNodeMessagesStore()
const { nodeMessages } = storeToRefs(useNodeMessages)

const componentTheme = computed(() => theme.value == 'default' ? 'light' : 'dark')
const NODE_RECENT_STORAGE_KEY = 'workflow-editor:recent-node-types'
const prettifyNodeType = (nodeType) => nodeType.replace(/([a-z0-9])([A-Z])/g, '$1 $2')
const getStoredRecentNodes = () => {
  try {
    const parsed = JSON.parse(localStorage.getItem(NODE_RECENT_STORAGE_KEY) || '[]')
    return Array.isArray(parsed) ? parsed : []
  } catch (error) {
    return []
  }
}
const nodeSearchKeyword = ref('')
const selectedNodeCategory = ref('all')
const selectedNodeTag = ref('all')
const recentNodeTypes = ref(getStoredRecentNodes())

const savedWorkflowHash = ref('')
const hasher = new ObjectHasher(['viewport'])
const currentWorkflow = ref({})
const flow = setupVueFlow()

// XYFlow 2 requires every user node to have a valid position. Workflows
// created before the XYFlow migration do not persist one, so normalize that
// legacy shape once at the API boundary instead of letting Vue Flow discard
// the nodes as invalid.
const normalizeWorkflowNodes = (workflowNodes) => {
  if (!Array.isArray(workflowNodes)) {
    throw new TypeError('Workflow nodes must be an array')
  }
  return workflowNodes.map((node, index) => {
    if (!node || typeof node !== 'object') {
      throw new TypeError(`Workflow node at index ${index} must be an object`)
    }
  const position = node.position
  if (position && Number.isFinite(position.x) && Number.isFinite(position.y)) {
    return node
  }
  const column = index % 4
  const row = Math.floor(index / 4)
  return {
    ...node,
    position: {
      x: 120 + column * 360,
      y: 120 + row * 280,
    },
  }
  })
}

// Keep the editor's persisted graph in one controlled state. Binding the
// Vue Flow store arrays back to the same store through v-model creates a
// synchronous store/model feedback loop in @xyflow/vue.
const nodes = ref([])
const edges = ref([])
// Vue Flow emits its initial empty model while the editor is mounting. Keep
// that bootstrap event from replacing the workflow loaded from the API.
const graphHydrated = ref(false)
const { vueFlowRef } = flowStoreToRefs(useVueFlowStore())
const flowNodes = computed({
  get: () => nodes.value,
  set: (nextNodes) => {
    if (!graphHydrated.value && nextNodes.length === 0) return
    nodes.value = nextNodes
  },
})
const flowEdges = computed({
  get: () => edges.value,
  set: (nextEdges) => {
    if (!graphHydrated.value && nextEdges.length === 0) return
    edges.value = nextEdges
  },
})
const elements = computed({
  get: () => [...nodes.value, ...edges.value],
  set: (value) => {
    nodes.value = value.filter(element => !('source' in element && 'target' in element))
    edges.value = value.filter(element => 'source' in element && 'target' in element)
  },
})
const diagnosisRecord = ref(userWorkflowsStore.diagnosisRecord)
const diagnosisRecordId = ref(router.currentRoute.value.query.rid)

const onVueFlowStyleSettingsSave = () => {
  edges.value = edges.value.map((edge) => ({
    ...edge,
    type: vueFlowStyleSettings.value.edge.type,
    animated: vueFlowStyleSettings.value.edge.animated,
    style: { ...vueFlowStyleSettings.value.edge.style },
  }))
  userSettingsStore.setVueFlowStyleSettings(vueFlowStyleSettings.value)
}

// 快捷键事件处理函数
const handleKeyDown = (event) => {
  // 检查是否按下了 Ctrl+S (Windows/Linux) 或 Cmd+S (macOS)
  if ((event.ctrlKey || event.metaKey) && event.key === 's') {
    event.preventDefault() // 阻止浏览器默认的保存行为
    saveWorkflow() // 调用我们自己的保存操作
    return
  }
  if (!(event.ctrlKey || event.metaKey) || event.altKey || event.defaultPrevented || event.isComposing) return
  if (loading.value || activeTab.value !== 'canvas' || codeEditorModal.open || testRunModal.open ||
    saveCheckModalOpen.value || exitModalOpen.value || document.querySelector('.ant-modal-wrap:not([style*="display: none"])') ||
    isHistoryTextTarget(event.target)) return
  const key = event.key.toLowerCase()
  if (key !== 'z' && key !== 'y') return
  event.preventDefault()
  if (key === 'y' || event.shiftKey) redo()
  else undo()
}

onUnmounted(() => {
  // 移除键盘事件监听器
  document.removeEventListener('keydown', handleKeyDown)
  clearTimeout(historyTimeout)
  clearTimeout(initialSnapshotTimeout)
  historyDisposed = true
  userWorkflowsStore.setDiagnosisRecord(null)
})

onMounted(async () => {
  // 添加键盘事件监听器
  document.addEventListener('keydown', handleKeyDown)

  if (diagnosisRecordId.value) {
    if (!diagnosisRecord.value) {
      const res = await workflowRunRecordAPI('get', { rid: diagnosisRecordId.value })
      diagnosisRecord.value = res.data
    }
  }
  if (route.name == 'WorkflowEditor') {
    workflowOrTemplate = 'workflow'
    workflowOrTemplateAPI = workflowAPI
    workflowId.value = route.params.workflowId
    queryParam = { wid: workflowId.value }
  } else {
    workflowOrTemplate = 'template'
    workflowOrTemplateAPI = workflowTemplateAPI
    workflowId.value = route.params.templateId
    queryParam = { tid: workflowId.value }
  }
  const getWorkflowRequest = workflowOrTemplateAPI('get', queryParam)
  const listVectorDbRequest = knowledgeBaseAPI('list')
  const listRelationalDbRequest = relationalDatabaseAPI('list')
  const workflowResponse = await getWorkflowRequest
  const listVectorDbResponse = await listVectorDbRequest
  const listRelationalDbResponse = await listRelationalDbRequest
  if (historyDisposed) return

  if (listVectorDbResponse.status == 200) {
    userDatabasesStore.setUserDatabases(listVectorDbResponse.data.bases)
  }
  if (listRelationalDbResponse.status == 200) {
    userRelationalDatabasesStore.setUserRelationalDatabases(listRelationalDbResponse.data)
  }
  if (workflowResponse.status != 200) {
    message.error(t('workspace.workflowSpace.get_workflow_failed'))
    await router.push({ name: 'WorkflowSpaceMain' })
    return
  }

  currentWorkflow.value = workflowResponse.data
  let errorNodes = []
  const skippedNodes = diagnosisRecord.value?.data?.skipped_nodes ?? []
  if (diagnosisRecord.value) {
    currentWorkflow.value.data = diagnosisRecord.value.data
    errorNodes = (diagnosisRecord.value.data?.error_tasks ?? []).map(task => task.node_id)
  }
  currentWorkflow.value.data.nodes = normalizeWorkflowNodes(currentWorkflow.value.data.nodes)
  currentWorkflow.value.data.nodes.forEach((node) => {
    if (diagnosisRecord.value) {
      node.data.debug = {
        run_time: skippedNodes.includes(node.id) ? -1 : (diagnosisRecord.value.data?.node_run_time?.[node.id] ?? -1),
        error: errorNodes.includes(node.id),
        skipped: skippedNodes.includes(node.id),
      }
    }
    if (node.category == "vectorDb") {
      node.data.template.database.options = userDatabases.value.map((item) => {
        return {
          value: item.id,
          label: item.name,
        }
      })
    }

    // 修复节点模板数据中的 condition 字段
    const nodeTemplateData = nodeTemplateCreators[node.type]()
    Object.entries(node.data.template).forEach(([key, value]) => {
      if (nodeTemplateData.template[key]?.condition) {
        value.condition = nodeTemplateData.template[key].condition
      }
    })
    // 创建一个新对象，按照 nodeTemplateData.template 的键的顺序来添加键值对
    const sortedTemplate = {}

    // 首先添加 nodeTemplateData.template 中定义的键
    Object.keys(nodeTemplateData.template).forEach(key => {
      if (node.data.template.hasOwnProperty(key)) {
        sortedTemplate[key] = node.data.template[key]
      }
      // 对于 llms 的 options 字段，采用 nodeTemplateData.template 中的 options，这样能确保选项和最新模板节点一致
      try {
        if (['llms', 'mediaProcessing'].includes(node.category) && nodeTemplateData.template[key]?.options?.length > 0) {
          sortedTemplate[key].options = nodeTemplateData.template[key].options
        }
      } catch (error) {
        console.error(error)
      }
    })

    // 然后添加那些在 nodeTemplateData.template 中不存在的键
    Object.keys(node.data.template).forEach(key => {
      if (!nodeTemplateData.template.hasOwnProperty(key)) {
        sortedTemplate[key] = node.data.template[key]
      }
    })

    // 更新 node.data.template 为新的排序后的对象
    node.data.template = sortedTemplate
  })
  currentWorkflow.value.tags = currentWorkflow.value.tags.map(tag => tag.tid)

  nextTick(async () => {
    if (historyDisposed) return
    await nextTick()
    if (currentWorkflow.value.data.nodes.length == 0) {
      addNodeToCanvas('ButtonTrigger', { x: 100, y: 100 })
    }
    elements.value = [...currentWorkflow.value.data.nodes, ...currentWorkflow.value.data.edges]
    flow.setNodes(nodes.value)
    flow.setEdges(edges.value)
    if (currentWorkflow.value.data.viewport) {
      setViewport(currentWorkflow.value.data.viewport)
    }
    // Let Vue Flow consume the controlled model before accepting its update
    // events. Its initial empty store must not replace the loaded graph.
    await nextTick()
    await nextTick()
    graphHydrated.value = true
    initialSnapshotTimeout = setTimeout(() => {
      // 让初始节点状态完成一次响应式提交后再建立历史基线。
      savedWorkflowHash.value = getWorkflowHash(currentWorkflow.value)
      history.reset(workflowSnapshot(nodes.value, edges.value))
      historyReady = true
      historyVersion.value++
      loading.value = false
    }, 300)
  })
})

const stripFlowSelection = (item) => {
  const cleanItem = cloneDeep(item)
  delete cleanItem.selected
  delete cleanItem.measured
  delete cleanItem.resizing
  delete cleanItem.dragging
  return cleanItem
}

function getCleanWorkflowData(noShadow = true, noIgnored = false) {
  return {
    nodes: nodes.value.filter((node) => {
      if (noShadow && node.shadow) return false;
      if (noIgnored && node.ignored) return false;
      return true;
    }).map(stripFlowSelection),
    edges: edges.value.filter((edge) => {
      if (noShadow && edge.shadow) return false;
      if (noIgnored && edge.ignored) return false;
      return true;
    }).map(stripFlowSelection),
    viewport: viewport.value,
  }
}

const updateWorkflowData = () => {
  const workflowData = getCleanWorkflowData()
  currentWorkflow.value.data = {
    ...workflowData,
    ui: currentWorkflow.value.data.ui || {},
  }
}

const saveCheckModalOpen = ref(false)
const workflowCheckList = ref({
  hasInput: false,
  hasOutput: false,
  hasTrigger: false,
})
const saveWorkflowCheck = () => {
  workflowCheckList.value = {
    hasInput: false,
    hasOutput: false,
    hasTrigger: false,
    noCycle: false,
    noIsolatedNodes: false,
  }
  const workflowDAGStatus = checkWorkflowDAG({ data: getCleanWorkflowData(true, true) })
  workflowCheckList.value.noCycle = workflowDAGStatus.noCycle
  workflowCheckList.value.noIsolatedNodes = workflowDAGStatus.noIsolatedNodes
  const uiDesign = getUIDesignFromWorkflow(currentWorkflow.value)
  const reactiveUIDesign = reactive(uiDesign)
  workflowCheckList.value.hasInput = reactiveUIDesign.inputFields.filter((inputField) => !nonFormItemsTypes.includes(inputField.field_type)).length > 0
  workflowCheckList.value.hasOutput = currentWorkflow.value.data.nodes.filter((node) => node.category == 'outputs').length > 0
  workflowCheckList.value.hasTrigger = reactiveUIDesign.triggerNodes.filter((node) => node.category == 'triggers').length > 0
  if (Object.values(workflowCheckList.value).some(val => val === false)) {
    saveCheckModalOpen.value = true
    return false
  }
  return true
}

const getWorkflowHash = (workflowObject) => {
  const uiDesign = deepCopy(workflowObject).data.ui || {}
  const workflowData = getCleanWorkflowData()
  const workflow = {
    title: workflowObject.title,
    brief: workflowObject.brief,
    tags: workflowObject.tags,
    images: workflowObject.images || [],
    ...workflowData,
    ui: uiDesign,
  }
  return hasher.hash(workflow)
}

const saving = ref(false)
const saveWorkflow = async () => {
  saving.value = true
  let persisted = false
  const uiDesign = currentWorkflow.value.data.ui || {}
  const workflowData = getCleanWorkflowData()
  currentWorkflow.value.data = {
    ...workflowData,
    ui: uiDesign,
  }
  const checkResult = saveWorkflowCheck()
  try {
    const response = await workflowOrTemplateAPI('update', {
      ...queryParam,
      ...currentWorkflow.value,
    })
    if (response.status == 200) {
      persisted = true
      message.success({
        content: () => t('workspace.workflowSpace.save_success'),
        style: {
          marginTop: '60px',
        },
      })
      savedWorkflowHash.value = getWorkflowHash(currentWorkflow.value)
      currentWorkflow.value.update_time = response.data.data.update_time
    } else if (response.status == 400) {
      message.error(t('workspace.workflowSpace.workflow_cant_invoke_itself'))
    } else {
      message.error(t('workspace.workflowSpace.save_failed'))
    }
    if (persisted && workflowOrTemplate == 'workflow') {
      userWorkflowsStore.updateUserWorkflow(currentWorkflow.value)
    }
  } catch (error) {
    console.error(error)
    message.error(t('workspace.workflowSpace.save_failed'))
  }
  saving.value = false
  return persisted && checkResult
}

const routerBack = async () => {
  if (workflowOrTemplate == 'workflow') {
    await router.replace({ name: 'WorkflowUse', params: { workflowId: workflowId.value } })
    return
  }
  await router.replace({ name: 'WorkflowTemplate', params: { workflowTemplateId: workflowId.value } })
}

const exitModalOpen = ref(false)
const saveAndExit = async () => {
  if (await saveWorkflow()) await routerBack()
}
const exitNoSave = async () => {
  await routerBack()
}
const exitConfirm = async () => {
  if (!!diagnosisRecordId.value) {
    await routerBack()
    return
  }
  const currentHash = getWorkflowHash(currentWorkflow.value)
  if (savedWorkflowHash.value != currentHash) {
    exitModalOpen.value = true
  } else {
    await routerBack()
  }
}

const {
  onConnect,
  getNode,
  getInternalNode,
  fitView,
  setViewport,
  viewport,
} = flow
const findNode = (nodeId) => nodes.value.find(node => node.id === nodeId) || getNode(nodeId)
const replaceNode = (nodeId, updater) => {
  let replaced = false
  nodes.value = nodes.value.map((node) => {
    if (node.id !== nodeId) return node
    replaced = true
    return updater(node)
  })
  return replaced
}
const replaceEdges = (updater) => {
  edges.value = edges.value.map(updater)
}

const history = createWorkflowHistory(50)
const historyVersion = ref(0)
let historyReady = false
let applyingHistory = false
let draggingHistory = false
let historyDisposed = false
let historyTimeout
let initialSnapshotTimeout
const canUndo = computed(() => { historyVersion.value; return historyReady && history.canUndo })
const canRedo = computed(() => { historyVersion.value; return historyReady && history.canRedo })
const flushHistory = () => {
  clearTimeout(historyTimeout)
  historyTimeout = null
  if (!historyReady || applyingHistory) return
  history.observe(workflowSnapshot(nodes.value, edges.value))
  history.commit()
  historyVersion.value++
}
watch(() => workflowSnapshot(nodes.value, edges.value), snapshot => {
  if (!historyReady || applyingHistory || !history.observe(snapshot)) return
  historyVersion.value++
  clearTimeout(historyTimeout)
  if (!draggingHistory) historyTimeout = setTimeout(flushHistory, 200)
}, { deep: true, flush: 'sync' })
const applyHistory = async snapshot => {
  if (!snapshot) return
  applyingHistory = true
  // Vue Flow merges existing elements, so explicitly clear removed persisted keys.
  const previous = workflowSnapshot(nodes.value, edges.value)
  for (const restored of [...snapshot.nodes, ...snapshot.edges]) {
    const existing = restored.source ? edges.value.find(edge => edge.id === restored.id) : findNode(restored.id)
    const persisted = [...previous.nodes, ...previous.edges].find(item => item.id === restored.id)
    if (!existing || !persisted) continue
    for (const key of Object.keys(persisted)) {
      if (!(key in restored)) delete existing[key]
    }
  }
  // Existing wrappers retain their template root from setup; restore it in place.
  for (const restored of snapshot.nodes) {
    const existing = findNode(restored.id)
    if (existing?.type !== restored.type || !existing?.data?.template || !restored.data?.template) continue
    const template = existing.data.template
    for (const key of Object.keys(template)) {
      if (!(key in restored.data.template)) delete template[key]
    }
    Object.assign(template, restored.data.template)
    restored.data.template = template
  }
  elements.value = [...snapshot.nodes, ...snapshot.edges]
  await nextTick()
  await nextTick()
  if (!historyDisposed) {
    // Newly restored wrappers hydrate defaults; keep that baseline without clearing redo.
    history.settle(workflowSnapshot(nodes.value, edges.value))
    applyingHistory = false
  }
  historyVersion.value++
}
const undo = () => {
  if (!historyReady || applyingHistory || draggingHistory) return
  flushHistory()
  applyHistory(history.undo())
}
const redo = () => {
  if (!historyReady || applyingHistory || draggingHistory) return
  flushHistory()
  applyHistory(history.redo())
}
const onHistoryDragStart = () => {
  flushHistory()
  draggingHistory = true
}
const onHistoryDragStop = () => {
  draggingHistory = false
  flushHistory()
}
onConnect((params) => {
  flushHistory()
  const hasConnectedEdge = edges.value.some((edge) => {
    return !edge.ignored && edge.target === params.target && edge.targetHandle === params.targetHandle
  })
  if (hasConnectedEdge) {
    message.error(t('workspace.workflowEditor.edge_already_connected_message'))
    return
  }

  params.type = vueFlowStyleSettings.value.edge?.type || 'default'
  params.animated = vueFlowStyleSettings.value.edge?.animated || true
  params.style = vueFlowStyleSettings.value.edge?.style || { strokeWidth: 3, stroke: '#28c5e5' }

  // 如果连线任意一端是 ignored 的节点，则节点也要设置为 ignored
  const sourceNode = findNode(params.source)
  const targetNode = findNode(params.target)
  if (sourceNode.ignored || targetNode.ignored) {
    params.ignored = true
    params.class = 'ignored-edge'
  }

  edges.value = [...edges.value, params]
})
const onEdgeUpdate = ({ edge, connection }) => {
  flushHistory()
  edges.value = edges.value.map(item => item.id === edge.id ? { ...item, ...connection } : item)
}

const onEdgeClick = ({ edge, event }) => {
  if (edge.selected) {
    message.info(t('workspace.workflowEditor.edge_delete_message'))
  }
}
const onPaneClick = (event) => {
}

const onEdgeDoubleClick = (event) => {
  flushHistory()
  elements.value = elements.value.filter((element) => {
    if (element.source === event.edge.source && element.target === event.edge.target && element.sourceHandle === event.edge.sourceHandle && element.targetHandle === event.edge.targetHandle) {
      return false
    }
    return true
  })
}

const nodeEvents = {
  change: (data, nodeId) => {
    if (data.event == 'removeField') {
      const edgesToRemove = edges.value.filter((edge) => {
        if (edge.source === nodeId && edge.sourceHandle === data.fieldName) {
          return true
        }
        if (edge.target === nodeId && edge.targetHandle === data.fieldName) {
          return true
        }
        return false
      })
      const removedEdgeIds = new Set(edgesToRemove.map(edge => edge.id))
      edges.value = edges.value.filter(edge => !removedEdgeIds.has(edge.id))
    } else if (data.event == 'editField') {
      const { oldFieldName, newFieldName } = data
      const handleBounds = getInternalNode(nodeId)?.internals.handleBounds
      // handleBounds 得手动修改一下才行
      handleBounds?.source?.forEach((handle) => {
        if (handle.id === oldFieldName) {
          handle.id = newFieldName
        }
      })
      handleBounds?.target?.forEach((handle) => {
        if (handle.id === oldFieldName) {
          handle.id = newFieldName
        }
      })
      edges.value = edges.value.map((edge) => ({
        ...edge,
        ...(edge.source === nodeId && edge.sourceHandle === oldFieldName ? { sourceHandle: newFieldName } : {}),
        ...(edge.target === nodeId && edge.targetHandle === oldFieldName ? { targetHandle: newFieldName } : {}),
      }))
    }
  },
  delete: (data, nodeId) => {
    flushHistory()
    const connectedEdgeIds = new Set(edges.value
      .filter(edge => edge.source === nodeId || edge.target === nodeId)
      .map(edge => edge.id))
    nodes.value = nodes.value.filter(node => node.id !== nodeId)
    edges.value = edges.value.filter(edge => !connectedEdgeIds.has(edge.id))
  },
  clone: (data, nodeId) => {
    flushHistory()
    const node = findNode(nodeId)
    if (!node) throw new Error(`Cannot clone missing workflow node: ${nodeId}`)
    const newNode = cloneDeep(workflowSnapshot([{ ...node, selected: false }], []).nodes[0])
    newNode.id = uuidv4()
    newNode.selected = true
    newNode.position.x += 50
    newNode.position.y -= 50
    nodes.value = [
      ...nodes.value.map((item) => item.id === nodeId ? { ...item, selected: false } : item),
      newNode,
    ]
  },
  titleChange: (newTitle, nodeId) => {
    const replaced = replaceNode(nodeId, (node) => ({
      ...node,
      data: {
        ...(node.data || {}),
        title: newTitle,
      },
    }))
    if (!replaced) throw new Error(`Cannot rename missing workflow node: ${nodeId}`)
  },
  ignore: (ignored, nodeId) => {
    flushHistory()
    const node = findNode(nodeId)
    if (!node) throw new Error(`Cannot update missing workflow node: ${nodeId}`)

    // 检查是否可以忽略该节点，主要判断 target 类端口在该节点恢复后不能有多个连线
    const resumable = { pass: true, errors: new Set() }
    const conflictEdgeIds = new Set()
    if (!ignored) {
      edges.value.forEach(edge => {
        if (edge.source === nodeId || edge.target === nodeId) {
          // 检查该 edge 的 target 端口是否存在除了该 edge 之外的连线
          const hasOtherConnections = edges.value.some(e => {
            return !e.ignored && e.target === edge.target && e.targetHandle === edge.targetHandle
          });

          if (hasOtherConnections) {
            resumable.pass = false
            resumable.errors.add('has_other_connections')
            conflictEdgeIds.add(edge.id)
            return
          }
        }
      })
    }

    if (!resumable.pass) {
      edges.value = edges.value.map((edge) => {
        if (!conflictEdgeIds.has(edge.id)) return edge
        return {
          ...edge,
          originalStyle: edge.originalStyle || edge.style,
          style: { stroke: '#f5222d', strokeWidth: 8 },
        }
      })
      setTimeout(() => {
        edges.value = edges.value.map((edge) => {
          if (!conflictEdgeIds.has(edge.id)) return edge
          const restored = { ...edge, style: edge.originalStyle || edge.style }
          delete restored.originalStyle
          return restored
        })
      }, 3000)
      resumable.errors.forEach(error => {
        if (error == 'has_other_connections') {
          message.error(t('workspace.workflowEditor.resume_node_but_edge_already_connected_message'))
        }
      })
      return
    }

    // 需要把所有连线都调整 ignore 状态
    edges.value = edges.value.map((edge) => {
      if (edge.source !== nodeId && edge.target !== nodeId) return edge
      if (ignored) return { ...edge, ignored: true, class: 'ignored-edge' }
      const otherNodeId = edge.source === nodeId ? edge.target : edge.source
      const otherNode = findNode(otherNodeId)
      if (!otherNode) throw new Error(`Cannot update edge for missing workflow node: ${otherNodeId}`)
      if (otherNode.ignored) return edge
      const nextEdge = { ...edge }
      delete nextEdge.ignored
      if (nextEdge.class) {
        nextEdge.class = nextEdge.class.replace('ignored-edge', '').trim()
      }
      return nextEdge
    })
    replaceNode(nodeId, (item) => ({ ...item, ignored }))
  },
}
let processingNodeMessages = false
const processNodeMessages = () => {
  if (processingNodeMessages) return
  processingNodeMessages = true
  try {
    while (nodeMessages.value.length > 0) {
      const message = useNodeMessages.pop()
      if (!message) throw new Error('Workflow node action queue returned no message')
      const { action, data, nodeId } = message
      const handler = nodeEvents[action]
      if (!handler) throw new Error(`Unsupported workflow node action: ${action}`)
      handler(data, nodeId)
    }
  } finally {
    processingNodeMessages = false
  }
}
watch(() => nodeMessages.value.length, processNodeMessages, { flush: 'sync' })

let ghostMenuItem
const onTouchStart = (event) => {
  if (ghostMenuItem) {
    document.body.removeChild(ghostMenuItem)
  }
  let rect = event.target.getBoundingClientRect()
  ghostMenuItem = event.target.cloneNode(true)
  ghostMenuItem.style.position = "absolute"
  ghostMenuItem.style.top = rect.top + "px"
  ghostMenuItem.style.left = rect.left + "px"
  ghostMenuItem.style.width = rect.width + "px"
  ghostMenuItem.style.height = rect.height + "px"
  ghostMenuItem.style.opacity = "0.5"
  ghostMenuItem.style.zIndex = "1000"
  document.body.appendChild(ghostMenuItem)
}
const onTouchMove = (event) => {
  if (ghostMenuItem) {
    ghostMenuItem.style.left = event.touches[0].clientX + "px"
    ghostMenuItem.style.top = event.touches[0].clientY + "px"
  }
}

const addNodeToCanvas = (nodeType, position, updateTemplateData = {}, extraData = {}) => {
  flushHistory()
  const nodeTemplateData = nodeTemplateCreators[nodeType]()
  nodeTemplateData.template = {
    ...nodeTemplateData.template,
    ...updateTemplateData,
  }

  // 翻译节点模板数据中的 display_name
  Object.entries(nodeTemplateData.template).forEach(([key, value]) => {
    const translationKey = `components.nodes.${nodeCategoriesReverse[nodeType]}.${nodeType}.${key}`
    if (te(translationKey) && value.display_name) {
      value.display_name = t(translationKey)
    }
    if (!value.options) return

    value.options = value.options.map(item => {
      const translationKey = `components.nodes.${nodeCategoriesReverse[nodeType]}.${nodeType}.${key}_${item.value}`
      if (te(translationKey)) {
        item.label = t(translationKey)
      }
      return item
    })
  })

  const newNode = {
    id: uuidv4(),
    type: nodeType,
    category: nodeCategoriesReverse[nodeType],
    position,
    data: nodeTemplateData,
    ...extraData,
  }

  nodes.value = [...nodes.value, newNode]
  recentNodeTypes.value = [nodeType, ...recentNodeTypes.value.filter((item) => item !== nodeType)].slice(0, 10)
  localStorage.setItem(NODE_RECENT_STORAGE_KEY, JSON.stringify(recentNodeTypes.value))
}

const addNodeToViewportCenter = (nodeType) => {
  const canvasRect = vueFlowRef.value?.getBoundingClientRect?.()
  if (!canvasRect) {
    addNodeToCanvas(nodeType, { x: 120, y: 120 })
    return
  }
  const { x, y, zoom } = viewport.value
  addNodeToCanvas(nodeType, {
    x: (canvasRect.width / 2 - x) / zoom,
    y: (canvasRect.height / 2 - y) / zoom,
  })
}

const onNewNodeDragEnd = (event) => {
  if (ghostMenuItem) {
    document.body.removeChild(ghostMenuItem)
    ghostMenuItem = null
  }

  let nodeType = event.srcElement.dataset.nodeType
  if (!nodeType) {
    nodeType = event.srcElement.children[0].dataset.nodeType
  }

  const dropZoneRect = vueFlowRef.value.getBoundingClientRect()
  const { x, y, zoom } = viewport.value
  let dropZoneX = 0
  let dropZoneY = 0
  if (event.type == 'touchend') {
    dropZoneX = event.changedTouches[0].clientX - dropZoneRect.left
    dropZoneY = event.changedTouches[0].clientY - dropZoneRect.top
  } else {
    dropZoneX = event.clientX - dropZoneRect.left
    dropZoneY = event.clientY - dropZoneRect.top
  }

  const position = {
    x: (dropZoneX - x) / zoom,
    y: (dropZoneY - y) / zoom,
  }

  addNodeToCanvas(nodeType, position)
}

const nodeFiles = import.meta.glob([
  '@/components/nodes/*/*.vue',
  '@/extensions/nodes/*/*.vue',
  '!@/components/nodes/*/_*.vue'
], { eager: true })

const nodeTemplateFiles = import.meta.glob([
  '@/components/nodes/*/*.js',
  '@/extensions/nodes/*/*.js',
  '!@/components/nodes/*/_*.js'
], { eager: true })
const nodeTypes = {}
const nodeCategories = {}
const nodeTemplateCreators = {}
const nodeCategoriesReverse = {}
Object.entries(nodeFiles).forEach(([path, component]) => {
  const name = path.match(/\/([^/]+)\.vue$/)[1]
  const categoryName = path.match(/\/([^/]+)\/[^/]+\.vue$/)[1]

  nodeTypes[name] = markRaw(component.default)

  const nodeTemplate = nodeTemplateFiles[path.replace(/\.vue$/, '.js')]
  if (typeof nodeTemplate?.createTemplateData !== 'function') {
    return
  }
  nodeTemplateCreators[name] = nodeTemplate.createTemplateData
  if (nodeTemplateCreators[name]().deprecated) return
  if (!nodeCategories[categoryName]) {
    nodeCategories[categoryName] = []
  }
  nodeCategories[categoryName].push(name)
  nodeCategoriesReverse[name] = categoryName
})

const getNodeTitle = (categoryName, nodeType) => {
  const translationKey = `components.nodes.${categoryName}.${nodeType}.title`
  return te(translationKey) ? t(translationKey) : prettifyNodeType(nodeType)
}

const getNodeDescription = (categoryName, nodeType) => {
  const translationKey = `components.nodes.${categoryName}.${nodeType}.description`
  return te(translationKey) ? t(translationKey) : ''
}

const getNodeCategoryTitle = (categoryName) => {
  const translationKey = `components.nodes.${categoryName}.title`
  return te(translationKey) ? t(translationKey) : categoryName
}

const isNodeEnabled = (nodeType) => {
  const nodeMeta = plannedNodeManifest[nodeType]
  if (!nodeMeta?.featureFlag) {
    return true
  }
  return isFeatureEnabled(nodeMeta.featureFlag)
}

const getNodeSearchMeta = (nodeType, categoryName = nodeCategoriesReverse[nodeType]) => {
  const manifestMeta = plannedNodeManifest[nodeType] || {}
  return {
    nodeType,
    categoryName,
    title: getNodeTitle(categoryName, nodeType),
    description: getNodeDescription(categoryName, nodeType),
    tags: [categoryName, ...(manifestMeta.tags || [])],
  }
}

const nodeCategoryFilterOptions = computed(() => [
  { label: t('common.all'), value: 'all' },
  ...nodeCategoryOptions.map((category) => ({
    label: getNodeCategoryTitle(category.name),
    value: category.name,
  })),
])

const nodeTagFilterOptions = computed(() => {
  const tags = new Set()
  Object.entries(nodeCategoriesReverse).forEach(([nodeType, categoryName]) => {
    if (!isNodeEnabled(nodeType)) {
      return
    }
    getNodeSearchMeta(nodeType, categoryName).tags.forEach((tag) => tags.add(tag))
  })
  return [
    { label: t('common.all_tags'), value: 'all' },
    ...Array.from(tags).sort().map((tag) => ({ label: tag, value: tag })),
  ]
})

const filteredNodeCategories = computed(() => {
  const keyword = nodeSearchKeyword.value.trim().toLowerCase()
  const result = {}
  Object.entries(nodeCategories).forEach(([categoryName, categoryNodes]) => {
    if (selectedNodeCategory.value !== 'all' && selectedNodeCategory.value !== categoryName) {
      return
    }
    const filtered = categoryNodes.filter((nodeType) => {
      if (!isNodeEnabled(nodeType)) {
        return false
      }
      const meta = getNodeSearchMeta(nodeType, categoryName)
      if (selectedNodeTag.value !== 'all' && !meta.tags.includes(selectedNodeTag.value)) {
        return false
      }
      if (!keyword) {
        return true
      }
      return [meta.title, meta.description, ...meta.tags]
        .filter(Boolean)
        .some((item) => item.toLowerCase().includes(keyword))
    })
    if (filtered.length > 0) {
      result[categoryName] = filtered
    }
  })
  return result
})

const visibleNodeCategoryOptions = computed(() => nodeCategoryOptions.filter((category) => filteredNodeCategories.value[category.name]?.length))
const recentNodeEntries = computed(() => recentNodeTypes.value
  .filter((nodeType) => nodeCategoriesReverse[nodeType] && isNodeEnabled(nodeType))
  .map((nodeType) => getNodeSearchMeta(nodeType))
  .filter((item) => {
    if (selectedNodeCategory.value !== 'all' && selectedNodeCategory.value !== item.categoryName) {
      return false
    }
    if (selectedNodeTag.value !== 'all' && !item.tags.includes(selectedNodeTag.value)) {
      return false
    }
    const keyword = nodeSearchKeyword.value.trim().toLowerCase()
    if (!keyword) {
      return true
    }
    return [item.title, item.description, ...item.tags].some((value) => value.toLowerCase().includes(keyword))
  }))

const codeEditorModal = reactive({
  open: false,
  code: '',
  openEditor: async () => {
    let editorData = getCleanWorkflowData()
    editorData.ui = currentWorkflow.value.data.ui || {}
    codeEditorModal.code = JSON.stringify(editorData, null, 2)
    codeEditorModal.open = true
  },
  updateCode: (code) => {
    flushHistory()
    const workflowData = JSON.parse(code)
    workflowData.nodes = normalizeWorkflowNodes(workflowData.nodes)
    currentWorkflow.value.data.ui = workflowData.ui || {}
    elements.value = [...workflowData.nodes, ...workflowData.edges]

    currentWorkflow.value.data.nodes = workflowData.nodes
    currentWorkflow.value.data.edges = workflowData.edges
    currentWorkflow.value.data.nodes.forEach((node) => {
      const template = nodeTemplateCreators[node.type]?.().template
      for (const [key, field] of Object.entries(node.data.template)) {
        if (template?.[key]?.condition) field.condition = template[key].condition
      }
      if (node.category == "vectorDb") {
        node.data.template.database.options = userDatabases.value.map((item) => {
          return {
            value: item.id,
            label: item.name,
          }
        })
      }
    })
  },
})

const testRunModal = reactive({
  open: false,
  openTestModal: () => {
    updateWorkflowData()
    testRunModal.open = true
  },
})

const { layout } = useLayout()
async function layoutGraph(direction) {
  flushHistory()
  const result = layout(nodes.value, edges.value, direction)
  const positions = new Map(result.map(node => [node.id, node.position]))
  nodes.value = nodes.value.map(node => ({
    ...node,
    position: positions.get(node.id) || node.position,
  }))

  nextTick(() => {
    fitView()
  })
}

const llmNodesCount = computed(() => {
  const nodes = currentWorkflow.value.data?.nodes || []
  const llmCategoryNodesCount = nodes.filter(node => !node.ignored && node.category == 'llms').length
  const vlmCategoryNodesCount = nodes.filter(node => !node.ignored && node.category == 'mediaProcessing' && node.type != 'SpeechRecognition').length
  return llmCategoryNodesCount + vlmCategoryNodesCount
})
</script>

<template>
  <div class="loading-container" v-if="loading">
    <a-spin size="large" />
  </div>
  <div class="editor-container" v-else>
    <header class="title-container">
      <div class="header-left">
        <button type="button" class="editor-back-btn vv-pressable" @click="exitConfirm">
          <Left :size="15" />
          <span>{{ t('common.back') }}</span>
        </button>

        <span class="header-sep" aria-hidden="true" />

        <a-typography-text
          class="title"
          :ellipsis="true"
          :editable="{ triggerType: ['text', 'icon'] }"
          v-model:content="currentWorkflow.title"
        />
      </div>

      <div class="header-center">
        <a-segmented v-model:value="activeTab" :options="tabs" @change="updateWorkflowData" />
      </div>

      <div class="header-right">
        <a-space :size="6">
          <IconButton :text="t('workspace.workflowEditor.edit_code')" type="text" size="small" @click="codeEditorModal.openEditor">
            <template #icon><Code :size="16" /></template>
          </IconButton>
          <IconButton :text="t('workspace.workflowEditor.test_run')" type="text" size="small" @click="testRunModal.openTestModal">
            <template #icon><Bug :size="16" /></template>
          </IconButton>
          <IconButton
            :text="diagnosisRecordId ? t('workspace.workflowEditor.cannot_save_when_diagnosing') : t('common.save')"
            type="primary"
            @click="saveWorkflow"
            :loading="saving"
            :disabled="!!diagnosisRecordId"
          >
            <template #icon><Save :size="16" /></template>
          </IconButton>
        </a-space>
      </div>
    </header>

    <a-modal v-model:open="exitModalOpen">
      <template #title>{{ t('settings.unsaved_changes') }}</template>
      {{ t('workspace.workflowEditor.exit_not_saved_confirm') }}
      <template #footer>
        <a-button @click="exitModalOpen = false">{{ t('common.cancel') }}</a-button>
        <a-button @click="exitNoSave">
          {{ t('workspace.workflowEditor.exit_without_save') }}
        </a-button>
        <a-button type="primary" @click="saveAndExit">
          {{ t('workspace.workflowEditor.save_and_exit') }}
        </a-button>
      </template>
    </a-modal>

    <a-modal v-model:open="saveCheckModalOpen" :footer="null">
      <template #title>
        <a-typography-text type="warning">
          <Caution />
          {{ t('workspace.workflowEditor.workflow_check_warning') }}
        </a-typography-text>
      </template>

      <a-typography-paragraph type="danger" v-if="!workflowCheckList.hasInput">
        {{ t('workspace.workflowEditor.workflow_has_no_inputs') }}
      </a-typography-paragraph>
      <a-typography-paragraph type="danger" v-if="!workflowCheckList.hasOutput">
        {{ t('workspace.workflowEditor.workflow_has_no_outputs') }}
      </a-typography-paragraph>
      <a-typography-paragraph type="danger" v-if="!workflowCheckList.hasTrigger">
        {{ t('workspace.workflowEditor.workflow_has_no_triggers') }}
      </a-typography-paragraph>
      <a-typography-paragraph type="danger" v-if="!workflowCheckList.noCycle">
        {{ t('workspace.workflowEditor.workflow_has_cycles') }}
      </a-typography-paragraph>
      <a-typography-paragraph type="danger" v-if="!workflowCheckList.noIsolatedNodes">
        {{ t('workspace.workflowEditor.workflow_has_isolated_nodes') }}
      </a-typography-paragraph>
    </a-modal>

    <CodeEditorModal
      language="json"
      v-model:open="codeEditorModal.open"
      v-model:code="codeEditorModal.code"
      @save="codeEditorModal.updateCode"
    />

    <a-modal
      v-model:open="testRunModal.open"
      :title="`${t('workspace.workflowEditor.test_run')}: ${currentWorkflow.title}`"
      :footer="null"
      width="90vw"
      class="test-run-modal"
    >
      <WorkflowUse v-if="testRunModal.open" :workflow="currentWorkflow" :isTemplate="false" style="flex: 1;" />
    </a-modal>

    <div v-show="activeTab == 'info'" class="workflow-info-editor custom-scrollbar">
      <div class="info-container">
        <section class="info-section vv-surface-card">
          <div class="section-header">
            <span class="section-title">{{ t('workspace.workflowEditor.statistics') }}</span>
            <span v-if="currentWorkflow.update_time" class="section-meta vv-tabular">
              {{ t('workspace.workflowEditor.last_updated') }}: {{ formatTime(currentWorkflow.update_time) }}
            </span>
          </div>
          <div class="section-content">
            <div class="stats-grid">
              <div class="stat-card">
                <div class="stat-icon node-icon">
                  <ConnectionPoint :size="20" />
                </div>
                <div class="stat-info">
                  <div class="stat-value vv-tabular">
                    {{ currentWorkflow.data?.nodes?.filter(n => !n.ignored)?.length || 0 }}
                  </div>
                  <div class="stat-label">{{ t('workspace.workflowEditor.nodes_count') }}</div>
                </div>
              </div>

              <div class="stat-card">
                <div class="stat-icon edge-icon">
                  <Connection :size="20" />
                </div>
                <div class="stat-info">
                  <div class="stat-value vv-tabular">
                    {{ currentWorkflow.data?.edges?.filter(e => !e.ignored)?.length || 0 }}
                  </div>
                  <div class="stat-label">{{ t('workspace.workflowEditor.connections') }}</div>
                </div>
              </div>

              <div class="stat-card">
                <div class="stat-icon time-icon">
                  <Robot :size="20" />
                </div>
                <div class="stat-info">
                  <div class="stat-value vv-tabular">
                    {{ llmNodesCount }}
                  </div>
                  <div class="stat-label">{{ t('workspace.workflowEditor.llm_nodes_count') }}</div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section class="info-section vv-surface-card">
          <div class="section-header">
            <span class="section-title">{{ t('workspace.workflowEditor.basic_info') }}</span>
            <div class="section-actions">
              <TagManage />
            </div>
          </div>
          <div class="section-content">
            <div class="fields-stack">
              <div class="field-item">
                <div class="field-label">{{ t('workspace.workflowEditor.tags') }}</div>
                <TagInput v-model="currentWorkflow.tags" />
                <div class="helper-text">{{ t('workspace.workflowEditor.tags_helper') }}</div>
              </div>

              <div class="field-item">
                <div class="field-label">{{ t('workspace.workflowEditor.brief_info') }}</div>
                <MarkdownEditor v-model="currentWorkflow.brief" />
                <div class="helper-text">{{ t('workspace.workflowEditor.brief_helper') }}</div>
              </div>
            </div>
          </div>
        </section>

        <section class="info-section vv-surface-card">
          <div class="section-header">
            <span class="section-title">{{ t('workspace.workflowEditor.visual_assets') }}</span>
          </div>
          <div class="section-content">
            <a-row :gutter="[24, 24]">
              <a-col :md="12" :sm="24" :xs="24">
                <div class="field-item">
                  <div class="field-label">{{ t('workspace.workflowEditor.brief_images') }}</div>
                  <UploaderFieldUse v-model="currentWorkflow.images" :multiple="true" :supportFileTypes="'image/*'" />
                  <div class="helper-text">{{ t('workspace.workflowEditor.images_helper') }}</div>
                </div>
              </a-col>

              <a-col :md="12" :sm="24" :xs="24">
                <div class="field-item">
                  <div class="field-label">{{ t('common.preview') }}</div>
                  <div class="preview-container">
                    <div v-if="currentWorkflow.images && currentWorkflow.images.length > 0" class="image-preview">
                      <ImageCarousel :images="currentWorkflow.images" />
                    </div>
                    <div v-else class="empty-preview">
                      <div class="empty-preview-content">
                        {{ t('workspace.workflowEditor.no_image_placeholder') }}
                      </div>
                    </div>
                  </div>
                </div>
              </a-col>
            </a-row>
          </div>
        </section>
      </div>
    </div>

    <a-layout v-show="activeTab == 'canvas'" has-sider class="editor-canvas-layout">
      <a-layout-sider
        class="editor-node-sider custom-scrollbar"
        :defaultCollapsed="collapsed"
        v-model:collapsed="collapsed"
        :trigger="null"
        :width="236"
        collapsible
        :collapsedWidth="52"
        @collapse="onCollapse"
        breakpoint="lg"
        :theme="componentTheme"
        :style="{ overflowY: sidebarHover ? 'auto' : 'hidden' }"
        @mouseover="sidebarHover = true"
        @mouseleave="sidebarHover = false"
      >
        <div v-if="!collapsed" class="node-sidebar-tools">
          <a-input-search
            v-model:value="nodeSearchKeyword"
            allow-clear
            size="small"
            :placeholder="t('workspace.workflowEditor.search_nodes_placeholder')"
          />
          <div class="node-filter-row">
            <a-select v-model:value="selectedNodeCategory" size="small" :options="nodeCategoryFilterOptions" />
            <a-select v-model:value="selectedNodeTag" size="small" :options="nodeTagFilterOptions" />
          </div>
          <div v-if="recentNodeEntries.length > 0" class="recent-node-section">
            <span class="recent-node-label">
              {{ t('workspace.workflowEditor.recent_nodes') }}
            </span>
            <div class="recent-node-tags">
              <a-tag
                v-for="node in recentNodeEntries"
                :key="`recent-${node.nodeType}`"
                :bordered="false"
                class="recent-node-tag"
                @click="addNodeToViewportCenter(node.nodeType)"
              >
                {{ node.title }}
              </a-tag>
            </div>
          </div>
        </div>
        <a-menu :theme="componentTheme" mode="inline" class="node-palette-menu">
          <a-sub-menu v-for="category in visibleNodeCategoryOptions" :key="`category-${category.name}`" :icon="category.icon">
            <template #title>
              {{ getNodeCategoryTitle(category.name) }}
            </template>
            <a-menu-item
              :data-node-type="node"
              :id="node"
              draggable="true"
              @touchstart="onTouchStart"
              @touchmove="onTouchMove"
              @dragend="onNewNodeDragEnd"
              @touchend="onNewNodeDragEnd"
              @click="addNodeToViewportCenter(node)"
              v-for="(node, nodeIndex) in filteredNodeCategories[category.name]"
              :key="`node-${nodeIndex}`"
            >
              <span :data-node-type="node">
                {{ getNodeTitle(category.name, node) }}
              </span>
            </a-menu-item>
          </a-sub-menu>
          <div v-if="visibleNodeCategoryOptions.length === 0 && !collapsed" class="empty-node-search-state">
            <a-typography-text type="secondary">
              {{ t('workspace.workflowEditor.no_nodes_found') }}
            </a-typography-text>
          </div>
          <div class="collapse-button">
            <IconButton
              :text="t(collapsed ? 'workspace.taskAgentSpace.expand_sidebar' : 'workspace.taskAgentSpace.collapse_sidebar')"
              type="text"
              @click="onCollapse(!collapsed)"
            >
              <template #icon><MenuFoldOne v-if="collapsed" class="trigger" /><MenuUnfoldOne v-else class="trigger" /></template>
            </IconButton>
          </div>
        </a-menu>
      </a-layout-sider>

      <a-layout class="editor-stage">
        <a-alert v-if="diagnosisRecord" banner class="diagnosis-banner">
          <template #message>
            <a-flex align="center" justify="space-between">
              <a-typography-text>
                {{ t('workspace.workflowEditor.diagnosing_record', {
                  record: `${diagnosisRecord.title} ${diagnosisRecord.data.rid}`
                }) }}
              </a-typography-text>
            </a-flex>
          </template>
        </a-alert>

        <a-layout-content class="editor-canvas">
          <VueFlow
            v-model:nodes="flowNodes"
            v-model:edges="flowEdges"
            :node-types="nodeTypes"
            :edges-updatable="true"
            @edge-update="onEdgeUpdate"
            @node-drag-start="onHistoryDragStart" @node-drag-stop="onHistoryDragStop"
            @selection-drag-start="onHistoryDragStart" @selection-drag-stop="onHistoryDragStop"
            @edge-click="onEdgeClick"
            @edge-double-click="onEdgeDoubleClick"
            @pane-click="onPaneClick"
            :snap-to-grid="true"
            :snap-grid="[20, 20]"
          >
            <MiniMap
              pannable
              :style="{ backgroundColor: 'var(--vv-bg-surface)' }"
              :maskColor="theme == 'default' ? 'rgba(15, 23, 42, 0.08)' : 'rgba(0, 0, 0, 0.45)'"
            />
            <Controls />
            <Background
              variant="dots"
              :pattern-color="theme == 'default' ? 'rgba(15, 23, 42, 0.14)' : 'rgba(255, 255, 255, 0.14)'"
            />
            <div class="vue-flow-toolbar">
              <IconButton :text="t('workspace.workflowEditor.undo')" type="text" :disabled="!canUndo" :aria-label="t('workspace.workflowEditor.undo')" @click="undo">
                <template #icon><Undo :size="16" /></template>
              </IconButton>
              <IconButton :text="t('workspace.workflowEditor.redo')" type="text" :disabled="!canRedo" :aria-label="t('workspace.workflowEditor.redo')" @click="redo">
                <template #icon><Redo :size="16" /></template>
              </IconButton>
              <span class="toolbar-sep" aria-hidden="true" />
              <VueFlowStyleSettings v-model="vueFlowStyleSettings" @save="onVueFlowStyleSettingsSave" />
              <IconButton :text="t('workspace.workflowEditor.layout_graph')" type="text" @click="layoutGraph('LR')">
                <template #icon><LayoutFive :size="16" /></template>
              </IconButton>
            </div>
          </VueFlow>
        </a-layout-content>
      </a-layout>
    </a-layout>

    <div v-if="activeTab == 'ui_design'" class="editor-ui-design custom-scrollbar">
      <UIDesign v-model="currentWorkflow" />
    </div>
  </div>
</template>

<style scoped>
.loading-container {
  display: flex;
  justify-content: center;
  align-items: center;
  height: 100vh;
  background: var(--vv-bg-canvas);
}

.editor-container {
  display: flex;
  flex-direction: column;
  height: 100vh;
  width: 100%;
  overflow: hidden;
  background-color: var(--vv-bg-canvas);
  color: var(--vv-text);
}

.title-container {
  flex: 0 0 var(--vv-header-height, 56px);
  height: var(--vv-header-height, 56px);
  padding: 0 18px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  align-items: center;
  gap: 16px;
  background: var(--vv-bg-surface);
  border-bottom: 1px solid var(--vv-border);
  z-index: 20;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.editor-back-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 10px 0 6px;
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  background: transparent;
  color: var(--vv-text-secondary);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  flex-shrink: 0;
}

@media (hover: hover) and (pointer: fine) {
  .editor-back-btn:hover {
    background: var(--vv-bg-hover);
    color: var(--vv-text);
    border-color: var(--vv-border-strong);
  }
}

.header-sep {
  width: 1px;
  height: 16px;
  background: var(--vv-border);
  flex-shrink: 0;
}

.title-container .title {
  white-space: nowrap;
  font-size: 15px;
  font-weight: 600;
  color: var(--vv-text);
  margin-bottom: 0;
  min-width: 0;
}

.header-center {
  display: flex;
  justify-content: center;
}

.header-right {
  display: flex;
  justify-content: flex-end;
  align-items: center;
}

.editor-canvas-layout {
  flex: 1;
  min-height: 0;
  height: calc(100vh - var(--vv-header-height, 56px));
  background: var(--vv-bg-canvas);
  overflow: hidden;
}

.editor-node-sider {
  height: calc(100vh - var(--vv-header-height, 56px));
  background: var(--vv-bg-surface) !important;
  border-right: 1px solid var(--vv-border);
}

.node-palette-menu {
  border-inline-end: none !important;
  background: transparent !important;
}

.node-sidebar-tools {
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  border-bottom: 1px solid var(--vv-border-subtle);
}

.node-filter-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
}

.recent-node-section {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-top: 2px;
}

.recent-node-label {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--vv-text-tertiary);
}

.recent-node-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.recent-node-tag {
  margin: 0;
  cursor: pointer;
  user-select: none;
  font-size: 11.5px;
  background: var(--vv-bg-subtle);
  color: var(--vv-text-secondary);
  transition: background-color 140ms var(--ease-out), color 140ms var(--ease-out);
}

@media (hover: hover) and (pointer: fine) {
  .recent-node-tag:hover {
    background: var(--vv-accent-soft);
    color: var(--vv-accent-strong);
  }
}

.empty-node-search-state {
  padding: 16px 12px;
  text-align: center;
}

.collapse-button {
  padding: 8px 10px 14px;
}

.editor-stage {
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background-color: var(--vv-bg-canvas);
}

.diagnosis-banner {
  flex-shrink: 0;
  border-bottom: 1px solid var(--vv-border);
}

.editor-canvas {
  flex: 1;
  min-height: 0;
  height: 100%;
  margin: 0;
  overflow: hidden;
  position: relative;
  background-color: var(--vv-bg-canvas);
}

.editor-ui-design {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 20px 24px 40px;
  background: var(--vv-bg-canvas);
}

.workflow-info-editor {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 24px 28px 48px;
  background-color: var(--vv-bg-canvas);
}

.info-container {
  max-width: 960px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.info-section {
  padding: 20px 24px;
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 18px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--vv-border-subtle);
}

.section-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--vv-text);
}

.section-meta {
  font-size: 12.5px;
  color: var(--vv-text-tertiary);
}

.section-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
}

.stat-card {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  background: var(--vv-bg-subtle);
  border: 1px solid var(--vv-border-subtle);
  border-radius: var(--vv-radius-sm);
  transition: border-color 150ms var(--ease-out), background-color 150ms var(--ease-out);
}

@media (hover: hover) and (pointer: fine) {
  .stat-card:hover {
    border-color: var(--vv-border-strong);
  }
}

.stat-icon {
  width: 38px;
  height: 38px;
  border-radius: var(--vv-radius-sm);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.node-icon {
  background-color: var(--vv-accent-soft);
  color: var(--vv-accent);
}

.edge-icon {
  background-color: var(--vv-success-soft);
  color: var(--vv-success);
}

.time-icon {
  background-color: var(--vv-warning-soft);
  color: var(--vv-warning);
}

.stat-info {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.stat-value {
  font-size: 20px;
  font-weight: 600;
  color: var(--vv-text);
  line-height: 1.2;
}

.stat-label {
  margin-top: 3px;
  font-size: 12px;
  color: var(--vv-text-tertiary);
}

.fields-stack {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.field-item {
  margin-bottom: 0;
}

.field-label {
  font-size: 13.5px;
  font-weight: 500;
  margin-bottom: 8px;
  color: var(--vv-text);
}

.helper-text {
  margin-top: 6px;
  font-size: 12.5px;
  color: var(--vv-text-tertiary);
}

.preview-container {
  min-height: 200px;
  border: 1px dashed var(--vv-border-strong);
  border-radius: var(--vv-radius-sm);
  overflow: hidden;
  background: var(--vv-bg-subtle);
}

.preview-image {
  max-width: 100%;
  max-height: 200px;
  object-fit: contain;
}

.empty-preview {
  width: 100%;
  height: 200px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--vv-text-tertiary);
}

.empty-preview-content {
  font-size: 13px;
}

:deep(.upload-field-container) {
  border: 1px dashed var(--vv-border-strong);
  border-radius: var(--vv-radius-sm);
  padding: 16px;
  background: var(--vv-bg-subtle);
  transition: border-color 150ms var(--ease-out), background-color 150ms var(--ease-out);
}

@media (hover: hover) and (pointer: fine) {
  :deep(.upload-field-container):hover {
    border-color: var(--vv-accent);
    background: var(--vv-accent-soft);
  }
}

.vue-flow-toolbar {
  position: absolute;
  top: 12px;
  right: 12px;
  z-index: 10;
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 4px;
  background: var(--vv-bg-glass);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  box-shadow: var(--vv-shadow-sm);
}

.toolbar-sep {
  width: 1px;
  height: 16px;
  margin: 0 3px;
  background: var(--vv-border);
}

@media (max-width: 768px) {
  .title-container {
    padding: 0 12px;
    gap: 8px;
  }

  .workflow-info-editor {
    padding: 16px 14px 36px;
  }

  .info-section {
    padding: 16px;
  }

  .stats-grid {
    grid-template-columns: 1fr;
  }
}
</style>

<style>
.vue-flow .vue-flow__edge.selected path {
  stroke: var(--vv-accent, #28c5e5) !important;
  stroke-width: 5 !important;
}

.vue-flow .shadow-edge,
.vue-flow .ignored-edge {
  opacity: 0.45;
}

.vue-flow .vue-flow__minimap {
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  box-shadow: var(--vv-shadow-sm);
  overflow: hidden;
}

.vue-flow .vue-flow__controls {
  border: 1px solid var(--vv-border);
  border-radius: var(--vv-radius-sm);
  box-shadow: var(--vv-shadow-sm);
  overflow: hidden;
  background: var(--vv-bg-surface);
}

.vue-flow .vue-flow__controls-button {
  background: var(--vv-bg-surface);
  border-bottom: 1px solid var(--vv-border-subtle);
  fill: var(--vv-text-secondary);
  color: var(--vv-text-secondary);
}

.vue-flow .vue-flow__controls-button:hover {
  background: var(--vv-bg-hover);
  fill: var(--vv-text);
  color: var(--vv-text);
}

.test-run-modal .ant-modal-body {
  height: 75vh;
  overflow-x: hidden;
  overflow-y: auto;
  padding: 12px;
  display: flex;
  flex-direction: column;
}
</style>
