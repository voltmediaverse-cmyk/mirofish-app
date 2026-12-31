<template>
  <div class="auth-screen">
    <div class="auth-card">
      <div class="brand">ENSAYIA</div>
      <p class="subtitle">
        {{ mode === 'activate' ? 'Activá tu suscripción a Ensayia' : mode === 'register' ? 'Creá tu cuenta gratis y probá 1 simulación' : 'Iniciá sesión para entrar a Ensayia' }}
      </p>

      <div class="tabs" role="tablist">
        <button
          type="button"
          role="tab"
          :class="{ active: mode === 'login' }"
          :aria-selected="mode === 'login'"
          @click="switchMode('login')"
        >Iniciar sesión</button>
        <button
          type="button"
          role="tab"
          :class="{ active: mode === 'activate' }"
          :aria-selected="mode === 'activate'"
          @click="switchMode('activate')"
        >Activar suscripción</button>
        <button
          type="button"
          role="tab"
          :class="{ active: mode === 'register' }"
          :aria-selected="mode === 'register'"
          @click="switchMode('register')"
        >Crear cuenta gratis</button>
      </div>

      <p v-if="mode === 'activate'" class="hint">
        ¿Acabás de pagar tu suscripción a <strong>Ensayia</strong>? Ingresá el <strong>mismo email</strong> que usaste en el checkout y elegí tu contraseña
        (mínimo 8 caracteres).
      </p>

      <form class="form" @submit.prevent="submit">
        <label>
          <span>Email</span>
          <input v-model.trim="email" type="email" autocomplete="email" required placeholder="tu@email.com" />
        </label>
        <label>
          <span>{{ mode === 'activate' || mode === 'register' ? 'Elegí una contraseña' : 'Contraseña' }}</span>
          <input
            v-model="password"
            type="password"
            :autocomplete="mode === 'activate' || mode === 'register' ? 'new-password' : 'current-password'"
            :minlength="mode === 'activate' || mode === 'register' ? 8 : undefined"
            required
            placeholder="••••••••"
          />
        </label>
        <label v-if="mode === 'activate' || mode === 'register'">
          <span>Repetí la contraseña</span>
          <input v-model="password2" type="password" autocomplete="new-password" minlength="8" required placeholder="••••••••" />
        </label>

        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="serverError" class="error" role="alert">{{ serverError }}</p>

        <button class="submit" type="submit" :disabled="busy">
          <span v-if="busy">Procesando…</span>
          <span v-else>{{ mode === 'activate' ? 'Activar y entrar' : mode === 'register' ? 'Crear cuenta gratis' : 'Entrar' }}</span>
        </button>
      </form>

      <p class="footer">
        <template v-if="mode === 'login'">
          ¿Primera vez en Ensayia después de pagar?
          <a href="#" @click.prevent="switchMode('activate')">Activá tu suscripción</a>
        </template>
        <template v-else-if="mode === 'register'">
          ¿Ya tenés cuenta? <a href="#" @click.prevent="switchMode('login')">Iniciá sesión</a>
        </template>
        <template v-else>
          ¿Ya tenés contraseña? <a href="#" @click.prevent="switchMode('login')">Iniciá sesión</a>
        </template>
      </p>

      <p class="plans">
        ¿Querés probar Ensayia gratis? <a href="#" @click.prevent="switchMode('register')">Creá tu cuenta</a> ·
        <a href="https://ensayia.com/#precios">Conocé los planes de Ensayia</a>
      </p>
      <footer class="attribution">
        <a href="https://github.com/voltmediaverse-cmyk/mirofish-app" target="_blank" rel="noopener noreferrer">{{ $t('branding.poweredBy') }}</a>
      </footer>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { login, activate, register } from '../store/auth'

defineProps({ serverError: { type: String, default: '' } })

// Permite abrir directo una pestaña, p. ej. desde la landing: https://app.ensayia.com/?mode=register
function initialMode() {
  try {
    const requested = new URLSearchParams(window.location.search).get('mode')
    if (requested === 'register' || requested === 'activate') return requested
  } catch {
    // ignorar
  }
  return 'login'
}

const mode = ref(initialMode())
const email = ref('')
const password = ref('')
const password2 = ref('')
const error = ref('')
const busy = ref(false)

function switchMode(next) {
  mode.value = next
  error.value = ''
  password.value = ''
  password2.value = ''
}

async function submit() {
  error.value = ''
  if (mode.value === 'activate' || mode.value === 'register') {
    if (password.value.length < 8) {
      error.value = 'La contraseña debe tener al menos 8 caracteres.'
      return
    }
    if (password.value !== password2.value) {
      error.value = 'Las contraseñas no coinciden.'
      return
    }
  }
  busy.value = true
  try {
    if (mode.value === 'activate') {
      await activate(email.value, password.value)
    } else if (mode.value === 'register') {
      await register(email.value, password.value)
    } else {
      await login(email.value, password.value)
    }
  } catch (err) {
    const code = err?.response?.data?.code
    if (code === 'activation_required') {
      mode.value = 'activate'
    } else if (code === 'already_activated') {
      mode.value = 'login'
    }
    error.value = err?.message || 'No se pudo completar la operación.'
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.auth-screen {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: radial-gradient(circle at 20% 10%, #0a2433 0%, #071c28 35%, #031018 100%);
  color: #f2f2f2;
}
.auth-card {
  width: 100%;
  max-width: 420px;
  background: #071c28;
  border: 1px solid rgba(125, 211, 252, 0.18);
  border-radius: 18px;
  padding: 36px 32px 28px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.6);
}
.brand {
  color: #67e8f9;
  font-family: 'Space Grotesk', 'Inter', sans-serif;
  font-weight: 700;
  letter-spacing: 3px;
  font-size: 22px;
}
.subtitle {
  margin-top: 6px;
  color: #8a8a8a;
  font-size: 12px;
}
.tabs {
  display: grid;
  grid-template-columns: 1fr 1fr 1fr;
  margin: 28px 0 18px;
  border: 1px solid #2a2a2a;
}
.tabs button {
  background: transparent;
  color: #9a9a9a;
  border: none;
  padding: 10px 8px;
  font-size: 12px;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}
.tabs button.active {
  background: #22d3ee;
  color: #03202b;
  font-weight: 700;
}
.hint {
  font-size: 12px;
  line-height: 1.6;
  color: #b5b5b5;
  margin-bottom: 14px;
}
.form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
label {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 11px;
  color: #9a9a9a;
  text-transform: uppercase;
  letter-spacing: 1px;
}
input {
  background: #0a0a0a;
  border: 1px solid #333;
  color: #f2f2f2;
  padding: 11px 12px;
  font-family: inherit;
  font-size: 14px;
  outline: none;
}
input:focus {
  border-color: #22d3ee;
}
.error {
  color: #ff6b5b;
  font-size: 12px;
  line-height: 1.5;
}
.submit {
  margin-top: 4px;
  background: #f2f2f2;
  color: #000;
  border: none;
  padding: 12px;
  font-weight: 700;
  font-size: 13px;
  letter-spacing: 1px;
  cursor: pointer;
}
.submit:disabled {
  opacity: 0.6;
  cursor: wait;
}
.footer {
  margin-top: 18px;
  font-size: 12px;
  color: #8a8a8a;
}
.footer a,
.plans a {
  color: #67e8f9;
}
.plans {
  margin-top: 10px;
  font-size: 12px;
  line-height: 1.6;
  color: #b7cdd8;
}
.attribution {
  margin-top: 22px;
  padding-top: 16px;
  border-top: 1px solid rgba(125, 211, 252, 0.18);
  text-align: center;
  font-size: 11px;
}
.attribution a {
  color: #9fb8c4;
  text-decoration: none;
}
.attribution a:hover {
  text-decoration: underline;
}
@media (max-width: 768px) {
  .auth-screen {
    padding: 16px;
    align-items: flex-start;
    padding-top: 10vh;
  }
  .auth-card {
    padding: 28px 20px 22px;
  }
  .tabs button {
    min-height: 44px;
    font-size: 14px;
  }
  input,
  button {
    min-height: 44px;
    font-size: 16px;
  }
  .hint {
    font-size: 14px;
  }
}
</style>
