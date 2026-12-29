<template>
  <div class="language-switcher" ref="switcherRef" @keydown.esc="closeDropdown">
    <button
      type="button"
      class="switcher-trigger"
      :aria-expanded="open"
      @click="toggleDropdown"
    >
      {{ currentLabel }}
      <span class="caret">{{ open ? '▲' : '▼' }}</span>
    </button>
    <ul v-if="open" class="switcher-dropdown">
      <li v-for="loc in availableLocales" :key="loc.key">
        <button
          type="button"
          class="switcher-option"
          :class="{ active: loc.key === locale }"
          :aria-current="loc.key === locale ? 'true' : undefined"
          @click="switchLocale(loc.key)"
        >
          {{ loc.label }}
        </button>
      </li>
    </ul>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { useI18n } from 'vue-i18n'
import { availableLocales } from '@/i18n/index.js'

const { locale } = useI18n()
const open = ref(false)
const switcherRef = ref(null)

const currentLabel = computed(() => {
  const found = availableLocales.find(l => l.key === locale.value)
  return found ? found.label : locale.value
})

const toggleDropdown = () => {
  open.value = !open.value
}

const closeDropdown = () => {
  open.value = false
  switcherRef.value?.querySelector('.switcher-trigger')?.focus()
}

const switchLocale = (key) => {
  locale.value = key
  localStorage.setItem('locale', key)
  localStorage.setItem('localeChosen', '1')
  document.documentElement.lang = key
  open.value = false
}

const onClickOutside = (e) => {
  if (switcherRef.value && !switcherRef.value.contains(e.target)) {
    open.value = false
  }
}

onMounted(() => {
  document.addEventListener('click', onClickOutside)
  document.documentElement.lang = locale.value
})

onUnmounted(() => {
  document.removeEventListener('click', onClickOutside)
})
</script>

<style scoped>
.language-switcher {
  position: relative;
  display: inline-block;
  font-family: 'JetBrains Mono', monospace;
}

/* Solid background keeps the control readable on both dark and light headers. */
.switcher-trigger {
  background: #ffffff;
  color: #111827;
  border: 1px solid #64748b;
  border-radius: 4px;
  padding: 6px 12px;
  min-height: 40px;
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  display: flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
  opacity: 1;
}

.switcher-trigger:hover {
  background: #f1f5f9;
  border-color: #334155;
  color: #111827;
}

.switcher-trigger:focus-visible,
.switcher-option:focus-visible {
  outline: 3px solid #0e7490;
  outline-offset: 2px;
  box-shadow: 0 0 0 1px #ffffff;
}

.caret {
  color: #111827;
  font-size: 0.65rem;
}

.switcher-dropdown {
  position: absolute;
  top: 100%;
  right: 0;
  margin-top: 4px;
  background: #ffffff;
  border: 1px solid #64748b;
  border-radius: 4px;
  list-style: none;
  padding: 4px 0;
  min-width: 100%;
  z-index: 1000;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.2);
}

.switcher-option {
  display: block;
  width: 100%;
  min-height: 40px;
  padding: 8px 12px;
  border: 0;
  background: #ffffff;
  text-align: left;
  font-size: 0.875rem;
  color: #111827;
  cursor: pointer;
  white-space: nowrap;
}

.switcher-option:hover {
  background: #f1f5f9;
}

.switcher-option.active {
  color: #a52a00;
  font-weight: 700;
}

@media (max-width: 768px) {
  .switcher-trigger,
  .switcher-option {
    min-height: 44px;
    font-size: 1rem;
  }
  .switcher-option:focus-visible {
    outline-offset: -3px;
  }
}
</style>
