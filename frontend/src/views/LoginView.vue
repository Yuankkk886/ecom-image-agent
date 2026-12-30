<script setup lang="ts">
import { ref } from 'vue'
import { login, type AuthUser } from '../api/client'

const emit = defineEmits<{ 'logged-in': [user: AuthUser] }>()
const username = ref('')
const password = ref('')
const loading = ref(false)
const error = ref('')

async function submit() {
  if (!username.value.trim() || !password.value || loading.value) return
  loading.value = true
  error.value = ''
  try {
    const user = await login(username.value.trim(), password.value)
    password.value = ''
    emit('logged-in', user)
  } catch (e) {
    const err = e as { response?: { data?: { detail?: string } }; message?: string }
    error.value = err.response?.data?.detail || err.message || '登录失败'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="login-card">
      <div class="login-brand">
        <div class="logo">🛍</div>
        <div>
          <div class="login-title">电商生图 Agent</div>
          <div class="login-sub">登录后使用商品知识库与生图工具</div>
        </div>
      </div>

      <form class="login-form" @submit.prevent="submit">
        <label>
          <span>用户名</span>
          <input v-model="username" autocomplete="username" placeholder="请输入账户名" :disabled="loading" />
        </label>
        <label>
          <span>密码</span>
          <input
            v-model="password"
            type="password"
            autocomplete="current-password"
            placeholder="请输入密码"
            :disabled="loading"
          />
        </label>
        <p v-if="error" class="login-error">{{ error }}</p>
        <button class="login-submit" type="submit" :disabled="loading || !username.trim() || !password">
          {{ loading ? '登录中…' : '登录' }}
        </button>
      </form>
      <p class="login-note">管理员可新建知识库、上传资料和编辑模板；员工可查看、检索和下载模板。</p>
    </div>
  </div>
</template>
