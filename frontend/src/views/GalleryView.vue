<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { listImages, type ImageItem } from '../api/client'

const groups = ref<{ label: string; items: ImageItem[] }[]>([])

function fmtDay(iso: string): string {
  const d = new Date(iso)
  const now = new Date()
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const day = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const diff = Math.round((startToday - day) / 86400000)
  if (diff <= 0) return '今天'
  if (diff === 1) return '昨天'
  const year = d.getFullYear() !== now.getFullYear() ? `${d.getFullYear()}年` : ''
  return `${year}${d.getMonth() + 1}月${d.getDate()}日`
}

onMounted(async () => {
  const items = await listImages() // 后端已按时间倒序
  const map = new Map<string, ImageItem[]>()
  for (const it of items) {
    const label = fmtDay(it.mtime)
    if (!map.has(label)) map.set(label, [])
    map.get(label)!.push(it)
  }
  groups.value = [...map.entries()].map(([label, items]) => ({ label, items }))
})
</script>

<template>
  <div class="gallery">
    <p v-if="!groups.length">还没有生成结果，先去"生图"页生成一张吧。</p>
    <template v-for="(g, gi) in groups" :key="gi">
      <h2>{{ g.label }} · {{ g.items.length }} 张</h2>
      <div class="grid">
        <div v-for="img in g.items" :key="img.url" class="card">
          <img :src="img.url" :alt="img.name" loading="lazy" />
          <a :href="img.url" download>⬇ 下载</a>
        </div>
      </div>
    </template>
  </div>
</template>
