import service from './index'

export const getMe = () => service({ url: '/api/auth/me', method: 'get' })

export const login = (email, password) =>
  service({ url: '/api/auth/login', method: 'post', data: { email, password } })

export const activate = (email, password) =>
  service({ url: '/api/auth/activate', method: 'post', data: { email, password } })

export const logout = () => service({ url: '/api/auth/logout', method: 'post' })

export const listUsers = () => service({ url: '/api/auth/admin/users', method: 'get' })

export const upsertUser = (data) =>
  service({ url: '/api/auth/admin/users', method: 'post', data })

export const register = (email, password) =>
  service({ url: '/api/auth/register', method: 'post', data: { email, password } })

export const getAdminCosts = () => service({ url: '/api/auth/admin/costs', method: 'get' })
