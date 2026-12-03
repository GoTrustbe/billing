import { useState } from 'react'
import { useAuth } from '@/contexts/AuthContext'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/Card'

export function LoginPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [rememberMe, setRememberMe] = useState(false)
  const [isLoading, setIsLoading] = useState(false)
  const { login } = useAuth()

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!email.trim() || !password.trim() || !apiKey.trim()) return

    setIsLoading(true)
    try {
      await login(email.trim(), password.trim(), apiKey.trim(), rememberMe)
    } catch (error) {
      // Error is already handled in AuthContext
    } finally {
      setIsLoading(false)
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50 px-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>Inloggen</CardTitle>
          <CardDescription>
            Voer je e-mailadres, wachtwoord en API-sleutel in om in te loggen
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-4">
            <Input
              type="email"
              label="E-mailadres"
              placeholder="jouw@email.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
              autoFocus
            />
            <Input
              type="password"
              label="Wachtwoord"
              placeholder="Voer je wachtwoord in"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            <Input
              type="password"
              label="API-sleutel"
              placeholder="Voer je API-sleutel in"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              required
            />
            <div className="flex items-center">
              <input
                type="checkbox"
                id="remember"
                checked={rememberMe}
                onChange={(e) => setRememberMe(e.target.checked)}
                className="h-4 w-4 text-primary-600 focus:ring-primary-500 border-gray-300 rounded"
              />
              <label htmlFor="remember" className="ml-2 block text-sm text-gray-700">
                Onthouden op dit toestel
              </label>
            </div>
            <Button type="submit" className="w-full" isLoading={isLoading}>
              Inloggen
            </Button>
          </form>
          <p className="mt-4 text-xs text-gray-500 text-center">
            Voor beveiliging worden je gegevens niet permanent opgeslagen
          </p>
        </CardContent>
      </Card>
    </div>
  )
}


