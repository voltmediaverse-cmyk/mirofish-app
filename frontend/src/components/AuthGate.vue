<template>
  <div class="auth-screen">
    <div class="auth-card">
      <div class="brand">MIROFISH</div>
      <p class="subtitle">Motor de inteligencia colectiva · Acceso de suscriptores</p>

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
      </div>

      <p v-if="mode === 'activate'" class="hint">
        ¿Acabás de pagar? Ingresá el <strong>mismo email</strong> que usaste en el checkout y elegí tu contraseña
        (mínimo 8 caracteres).
      </p>

      <form class="form" @submit.prevent="submit">
        <label>
          <span>Email</span>
          <input v-model.trim="email" type="email" autocomplete="email" required placeholder="tu@email.com" />
        </label>
        <label>
          <span>{{ mode === 'activate' ? 'Elegí una contraseña' : 'Contraseña' }}</span>
          <input
            v-model="password"
            type="password"
            :autocomplete="mode === 'activate' ? 'new-password' : 'current-password'"
            :minlength="mode === 'activate' ? 8 : undefined"
            required
            placeholder="••••••••"
          />
        </label>
        <label v-if="mode === 'activate'">
          <span>Repetí la contraseña</span>
          <input v-model="password2" type="password" autocomplete="new-password" minlength="8" required placeholder="••••••••" />
        </label>

        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="serverError" class="error" role="alert">{{ serverError }}</p>

        <button class="submit" type="submit" :disabled="busy">
          <span v-if="busy">Procesando…</span>
          <span v-else>{{ mode === 'activate' ? 'Activar y entrar' : 'Entrar' }}</span>
        </button>
      </form>

      <p class="footer">
        <template v-if="mode === 'login'">
          ¿Primera vez después de pagar?
          <a href="#" @click.prevent="switchMode('activate')">Activá tu suscripción</a>
        </template>
        <template v-else>
          ¿Ya tenés contraseña? <a href="#" @click.prevent="switchMode('login')">Iniciá sesión</a>
        </template>
      </p>
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { login, activate } from '../store/auth'

defineProps({ serverError: { type: String, default: '' } })

const mode = ref('login')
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
  if (mode.value === 'activate') {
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
  background: radial-gradient(circle at 20% 10%, #1f1f1f 0%, #0a0a0a 55%, #000 100%);
  color: #f2f2f2;
}
.auth-card {
  width: 100%;
  max-width: 420px;
  background: #111;
  border: 1px solid #2a2a2a;
  padding: 36px 32px 28px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.6);
}
.brand {
  font-weight: 800;
  letter-spacing: 4px;
  font-size: 22px;
}
.subtitle {
  margin-top: 6px;
  color: #8a8a8a;
  font-size: 12px;
}
.tabs {
  display: grid;
  grid-template-columns: 1fr 1fr;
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
  background: #ff4500;
  color: #fff;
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
  border-color: #ff4500;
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
.footer a {
  color: #ff7a45;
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
