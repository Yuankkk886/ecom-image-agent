<script setup lang="ts">
import { onBeforeUnmount, onMounted } from 'vue'
import type { AuthUser } from '../api/client'

const props = defineProps<{
  open: boolean
  accent: string
  user: AuthUser | null
}>()

const emit = defineEmits<{
  close: []
  'change-theme': [color: string]
  logout: []
}>()

const PRESETS = ['#7c5cff', '#1a56a8', '#0ea47a', '#f59e0b']

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && props.open) emit('close')
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="settings-overlay" @click.self="emit('close')">
      <section class="settings-modal" role="dialog" aria-modal="true" aria-labelledby="settings-title">
        <header class="settings-head">
          <div>
            <h2 id="settings-title">设置</h2>
            <p>调整应用外观与界面偏好</p>
          </div>
          <button type="button" class="settings-close" aria-label="关闭设置" @click="emit('close')">×</button>
        </header>

        <div class="settings-body">
          <div class="settings-section-title">账户</div>
          <div class="settings-card settings-account">
            <div class="settings-copy">
              <div class="settings-label">{{ user?.display_name || '' }}</div>
              <div class="settings-desc">
                账号：{{ user?.username || '' }} · {{ user?.role === 'admin' ? '管理员' : '员工' }}
              </div>
            </div>
            <button type="button" class="settings-logout" @click="emit('logout')">退出登录</button>
          </div>

          <div class="settings-section-title settings-section-gap">外观</div>
          <div class="settings-card">
            <div class="settings-copy">
              <div class="settings-label">主题色</div>
              <div class="settings-desc">应用于按钮、标签、选中状态和重点提示</div>
            </div>
            <div class="swatches">
              <button
                v-for="c in PRESETS"
                :key="c"
                type="button"
                class="sw"
                :class="{ active: accent === c }"
                :style="{ background: c }"
                :title="`主题色 ${c}`"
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
        </div>
      </section>
    </div>
  </Teleport>
</template>
