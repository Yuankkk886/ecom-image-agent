<script setup lang="ts">
import { ref } from 'vue'
import type { ChatMsg } from '../api/client'
import { asr } from '../api/client'
import { AudioRecorder } from '../utils/audioRecorder'

const props = defineProps<{ messages: ChatMsg[]; loading: boolean }>()
const emit = defineEmits<{ send: [text: string, file: File | undefined]; regenerate: [] }>()

const input = ref('')
const file = ref<File | null>(null)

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

function send() {
  const text = input.value.trim()
  if (!text || props.loading) return
  emit('send', text, file.value ?? undefined)
  input.value = ''
  file.value = null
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
        也可以点 🎤 直接口述需求，识别结果会回填到输入框。<br />
        左侧可切换历史会话，底部色板可自定义主题色。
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
        Agent 正在生成图片…（约 10-30 秒）
      </div>
    </div>

    <div class="composer">
      <div class="composer-box">
        <button
          class="mic"
          :class="{ active: recording }"
          :disabled="loading || recognizing"
          :title="recording ? '结束录音' : '语音输入（点一下开始，再点结束）'"
          @click="toggleMic"
        >{{ recognizing ? '…' : recording ? '⏹' : '🎤' }}</button>
        <label class="add">
          📷
          <input type="file" accept="image/*" @change="onPickFile" />
        </label>
        <input
          v-model="input"
          type="text"
          placeholder="输入你想生成的图片需求…（Enter 发送）"
          :disabled="loading"
          @keyup.enter="send"
        />
        <button class="send" :disabled="loading || !input.trim()" @click="send">发送</button>
      </div>

      <div v-if="recording || recognizing" class="rec-bar">
        <span v-if="recording" class="rec-dot"></span>
        <span v-if="recording">正在录音… {{ recSeconds }}s / 60s</span>
        <span v-else>语音识别中…</span>
        <button v-if="recording" class="link-btn" @click="cancelRecording">取消</button>
      </div>

      <div v-if="recMsg" class="rec-msg">{{ recMsg }}</div>

      <div class="composer-hint">
        💬 对话模式 · 📷 上传商品图（换背景自动保留商品）· 🎤 语音输入 · 会话已持久化，刷新不丢
        <span v-if="file" style="color: var(--accent)">｜已选择：{{ file.name }}</span>
      </div>
    </div>
  </div>
</template>
