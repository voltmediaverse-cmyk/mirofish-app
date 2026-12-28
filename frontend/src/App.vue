<template>
  <div v-if="authState.loading" class="auth-loading">MIROFISH</div>
  <AuthGate v-else-if="!authState.authenticated" :server-error="authState.error" />
  <template v-else>
    <router-view />
    <SessionBadge v-if="!authState.authDisabled" />
  </template>
</template>

<script setup>
// 使用 Vue Router 来管理页面；la app queda bloqueada hasta tener sesión válida
import { onBeforeUnmount, onMounted } from 'vue'
import AuthGate from './components/AuthGate.vue'
import SessionBadge from './components/SessionBadge.vue'
import { authState, refreshSession, onAuthRequired } from './store/auth'

const handleAuthRequired = () => onAuthRequired()

onMounted(() => {
  window.addEventListener('mirofish:auth-required', handleAuthRequired)
  refreshSession()
})

onBeforeUnmount(() => {
  window.removeEventListener('mirofish:auth-required', handleAuthRequired)
})
</script>

<style>
/* 全局样式重置 */
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

#app {
  font-family: 'JetBrains Mono', 'Space Grotesk', 'Noto Sans SC', monospace;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
  color: #000000;
  background-color: #ffffff;
}

.auth-loading {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #000;
  color: #555;
  letter-spacing: 6px;
  font-weight: 800;
}

/* 滚动条样式 */
::-webkit-scrollbar {
  width: 8px;
  height: 8px;
}

::-webkit-scrollbar-track {
  background: #f1f1f1;
}

::-webkit-scrollbar-thumb {
  background: #000000;
}

::-webkit-scrollbar-thumb:hover {
  background: #333333;
}

/* 全局按钮样式 */
button {
  font-family: inherit;
}
</style>
