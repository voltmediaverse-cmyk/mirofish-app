<template>
  <div class="session-badge" ref="badgeRef" v-if="user">
    <span class="email" :title="user.email">{{ user.email }}</span>
    <span class="plan" :class="'plan-' + user.plan">{{ planLabel }}</span>
    <span v-if="usageLabel" class="usage">{{ usageLabel }}</span>
    <button v-if="isAdmin" type="button" class="link" @click="openAdmin">{{ labels.users }}</button>
    <button type="button" class="link" @click="doLogout">{{ labels.logout }}</button>
  </div>

  <div v-if="showAdmin" class="admin-overlay" @click.self="showAdmin = false">
    <div class="admin-panel">
      <div class="admin-head">
        <h3>{{ adminTab === 'costs' ? ct.title : 'Usuarios' }}</h3>
        <button type="button" class="close" @click="showAdmin = false" :aria-label="ct.close">×</button>
      </div>

      <div class="admin-tabs" role="tablist">
        <button type="button" role="tab" :aria-selected="adminTab === 'users'" :class="{ active: adminTab === 'users' }" @click="adminTab = 'users'">{{ ct.tabUsers }}</button>
        <button type="button" role="tab" :aria-selected="adminTab === 'costs'" :class="{ active: adminTab === 'costs' }" @click="openCosts">{{ ct.tabCosts }}</button>
      </div>

      <template v-if="adminTab === 'users'">
      <form class="add-form" @submit.prevent="addUser">
        <input v-model.trim="form.email" type="email" placeholder="email@ejemplo.com" required />
        <input v-model="form.password" type="password" placeholder="Contraseña (opcional, mín. 8)" />
        <select v-model="form.plan">
          <option value="pro">Pro</option>
          <option value="starter">Starter</option>
        </select>
        <button type="submit" :disabled="busy">Dar acceso</button>
      </form>
      <p class="note">Sin contraseña, la persona la elige en “Activar suscripción”.</p>
      <p v-if="adminError" class="err">{{ adminError }}</p>

      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Email</th><th>Plan</th><th>Estado</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="u in users" :key="u.id">
              <td>{{ u.email }}<span v-if="!u.has_password" class="muted"> · sin contraseña</span></td>
              <td>{{ u.plan }}</td>
              <td :class="u.subscription_status === 'active' ? 'ok' : 'off'">{{ u.subscription_status }}</td>
              <td>
                <button
                  v-if="u.role !== 'admin'"
                  type="button"
                  class="link small"
                  :disabled="busy"
                  @click="toggle(u)"
                >{{ u.subscription_status === 'active' ? 'Deshabilitar' : 'Habilitar' }}</button>
                <span v-else class="muted">admin</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      </template>

      <div v-else class="costs">
        <p v-if="costsLoading" class="note">{{ ct.loading }}</p>
        <p v-if="costsError" class="err">{{ costsError }}</p>
        <template v-if="costs">
          <div class="cards">
            <div class="card"><span>{{ ct.monthSpend }}</span><strong>{{ usd(costs.month_total_usd) }}</strong></div>
            <div class="card"><span>{{ ct.allTimeSpend }}</span><strong>{{ usd(costs.all_time_total_usd) }}</strong></div>
            <div class="card"><span>{{ ct.totalTokens }}</span><strong>{{ num(costs.total_tokens) }}</strong></div>
          </div>

          <h4>{{ ct.byStage }}</h4>
          <p v-if="!costs.by_stage?.length" class="note">{{ ct.empty }}</p>
          <div v-else class="table-wrap">
            <table>
              <thead><tr><th>{{ ct.stage }}</th><th>{{ ct.calls }}</th><th>{{ ct.tokens }}</th><th>USD</th></tr></thead>
              <tbody>
                <tr v-for="st in costs.by_stage" :key="st.stage">
                  <td>{{ stageLabel(st.stage) }}</td>
                  <td>{{ num(st.calls) }}</td>
                  <td>{{ num(st.tokens) }}</td>
                  <td>{{ usd(st.cost_usd) }}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <h4>{{ ct.recentRuns }}</h4>
          <p v-if="!costs.recent_runs?.length" class="note">{{ ct.empty }}</p>
          <ul v-else class="runs">
            <li v-for="run in costs.recent_runs" :key="run.key">
              <div class="run-top">
                <span class="run-id">{{ run.simulation_id || run.project_id || run.key }}</span>
                <strong>{{ usd(run.cost_usd) }}</strong>
              </div>
              <div class="run-meta">
                <span>{{ fmtDate(run.last_at) }}</span>
                <span v-if="run.user_email"> · {{ run.user_email }}</span>
                <span> · {{ num(run.tokens) }} {{ ct.tokensLower }}</span>
              </div>
              <div class="run-stages">{{ (run.stages || []).map(stageLabel).join(', ') }}</div>
            </li>
          </ul>
          <p class="note coverage">{{ ct.coverageNote }}</p>
          <button type="button" class="link" @click="loadCosts">{{ ct.refresh }}</button>
        </template>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, reactive, ref, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import { useI18n } from 'vue-i18n'
import { authState, logout } from '../store/auth'
import { listUsers, upsertUser, getAdminCosts } from '../api/auth'

const { locale } = useI18n()
const labels = computed(() => ({
  es: { users: 'Usuarios', logout: 'Salir' },
  en: { users: 'Users', logout: 'Sign out' },
  zh: { users: '用户', logout: '退出' }
}[locale.value] || { users: 'Usuarios', logout: 'Salir' }))
const badgeRef = ref(null)
let observer = null

const updateHeight = () => {
  const height = badgeRef.value ? badgeRef.value.getBoundingClientRect().height : 0
  document.documentElement.style.setProperty('--session-bar-height', height + 'px')
}
onMounted(() => {
  observer = new ResizeObserver(updateHeight)
  if (badgeRef.value) observer.observe(badgeRef.value)
  updateHeight()
})
onBeforeUnmount(() => {
  observer?.disconnect()
  document.documentElement.style.removeProperty('--session-bar-height')
})

const user = computed(() => authState.user)
watch(user, async () => {
  await nextTick()
  observer?.disconnect()
  if (badgeRef.value) observer?.observe(badgeRef.value)
  updateHeight()
})
const isAdmin = computed(() => user.value?.role === 'admin')
const usageLabel = computed(() => {
  const u = user.value
  if (!u || u.role === 'admin' || u.plan === 'admin') return ''
  if (u.simulations_limit == null) return ''
  return `${u.simulations_used ?? 0}/${u.simulations_limit}`
})

const planLabel = computed(() => {
  const plan = user.value?.plan
  if (user.value?.role === 'admin' || plan === 'admin') return 'Admin'
  if (plan === 'pro') return 'Pro'
  if (plan === 'starter') return 'Starter'
  if (plan === 'free') return 'Gratis'
  return 'Activo'
})

const COST_LABELS = {
  es: {
    title: 'Costos de IA', tabUsers: 'Usuarios', tabCosts: 'Costos', close: 'Cerrar', loading: 'Cargando...',
    monthSpend: 'Gasto del mes (USD)', allTimeSpend: 'Gasto histórico (USD)', totalTokens: 'Tokens totales',
    byStage: 'Desglose por etapa', stage: 'Etapa', calls: 'Llamadas', tokens: 'Tokens', tokensLower: 'tokens',
    recentRuns: 'Últimas corridas', empty: 'Todavía no hay consumo registrado.', refresh: 'Actualizar',
    error: 'No se pudieron cargar los costos.',
    coverageNote: 'Incluye las llamadas de IA del backend: condensado del modo rápido, ontología, perfiles, configuración, informe y chat con el informe. Las rondas de la simulación y las entrevistas corren en un proceso aparte que no informa tokens, así que su costo no está incluido.',
    stages: { condense: 'Condensado (modo rápido)', ontology: 'Ontología', profiles: 'Perfiles', config: 'Configuración', report: 'Informe', report_chat: 'Chat con el informe', interview: 'Entrevistas', simulation: 'Rondas de simulación', other: 'Otras' }
  },
  en: {
    title: 'AI costs', tabUsers: 'Users', tabCosts: 'Costs', close: 'Close', loading: 'Loading...',
    monthSpend: 'Spend this month (USD)', allTimeSpend: 'All-time spend (USD)', totalTokens: 'Total tokens',
    byStage: 'Breakdown by stage', stage: 'Stage', calls: 'Calls', tokens: 'Tokens', tokensLower: 'tokens',
    recentRuns: 'Latest runs', empty: 'No usage recorded yet.', refresh: 'Refresh',
    error: 'Could not load costs.',
    coverageNote: 'Includes AI calls made by the backend: fast-mode condensing, ontology, profiles, configuration, report and report chat. Simulation rounds and interviews run in a separate process that does not report tokens, so their cost is not included.',
    stages: { condense: 'Condensing (fast mode)', ontology: 'Ontology', profiles: 'Profiles', config: 'Configuration', report: 'Report', report_chat: 'Report chat', interview: 'Interviews', simulation: 'Simulation rounds', other: 'Other' }
  },
  zh: {
    title: 'AI 成本', tabUsers: '用户', tabCosts: '成本', close: '关闭', loading: '加载中...',
    monthSpend: '本月花费 (USD)', allTimeSpend: '累计花费 (USD)', totalTokens: '总 Token 数',
    byStage: '按阶段统计', stage: '阶段', calls: '调用次数', tokens: 'Token', tokensLower: 'token',
    recentRuns: '最近运行', empty: '暂无用量记录。', refresh: '刷新',
    error: '无法加载成本数据。',
    coverageNote: '包含后端发起的 AI 调用：快速模式压缩、本体、角色、配置、报告和报告对话。模拟轮次和采访在单独的进程中运行，该进程不报告 token，因此其成本未包含在内。',
    stages: { condense: '压缩（快速模式）', ontology: '本体', profiles: '角色', config: '配置', report: '报告', report_chat: '报告对话', interview: '采访', simulation: '模拟轮次', other: '其他' }
  }
}
const ct = computed(() => COST_LABELS[locale.value] || COST_LABELS.es)
const adminTab = ref('users')
const costs = ref(null)
const costsLoading = ref(false)
const costsError = ref('')

function usd(v) {
  const n = Number(v || 0)
  if (n === 0) return 'USD 0.00'
  return 'USD ' + (n < 0.01 ? n.toFixed(4) : n.toFixed(2))
}
function num(v) {
  return Number(v || 0).toLocaleString(locale.value === 'zh' ? 'zh-CN' : locale.value === 'en' ? 'en-US' : 'es-UY')
}
function stageLabel(stage) {
  return ct.value.stages[stage] || stage
}
function fmtDate(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString()
}
async function loadCosts() {
  costsLoading.value = true
  costsError.value = ''
  try {
    costs.value = await getAdminCosts()
  } catch (err) {
    costsError.value = err?.message || ct.value.error
  } finally {
    costsLoading.value = false
  }
}
async function openCosts() {
  adminTab.value = 'costs'
  await loadCosts()
}

const showAdmin = ref(false)
const users = ref([])
const busy = ref(false)
const adminError = ref('')
const form = reactive({ email: '', password: '', plan: 'pro' })

async function loadUsers() {
  adminError.value = ''
  try {
    const res = await listUsers()
    users.value = res.data || []
  } catch (err) {
    adminError.value = err?.message || 'No se pudo cargar la lista.'
  }
}

async function openAdmin() {
  showAdmin.value = true
  adminTab.value = 'users'
  await loadUsers()
}

async function addUser() {
  busy.value = true
  adminError.value = ''
  try {
    const payload = { email: form.email, plan: form.plan, enabled: true }
    if (form.password) payload.password = form.password
    await upsertUser(payload)
    form.email = ''
    form.password = ''
    await loadUsers()
  } catch (err) {
    adminError.value = err?.message || 'No se pudo guardar.'
  } finally {
    busy.value = false
  }
}

async function toggle(u) {
  busy.value = true
  adminError.value = ''
  try {
    await upsertUser({ email: u.email, enabled: u.subscription_status !== 'active' })
    await loadUsers()
  } catch (err) {
    adminError.value = err?.message || 'No se pudo actualizar.'
  } finally {
    busy.value = false
  }
}

async function doLogout() {
  showAdmin.value = false
  await logout()
}
</script>

<style scoped>
.session-badge {
  position: relative;
  flex: 0 0 auto;
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 4px 10px;
  min-height: 40px;
  padding: 4px 40px;
  background: #0a2433;
  color: #eaf6fa;
  border-bottom: 1px solid rgba(125, 211, 252, 0.18);
  font-size: 12px;
}
.email {
  flex: 0 1 auto;
  min-width: 0;
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: #eaf6fa;
}
.plan {
  flex: none;
  padding: 2px 6px;
  font-weight: 700;
  letter-spacing: 0.5px;
  background: #333;
  color: #fff;
}
.plan-admin { background: #b83200; }
.plan-pro { background: #5936cc; }
.plan-starter { background: #187347; }
.plan-free { background: #0f5f78; }
.usage { font-size: 12px; opacity: 0.85; }
.link {
  flex: none;
  background: none;
  border: none;
  color: #ffae8a;
  cursor: pointer;
  font-size: 12px;
  padding: 4px 2px;
  min-height: 28px;
}
.link:hover { text-decoration: underline; }
.link:focus-visible { outline: 2px solid #a5f3fc; outline-offset: 2px; }
.link.small { font-size: 11px; }
.admin-overlay {
  position: fixed;
  inset: 0;
  z-index: 10000;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}
.admin-panel {
  width: 100%;
  max-width: 640px;
  max-height: 85vh;
  overflow: auto;
  background: #111;
  color: #eee;
  border: 1px solid #2a2a2a;
  padding: 20px;
  font-size: 12px;
}
.admin-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 14px;
}
.admin-head h3 { font-size: 14px; letter-spacing: 1px; }
.close {
  background: none;
  border: none;
  color: #aaa;
  font-size: 22px;
  cursor: pointer;
}
.add-form {
  display: grid;
  grid-template-columns: 1.4fr 1.2fr 0.6fr auto;
  gap: 8px;
}
.add-form input,
.add-form select {
  background: #0a0a0a;
  border: 1px solid #333;
  color: #eee;
  padding: 8px;
  font-family: inherit;
  font-size: 12px;
}
.add-form button {
  background: #f2f2f2;
  color: #000;
  border: none;
  padding: 8px 12px;
  font-weight: 700;
  cursor: pointer;
}
.note { color: #888; margin: 8px 0 4px; }
.admin-tabs { display: flex; gap: 6px; margin-bottom: 14px; border-bottom: 1px solid #222; }
.admin-tabs button {
  background: none; border: none; border-bottom: 2px solid transparent; color: #aaa;
  padding: 8px 10px; cursor: pointer; font: inherit; min-height: 36px;
}
.admin-tabs button.active { color: #fff; border-bottom-color: #ffae8a; }
.cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
.card { background: #0a0a0a; border: 1px solid #2a2a2a; padding: 10px; display: flex; flex-direction: column; gap: 6px; }
.card span { color: #888; font-size: 11px; }
.card strong { font-size: 16px; color: #fff; }
.costs h4 { margin: 16px 0 6px; font-size: 12px; letter-spacing: 1px; text-transform: uppercase; color: #bbb; }
.runs { list-style: none; margin: 0; padding: 0; }
.runs li { padding: 8px 0; border-bottom: 1px solid #222; }
.run-top { display: flex; justify-content: space-between; gap: 8px; }
.run-id { overflow-wrap: anywhere; }
.run-meta, .run-stages { color: #888; margin-top: 2px; overflow-wrap: anywhere; }
.coverage { margin-top: 12px; line-height: 1.4; }
.err { color: #ff6b5b; margin: 6px 0; }
.table-wrap { margin-top: 12px; overflow-x: auto; }
table { width: 100%; border-collapse: collapse; }
th, td { text-align: left; padding: 8px 6px; border-bottom: 1px solid #222; }
th { color: #888; font-weight: 400; text-transform: uppercase; font-size: 10px; letter-spacing: 1px; }
.ok { color: #4cd07d; }
.off { color: #ff6b5b; }
.muted { color: #777; }
@media (max-width: 560px) {
  .add-form { grid-template-columns: 1fr; }
  .cards { grid-template-columns: 1fr; }
}
@media (max-width: 768px) {
  .session-badge {
    min-height: 44px;
    padding: env(safe-area-inset-top) 12px 0;
    gap: 2px 8px;
    justify-content: space-between;
  }
  .session-badge .email {
    flex: 1 1 60px;
    max-width: none;
  }
  .session-badge .link {
    min-height: 44px;
    padding: 0 6px;
    font-size: 14px;
  }
  .admin-panel { max-height: 90vh; padding: 16px; }
  .add-form input,
  .add-form select { font-size: 16px; min-height: 44px; }
  .add-form button { min-height: 44px; }
  .close { min-width: 44px; min-height: 44px; }
}
</style>
