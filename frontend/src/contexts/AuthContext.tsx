import { createContext, useContext, useState, useEffect, ReactNode } from 'react'
import { useNavigate, Navigate } from 'react-router-dom'
import { createSession, getMe, logout as authLogout, isAuthenticated } from '@/services/authService'
import type { User } from '@/types'

// Simple toast function (will be replaced by actual toast context)
let showToastFn = (type: string, message: string) => {
  // For now, just log. ToastProvider will override this
  console.log(`[${type.toUpperCase()}] ${message}`)
}

// Global toast setter (set by ToastProvider)
export function setGlobalToast(toast: { showToast: (type: 'success' | 'error' | 'info' | 'warning' | string, message: string) => void }) {
  showToastFn = (type: string, message: string) => {
    toast.showToast(type as any, message)
  }
}

function showToast(type: string, message: string) {
  showToastFn(type, message)
}

interface AuthContextType {
  user: User | null
  isLoading: boolean
  login: (email: string, password: string, apiKey: string, rememberMe: boolean) => Promise<void>
  logout: () => void
  isAdmin: boolean
}

const AuthContext = createContext<AuthContextType | undefined>(undefined)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const navigate = useNavigate()

  useEffect(() => {
    // Check if user is authenticated on mount
    if (isAuthenticated()) {
      loadUser()
    } else {
      setIsLoading(false)
    }
  }, [])

  async function loadUser() {
    try {
      const userData = await getMe()
      setUser(userData)
    } catch (error) {
      console.error('Failed to load user:', error)
      authLogout()
    } finally {
      setIsLoading(false)
    }
  }

  async function login(email: string, password: string, apiKey: string, rememberMe: boolean) {
    try {
      setIsLoading(true)
      await createSession(email, password, apiKey, rememberMe)
      
      // Load user data
      const userData = await getMe()
      setUser(userData)
      
      showToast('success', 'Succesvol ingelogd')
      navigate('/')
    } catch (error: any) {
      const message = error.response?.data?.detail || 'Ongeldige inloggegevens'
      showToast('error', message)
      throw error
    } finally {
      setIsLoading(false)
    }
  }

  function logout() {
    authLogout()
    setUser(null)
    showToast('info', 'Uitgelogd')
  }

  const isAdmin = user?.role === 'admin'

  return (
    <AuthContext.Provider value={{ user, isLoading, login, logout, isAdmin }}>
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuth must be used within AuthProvider')
  }
  return context
}

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isLoading } = useAuth()
  const authenticated = isAuthenticated()

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-primary-600"></div>
      </div>
    )
  }

  if (!authenticated) {
    return <Navigate to="/login" replace />
  }

  return <>{children}</>
}

