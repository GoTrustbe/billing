import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios'

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api/v1'

// Health endpoint is at /health, not /api/v1/health
export const HEALTH_ENDPOINT = '/health'

export const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
})

// Request interceptor: inject token or API key
api.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const token = getAuthToken()
    const devApiKey = sessionStorage.getItem('dev_api_key')
    
    if (config.headers) {
      // If we have a JWT token, use Bearer auth
      if (token && token.length > 50) {
        // JWT tokens are longer than API keys (typical JWT is 200+ chars)
        config.headers.Authorization = `Bearer ${token}`
      } else if (devApiKey) {
        // Fallback: use API key in header (for dev mode when session endpoint doesn't exist)
        config.headers['X-API-Key'] = devApiKey
      } else if (token) {
        // If token looks like API key, use X-API-Key header
        config.headers['X-API-Key'] = token
      }
    }
    return config
  },
  (error) => {
    return Promise.reject(error)
  }
)

// Response interceptor: handle 401
api.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      // Token expired or invalid
      clearAuthToken()
      if (window.location.pathname !== '/login') {
        window.location.href = '/login'
      }
    }
    return Promise.reject(error)
  }
)

// Token management
const TOKEN_KEY = 'auth_token'
const TOKEN_EXPIRY_KEY = 'auth_token_expiry'

export function setAuthToken(token: string, expiresAt: string): void {
  sessionStorage.setItem(TOKEN_KEY, token)
  sessionStorage.setItem(TOKEN_EXPIRY_KEY, expiresAt)
}

export function getAuthToken(): string | null {
  const token = sessionStorage.getItem(TOKEN_KEY)
  const expiry = sessionStorage.getItem(TOKEN_EXPIRY_KEY)
  
  if (!token || !expiry) {
    return null
  }
  
  // Check if token is expired
  if (new Date(expiry) < new Date()) {
    clearAuthToken()
    return null
  }
  
  return token
}

export function clearAuthToken(): void {
  sessionStorage.removeItem(TOKEN_KEY)
  sessionStorage.removeItem(TOKEN_EXPIRY_KEY)
}

export function isTokenExpired(): boolean {
  const expiry = sessionStorage.getItem(TOKEN_EXPIRY_KEY)
  if (!expiry) return true
  return new Date(expiry) < new Date()
}

