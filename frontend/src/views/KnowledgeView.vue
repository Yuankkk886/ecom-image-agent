<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  createKbLibrary, deleteKbLibrary, getKbTemplate, kbDelete, kbSearch, kbUpload,
  listKbDocuments, listKbLibraries, updateKbTemplate,
  type AuthUser, type KbDoc, type KbLib, type KbSearchResult,
} from '../api/client'

const props = defineProps<{ user: AuthUser }>()
const isAdmin = computed(() => props.user.role === 'admin')

const libs = ref<KbLib[]>([])
const docs = ref<KbDoc[]>([])
const currentLib = ref('')
const newLibName = ref('')
const creatingLib = ref(false)
const newLibErr = ref('')
const uploading = ref(false)
const searching = ref(false)
const uploadMsg = ref('')
const uploadErr = ref('')
const searchQuery = ref('')
const searchLib = ref('')
const searchResult = ref<KbSearchResult | null>(null)
const searchErr = ref('')
const uploadInput = ref<HTMLInputElement | null>(null)

const templateOpen = ref(false)
const templateLoading = ref(false)
const templateSaving = ref(false)
const templateErr = ref('')
const templateFilename = ref('')
const templateContent = ref('')

const filteredDocs = computed(() =>
  currentLib.value ? docs.value.filter((d) => d.library_id === currentLib.value) : docs.value,
)
const currentLibName = computed(() => {
  if (currentLib.value) return libs.value.find((l) => l.lib_id === currentLib.value)?.name || ''
  return '全部'
})
const currentTemplate = computed(() => {
  const lib = libs.value.find((item) => item.lib_id === currentLib.value)
  if (!lib || !lib.has_template || !lib.template_filename) return undefined
  return {
    url: `/api/kb/libraries/${lib.lib_id}/template/download`,
    filename: lib.template_filename,
  }
})

function selectLibrary(lib: KbLib) {
  currentLib.value = lib.lib_id
}

function onPickUpload() {
  if (!isAdmin.value || uploading.value || !currentLib.value) return
  uploadInput.value?.click()
}

async function refresh() {
  libs.value = await listKbLibraries()
  docs.value = await listKbDocuments()
  if (currentLib.value && !libs.value.some((l) => l.lib_id === currentLib.value)) currentLib.value = ''
}

async function onCreateLib() {
  if (!isAdmin.value) return
  const name = newLibName.value.trim()
  if (!name) return
  creatingLib.value = true
  newLibErr.value = ''
  try {
    const created = await createKbLibrary(name)
    newLibName.value = ''
    await refresh()
    currentLib.value = created.lib_id
  } catch (e) {
    const err = e as { response?: { data?: { detail?: string } }; message?: string }
    newLibErr.value = err.response?.data?.detail || err.message || '新建失败'
  } finally {
    creatingLib.value = false
  }
}

async function onDeleteLib(libId: string) {
  if (!isAdmin.value) return
  const lib = libs.value.find((l) => l.lib_id === libId)
  if (!confirm(`确认删除知识库「${lib?.name}」及其下所有文档与向量？`)) return
  await deleteKbLibrary(libId)
  await refresh()
}

async function onUpload(e: Event) {
  if (!isAdmin.value) return
  const el = e.target as HTMLInputElement
  const file = el.files?.[0]
  if (!file) return
  const target = currentLib.value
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
  if (!isAdmin.value) return
  if (!confirm('确认删除该文档及其向量？')) return
  await kbDelete(docId)
  await refresh()
}

async function openTemplateEditor() {
  if (!isAdmin.value || !currentLib.value) return
  templateOpen.value = true
  templateLoading.value = true
  templateErr.value = ''
  try {
    const tpl = await getKbTemplate(currentLib.value)
    templateFilename.value = tpl.filename
    templateContent.value = tpl.content
  } catch (e) {
    const err = e as { response?: { data?: { detail?: string } }; message?: string }
    templateErr.value = err.response?.data?.detail || err.message || '模板加载失败'
  } finally {
    templateLoading.value = false
  }
}

function closeTemplateEditor() {
  if (templateSaving.value) return
  templateOpen.value = false
}

async function saveTemplate() {
  if (!isAdmin.value || !currentLib.value || templateSaving.value) return
  if (!templateFilename.value.trim() || !templateContent.value.trim()) {
    templateErr.value = '模板文件名和内容不能为空'
    return
  }
  templateSaving.value = true
  templateErr.value = ''
  try {
    await updateKbTemplate(currentLib.value, {
      filename: templateFilename.value.trim(),
      content: templateContent.value,
    })
    await refresh()
    templateOpen.value = false
  } catch (e) {
    const err = e as { response?: { data?: { detail?: string } }; message?: string }
    templateErr.value = err.response?.data?.detail || err.message || '模板保存失败'
  } finally {
    templateSaving.value = false
  }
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
      未命中时不注入，会请用户提供商品样例图 + 描述。当前账号：{{ user.display_name }}（{{ isAdmin ? '管理员' : '员工' }}）。
    </p>

    <div class="kb-libs">
      <button class="kb-lib" :class="{ active: currentLib === '' }" @click="currentLib = ''">全部</button>
      <button
        v-for="l in libs"
        :key="l.lib_id"
        class="kb-lib"
        :class="{ active: currentLib === l.lib_id }"
        @click="selectLibrary(l)"
      >
        {{ l.name }}<span class="cnt">{{ l.doc_count }}</span>
        <span v-if="isAdmin" class="del" title="删除该库" @click.stop="onDeleteLib(l.lib_id)">🗑</span>
      </button>
      <template v-if="isAdmin">
        <div class="kb-newlib">
          <input v-model="newLibName" placeholder="新建库名称" @input="newLibErr = ''" @keyup.enter="onCreateLib" />
          <button class="link-btn" :disabled="creatingLib || !newLibName.trim()" @click="onCreateLib">＋ 新建库</button>
        </div>
        <span v-if="newLibErr" class="kb-newlib-err">{{ newLibErr }}</span>
      </template>
    </div>

    <div v-if="currentLib" class="kb-upload">
      <template v-if="isAdmin">
        <input
          ref="uploadInput"
          class="kb-file-input"
          type="file"
          accept=".txt,.md,.markdown,.csv"
          :disabled="uploading"
          @change="onUpload"
        />
        <button type="button" class="kb-file" :disabled="uploading" @click="onPickUpload">
          {{ uploading ? '入库中…（切分+向量化）' : `📄 上传资料到「${currentLibName}」` }}
        </button>
      </template>
      <a
        v-if="currentTemplate"
        class="kb-template-download"
        :href="currentTemplate.url"
        :download="currentTemplate.filename"
      >下载模板：{{ currentTemplate.filename }}</a>
      <button v-if="isAdmin && currentTemplate" type="button" class="kb-edit-template" @click="openTemplateEditor">编辑模板</button>
      <template v-if="isAdmin">
        <span v-if="uploadMsg" class="ok">{{ uploadMsg }}</span>
        <span v-if="uploadErr" class="err">{{ uploadErr }}</span>
      </template>
    </div>

    <div class="kb-cols">
      <div class="kb-card">
        <div class="kb-card-t">📚 文档列表（{{ currentLibName }} · {{ filteredDocs.length }}）</div>
        <div v-if="!filteredDocs.length" class="kb-empty">
          {{ isAdmin ? '该库还没有文档，先上传资料' : '该库还没有文档' }}
        </div>
        <div v-for="d in filteredDocs" :key="d.doc_id" class="kb-doc">
          <div class="kb-doc-main">
            <span class="kb-doc-name">{{ d.name }}</span>
            <span class="kb-doc-meta">{{ d.library_name }} · {{ d.chunk_count }} 片段 · {{ d.created_at?.slice(0, 16)?.replace('T', ' ') }}</span>
          </div>
          <button v-if="isAdmin" class="link-btn" @click="onDelete(d.doc_id)">删除</button>
        </div>
      </div>

      <div class="kb-card">
        <div class="kb-card-t">🔍 检索测试（阈值 {{ searchResult?.threshold ?? 0.6 }}，.env 可调）</div>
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
            <template v-if="!searchResult.hits.length">⚠️ 未检索到结果（不注入）</template>
            <template v-else-if="searchResult.matched">
              ✅ 命中 {{ searchResult.injectable_count }} 条达到阈值（可注入）
              <span v-if="searchResult.hits.length > searchResult.injectable_count" class="kb-hit-extra">
                ，其余 {{ searchResult.hits.length - searchResult.injectable_count }} 条低于阈值（仅展示，不注入）
              </span>
            </template>
            <template v-else>⚠️ 全部结果低于阈值 {{ searchResult.threshold }}（不注入）</template>
          </p>
          <div
            v-for="(h, i) in searchResult.hits"
            :key="i"
            class="kb-hit"
            :class="{ 'below-threshold': !h.injectable }"
          >
            <div class="kb-hit-score">
              <span>相关度 {{ h.score }} · {{ h.library }}</span>
              <span class="kb-inject-tag" :class="h.injectable ? 'ok' : 'low'">
                {{ h.injectable ? '可注入' : '低于阈值 · 不注入' }}
              </span>
            </div>
            <div class="kb-hit-content">{{ h.content }}</div>
            <div class="kb-hit-doc">{{ h.doc_name }}</div>
          </div>
        </div>
      </div>
    </div>

    <Teleport to="body">
      <div v-if="templateOpen" class="template-overlay" @click.self="closeTemplateEditor">
        <section class="template-modal" role="dialog" aria-modal="true" aria-labelledby="template-title">
          <header class="template-head">
            <div>
              <h2 id="template-title">编辑知识库模板</h2>
              <p>{{ currentLibName }} · 管理员维护</p>
            </div>
            <button type="button" class="settings-close" aria-label="关闭" @click="closeTemplateEditor">×</button>
          </header>
          <div class="template-body">
            <label class="template-field">
              <span>模板文件名</span>
              <input v-model="templateFilename" :disabled="templateLoading || templateSaving" placeholder="例如：商品库上传模板.csv" />
            </label>
            <label class="template-field template-content-field">
              <span>模板内容（CSV / Markdown / TXT）</span>
              <textarea v-model="templateContent" :disabled="templateLoading || templateSaving" spellcheck="false"></textarea>
            </label>
            <p v-if="templateErr" class="template-error">{{ templateErr }}</p>
          </div>
          <footer class="template-foot">
            <button type="button" class="template-cancel" :disabled="templateSaving" @click="closeTemplateEditor">取消</button>
            <button type="button" class="template-save" :disabled="templateLoading || templateSaving" @click="saveTemplate">
              {{ templateSaving ? '保存中…' : '保存模板' }}
            </button>
          </footer>
        </section>
      </div>
    </Teleport>
  </div>
</template>
