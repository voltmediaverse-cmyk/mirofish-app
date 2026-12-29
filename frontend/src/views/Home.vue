<template>
  <div class="home-container">
    <!-- 顶部导航栏 -->
    <nav class="navbar">
      <div class="nav-brand">ENSAYIA</div>
      <div class="nav-links">
        <LanguageSwitcher />
      </div>
    </nav>

    <div class="main-content">
      <!-- Intro breve -->
      <section class="intro-section">
        <h1 class="main-title intro-title">
          {{ $t('home.heroTitle1') }}
          <span class="gradient-text">{{ $t('home.heroTitle2') }}</span>
        </h1>
        <p class="intro-desc">{{ $t('home.introDesc') }}</p>
      </section>

      <SampleReportPreview />

      <!-- Bloque de trabajo: subir documento + pregunta + iniciar -->
      <section class="work-section">
        <div class="console-box">
          <!-- Modo de prueba guiado -->
          <div class="console-section mode-section">
            <div class="console-header">
              <span class="console-label" id="test-mode-label">{{ $t('home.testModeLabel') }}</span>
            </div>
            <p class="mode-hint">{{ $t('home.testModeHint') }}</p>
            <div class="mode-grid" role="tablist" aria-labelledby="test-mode-label">
              <button
                v-for="mode in testModes"
                :key="mode.key"
                type="button"
                role="tab"
                class="mode-card"
                :class="{ active: testMode === mode.key, recommended: mode.key === 'compare' }"
                :aria-selected="testMode === mode.key"
                :disabled="loading"
                @click="selectTestMode(mode.key)"
              >
                <span class="mode-card-title">{{ $t('home.modes.' + mode.key + '.title') }}</span>
                <span v-if="mode.key === 'compare'" class="mode-badge">{{ $t('home.modeRecommended') }}</span>
                <span class="mode-card-desc">{{ $t('home.modes.' + mode.key + '.desc') }}</span>
              </button>
            </div>
          </div>

          <!-- Comparar A vs. B -->
          <div v-if="testMode === 'compare'" class="console-section">
            <div class="console-header">
              <span class="console-label">{{ $t('home.compareLabel') }}</span>
            </div>
            <div class="compare-grid">
              <label class="compare-field">
                <span class="compare-field-label">{{ $t('home.optionALabel') }}</span>
                <textarea
                  v-model="optionA"
                  class="compare-text"
                  rows="4"
                  :placeholder="$t('home.optionAPlaceholder')"
                  :disabled="loading"
                  @input="syncCompareQuestion"
                ></textarea>
              </label>
              <label class="compare-field">
                <span class="compare-field-label">{{ $t('home.optionBLabel') }}</span>
                <textarea
                  v-model="optionB"
                  class="compare-text"
                  rows="4"
                  :placeholder="$t('home.optionBPlaceholder')"
                  :disabled="loading"
                  @input="syncCompareQuestion"
                ></textarea>
              </label>
            </div>
            <label class="compare-field compare-context">
              <span class="compare-field-label">{{ $t('home.compareContextLabel') }}</span>
              <input
                v-model="compareContext"
                type="text"
                class="paste-title"
                :placeholder="$t('home.compareContextPlaceholder')"
                :disabled="loading"
                maxlength="300"
              />
            </label>
          </div>

          <!-- 上传区域 -->
          <template v-if="testMode !== 'compare'">
          <div class="console-section">
            <div class="console-header">
              <span class="console-label">{{ $t('home.realitySeed') }}</span>
              <span class="console-meta">{{ $t('home.supportedFormats') }}</span>
            </div>

            <!-- Pestañas: subir archivo / pegar texto -->
            <div class="source-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                class="source-tab"
                :class="{ active: sourceMode === 'file' }"
                :aria-selected="sourceMode === 'file'"
                :disabled="loading"
                @click="sourceMode = 'file'"
              >{{ $t('home.tabUploadFile') }}</button>
              <button
                type="button"
                role="tab"
                class="source-tab"
                :class="{ active: sourceMode === 'paste' }"
                :aria-selected="sourceMode === 'paste'"
                :disabled="loading"
                @click="sourceMode = 'paste'"
              >{{ $t('home.tabPasteText') }}</button>
            </div>

            <div
              v-if="sourceMode === 'file'"
              class="upload-zone"
              :class="{ 'drag-over': isDragOver, 'has-files': files.length > 0 }"
              @dragover.prevent="handleDragOver"
              @dragleave.prevent="handleDragLeave"
              @drop.prevent="handleDrop"
              @click="triggerFileInput"
            >
              <input
                ref="fileInput"
                type="file"
                multiple
                accept=".pdf,.md,.txt,.docx,.xlsx,.pptx"
                @change="handleFileSelect"
                style="display: none"
                :disabled="loading"
              />

              <div v-if="files.length === 0 && !converting" class="upload-placeholder">
                <div class="upload-icon">↑</div>
                <div class="upload-title">{{ $t('home.dragToUpload') }}</div>
                <div class="upload-hint">{{ $t('home.orBrowse') }}</div>
              </div>

              <div v-else class="file-list">
                <div v-for="(file, index) in files" :key="index" class="file-item">
                  <span class="file-icon">📄</span>
                  <span class="file-details">
                    <span class="file-name">{{ file.name }}</span>
                    <span
                      v-if="fileNotes[index]"
                      class="file-note"
                      :class="{ muted: fileNotes[index].muted }"
                    >{{ fileNotes[index].text }}</span>
                  </span>
                  <button @click.stop="removeFile(index)" class="remove-btn" :aria-label="$t('common.cancel')">×</button>
                </div>
                <div v-if="converting" class="file-item converting-item">
                  <span class="file-icon">⏳</span>
                  <span class="file-name">{{ $t('home.convertingPdf') }}</span>
                </div>
                <div class="add-more-hint">{{ $t('home.addMoreFiles') }}</div>
              </div>
            </div>

            <div v-else class="paste-zone">
              <input
                v-model="pasteTitle"
                type="text"
                class="paste-title"
                :placeholder="$t('home.pasteTitlePlaceholder')"
                :disabled="loading"
                maxlength="120"
              />
              <textarea
                v-model="pasteText"
                class="paste-text"
                :placeholder="$t('home.pasteTextPlaceholder')"
                rows="7"
                :disabled="loading"
              ></textarea>
              <div class="paste-meta">{{ $t('home.pasteCharCount', { count: pasteText.trim().length }) }}</div>
            </div>
          </div>

          </template>

          <!-- 输入区域 -->
          <div class="console-section">
            <div class="console-header">
              <span class="console-label">{{ $t('home.simulationPrompt') }}</span>
            </div>
            <div class="examples-row">
              <span class="examples-label">{{ $t('home.quickExamples') }}</span>
              <div class="example-chips">
                <button
                  v-for="ex in examples"
                  :key="ex.key"
                  type="button"
                  class="example-chip"
                  :disabled="loading"
                  @click="useExample(ex.key)"
                >
                  {{ $t('home.examples.' + ex.key + '.label') }}
                </button>
              </div>
            </div>
            <div class="input-wrapper">
              <textarea
                v-model="formData.simulationRequirement"
                class="code-input"
                :placeholder="$t('home.promptPlaceholder')"
                rows="5"
                :disabled="loading"
              ></textarea>
            </div>
          </div>

          <!-- Modo rápido -->
          <div class="console-section options-section">
            <label class="fast-mode-toggle" :class="{ disabled: loading }">
              <input type="checkbox" v-model="fastMode" :disabled="loading" />
              <span class="fast-mode-text">
                <span class="fast-mode-label">{{ $t('home.fastModeLabel') }}</span>
                <span class="fast-mode-hint">{{ $t('home.fastModeHint') }}</span>
              </span>
            </label>
            <p v-if="deepModeLocked" class="plan-note">
              El modo profundo está disponible solo en Pro. Tu plan usa el modo rápido, de hasta 24 rondas.
              <a href="https://ensayia.com/#precios">Ver planes</a>
            </p>
            <p v-if="reuseLocked" class="plan-note">
              Reutilizar audiencias requiere Starter o Pro.
              <a href="https://ensayia.com/#precios">Ver planes</a>
            </p>
          </div>

          <!-- 启动按钮 -->
          <div class="console-section btn-section">
            <button
              class="start-engine-btn"
              @click="startSimulation"
              :disabled="!canSubmit || loading"
            >
              <span v-if="!loading">{{ $t('home.startEngine') }}</span>
              <span v-else>{{ $t('home.initializing') }}</span>
              <span class="btn-arrow">→</span>
            </button>
            <p v-if="!canSubmit && !loading" class="start-hint">{{ $t('home.startHint') }}</p>
          </div>
        </div>
      </section>

      <!-- Reutilizar una audiencia ya creada -->
      <div v-if="reusableAudiences.length > 0" class="reuse-entry">
        <button type="button" class="reuse-entry-btn" @click="showReusePicker = !showReusePicker">
          {{ $t('home.reuseAudienceLink') }}
          <span class="reuse-entry-arrow">{{ showReusePicker ? '▴' : '▾' }}</span>
        </button>
        <div v-if="showReusePicker" class="reuse-picker">
          <p class="reuse-picker-hint">{{ $t('home.reuseAudienceHint') }}</p>
          <button
            v-for="aud in reusableAudiences"
            :key="aud.project_id"
            type="button"
            class="reuse-picker-item"
            @click="openReuse(aud)"
          >
            <span class="reuse-picker-title">{{ audienceTitle(aud) }}</span>
            <span class="reuse-picker-meta">{{ formatAudienceDate(aud.created_at) }}</span>
          </button>
        </div>
      </div>

      <!-- 历史项目数据库 -->
      <HistoryDatabase @reuse="openReuse" />

      <Teleport to="body">
        <div v-if="reuseTarget" class="reuse-overlay" @click.self="closeReuse">
          <div class="reuse-modal" role="dialog" aria-modal="true">
            <div class="reuse-modal-header">
              <h3 class="reuse-modal-title">{{ $t('history.reuseTitle') }}</h3>
              <button type="button" class="reuse-modal-close" @click="closeReuse">×</button>
            </div>
            <p class="reuse-modal-audience">{{ audienceTitle(reuseTarget) }}</p>
            <p class="reuse-modal-desc">{{ $t('history.reuseDesc') }}</p>
            <textarea
              v-model="reuseQuestion"
              class="reuse-modal-input"
              rows="4"
              :placeholder="$t('history.reusePlaceholder')"
              :disabled="reuseLoading"
            ></textarea>
            <p v-if="reuseError" class="reuse-modal-error">{{ reuseError }}</p>
            <div class="reuse-modal-actions">
              <button type="button" class="reuse-btn secondary" :disabled="reuseLoading" @click="closeReuse">{{ $t('common.cancel') }}</button>
              <button type="button" class="reuse-btn primary" :disabled="reuseLoading || !reuseQuestion.trim()" @click="launchReuse">
                {{ reuseLoading ? $t('history.reuseCreating') : $t('history.reuseLaunch') }}
              </button>
            </div>
          </div>
        </div>
      </Teleport>

      <!-- Cómo funciona -->
      <section class="about-section">
        <div class="hero-desc">
          <p>
            <i18n-t keypath="home.heroDesc" tag="span">
              <template #brand><span class="highlight-bold">{{ $t('home.heroDescBrand') }}</span></template>
              <template #agentScale><span class="highlight-orange">{{ $t('home.heroDescAgentScale') }}</span></template>
              <template #optimalSolution><span class="highlight-code">{{ $t('home.heroDescOptimalSolution') }}</span></template>
            </i18n-t>
          </p>
        </div>
        <div class="steps-container">
          <div class="steps-header">
            <span class="diamond-icon">◇</span> {{ $t('home.workflowSequence') }}
          </div>
          <div class="workflow-list">
            <div v-for="n in ['01','02','03','04','05']" :key="n" class="workflow-item">
              <span class="step-num">{{ n }}</span>
              <div class="step-info">
                <div class="step-title">{{ $t('home.step' + n + 'Title') }}</div>
                <div class="step-desc">{{ $t('home.step' + n + 'Desc') }}</div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <footer class="home-footer">
        <a href="https://github.com/voltmediaverse-cmyk/mirofish-app" target="_blank" rel="noopener noreferrer">{{ $t('branding.poweredBy') }}</a>
      </footer>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import HistoryDatabase from '../components/HistoryDatabase.vue'
import LanguageSwitcher from '../components/LanguageSwitcher.vue'
import SampleReportPreview from '../components/SampleReportPreview.vue'
import { useI18n } from 'vue-i18n'
import { isPdfFile, convertPdfToMarkdown, formatBytes } from '../utils/pdfToMarkdown'
import { getSimulationHistory, createSimulation } from '../api/simulation'
import { authState } from '../store/auth'

const router = useRouter()
const { t } = useI18n()

// Ejemplos rápidos para guiar a usuarios nuevos
const examples = [{ key: 'launch' }, { key: 'price' }, { key: 'news' }]

// Modo de prueba guiado: 'compare' | 'offer' | 'change' | 'free'
const testModes = [{ key: 'compare' }, { key: 'offer' }, { key: 'change' }, { key: 'free' }]
const testMode = ref('free')
const optionA = ref('')
const optionB = ref('')
const compareContext = ref('')
// Última pregunta sugerida por un modo, para no pisar lo que el usuario escribió
const lastSuggestedQuestion = ref('')

const modeQuestion = (mode) => {
  if (mode === 'compare') return t('home.modes.compare.question')
  if (mode === 'offer') return t('home.modes.offer.question')
  if (mode === 'change') return t('home.modes.change.question')
  return ''
}

const selectTestMode = (mode) => {
  if (loading.value) return
  testMode.value = mode
  const current = formData.value.simulationRequirement.trim()
  const suggested = modeQuestion(mode)
  const canReplace = current === '' || current === lastSuggestedQuestion.value.trim()
  if (mode === 'free') {
    if (current !== '' && current === lastSuggestedQuestion.value.trim()) {
      formData.value.simulationRequirement = ''
    }
    lastSuggestedQuestion.value = ''
    return
  }
  if (canReplace) {
    formData.value.simulationRequirement = suggested
    lastSuggestedQuestion.value = suggested
  }
}

const syncCompareQuestion = () => {
  if (testMode.value !== 'compare') return
  const current = formData.value.simulationRequirement.trim()
  if (optionA.value.trim() && optionB.value.trim() && (current === '' || current === lastSuggestedQuestion.value.trim())) {
    const suggested = modeQuestion('compare')
    formData.value.simulationRequirement = suggested
    lastSuggestedQuestion.value = suggested
  }
}

const buildComparisonFile = () => {
  const context = compareContext.value.trim()
  const lines = [
    '# ' + t('home.compareDocTitle'),
    '',
    '## ' + t('home.optionALabel'),
    '',
    optionA.value.trim(),
    '',
    '## ' + t('home.optionBLabel'),
    '',
    optionB.value.trim(),
    ''
  ]
  if (context) {
    lines.push('## ' + t('home.compareContextLabel'), '', context, '')
  }
  return new File([lines.join('\n')], 'comparacion-a-vs-b.md', { type: 'text/markdown', lastModified: Date.now() })
}
const useExample = (key) => {
  if (loading.value) return
  formData.value.simulationRequirement = t('home.examples.' + key + '.prompt')
  lastSuggestedQuestion.value = ''
}

// 表单数据
const formData = ref({
  simulationRequirement: ''
})

// 文件列表
const files = ref([])
// Avisos por archivo (conversión a Markdown, fallback), alineados por índice
const fileNotes = ref([])
const converting = ref(false)

// Pestañas de origen: 'file' | 'paste'
const sourceMode = ref('file')
const pasteTitle = ref('')
const pasteText = ref('')

// Modo rápido
const fastMode = ref(false)
const deepModeLocked = computed(() => {
  const user = authState.user
  if (!user || authState.authDisabled) return false
  if (user.role === 'admin' || user.plan === 'admin' || user.plan === 'pro') return false
  return user.features ? user.features.deep_mode === false : true
})
const reuseLocked = computed(() => {
  const user = authState.user
  if (!user || authState.authDisabled) return false
  return user.plan === 'free'
})

const ALLOWED_EXTENSIONS = ['pdf', 'md', 'markdown', 'txt', 'docx', 'xlsx', 'pptx']

// 状态
const loading = ref(false)
const error = ref('')
const isDragOver = ref(false)

// 文件输入引用
const fileInput = ref(null)

// 计算属性:是否可以提交
const hasSource = computed(() => {
  if (testMode.value === 'compare') return optionA.value.trim() !== '' && optionB.value.trim() !== ''
  if (sourceMode.value === 'paste') return pasteText.value.trim() !== ''
  return files.value.length > 0 && !converting.value
})

const canSubmit = computed(() => {
  return formData.value.simulationRequirement.trim() !== '' && hasSource.value
})

// 触发文件选择
const triggerFileInput = () => {
  if (!loading.value) {
    fileInput.value?.click()
  }
}

// 处理文件选择
const handleFileSelect = (event) => {
  const selectedFiles = Array.from(event.target.files)
  addFiles(selectedFiles)
}

// 处理拖拽相关
const handleDragOver = (e) => {
  if (!loading.value) {
    isDragOver.value = true
  }
}

const handleDragLeave = (e) => {
  isDragOver.value = false
}

const handleDrop = (e) => {
  isDragOver.value = false
  if (loading.value) return
  
  const droppedFiles = Array.from(e.dataTransfer.files)
  addFiles(droppedFiles)
}

// 添加文件 (los PDF se convierten a Markdown liviano en el navegador)
const addFiles = async (newFiles) => {
  const validFiles = newFiles.filter(file => {
    const ext = file.name.split('.').pop().toLowerCase()
    return ALLOWED_EXTENSIONS.includes(ext)
  })
  for (const file of validFiles) {
    if (isPdfFile(file)) {
      converting.value = true
      try {
        const result = await convertPdfToMarkdown(file)
        if (result.converted) {
          files.value.push(result.file)
          fileNotes.value.push({
            text: t('home.pdfConverted', {
              from: formatBytes(result.originalSize),
              to: formatBytes(result.newSize)
            }),
            muted: false
          })
        } else {
          files.value.push(file)
          fileNotes.value.push({
            text: result.reason === 'no_text' ? t('home.pdfNoText') : t('home.pdfKeptOriginal'),
            muted: true
          })
        }
      } finally {
        converting.value = false
      }
    } else {
      files.value.push(file)
      fileNotes.value.push(null)
    }
  }
  if (fileInput.value) fileInput.value.value = ''
}

// 移除文件
const removeFile = (index) => {
  files.value.splice(index, 1)
  fileNotes.value.splice(index, 1)
}

// Genera un File .md en memoria a partir del texto pegado
const buildPastedFile = () => {
  const title = pasteTitle.value.trim()
  const body = pasteText.value.trim()
  const markdown = title ? '# ' + title + '\n\n' + body + '\n' : body + '\n'
  const safeName = (title || t('home.pastedFileName'))
    .replace(/[\\/:*?"<>|]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 80) || 'texto'
  return new File([markdown], safeName + '.md', { type: 'text/markdown', lastModified: Date.now() })
}

// ===== Reutilizar audiencia =====
const historyItems = ref([])
const showReusePicker = ref(false)
const reuseTarget = ref(null)
const reuseQuestion = ref('')
const reuseLoading = ref(false)
const reuseError = ref('')

const reusableAudiences = computed(() => {
  const seen = new Set()
  const list = []
  for (const item of historyItems.value) {
    if (!item.graph_ready || !item.project_id || !item.graph_id) continue
    if (seen.has(item.project_id)) continue
    seen.add(item.project_id)
    list.push(item)
  }
  return list
})

const audienceTitle = (aud) => {
  if (!aud) return ''
  const req = (aud.simulation_requirement || '').trim()
  if (req) return req.length > 70 ? req.slice(0, 70) + '...' : req
  return aud.project_name || t('history.untitledSimulation')
}

const formatAudienceDate = (dateStr) => {
  if (!dateStr) return ''
  try { return new Date(dateStr).toLocaleDateString() } catch { return '' }
}

const loadReusableAudiences = async () => {
  try {
    const res = await getSimulationHistory(50)
    historyItems.value = res?.success ? (res.data || []) : []
  } catch {
    historyItems.value = []
  }
}

const openReuse = (aud) => {
  reuseTarget.value = aud
  reuseQuestion.value = ''
  reuseError.value = ''
}

const closeReuse = () => {
  if (reuseLoading.value) return
  reuseTarget.value = null
}

const launchReuse = async () => {
  const question = reuseQuestion.value.trim()
  if (!reuseTarget.value || !question || reuseLoading.value) return
  reuseLoading.value = true
  reuseError.value = ''
  try {
    const res = await createSimulation({
      project_id: reuseTarget.value.project_id,
      graph_id: reuseTarget.value.graph_id,
      simulation_requirement: question
    })
    if (res?.success && res.data?.simulation_id) {
      router.push({ name: 'Simulation', params: { simulationId: res.data.simulation_id } })
    } else {
      reuseError.value = t('history.reuseError', { error: res?.error || t('common.unknownError') })
    }
  } catch (err) {
    reuseError.value = t('history.reuseError', { error: err?.response?.data?.error || err.message || t('common.unknownError') })
  } finally {
    reuseLoading.value = false
  }
}

onMounted(loadReusableAudiences)

// 滚动到底部
const scrollToBottom = () => {
  window.scrollTo({
    top: document.body.scrollHeight,
    behavior: 'smooth'
  })
}

// 开始模拟 - 立即跳转，API调用在Process页面进行
const startSimulation = () => {
  if (!canSubmit.value || loading.value) return
  
  const uploadFiles = testMode.value === 'compare'
    ? [buildComparisonFile()]
    : (sourceMode.value === 'paste' ? [buildPastedFile()] : files.value)

  // 存储待上传的数据
  import('../store/pendingUpload.js').then(({ setPendingUpload }) => {
    setPendingUpload(uploadFiles, formData.value.simulationRequirement, fastMode.value)
    
    // 立即跳转到Process页面（使用特殊标识表示新建项目）
    router.push({
      name: 'Process',
      params: { projectId: 'new' }
    })
  })
}
</script>

<style scoped>
/* 全局变量与重置 */
:root {
  --black: #000000;
  --white: #FFFFFF;
  --orange: #FF4500;
  --gray-light: #F5F5F5;
  --gray-text: #666666;
  --border: #E5E5E5;
  /* 
    使用 Space Grotesk 作为主要标题字体，JetBrains Mono 作为代码/标签字体
    确保已在 index.html 引入这些 Google Fonts 
  */
  --font-mono: 'JetBrains Mono', monospace;
  --font-sans: 'Space Grotesk', 'Noto Sans SC', system-ui, sans-serif;
  --font-cn: 'Noto Sans SC', system-ui, sans-serif;
}

.home-container {
  min-height: 100vh;
  background: var(--white);
  font-family: var(--font-sans);
  color: var(--black);
}

/* 顶部导航 */
.navbar {
  height: 60px;
  background: #031018;
  color: var(--white);
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 0 40px;
}

.nav-brand {
  color: #67e8f9;
  font-family: 'Space Grotesk', 'Inter', sans-serif;
  font-weight: 700;
  letter-spacing: 1.5px;
  font-size: 1.2rem;
}

.nav-links {
  display: flex;
  align-items: center;
  gap: 16px;
}

.github-link {
  color: var(--white);
  text-decoration: none;
  font-family: var(--font-mono);
  font-size: 0.9rem;
  font-weight: 500;
  display: flex;
  align-items: center;
  gap: 8px;
  transition: opacity 0.2s;
}

.github-link:hover {
  opacity: 0.8;
}

.arrow {
  font-family: sans-serif;
}

/* 主要内容区 */
.main-content {
  max-width: 1400px;
  margin: 0 auto;
  padding: 60px 40px;
}

.home-footer {
  margin-top: 48px;
  padding-top: 20px;
  border-top: 1px solid #e5e5e5;
  text-align: center;
  font-size: 12px;
}
.home-footer a {
  color: #666;
  text-decoration: none;
}
.home-footer a:hover {
  text-decoration: underline;
}

/* Hero 区域 */
.hero-section {
  display: flex;
  justify-content: space-between;
  margin-bottom: 80px;
  position: relative;
}

.hero-left {
  flex: 1;
  padding-right: 60px;
}

.tag-row {
  display: flex;
  align-items: center;
  gap: 15px;
  margin-bottom: 25px;
  font-family: var(--font-mono);
  font-size: 0.8rem;
}

.orange-tag {
  background: var(--orange);
  color: var(--white);
  padding: 4px 10px;
  font-weight: 700;
  letter-spacing: 1px;
  font-size: 0.75rem;
}

.version-text {
  color: #999;
  font-weight: 500;
  letter-spacing: 0.5px;
}

.main-title {
  font-size: 4.5rem;
  line-height: 1.2;
  font-weight: 500;
  margin: 0 0 40px 0;
  letter-spacing: -2px;
  color: var(--black);
}

.gradient-text {
  background: linear-gradient(90deg, #000000 0%, #444444 100%);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  display: inline-block;
}

.hero-desc {
  font-size: 1.05rem;
  line-height: 1.8;
  color: var(--gray-text);
  max-width: 640px;
  margin-bottom: 50px;
  font-weight: 400;
  text-align: justify;
}

.hero-desc p {
  margin-bottom: 1.5rem;
}

.highlight-bold {
  color: var(--black);
  font-weight: 700;
}

.highlight-orange {
  color: var(--orange);
  font-weight: 700;
  font-family: var(--font-mono);
}

.highlight-code {
  background: rgba(0, 0, 0, 0.05);
  padding: 2px 6px;
  border-radius: 2px;
  font-family: var(--font-mono);
  font-size: 0.9em;
  color: var(--black);
  font-weight: 600;
}

.slogan-text {
  font-size: 1.2rem;
  font-weight: 520;
  color: var(--black);
  letter-spacing: 1px;
  border-left: 3px solid var(--orange);
  padding-left: 15px;
  margin-top: 20px;
}

.blinking-cursor {
  color: var(--orange);
  animation: blink 1s step-end infinite;
  font-weight: 700;
}

@keyframes blink {
  0%, 100% { opacity: 1; }
  50% { opacity: 0; }
}

.decoration-square {
  width: 16px;
  height: 16px;
  background: var(--orange);
}

.hero-right {
  flex: 0.8;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  align-items: flex-end;
}

.logo-container {
  width: 100%;
  display: flex;
  justify-content: flex-end;
  padding-right: 40px;
}

.hero-logo {
  max-width: 500px; /* 调整logo大小 */
  width: 100%;
}

.scroll-down-btn {
  width: 40px;
  height: 40px;
  border: 1px solid var(--border);
  background: transparent;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  color: var(--orange);
  font-size: 1.2rem;
  transition: all 0.2s;
}

.scroll-down-btn:hover {
  border-color: var(--orange);
}

/* Dashboard 双栏布局 */
.dashboard-section {
  display: flex;
  gap: 60px;
  border-top: 1px solid var(--border);
  padding-top: 60px;
  align-items: flex-start;
}

.dashboard-section .left-panel,
.dashboard-section .right-panel {
  display: flex;
  flex-direction: column;
}

/* 左侧面板 */
.left-panel {
  flex: 0.8;
}

.panel-header {
  font-family: var(--font-mono);
  font-size: 0.8rem;
  color: #999;
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 20px;
}

.status-dot {
  color: var(--orange);
  font-size: 0.8rem;
}

.section-title {
  font-size: 2rem;
  font-weight: 520;
  margin: 0 0 15px 0;
}

.section-desc {
  color: var(--gray-text);
  margin-bottom: 25px;
  line-height: 1.6;
}

.metrics-row {
  display: flex;
  gap: 20px;
  margin-bottom: 15px;
}

.metric-card {
  border: 1px solid var(--border);
  padding: 20px 30px;
  min-width: 150px;
}

.metric-value {
  font-family: var(--font-mono);
  font-size: 1.8rem;
  font-weight: 520;
  margin-bottom: 5px;
}

.metric-label {
  font-size: 0.85rem;
  color: #999;
}

/* 项目模拟步骤介绍 */
.steps-container {
  border: 1px solid var(--border);
  padding: 30px;
  position: relative;
}

.steps-header {
  font-family: var(--font-mono);
  font-size: 0.8rem;
  color: #999;
  margin-bottom: 25px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.diamond-icon {
  font-size: 1.2rem;
  line-height: 1;
}

.workflow-list {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.workflow-item {
  display: flex;
  align-items: flex-start;
  gap: 20px;
}

.step-num {
  font-family: var(--font-mono);
  font-weight: 700;
  color: var(--black);
  opacity: 0.3;
}

.step-info {
  flex: 1;
}

.step-title {
  font-weight: 520;
  font-size: 1rem;
  margin-bottom: 4px;
}

.step-desc {
  font-size: 0.85rem;
  color: var(--gray-text);
}

/* 右侧交互控制台 */
.right-panel {
  flex: 1.2;
}

.console-box {
  border: 1px solid #CCC; /* 外部实线 */
  padding: 8px; /* 内边距形成双重边框感 */
}

.console-section {
  padding: 20px;
}

.console-section.btn-section {
  padding-top: 0;
}

.console-header {
  display: flex;
  justify-content: space-between;
  margin-bottom: 15px;
  font-family: var(--font-mono);
  font-size: 0.75rem;
  color: #666;
}

.upload-zone {
  border: 1px dashed #CCC;
  height: 200px;
  overflow-y: auto;
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.3s;
  background: #FAFAFA;
}

.upload-zone.has-files {
  align-items: flex-start;
}

.upload-zone:hover {
  background: #F0F0F0;
  border-color: #999;
}

.upload-placeholder {
  text-align: center;
}

.upload-icon {
  width: 40px;
  height: 40px;
  border: 1px solid #DDD;
  display: flex;
  align-items: center;
  justify-content: center;
  margin: 0 auto 15px;
  color: #999;
}

.upload-title {
  font-weight: 500;
  font-size: 0.9rem;
  margin-bottom: 5px;
}

.upload-hint {
  font-family: var(--font-mono);
  font-size: 0.75rem;
  color: #999;
}

.file-list {
  width: 100%;
  padding: 15px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.file-item {
  display: flex;
  align-items: center;
  background: var(--white);
  padding: 8px 12px;
  border: 1px solid #EEE;
  font-family: var(--font-mono);
  font-size: 0.85rem;
}

.file-name {
  flex: 1;
  margin: 0 10px;
}

.remove-btn {
  background: none;
  border: none;
  cursor: pointer;
  font-size: 1.2rem;
  color: #999;
}

.console-divider {
  display: flex;
  align-items: center;
  margin: 10px 0;
}

.console-divider::before,
.console-divider::after {
  content: '';
  flex: 1;
  height: 1px;
  background: #EEE;
}

.console-divider span {
  padding: 0 15px;
  font-family: var(--font-mono);
  font-size: 0.7rem;
  color: #BBB;
  letter-spacing: 1px;
}

.input-wrapper {
  position: relative;
  border: 1px solid #DDD;
  background: #FAFAFA;
}

.code-input {
  width: 100%;
  border: none;
  background: transparent;
  padding: 20px;
  font-family: var(--font-mono);
  font-size: 0.9rem;
  line-height: 1.6;
  resize: vertical;
  outline: none;
  min-height: 150px;
}

.model-badge {
  position: absolute;
  bottom: 10px;
  right: 15px;
  font-family: var(--font-mono);
  font-size: 0.7rem;
  color: #AAA;
}

.start-engine-btn {
  width: 100%;
  background: var(--black);
  color: var(--white);
  border: none;
  padding: 20px;
  font-family: var(--font-mono);
  font-weight: 700;
  font-size: 1.1rem;
  display: flex;
  justify-content: space-between;
  align-items: center;
  cursor: pointer;
  transition: all 0.3s ease;
  letter-spacing: 1px;
  position: relative;
  overflow: hidden;
}

/* 可点击状态（非禁用） */
.start-engine-btn:not(:disabled) {
  background: var(--black);
  border: 1px solid var(--black);
  animation: pulse-border 2s infinite;
}

.start-engine-btn:hover:not(:disabled) {
  background: var(--orange);
  border-color: var(--orange);
  transform: translateY(-2px);
}

.start-engine-btn:active:not(:disabled) {
  transform: translateY(0);
}

.start-engine-btn:disabled {
  background: #E5E5E5;
  color: #999;
  cursor: not-allowed;
  transform: none;
  border: 1px solid #E5E5E5;
}

/* 引导动画：微妙的边框脉冲 */
@keyframes pulse-border {
  0% { box-shadow: 0 0 0 0 rgba(0, 0, 0, 0.2); }
  70% { box-shadow: 0 0 0 6px rgba(0, 0, 0, 0); }
  100% { box-shadow: 0 0 0 0 rgba(0, 0, 0, 0); }
}

/* 响应式适配 */
@media (max-width: 1024px) {
  .dashboard-section {
    flex-direction: column;
  }
  
  .hero-section {
    flex-direction: column;
  }
  
  .hero-left {
    padding-right: 0;
    margin-bottom: 40px;
  }
  
  .hero-logo {
    max-width: 200px;
    margin-bottom: 20px;
  }
}
.intro-section {
  margin-bottom: 32px;
}

.intro-title {
  font-size: 2.6rem !important;
  line-height: 1.15;
  margin-bottom: 12px;
}

.intro-desc {
  font-size: 1.05rem;
  color: #555;
  line-height: 1.6;
  max-width: 720px;
}

.work-section {
  max-width: 900px;
  margin-bottom: 60px;
}

.examples-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 10px;
  margin-bottom: 12px;
}

.examples-label {
  font-size: 0.8rem;
  color: #666;
  font-family: var(--font-mono);
}

.example-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.example-chip {
  border: 1px solid #DDD;
  background: #FFF;
  color: #111;
  padding: 8px 14px;
  min-height: 40px;
  border-radius: 999px;
  font-size: 0.85rem;
  cursor: pointer;
  transition: all 0.2s;
}

.example-chip:hover:not(:disabled) {
  border-color: var(--orange);
  color: var(--orange);
}

.start-hint {
  margin-top: 10px;
  font-size: 0.8rem;
  color: #888;
}

.about-section {
  border-top: 1px solid var(--border);
  margin-top: 60px;
  padding-top: 40px;
  max-width: 900px;
}

.about-section .hero-desc {
  margin-bottom: 30px;
}

/* ===== Pestañas subir archivo / pegar texto ===== */
.source-tabs {
  display: flex;
  gap: 4px;
  padding: 4px;
  background: #F2F2F2;
  border-radius: 8px;
  margin-bottom: 12px;
}

.source-tab {
  flex: 1;
  min-height: 40px;
  border: none;
  background: transparent;
  color: #555;
  font-family: var(--font-sans);
  font-size: 0.9rem;
  font-weight: 600;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.2s;
}

.source-tab.active {
  background: #FFF;
  color: #000;
  box-shadow: 0 1px 3px rgba(0,0,0,0.08);
}

.upload-zone.has-files {
  height: auto;
  min-height: 120px;
  max-height: 320px;
}

.file-details {
  flex: 1;
  min-width: 0;
  margin: 0 10px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.file-details .file-name {
  margin: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-note {
  font-size: 0.72rem;
  color: #1A7F5A;
  font-family: var(--font-sans);
}

.file-note.muted {
  color: #888;
}

.converting-item {
  color: #666;
}

.add-more-hint {
  font-size: 0.72rem;
  color: #999;
  text-align: center;
  padding: 4px 0;
}

.paste-zone {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.paste-title,
.paste-text {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #DDD;
  background: #FAFAFA;
  padding: 12px;
  font-family: var(--font-sans);
  font-size: 0.95rem;
  color: #111;
  outline: none;
}

.paste-title:focus,
.paste-text:focus {
  border-color: #000;
  background: #FFF;
}

.paste-text {
  resize: vertical;
  min-height: 150px;
  line-height: 1.5;
}

.paste-meta {
  font-size: 0.72rem;
  color: #999;
  text-align: right;
}

/* ===== Modo rápido ===== */
.options-section {
  padding-top: 4px !important;
  padding-bottom: 4px !important;
}

.fast-mode-toggle {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  cursor: pointer;
  padding: 6px 0;
  min-height: 44px;
}

.fast-mode-toggle input {
  width: 20px;
  height: 20px;
  margin-top: 2px;
  accent-color: #000;
  flex-shrink: 0;
  cursor: pointer;
}

.fast-mode-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.fast-mode-label {
  font-size: 0.9rem;
  font-weight: 600;
}

.fast-mode-hint {
  font-size: 0.75rem;
  color: #888;
}

/* ===== Reutilizar audiencia ===== */
.reuse-entry {
  margin-top: 18px;
}

.reuse-entry-btn {
  background: none;
  border: none;
  padding: 8px 0;
  min-height: 44px;
  color: #555;
  font-family: var(--font-sans);
  font-size: 0.9rem;
  text-decoration: underline;
  text-underline-offset: 3px;
  cursor: pointer;
}

.reuse-entry-btn:hover {
  color: var(--orange);
}

.reuse-picker {
  margin-top: 6px;
  border: 1px solid var(--border);
  background: #FAFAFA;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.reuse-picker-hint {
  margin: 0 0 4px 0;
  font-size: 0.8rem;
  color: #777;
}

.reuse-picker-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 44px;
  padding: 10px 12px;
  background: #FFF;
  border: 1px solid #E5E5E5;
  text-align: left;
  font-family: var(--font-sans);
  font-size: 0.9rem;
  cursor: pointer;
}

.reuse-picker-item:hover {
  border-color: #000;
}

.reuse-picker-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.reuse-picker-meta {
  font-size: 0.75rem;
  color: #999;
  flex-shrink: 0;
}

.reuse-overlay {
  position: fixed;
  inset: 0;
  background: rgba(0,0,0,0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  z-index: 3000;
}

.reuse-modal {
  background: #FFF;
  width: 100%;
  max-width: 520px;
  padding: 20px;
  box-sizing: border-box;
  box-shadow: 0 10px 40px rgba(0,0,0,0.2);
  font-family: 'Space Grotesk', system-ui, sans-serif;
}

.reuse-modal-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}

.reuse-modal-title {
  margin: 0;
  font-size: 1.15rem;
}

.reuse-modal-close {
  background: none;
  border: none;
  font-size: 1.6rem;
  min-width: 44px;
  min-height: 44px;
  cursor: pointer;
}

.reuse-modal-audience {
  margin: 8px 0 4px;
  font-weight: 600;
  font-size: 0.95rem;
}

.reuse-modal-desc {
  margin: 0 0 12px;
  font-size: 0.85rem;
  color: #666;
}

.reuse-modal-input {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #DDD;
  padding: 12px;
  font-family: inherit;
  font-size: 16px;
  resize: vertical;
  min-height: 110px;
}

.reuse-modal-error {
  color: #C0392B;
  font-size: 0.85rem;
  margin: 8px 0 0;
}

.reuse-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 14px;
}

.reuse-btn {
  min-height: 44px;
  padding: 10px 18px;
  font-family: inherit;
  font-size: 0.95rem;
  font-weight: 600;
  cursor: pointer;
  border: 1px solid #000;
}

.reuse-btn.secondary {
  background: #FFF;
  color: #000;
}

.reuse-btn.primary {
  background: #000;
  color: #FFF;
}

.reuse-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

@media (max-width: 768px) {
  .navbar {
    padding: 0 16px;
  }
  .main-content {
    padding: 24px 16px 40px;
  }
  .intro-section {
    margin-bottom: 20px;
  }
  .intro-title {
    font-size: 1.9rem !important;
    letter-spacing: -0.5px;
  }
  .intro-desc {
    font-size: 1rem;
  }
  .console-box {
    padding: 4px;
  }
  .console-section {
    padding: 14px 12px;
  }
  .console-header {
    flex-direction: column;
    gap: 4px;
    font-size: 0.8rem;
  }
  .upload-zone {
    height: 150px;
  }
  .code-input {
    font-size: 16px;
    padding: 14px;
    min-height: 130px;
  }
  .example-chip {
    min-height: 44px;
    font-size: 0.9rem;
  }
  .remove-btn {
    min-width: 44px;
    min-height: 44px;
  }
  .source-tab {
    min-height: 44px;
    font-size: 0.95rem;
  }
  .paste-title,
  .paste-text {
    font-size: 16px;
  }
  .upload-zone.has-files {
    height: auto;
  }
  .reuse-overlay {
    align-items: flex-end;
    padding: 0;
  }
  .reuse-modal {
    max-width: none;
    padding: 18px 16px calc(18px + env(safe-area-inset-bottom));
  }
  .reuse-modal-actions .reuse-btn {
    flex: 1;
  }
  .start-engine-btn {
    min-height: 56px;
    padding: 16px;
    font-size: 1rem;
  }
  .about-section {
    margin-top: 40px;
    padding-top: 28px;
  }
}
.plan-note { margin: 10px 0 0; font-size: 13px; line-height: 1.4; }

.mode-hint { margin: 0 0 12px; color: #444; font-size: 0.95rem; line-height: 1.45; }
.mode-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
.mode-card {
  min-height: 88px;
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  padding: 12px;
  border: 1.5px solid #D4D4D4;
  border-radius: 10px;
  background: #FFF;
  color: #111;
  text-align: left;
  cursor: pointer;
  font-family: var(--font-sans);
}
.mode-card:hover { border-color: #111; }
.mode-card.active { border-color: #0F172A; background: #0F172A; color: #FFF; }
.mode-card.recommended:not(.active) { border-color: #0E7490; }
.mode-card-title { font-weight: 700; font-size: 0.98rem; line-height: 1.25; overflow-wrap: anywhere; }
.mode-card-desc { font-size: 0.82rem; line-height: 1.35; color: #444; overflow-wrap: anywhere; }
.mode-card.active .mode-card-desc { color: #E5E7EB; }
.mode-badge {
  display: inline-block;
  font-size: 0.72rem;
  font-weight: 700;
  letter-spacing: 0.02em;
  padding: 2px 8px;
  border-radius: 999px;
  background: #CFFAFE;
  color: #155E75;
}
.mode-card.active .mode-badge { background: #67E8F9; color: #083344; }
.compare-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.compare-field { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.compare-field-label { font-weight: 700; font-size: 0.95rem; color: #111; }
.compare-text {
  width: 100%;
  box-sizing: border-box;
  min-height: 110px;
  padding: 12px;
  border: 1px solid #CFCFCF;
  border-radius: 8px;
  font-family: var(--font-sans);
  font-size: 1rem;
  line-height: 1.45;
  color: #111;
  resize: vertical;
}
.compare-context { margin-top: 12px; }
.compare-context .paste-title { width: 100%; box-sizing: border-box; min-height: 44px; }
@media (max-width: 768px) {
  .mode-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .compare-grid { grid-template-columns: minmax(0, 1fr); }
  .mode-card { min-height: 96px; }
  .compare-text { font-size: 16px; }
}

.plan-note a { text-decoration: underline; }
</style>

<style>
/* English locale adjustments (unscoped to target html[lang]) */
html:not([lang="zh"]) .main-title {
  font-size: 3.5rem;
  font-family: 'Space Grotesk', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  letter-spacing: -1px;
}

html:not([lang="zh"]) .hero-desc {
  text-align: left;
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  letter-spacing: 0;
}

html:not([lang="zh"]) .slogan-text {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  letter-spacing: 0;
}

html:not([lang="zh"]) .tag-row {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

html:not([lang="zh"]) .navbar .nav-links {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

/* Left pane: system status + workflow */
html:not([lang="zh"]) .status-section {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

html:not([lang="zh"]) .status-section .status-ready {
  font-size: 1.6rem;
}

html:not([lang="zh"]) .status-section .metric-value {
  font-family: 'Space Grotesk', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
  font-size: 1.4rem;
}

html:not([lang="zh"]) .workflow-list .step-title {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}

html:not([lang="zh"]) .workflow-list .step-desc {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif !important;
  font-size: 0.72rem !important;
  line-height: 1.4 !important;
}

html:not([lang="zh"]) .workflow-list {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
}
</style>
