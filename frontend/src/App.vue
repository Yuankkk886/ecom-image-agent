<script setup lang="ts">
import { onMounted, ref } from 'vue'
import Sidebar from './components/Sidebar.vue'
import ChatView from './views/ChatView.vue'
import GalleryView from './views/GalleryView.vue'
import KnowledgeView from './views/KnowledgeView.vue'
import MemoryView from './views/MemoryView.vue'
import { chat, deleteSession, getSession, listSessions, regenerate, type ChatMsg, type SessionMeta } from './api/client'

type Mode = 'chat' | 'gallery' | 'kb' | 'memory'

const mode = ref<Mode>('chat')
const collapsed = ref(localStorage.getItem('sidebar_collapsed') === '1')
const sessions = ref<SessionMeta[]>([])
const sessionId = ref(localStorage.getItem('chat_session_id') || '')
const messages = ref<ChatMsg[]>(JSON.parse(localStorage.getItem('chat_messages') || '[]'))
const loading = ref(false)
const title = ref('新建对话')
const accent = ref(localStorage.getItem('theme_color') || '#7c5cff')

function hexToRgb(hex: string): [number, number, number] {
  const h = hex.replace('#', '')
  const v = h.length === 3 ? h.split('').map((c) => c + c).join('') : h
  return [parseInt(v.slice(0, 2), 16), parseInt(v.slice(2, 4), 16), parseInt(v.slice(4, 6), 16)]
}
function mix(hex: string, to: string, ratio: number): string {
  const a = hexToRgb(hex)
  const b = hexToRgb(to)
  const c = a.map((x, i) => Math.round(x * ratio + b[i] * (1 - ratio)))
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

function persistChat() {
  localStorage.setItem('chat_session_id', sessionId.value)
  localStorage.setItem('chat_messages', JSON.stringify(messages.value))
}

async function refreshSessions() {
  try {
    sessions.value = await listSessions(50)
  } catch {
    /* 后端未启动时忽略 */
  }
}

function newChat() {
  sessionId.value = ''
  messages.value = []
  title.value = '新建对话'
  mode.value = 'chat'
  persistChat()
  refreshSessions()
}

async function openSession(id: string) {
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
    messages.value.push({ role: 'agent', text: '重新生成失败：' + ((e as Error)?.message || '未知错误'), images: [], reviews: [] })
  } finally {
    loading.value = false
    persistChat()
  }
}

async function sendChat(text: string, file?: File) {
  messages.value.push({ role: 'user', text, images: [] })
  loading.value = true
  persistChat()
  try {
    const r = await chat(text, sessionId.value, file)
    sessionId.value = r.session_id
    messages.value.push({ role: 'agent', text: r.reply, images: r.images, reviews: r.reviews || [] })
    persistChat()
    await refreshSessions()
    const meta = sessions.value.find((s) => s.session_id === sessionId.value)
    if (meta) title.value = meta.title
  } catch (e) {
    messages.value.push({ role: 'agent', text: '出错了：' + ((e as Error)?.message || '未知错误'), images: [] })
  } finally {
    loading.value = false
    persistChat()
  }
}



async function handleDeleteSession(id: string) {
  if (!window.confirm('确定删除这个对话吗？将同时删除该会话生成的商品图与图片。')) return
  try {
    await deleteSession(id)
  } catch {
    /* ignore */
  }
  if (sessionId.value === id) newChat()
  refreshSessions()
}

function toggleSidebar() {
  collapsed.value = !collapsed.value
  localStorage.setItem('sidebar_collapsed', collapsed.value ? '1' : '0')
}

onMounted(() => {
  applyTheme(accent.value)
  refreshSessions()
})
</script>

<template>
  <div class="app">
    <Sidebar
      :collapsed="collapsed"
      :sessions="sessions"
      :active-id="sessionId"
      :accent="accent"
      @toggle="toggleSidebar"
      @new-chat="newChat"
      @open-session="openSession"
      @delete-session="handleDeleteSession"
      @change-theme="applyTheme"
    @open-kb="mode = 'kb'"
    @open-memory="mode = 'memory'"
    />

    <main class="main">
      <header class="topbar">
        <button v-if="collapsed" class="fold-btn" @click="toggleSidebar" title="展开侧边栏">»</button>
        <span class="dot"></span>
        <span class="title">{{ title }}</span>
        <span class="spacer"></span>
        <span class="theme-dot" :style="{ background: accent }" title="当前主题色"></span>
        <span class="chip accent">💬 Agent</span>
        <span class="chip">qwen-image-edit</span>
        <span class="chip">DeepSeek V4</span>
        <div class="mode-switch">
          <button :class="{ active: mode === 'chat' }" @click="mode = 'chat'">💬 对话</button>
          <button :class="{ active: mode === 'gallery' }" @click="mode = 'gallery'">🗂 画廊</button>
        </div>
      </header>

      <div class="view">
        <ChatView v-if="mode === 'chat'" :messages="messages" :loading="loading" @send="sendChat" @regenerate="regenerateLast" />
        <KnowledgeView v-else-if="mode === 'kb'" class="quick" />
        <MemoryView v-else-if="mode === 'memory'" class="quick" />
        <div v-else class="quick"><GalleryView /></div>
      </div>
    </main>
  </div>
</template>
