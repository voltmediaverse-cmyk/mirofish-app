import { reactive } from 'vue'
import * as authApi from '../api/auth'

export const authState = reactive({
  loading: true,
  authenticated: false,
  authDisabled: false,
  user: null,
  error: ''
})

function apply(res) {
  authState.authenticated = !!res?.authenticated && res?.has_access !== false
  authState.authDisabled = !!res?.auth_disabled
  authState.user = res?.user || null
}

export async function refreshSession() {
  try {
    apply(await authApi.getMe())
    authState.error = ''
  } catch (err) {
    authState.authenticated = false
    authState.user = null
    authState.error = 'No se pudo conectar con el servidor.'
  } finally {
    authState.loading = false
  }
}

export async function login(email, password) {
  apply(await authApi.login(email, password))
}

export async function activate(email, password) {
  apply(await authApi.activate(email, password))
}

export async function register(email, password) {
  apply(await authApi.register(email, password))
}

export async function logout() {
  try {
    await authApi.logout()
  } finally {
    authState.authenticated = false
    authState.user = null
  }
}

export function onAuthRequired() {
  if (!authState.authDisabled) {
    authState.authenticated = false
    authState.user = null
  }
}
