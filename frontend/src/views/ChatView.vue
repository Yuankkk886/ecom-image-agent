<script setup lang="ts">
import { computed, ref } from 'vue'
import type { ChatMsg, LLMModel } from '../api/client'
import { asr } from '../api/client'
import { AudioRecorder } from '../utils/audioRecorder'

interface ModelGroup {
  provider: string
  label: string
  models: LLMModel[]
}

const props = defineProps<{
  messages: ChatMsg[]
  loading: boolean
  models: LLMModel[]
  selectedModel: string
}>()
const emit = defineEmits<{
  send: [text: string, file: File | undefined]
  regenerate: []
  'change-model': [modelId: string]
}>()

const input = ref('')
const file = ref<File | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)

const modelGroups = computed<ModelGroup[]>(() => {
  const groups: ModelGroup[] = []
  for (const model of props.models) {
    let group = groups.find((item) => item.provider === model.provider)
    if (!group) {
      group = { provider: model.provider, label: model.provider_label, models: [] }
      groups.push(group)
    }
    group.models.push(model)
  }
  return groups
})
const selectedModelInfo = computed(() => props.models.find((item) => item.id === props.selectedModel))
const modelSelectTitle = computed(() => {
  const info = selectedModelInfo.value
  if (!info) return '选择对话模型'
  if (info.configured) return `${info.provider_label} · ${info.model}`
  return `未配置：请在 backend/.env 设置 ${info.missing_config.join('、')}`
})
const canSend = computed(() => !!input.value.trim() && !props.loading && !recognizing.value)

function onModelChange(e: Event) {
  emit('change-model', (e.target as HTMLSelectElement).value)
}

// ---- 语音输入（多模态）----
const recording = ref(false)
const recognizing = ref(false)
const recSeconds = ref(0)
const recMsg = ref('')
let recorder: AudioRecorder | null = null

async function toggleMic() {
  if (recording.value) {
    await stopAndTranscribe()
  } else {
    await startRecording()
  }
}

async function startRecording() {
  if (props.loading || recognizing.value) return
  recMsg.value = ''
  recSeconds.value = 0
  try {
    recorder = new AudioRecorder()
    recorder.onTick = (s) => { recSeconds.value = Math.floor(s) }
    recorder.onAutoStop = () => { void stopAndTranscribe() }
    await recorder.start(60)
    recording.value = true
  } catch (e) {
    recorder = null
    recMsg.value = '无法访问麦克风：' + (e as Error).message + '（请检查浏览器麦克风权限）'
  }
}

async function stopAndTranscribe() {
  const r = recorder
  if (!r) return
  recorder = null
  recording.value = false
  recognizing.value = true
  recMsg.value = ''
  try {
    const blob = await r.stop()
    if (!blob.size) {
      recMsg.value = '没有录到声音，请重试'
      return
    }
    const res = await asr(blob, 'opus')
    if (res.text) {
      input.value = res.text
      recMsg.value = `已识别 ${res.duration}s 语音，可编辑后发送`
    } else {
      recMsg.value = '未识别到有效语音，请重试'
    }
  } catch (e) {
    const err = e as { response?: { data?: { detail?: string } }; message?: string }
    const msg = err.response?.data?.detail || err.message || String(e)
    recMsg.value = (msg.includes('没有采集到声音') || msg.includes('未识别到有效语音')) ? msg : '语音识别失败：' + msg
  } finally {
    recognizing.value = false
  }
}

function cancelRecording() {
  recorder?.cancel()
  recorder = null
  recording.value = false
  recSeconds.value = 0
  recMsg.value = ''
}

function removeFile() {
  file.value = null
  if (fileInput.value) fileInput.value.value = ''
}

function send() {
  const text = input.value.trim()
  if (!canSend.value) return
  emit('send', text, file.value ?? undefined)
  input.value = ''
  removeFile()
}

function failedReasons(m: ChatMsg) {
  return (m.reviews || []).filter((r) => !r.pass).map((r) => r.reason).join('；') || '未知原因'
}

function onPickFile(e: Event) {
  const el = e.target as HTMLInputElement
  file.value = el.files?.[0] || null
}
</script>

<template>
  <div class="chat">
    <div class="thread">
      <p v-if="!messages.length" class="hint">
        上传商品图后直接说需求，例如：<br />
        "给这两台手机换成咖啡馆背景"、"生成一张白底主图"<br />
        也可以点击右侧麦克风口述需求，识别结果会回填到输入框。<br />
        左侧可切换历史会话，左下角设置可调整主题色。
      </p>

      <div v-for="(m, i) in messages" :key="i" :class="['msg', m.role]">
        <div v-if="m.role === 'agent'" class="bot-avatar">🤖</div>
        <div class="body">
          <div v-if="m.role === 'user'" class="user-card">{{ m.text }}</div>
          <template v-else>
            <div class="agent-text">{{ m.text }}</div>

            <div v-if="m.images.length" class="chat-thumbs">
              <a
                class="thumb"
                :href="m.images[m.images.length - 1]"
                target="_blank"
                rel="noopener"
                title="查看最新生成图"
              >
                <img :src="m.images[m.images.length - 1]" alt="最新生成图" loading="lazy" />
              </a>
            </div>

            <div v-if="i === messages.length - 1 && m.memorized && m.memorized.length" class="mem-tip">
              🧠 已记住你的偏好：{{ m.memorized.map((x) => x.content).join('；') }}（可到「记忆」页管理）
            </div>

            <div v-if="m.reviews && m.reviews.length" class="reviews">
              <span v-if="m.reviews.every((r) => r.pass)" class="rv pass">✅ 质检通过</span>
              <span v-else class="rv fail">⚠️ 质检未通过：{{ failedReasons(m) }}</span>
              <button
                v-if="i === messages.length - 1 && m.reviews.some((r) => !r.pass)"
                class="link-btn"
                @click="emit('regenerate')"
              >🔄 重新生成</button>
            </div>
          </template>
        </div>
      </div>

      <div v-if="loading" class="typing">
        <span class="dots"><span></span><span></span><span></span></span>
        Agent 正在处理…（生图约 10-30 秒）
      </div>
    </div>

    <div class="composer">
      <div class="composer-shell">
        <div class="composer-input-row">
          <input
            v-model="input"
            type="text"
            placeholder="发消息或描述你的生图需求… / 添加商品图"
            :disabled="loading"
            @keyup.enter="send"
          />
        </div>

        <div class="composer-toolbar">
          <div class="composer-tools-left">
            <label class="attach-trigger" :class="{ disabled: loading }" title="添加商品图">
              <span class="plus-glyph">+</span>
              <span>添加商品图</span>
              <input
                ref="fileInput"
                type="file"
                accept="image/*"
                :disabled="loading"
                @change="onPickFile"
              />
            </label>
            <span v-if="file" class="file-chip" :title="file.name">
              <span class="file-chip-icon">🖼</span>
              <span class="file-chip-name">{{ file.name }}</span>
              <button
                type="button"
                class="file-chip-remove"
                :disabled="loading"
                title="移除文件"
                @click="removeFile"
              >×</button>
            </span>
          </div>

          <div class="composer-tools-right">
            <div class="composer-model-wrap" :title="modelSelectTitle">
              <select
                v-if="models.length"
                class="composer-model-select"
                :class="{ unconfigured: selectedModelInfo && !selectedModelInfo.configured }"
                :value="selectedModel"
                :disabled="loading"
                aria-label="选择对话模型"
                @change="onModelChange"
              >
                <optgroup v-for="group in modelGroups" :key="group.provider" :label="group.label">
                  <option v-for="item in group.models" :key="item.id" :value="item.id">
                    {{ item.label }}
                  </option>
                </optgroup>
              </select>
              <span v-if="models.length" class="composer-model-chevron">›</span>
              <span v-else class="composer-model-loading">模型加载中…</span>
            </div>

            <button
              type="button"
              class="composer-icon-btn mic-btn"
              :class="{ active: recording }"
              :disabled="loading || recognizing"
              :title="recording ? '结束录音' : '语音输入（点一下开始，再点结束）'"
              @click="toggleMic"
            >
              <span v-if="recognizing" class="mic-ellipsis">…</span>
              <span v-else-if="recording" class="stop-square"></span>
              <svg v-else viewBox="0 0 24 24" aria-hidden="true">
                <rect x="9" y="3" width="6" height="11" rx="3"></rect>
                <path d="M5 11a7 7 0 0 0 14 0M12 18v3M8 21h8"></path>
              </svg>
            </button>

            <button
              v-if="input.trim()"
              type="button"
              class="composer-send-btn"
              :disabled="!canSend"
              title="发送（Enter）"
              @click="send"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M12 19V5M6 11l6-6 6 6"></path>
              </svg>
            </button>
          </div>
        </div>
      </div>

      <div v-if="recording || recognizing" class="rec-bar">
        <span v-if="recording" class="rec-dot"></span>
        <span v-if="recording">正在录音… {{ recSeconds }}s / 60s</span>
        <span v-else>语音识别中…</span>
        <button v-if="recording" class="link-btn" @click="cancelRecording">取消</button>
      </div>

      <div v-if="recMsg" class="rec-msg">{{ recMsg }}</div>

    </div>
  </div>
</template>
