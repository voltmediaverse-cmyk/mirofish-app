<template>
  <div v-if="authState.loading" class="auth-loading">ENSAYIA</div>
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
  /* Espacio seguro para que el botón de cuenta flotante no tape texto */
  .home-container,
  .report-content-wrapper,
  .main-split-layout,
  .content-area {
    padding-bottom: calc(68px + env(safe-area-inset-bottom));
  }
}
</style>
