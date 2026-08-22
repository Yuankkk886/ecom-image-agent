<script setup lang="ts">
import { computed } from 'vue'
import type { SessionMeta } from '../api/client'

const props = defineProps<{
  collapsed: boolean
  sessions: SessionMeta[]
  activeId: string
  accent: string
}>()

const emit = defineEmits<{
  toggle: []
  'new-chat': []
  'open-session': [id: string]
  'delete-session': [id: string]
  'open-kb': []
  'open-memory': []
  'change-theme': [color: string]
}>()

const PRESETS = ['#7c5cff', '#1a56a8', '#0ea47a', '#f59e0b']

function groupLabel(dateStr: string): string {
  const d = new Date(dateStr)
  if (isNaN(d.getTime())) return '更早'
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const that = new Date(d)
  that.setHours(0, 0, 0, 0)
  const diff = Math.round((today.getTime() - that.getTime()) / 86400000)
  if (diff <= 0) return '今天'
  if (diff === 1) return '昨天'
  return '更早'
}

function fmtTime(dateStr: string): string {
  const d = new Date(dateStr)
  if (isNaN(d.getTime())) return dateStr
  const today = new Date()
  const yesterday = new Date(today)
  yesterday.setDate(today.getDate() - 1)
  const pad = (n: number) => String(n).padStart(2, '0')
  if (d.toDateString() === today.toDateString()) return `${pad(d.getHours())}:${pad(d.getMinutes())}`
  if (d.toDateString() === yesterday.toDateString()) return `昨天 ${pad(d.getHours())}:${pad(d.getMinutes())}`
  return `${d.getMonth() + 1}月${d.getDate()}日`
}

const groups = computed(() => {
  const map = new Map<string, SessionMeta[]>()
  for (const s of props.sessions) {
    const g = groupLabel(s.updated_at)
    if (!map.has(g)) map.set(g, [])
    map.get(g)!.push(s)
  }
  return [...map.entries()]
})
</script>

<template>
  <aside class="sidebar" :class="{ collapsed }">
    <template v-if="!collapsed">
      <div class="brand">
        <div class="logo">🛍</div>
        <div>
          <div class="name">电商生图 Agent</div>
          <div class="sub">AI 商品图生成</div>
        </div>
        <button class="collapse-btn" @click="emit('toggle')" title="折叠侧边栏">«</button>
      </div>

      <button class="new-btn" @click="emit('new-chat')">＋ 新建对话</button>

      <button class="new-btn kb-btn" @click="emit('open-kb')">🗂 商品知识库</button>

      <button class="new-btn kb-btn" @click="emit('open-memory')">🧠 记忆</button>

      <div class="session-scroll">
        <template v-for="[label, list] in groups" :key="label">
          <div class="group-label">{{ label }}</div>
          <div
            v-for="s in list"
            :key="s.session_id"
            class="session"
            :class="{ active: s.session_id === activeId }"
            @click="emit('open-session', s.session_id)"
          >
            <div class="t">
              <span>{{ s.title }}</span>
              <button class="del" title="删除对话" @click.stop="emit('delete-session', s.session_id)">🗑</button>
            </div>
            <div class="s">{{ s.snippet }}</div>
            <div class="time">{{ fmtTime(s.updated_at) }} · {{ s.image_count }} 张图</div>
          </div>
        </template>
        <div v-if="!sessions.length" class="empty">还没有对话，点"新建对话"开始</div>
      </div>

      <div class="theme">
        <div class="tl">外观 · 主题色</div>
        <div class="swatches">
          <button
            v-for="c in PRESETS"
            :key="c"
            class="sw"
            :class="{ active: accent === c }"
            :style="{ background: c }"
            @click="emit('change-theme', c)"
          ></button>
          <label class="sw pick" title="自定义取色">
            <input
              type="color"
              :value="accent"
              @input="emit('change-theme', ($event.target as HTMLInputElement).value)"
            />
          </label>
        </div>
      </div>

      <div class="side-foot">
        <div class="avatar">袁</div>
        <div>
          <div class="u">袁雨昕</div>
          <div class="role">前端 · Agent 方向</div>
        </div>
        <span class="gear">⚙️</span>
      </div>
    </template>

    <template v-else>
      <div class="rail">
        <div class="logo" title="电商生图 Agent">🛍</div>
        <button class="r-new" title="新建对话" @click="emit('new-chat')">＋</button>
        <button class="r-new" title="商品知识库" @click="emit('open-kb')">🗂</button>
        <button class="r-new" title="记忆管理" @click="emit('open-memory')">🧠</button>
        <button
          v-for="s in sessions.slice(0, 8)"
          :key="s.session_id"
          class="r-dot"
          :class="{ active: s.session_id === activeId }"
          :title="s.title"
          @click="emit('open-session', s.session_id)"
        ></button>
        <div class="avatar" title="袁雨昕">袁</div>
      </div>
    </template>
  </aside>
</template>
