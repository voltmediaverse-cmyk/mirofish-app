<template>
  <div v-if="authState.loading" class="auth-loading">ENSAYIA</div>
  <AuthGate v-else-if="!authState.authenticated" :server-error="authState.error" />
  <template v-else>
    <div class="authenticated-shell">
      <SessionBadge v-if="!authState.authDisabled" />
      <router-view />
    </div>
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
  font-family: 'Space Grotesk', 'Inter', sans-serif;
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

html,
body {
  max-width: 100%;
  overflow-x: hidden;
}

img,
svg,
canvas {
  max-width: 100%;
}

/* Mobile-first: textos legibles, inputs sin zoom en iOS/Android, toques cómodos */
@media (max-width: 768px) {
  body {
    -webkit-text-size-adjust: 100%;
  }
  #app {
    overflow-x: hidden;
  }
  input,
  textarea,
  select {
    font-size: 16px !important;
  }
  input:not([type='checkbox']):not([type='radio']):not([type='file']),
  select {
    min-height: 44px;
  }
}

#app .authenticated-shell > .main-view {
  height: calc(100vh - var(--session-bar-height, 0px));
  height: calc(100dvh - var(--session-bar-height, 0px));
}
#app .authenticated-shell > .home-container {
  min-height: calc(100vh - var(--session-bar-height, 0px));
}

.technical-details {
  margin: 0 0 12px;
  color: #4b5563;
  font-size: 12px;
}
.technical-details summary,
details.system-logs > summary {
  cursor: pointer;
  font-size: 13px;
  padding: 4px 0;
}
.technical-details summary {
  color: #4b5563;
}
details.system-logs {
  padding-top: 8px;
  padding-bottom: 8px;
}
details.system-logs > summary {
  color: #eee;
}
</style>
