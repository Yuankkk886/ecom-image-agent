<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import Sidebar from './components/Sidebar.vue'
import SettingsModal from './components/SettingsModal.vue'
import ChatView from './views/ChatView.vue'
import GalleryView from './views/GalleryView.vue'
import KnowledgeView from './views/KnowledgeView.vue'
import MemoryView from './views/MemoryView.vue'
import LoginView from './views/LoginView.vue'
import { chat, deleteSession, getMe, getSession, listModels, listSessions, logout as apiLogout, regenerate, type AuthUser, type ChatMsg, type LLMModel, type SessionMeta } from './api/client'

type Mode = 'chat' | 'gallery' | 'kb' | 'memory'
interface LocalSession extends SessionMeta {
  messages: ChatMsg[]
}

const LOCAL_SESSIONS_KEY = 'local_session_history'
const mode = ref<Mode>('chat')
const collapsed = ref(localStorage.getItem('sidebar_collapsed') === '1')
const settingsOpen = ref(false)
const serverSessions = ref<SessionMeta[]>([])
const localSessions = ref<LocalSession[]>(loadLocalSessions())
const sessions = computed<SessionMeta[]>(() => {
  const serverIds = new Set(serverSessions.value.map((item) => item.session_id))
  const localMeta = localSessions.value
    .filter((item) => !serverIds.has(item.session_id))
    .map((item) => ({
      session_id: item.session_id,
      title: item.title,
      snippet: item.snippet,
      updated_at: item.updated_at,
      image_count: item.image_count,
    }))
  return [...serverSessions.value, ...localMeta].sort(
    (a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
  )
})
const sessionId = ref(localStorage.getItem('chat_session_id') || '')
const messages = ref<ChatMsg[]>(JSON.parse(localStorage.getItem('chat_messages') || '[]'))
const loading = ref(false)
const title = ref('新建对话')
const accent = ref(localStorage.getItem('theme_color') || '#7c5cff')
const currentUser = ref<AuthUser | null>(null)
const authReady = ref(false)
const models = ref<LLMModel[]>([])
const selectedModel = ref(localStorage.getItem('llm_model_id') || '')

function errorMessage(e: unknown): string {
  const err = e as { response?: { data?: { detail?: unknown } }; message?: string }
  const detail = err.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0] as { msg?: unknown }
    if (first && typeof first.msg === 'string') return first.msg
  }
  return err.message || '未知错误'
}

async function loadModelCatalog() {
  try {
    const catalog = await listModels()
    models.value = catalog.models
    const stored = localStorage.getItem('llm_model_id') || ''
    const exists = catalog.models.some((item) => item.id === stored)
    selectedModel.value = exists ? stored : catalog.default_model_id
    localStorage.setItem('llm_model_id', selectedModel.value)
  } catch {
    /* 后端未启动时忽略 */
  }
}

function setSelectedModel(modelId: string) {
  selectedModel.value = modelId
  localStorage.setItem('llm_model_id', modelId)
}

function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  const v = h.length === 3 ? h.split('').map((c) => c + c).join('') : h
  return [parseInt(v.slice(0, 2), 16), parseInt(v.slice(2, 4), 16), parseInt(v.slice(4, 6), 16)]
}
function mix(hex: string, to: string, ratio: number): string {
  // ratio 表示目标色的占比：例如 0.92 表示与白色混合出 92% 的浅色背景
  const a = hexToRgb(hex)
  const b = hexToRgb(to)
  const c = a.map((x, i) => Math.round(x * (1 - ratio) + b[i] * ratio))
  return `rgb(${c[0]}, ${c[1]}, ${c[2]})`
}
function applyTheme(color: string) {
  accent.value = color
  localStorage.setItem('theme_color', color)
  const root = document.documentElement
  root.style.setProperty('--accent', color)
  root.style.setProperty('--accent-soft', mix(color, '#ffffff', 0.92))
  root.style.setProperty('--accent-border', mix(color, '#ffffff', 0.72))
}

function loadLocalSessions(): LocalSession[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(LOCAL_SESSIONS_KEY) || '[]')
    return Array.isArray(parsed) ? parsed.filter((item) => item && item.session_id && Array.isArray(item.messages)) : []
  } catch {
    return []
  }
}

function persistLocalSessions() {
  try {
    localStorage.setItem(LOCAL_SESSIONS_KEY, JSON.stringify(localSessions.value))
  } catch {
    /* localStorage 被禁用或容量不足时忽略 */
  }
}

function createLocalSessionId(): string {
  return `local-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`
}

function deriveLocalTitle(items: ChatMsg[]): string {
  const first = items.find((item) => item.role === 'user')?.text?.trim() || '新对话'
  return first.length <= 20 ? first : first.slice(0, 20) + '…'
}

function deriveLocalSnippet(items: ChatMsg[]): string {
  const last = [...items].reverse().find((item) => item.role === 'agent')?.text?.trim() || '等待回复…'
  const compact = last.replace(/\s+/g, ' ')
  return compact.length <= 36 ? compact : compact.slice(0, 36) + '…'
}

function upsertLocalConversation(id = sessionId.value) {
  if (!id || !messages.value.some((item) => item.role === 'user')) return
  const record: LocalSession = {
    session_id: id,
    title: deriveLocalTitle(messages.value),
    snippet: deriveLocalSnippet(messages.value),
    updated_at: new Date().toISOString(),
    image_count: messages.value.reduce((total, item) => total + (item.images?.length || 0), 0),
    messages: JSON.parse(JSON.stringify(messages.value)) as ChatMsg[],
  }
  const index = localSessions.value.findIndex((item) => item.session_id === id)
  if (index >= 0) localSessions.value[index] = record
  else localSessions.value.unshift(record)
  localSessions.value.sort((a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime())
  localSessions.value = localSessions.value.slice(0, 50)
  persistLocalSessions()
}

function removeLocalConversation(id: string) {
  const next = localSessions.value.filter((item) => item.session_id !== id)
  if (next.length !== localSessions.value.length) {
    localSessions.value = next
    persistLocalSessions()
  }
}

function archiveCurrentConversation() {
  if (!messages.value.some((item) => item.role === 'user')) return
  if (sessionId.value && serverSessions.value.some((item) => item.session_id === sessionId.value)) return
  if (!sessionId.value) sessionId.value = createLocalSessionId()
  upsertLocalConversation(sessionId.value)
  persistChat()
}

function persistChat() {
  localStorage.setItem('chat_session_id', sessionId.value)
  localStorage.setItem('chat_messages', JSON.stringify(messages.value))
}

async function refreshSessions() {
  try {
    serverSessions.value = await listSessions(50)
    const serverIds = new Set(serverSessions.value.map((item) => item.session_id))
    const nextLocal = localSessions.value.filter((item) => !serverIds.has(item.session_id))
    if (nextLocal.length !== localSessions.value.length) {
      localSessions.value = nextLocal
      persistLocalSessions()
    }
  } catch {
    /* 后端未启动时忽略；本地归档仍会显示 */
  }
}

function newChat() {
  archiveCurrentConversation()
  sessionId.value = ''
  messages.value = []
  title.value = '新建对话'
  mode.value = 'chat'
  persistChat()
  refreshSessions()
}

async function openSession(id: string) {
  if (id !== sessionId.value) archiveCurrentConversation()
  const local = localSessions.value.find((item) => item.session_id === id)
  if (local) {
    sessionId.value = local.session_id
    messages.value = JSON.parse(JSON.stringify(local.messages)) as ChatMsg[]
    title.value = local.title
    persistChat()
    mode.value = 'chat'
    return
  }
  try {
    const d = await getSession(id)
    sessionId.value = d.session_id
    messages.value = d.messages.map((m) => ({ role: m.role === 'assistant' ? 'agent' : 'user', text: m.content, images: m.images, reviews: m.reviews || [] }))
    title.value = sessions.value.find((s) => s.session_id === id)?.title || '对话'
    persistChat()
    mode.value = 'chat'
  } catch {
    /* ignore */
  }
}



async function regenerateLast() {
  if (!sessionId.value || loading.value) return
  loading.value = true
  try {
    const r = await regenerate(sessionId.value)
    messages.value.push({ role: 'agent', text: r.reply, images: r.images, reviews: r.reviews || [], memorized: r.memorized })
    persistChat()
    await refreshSessions()
  } catch (e) {
    messages.value.push({ role: 'agent', text: '重新生成失败：' + errorMessage(e), images: [], reviews: [] })
  } finally {
    loading.value = false
    persistChat()
  }
}

async function sendChat(text: string, file?: File) {
  if (!sessionId.value) sessionId.value = createLocalSessionId()
  messages.value.push({ role: 'user', text, images: [] })
  loading.value = true
  persistChat()
  try {
    const r = await chat(text, sessionId.value, file, selectedModel.value || undefined)
    sessionId.value = r.session_id
    messages.value.push({ role: 'agent', text: r.reply, images: r.images, reviews: r.reviews || [] })
    removeLocalConversation(r.session_id)
    persistChat()
    await refreshSessions()
    const meta = serverSessions.value.find((s) => s.session_id === sessionId.value)
    if (meta) title.value = meta.title
  } catch (e) {
    messages.value.push({ role: 'agent', text: '出错了：' + errorMessage(e), images: [] })
    if (!serverSessions.value.some((s) => s.session_id === sessionId.value)) {
      upsertLocalConversation(sessionId.value)
    }
  } finally {
    loading.value = false
    persistChat()
  }
}



async function handleDeleteSession(id: string) {
  if (!window.confirm('确定删除这个对话吗？将同时删除该会话生成的商品图与图片。')) return
  const isLocal = localSessions.value.some((item) => item.session_id === id)
  const isServer = serverSessions.value.some((item) => item.session_id === id)
  if (isServer) {
    try {
      await deleteSession(id)
    } catch {
      /* ignore */
    }
  }
  removeLocalConversation(id)
  if (sessionId.value === id) {
    sessionId.value = ''
    messages.value = []
    title.value = '新建对话'
    mode.value = 'chat'
    persistChat()
  }
  refreshSessions()
}

function toggleSidebar() {
  collapsed.value = !collapsed.value
  localStorage.setItem('sidebar_collapsed', collapsed.value ? '1' : '0')
}

function clearClientUserState() {
  serverSessions.value = []
  localSessions.value = []
  localStorage.removeItem(LOCAL_SESSIONS_KEY)
  sessionId.value = ''
  messages.value = []
  title.value = '新建对话'
  localStorage.removeItem('chat_session_id')
  localStorage.removeItem('chat_messages')
}

async function handleLoggedIn(user: AuthUser) {
  currentUser.value = user
  await Promise.all([loadModelCatalog(), refreshSessions()])
}

async function handleLogout() {
  try {
    await apiLogout()
  } catch {
    /* ignore */
  }
  currentUser.value = null
  settingsOpen.value = false
  clearClientUserState()
}

onMounted(async () => {
  applyTheme(accent.value)
  try {
    currentUser.value = await getMe()
    await Promise.all([loadModelCatalog(), refreshSessions()])
  } catch {
    currentUser.value = null
  } finally {
    authReady.value = true
  }
})
</script>

<template>
  <div v-if="!authReady" class="auth-loading">加载中…</div>
  <LoginView v-else-if="!currentUser" @logged-in="handleLoggedIn" />

  <div v-else class="app">
    <Sidebar
      :collapsed="collapsed"
      :sessions="sessions"
      :active-id="sessionId"
      :display-name="currentUser?.display_name || ''"
      :role="currentUser?.role || ''"
      @toggle="toggleSidebar"
      @new-chat="newChat"
      @open-session="openSession"
      @delete-session="handleDeleteSession"
      @open-settings="settingsOpen = true"
      @open-kb="mode = 'kb'"
      @open-memory="mode = 'memory'"
    />

    <main class="main">
      <header class="topbar">
        <button v-if="collapsed" class="fold-btn" @click="toggleSidebar" title="展开侧边栏">»</button>
        <span class="title">{{ title }}</span>
        <span class="spacer"></span>
        <div class="mode-switch">
          <button :class="{ active: mode === 'chat' }" @click="mode = 'chat'">对话</button>
          <button :class="{ active: mode === 'gallery' }" @click="mode = 'gallery'">画廊</button>
        </div>
      </header>

      <div class="view">
        <ChatView
          v-if="mode === 'chat'"
          :messages="messages"
          :loading="loading"
          :models="models"
          :selected-model="selectedModel"
          @change-model="setSelectedModel"
          @send="sendChat"
          @regenerate="regenerateLast"
        />
        <KnowledgeView v-else-if="mode === 'kb'" :user="currentUser" class="quick" />
        <MemoryView v-else-if="mode === 'memory'" class="quick" />
        <div v-else class="quick"><GalleryView /></div>
      </div>
    </main>

    <SettingsModal
      :open="settingsOpen"
      :accent="accent"
      :user="currentUser"
      @close="settingsOpen = false"
      @change-theme="applyTheme"
      @logout="handleLogout"
    />
  </div>
</template>
