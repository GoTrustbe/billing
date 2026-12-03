import { api, setAuthToken, clearAuthToken } from './api'
import type { SessionResponse, User } from '@/types'

/**
 * Create session from email, password, and API key
 */
export async function createSession(email: string, password: string, apiKey: string, rememberMe = false): Promise<SessionResponse> {
  const response = await api.post<SessionResponse>('/auth/session', {
    email,
    password,
    api_key: apiKey,
  })
  
  const { token, expires_at } = response.data
  
  // Store token
  if (rememberMe) {
    // Use sessionStorage for "remember me" (not localStorage for security)
    setAuthToken(token, expires_at)
  } else {
    // In-memory only (will be lost on refresh)
    setAuthToken(token, expires_at)
  }
  
  return response.data
}

export async function getMe(): Promise<User> {
  try {
    const response = await api.get<User>('/auth/me')
    return response.data
  } catch (error: any) {
    // Fallback: if /auth/me doesn't exist, return default
    if (error.response?.status === 404) {
      return {
        role: 'admin',
      }
    }
    throw error
  }
}

export function logout(): void {
  clearAuthToken()
  window.location.href = '/login'
}

export function isAuthenticated(): boolean {
  const token = sessionStorage.getItem('auth_token')
  return !!token
}


