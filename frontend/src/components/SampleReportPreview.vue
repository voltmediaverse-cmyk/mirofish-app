<template>
  <div class="sample-entry">
    <p>{{ labels.intro }}</p>
    <div class="sample-entry-actions">
      <button type="button" class="sample-open" aria-haspopup="dialog" @click="open">{{ labels.view }}</button>
      <a :href="pdf" download>{{ d.download }}</a>
    </div>

    <Teleport to="body">
      <dialog ref="dialog" class="sample-dialog" aria-labelledby="app-sample-title" @click="backdrop">
        <div class="sample-dialog-header">
          <div>
            <span class="sample-tag">{{ d.label }}</span>
            <h2 id="app-sample-title">{{ labels.title }}</h2>
          </div>
          <button type="button" class="sample-close" autofocus @click="close">{{ $t('common.close') }}</button>
        </div>
        <div class="sample-dialog-body">
          <h3>{{ d.name }}</h3>
          <p class="sample-disclaimer">{{ d.disclaimer }}</p>
          <p><span v-for="(part, i) in parts(d.context)" :key="i"><strong v-if="part.bold">{{ part.text }}</strong><span v-else>{{ part.text }}</span></span></p>
          <p><span v-for="(part, i) in parts(d.question)" :key="i"><strong v-if="part.bold">{{ part.text }}</strong><span v-else>{{ part.text }}</span></span></p>

          <section v-for="(section, si) in d.sections" :key="section.title" class="sample-section">
            <h3>{{ si + 1 }}. {{ section.title }}</h3>
            <template v-for="(block, bi) in section.blocks" :key="bi">
              <ul v-if="block.type === 'ul'">
                <li v-for="(item, ii) in block.items" :key="ii">
                  <span v-for="(part, pi) in parts(item)" :key="pi"><strong v-if="part.bold">{{ part.text }}</strong><span v-else>{{ part.text }}</span></span>
                </li>
              </ul>
              <p v-else>
                <span v-for="(part, pi) in parts(block.text)" :key="pi"><strong v-if="part.bold">{{ part.text }}</strong><span v-else>{{ part.text }}</span></span>
              </p>
            </template>
          </section>
        </div>
        <div class="sample-dialog-footer">
          <a class="sample-download" :href="pdf" download>{{ d.download }}</a>
        </div>
      </dialog>
    </Teleport>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import sample from '../assets/sampleReport.json'

const { locale } = useI18n()
const dialog = ref(null)
const lang = computed(() => locale.value === 'en' || locale.value === 'zh' ? 'en' : 'es')
const d = computed(() => sample[lang.value])
const pdf = computed(() => lang.value === 'en' ? '/ensayia-sample-report.pdf' : '/ejemplo-informe-ensayia.pdf')
const labels = computed(() => {
  const all = {
    es: {
      intro: 'Vas a recibir un veredicto, las reacciones de tu audiencia, mejoras y alternativas.',
      view: 'Ver un informe de ejemplo'
    },
    en: {
      intro: 'You will receive a verdict, your audience’s reactions, improvements and alternatives.',
      view: 'See a sample report'
    },
    zh: {
      intro: '你将获得结论、受众反应、改进建议和备选方案。示例报告为英文。',
      view: '查看示例报告'
    }
  }
  const base = all[locale.value] || all.es
  return { ...base, title: locale.value === 'zh' ? '示例报告' : locale.value === 'en' ? 'Sample simulation report' : 'Así será tu informe' }
})

const parts = (text) => String(text || '').split(/(\*\*.*?\*\*)/g).filter(Boolean).map(part =>
  part.startsWith('**') && part.endsWith('**')
    ? { text: part.slice(2, -2), bold: true }
    : { text: part, bold: false }
)
const open = () => dialog.value?.showModal()
const close = () => dialog.value?.close()
const backdrop = (event) => {
  if (event.target === dialog.value) close()
}
</script>

<style scoped>
.sample-entry {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 4px 16px;
  margin: 0 0 20px;
  padding: 12px 16px;
  background: #f1f7f7;
  border: 1px solid #d4e3e3;
  color: #263b43;
  font-family: 'Inter', sans-serif;
  font-size: 14px;
  line-height: 1.45;
}
.sample-entry p { flex: 1 1 280px; }
.sample-entry-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 16px; }
.sample-entry-actions a, .sample-open {
  display: inline-flex;
  align-items: center;
  min-height: 40px;
  color: #145e69;
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 3px;
}
.sample-open {
  padding: 0;
  border: 0;
  background: transparent;
  font-size: 14px;
  cursor: pointer;
}
.sample-dialog {
  width: min(760px, calc(100% - 24px));
  max-width: none;
  max-height: calc(100dvh - 24px);
  padding: 0;
  border: 1px solid #cbd5d5;
  background: #fff;
  color: #26313a;
  font-family: 'Inter', sans-serif;
  overflow: hidden;
}
.sample-dialog[open] { display: flex; flex-direction: column; }
.sample-dialog::backdrop { background: rgba(3, 16, 24, 0.7); }
.sample-dialog-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding: 18px 22px;
  border-bottom: 1px solid #d8dfe2;
}
.sample-tag {
  display: inline-block;
  margin-bottom: 6px;
  color: #145e69;
  font-size: 12px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: .04em;
}
.sample-dialog-header h2 { font-family: 'Space Grotesk', 'Inter', sans-serif; font-size: 22px; line-height: 1.2; }
.sample-close {
  flex: none;
  min-height: 40px;
  padding: 6px 12px;
  border: 1px solid #64748b;
  background: #fff;
  color: #111827;
  cursor: pointer;
}
.sample-dialog-body {
  padding: 20px 22px;
  overflow-y: auto;
  min-height: 0;
  font-size: 15px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.sample-dialog-body h3 { color: #145e69; font-size: 17px; line-height: 1.35; margin-bottom: 10px; }
.sample-dialog-body p { margin: 0 0 10px; }
.sample-dialog-body .sample-disclaimer { font-size: 13px; color: #4b5563; background: #f1f5f5; padding: 10px 12px; }
.sample-dialog-body ul { margin: 0 0 12px; padding-left: 22px; }
.sample-dialog-body li { margin-bottom: 6px; }
.sample-section { margin-top: 22px; padding-top: 18px; border-top: 1px solid #d8dfe2; }
.sample-dialog-footer { padding: 12px 22px; border-top: 1px solid #d8dfe2; text-align: right; }
.sample-download {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  padding: 8px 16px;
  background: #145e69;
  color: #fff;
  font-weight: 600;
  text-decoration: none;
  font-size: 14px;
}
button:focus-visible, a:focus-visible { outline: 3px solid #0e7490; outline-offset: 2px; }
@media (max-width: 768px) {
  .sample-entry-actions { display: flex; flex-direction: column; align-items: flex-start; gap: 0; }
  .sample-entry { margin-bottom: 16px; padding: 10px 12px; }
  .sample-entry-actions { gap: 0 20px; }
  .sample-entry-actions a, .sample-open, .sample-close { min-height: 44px; }
  .sample-dialog-header { padding: 14px; }
  .sample-dialog-header h2 { font-size: 18px; }
  .sample-dialog-body { padding: 16px 14px; }
  .sample-dialog-footer { padding: 10px 14px; }
  .sample-download { width: 100%; }
}
</style>
