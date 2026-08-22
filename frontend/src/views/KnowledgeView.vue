<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  createKbLibrary, deleteKbLibrary, kbDelete, kbSearch, kbUpload,
  listKbDocuments, listKbLibraries, type KbDoc, type KbLib, type KbSearchResult,
} from '../api/client'

const libs = ref<KbLib[]>([])
const docs = ref<KbDoc[]>([])
const currentLib = ref('') // '' = 全部
const newLibName = ref('')
const creatingLib = ref(false)
const uploading = ref(false)
const searching = ref(false)
const uploadMsg = ref('')
const uploadErr = ref('')
const searchQuery = ref('')
const searchLib = ref('') // '' = 全部
const searchResult = ref<KbSearchResult | null>(null)
const searchErr = ref('')

const filteredDocs = computed(() =>
  currentLib.value ? docs.value.filter((d) => d.library_id === currentLib.value) : docs.value,
)

const currentLibName = computed(() => {
  if (currentLib.value) return libs.value.find((l) => l.lib_id === currentLib.value)?.name || ''
  return '全部'
})

async function refresh() {
  libs.value = await listKbLibraries()
  docs.value = await listKbDocuments()
  if (currentLib.value && !libs.value.some((l) => l.lib_id === currentLib.value)) currentLib.value = ''
}

async function onCreateLib() {
  const name = newLibName.value.trim()
  if (!name) return
  creatingLib.value = true
  uploadErr.value = ''
  try {
    await createKbLibrary(name)
    newLibName.value = ''
    await refresh()
  } catch (e) {
    const err = e as { response?: { data?: { detail?: string } }; message?: string }
    uploadErr.value = err.response?.data?.detail || err.message || '新建失败'
  } finally {
    creatingLib.value = false
  }
}

async function onDeleteLib(libId: string) {
  const lib = libs.value.find((l) => l.lib_id === libId)
  if (!confirm(`确认删除知识库「${lib?.name}」及其下所有文档与向量？`)) return
  await deleteKbLibrary(libId)
  await refresh()
}

async function onUpload(e: Event) {
  const el = e.target as HTMLInputElement
  const file = el.files?.[0]
  if (!file) return
  const target = currentLib.value || libs.value.find((l) => l.name === '商品库')?.lib_id || ''
  if (!target) {
    uploadErr.value = '请先选择要上传的知识库'
    return
  }
  uploading.value = true
  uploadMsg.value = ''
  uploadErr.value = ''
  try {
    const r = await kbUpload(file, target)
    const lib = libs.value.find((l) => l.lib_id === target)
    uploadMsg.value = `已上传到「${lib?.name || ''}」：${r.name}，切分 ${r.chunk_count} 个片段`
    el.value = ''
    await refresh()
  } catch (err) {
    const e2 = err as { response?: { data?: { detail?: string } }; message?: string }
    uploadErr.value = e2.response?.data?.detail || e2.message || '上传失败'
  } finally {
    uploading.value = false
  }
}

async function onDelete(docId: string) {
  if (!confirm('确认删除该文档及其向量？')) return
  await kbDelete(docId)
  await refresh()
}

async function onSearch() {
  const q = searchQuery.value.trim()
  if (!q) return
  searching.value = true
  searchErr.value = ''
  searchResult.value = null
  try {
    searchResult.value = await kbSearch(q, 5, undefined, searchLib.value || undefined)
  } catch (err) {
    const e = err as { response?: { data?: { detail?: string } }; message?: string }
    searchErr.value = e.response?.data?.detail || e.message || '检索失败'
  } finally {
    searching.value = false
  }
}

watch(searchQuery, (v) => {
  if (!v.trim()) {
    searchResult.value = null
    searchErr.value = ''
  }
})

// 切换知识库时，清掉上一库的上传提示，避免残留
watch(currentLib, () => {
  uploadMsg.value = ''
  uploadErr.value = ''
})

onMounted(refresh)
</script>

<template>
  <div class="quick kb">
    <h2 class="kb-title">🗂 商品知识库</h2>
    <p class="kb-sub">
      多库管理：商品库 / 品牌视觉规范库 / 活动库（可自建）。Agent 生成时按问题类型自动选库检索；
      未命中时不注入，会请用户提供商品样例图 + 描述。当前仅本地单用户，登录与上传权限部署阶段接入。
    </p>

    <div class="kb-libs">
      <button class="kb-lib" :class="{ active: currentLib === '' }" @click="currentLib = ''">全部</button>
      <button
        v-for="l in libs"
        :key="l.lib_id"
        class="kb-lib"
        :class="{ active: currentLib === l.lib_id }"
        @click="currentLib = l.lib_id"
      >
        {{ l.name }}<span class="cnt">{{ l.doc_count }}</span>
        <span class="del" title="删除该库" @click.stop="onDeleteLib(l.lib_id)">🗑</span>
      </button>
      <div class="kb-newlib">
        <input v-model="newLibName" placeholder="新建库名称" @keyup.enter="onCreateLib" />
        <button class="link-btn" :disabled="creatingLib || !newLibName.trim()" @click="onCreateLib">＋ 新建库</button>
      </div>
    </div>

    <div class="kb-upload">
      <label class="kb-file">
        <span>{{ uploading ? '入库中…（切分+向量化）' : `📄 上传资料到「${currentLibName}」` }}</span>
        <input type="file" accept=".txt,.md,.markdown,.csv" :disabled="uploading" @change="onUpload" />
      </label>
      <span v-if="uploadMsg" class="ok">{{ uploadMsg }}</span>
      <span v-if="uploadErr" class="err">{{ uploadErr }}</span>
    </div>

    <div class="kb-cols">
      <div class="kb-card">
        <div class="kb-card-t">📚 文档列表（{{ currentLibName }} · {{ filteredDocs.length }}）</div>
        <div v-if="!filteredDocs.length" class="kb-empty">该库还没有文档，先上传资料</div>
        <div v-for="d in filteredDocs" :key="d.doc_id" class="kb-doc">
          <div class="kb-doc-main">
            <span class="kb-doc-name">{{ d.name }}</span>
            <span class="kb-doc-meta">{{ d.library_name }} · {{ d.chunk_count }} 片段 · {{ d.created_at?.slice(0, 16)?.replace('T', ' ') }}</span>
          </div>
          <button class="link-btn" @click="onDelete(d.doc_id)">删除</button>
        </div>
      </div>

      <div class="kb-card">
        <div class="kb-card-t">🔍 检索测试（阈值 0.6，.env 可调）</div>
        <div class="kb-search">
          <select v-model="searchLib" class="kb-libselect">
            <option value="">全部库</option>
            <option v-for="l in libs" :key="l.lib_id" :value="l.name">{{ l.name }}</option>
          </select>
          <input
            v-model="searchQuery"
            type="text"
            placeholder="例如：某手机的主打卖点 / 品牌主色"
            @keyup.enter="onSearch"
          />
          <button class="send" :disabled="searching || !searchQuery.trim()" @click="onSearch">
            {{ searching ? '检索中…' : '检索' }}
          </button>
        </div>
        <p v-if="searchErr" class="err">{{ searchErr }}</p>
        <div v-if="searchResult" class="kb-hits">
          <p class="kb-hit-state" :class="searchResult.matched ? 'ok' : 'warn'">
            {{ searchResult.matched ? `✅ 命中「${searchResult.library}」（可注入）` : `⚠️「${searchResult.library}」未达阈值（不注入）` }}
          </p>
          <div v-for="(h, i) in searchResult.hits" :key="i" class="kb-hit">
            <div class="kb-hit-score">相关度 {{ h.score }} · {{ h.library }}</div>
            <div class="kb-hit-content">{{ h.content }}</div>
            <div class="kb-hit-doc">{{ h.doc_name }}</div>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
