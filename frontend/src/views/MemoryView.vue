<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { addMemory, deleteMemory, listMemories, type MemoryItem } from '../api/client'

const memories = ref<MemoryItem[]>([])
const newContent = ref('')
const adding = ref(false)
const msg = ref('')
const err = ref('')

async function refresh() {
  memories.value = await listMemories()
}

async function onAdd() {
  const content = newContent.value.trim()
  if (!content) return
  adding.value = true
  msg.value = ''
  err.value = ''
  try {
    await addMemory(content)
    newContent.value = ''
    msg.value = '已添加记忆'
    await refresh()
  } catch (e) {
    const ex = e as { response?: { data?: { detail?: string } }; message?: string }
    err.value = ex.response?.data?.detail || ex.message || '添加失败'
  } finally {
    adding.value = false
  }
}

async function onDelete(id: number) {
  if (!confirm('确认遗忘这条记忆？')) return
  await deleteMemory(id)
  await refresh()
}

function fmtTime(iso: string): string {
  const d = new Date(iso)
  if (isNaN(d.getTime())) return iso
  const now = new Date()
  const diffMin = Math.round((now.getTime() - d.getTime()) / 60000)
  if (diffMin < 1) return '刚刚'
  if (diffMin < 60) return `${diffMin} 分钟前`
  const diffH = Math.round(diffMin / 60)
  if (diffH < 24) return `${diffH} 小时前`
  return `${d.getMonth() + 1}月${d.getDate()}日`
}

const KIND_COLOR: Record<string, string> = {
  风格: 'style', 场景: 'scene', 品牌: 'brand', 习惯: 'habit', 反馈: 'feedback',
}

onMounted(refresh)
</script>

<template>
  <div class="quick kb">
    <h2 class="kb-title">🧠 记忆管理</h2>
    <p class="kb-sub">
      跨会话记住你的出图偏好与反馈（风格 / 场景 / 品牌 / 习惯 / 反馈）。对话后自动抽取，
      也可手动添加；记忆持久化在本地 SQLite，可随时删除（遗忘）。
    </p>

    <div class="mem-bar">
      <span class="stat">共 {{ memories.length }} 条</span>
      <span v-if="msg" class="ok" style="margin-left:10px;">{{ msg }}</span>
      <span v-if="err" class="err" style="margin-left:10px;">{{ err }}</span>
    </div>

    <div class="mem-list">
      <div v-if="!memories.length" class="kb-empty">
        还没有记忆。在对话里说"我一般喜欢暖色调"、"常做咖啡馆场景"，Agent 会自动记住。
      </div>
      <div v-for="m in memories" :key="m.id" class="mrow">
        <span class="ty" :class="KIND_COLOR[m.kind] || 'habit'">{{ m.kind }}</span>
        <span class="txt">{{ m.content }}</span>
        <span class="meta">{{ fmtTime(m.last_used_at) }} · 来源{{ m.source_session ? ' #' + m.source_session.slice(0, 6) : ' 手动' }}</span>
        <span class="del" title="遗忘" @click="onDelete(m.id)">删除</span>
      </div>
    </div>

    <div class="mem-add">
      <input v-model="newContent" placeholder="手动添加记忆，例如：用户常用深蓝色科技感背景" @keyup.enter="onAdd" />
      <button :disabled="adding || !newContent.trim()" @click="onAdd">＋ 添加</button>
    </div>
  </div>
</template>
