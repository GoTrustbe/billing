import { createContext, useContext, useState, useEffect, ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from './AuthContext'
import { listIssuers } from '@/services/issuersService'
import type { Issuer } from '@/types'

interface IssuerContextType {
  selectedIssuerId: string | null
  setSelectedIssuerId: (issuerId: string | null) => void
  issuers: Issuer[]
  isLoading: boolean
  selectedIssuer: Issuer | null
}

const IssuerContext = createContext<IssuerContextType | undefined>(undefined)

const SELECTED_ISSUER_KEY = 'selected_issuer_id'

export function IssuerProvider({ children }: { children: ReactNode }) {
  const { user, isAdmin } = useAuth()
  const [selectedIssuerId, setSelectedIssuerId] = useState<string | null>(
    () => localStorage.getItem(SELECTED_ISSUER_KEY)
  )

  const { data: issuers = [], isLoading } = useQuery({
    queryKey: ['issuers'],
    queryFn: listIssuers,
    enabled: isAdmin,
  })

  // Client: pin selection to the user's own issuer.
  useEffect(() => {
    if (!isAdmin && user?.issuer_id) {
      setSelectedIssuerId(user.issuer_id)
    }
  }, [isAdmin, user?.issuer_id])

  // Admin: validate the persisted selection against the loaded list.
  // Falls back to the first issuer when the stored id is missing or stale.
  useEffect(() => {
    if (!isAdmin || issuers.length === 0) return
    setSelectedIssuerId((current) =>
      current && issuers.some((i) => i.id === current) ? current : issuers[0].id
    )
  }, [isAdmin, issuers])

  useEffect(() => {
    if (selectedIssuerId) {
      localStorage.setItem(SELECTED_ISSUER_KEY, selectedIssuerId)
    } else {
      localStorage.removeItem(SELECTED_ISSUER_KEY)
    }
  }, [selectedIssuerId])

  const selectedIssuer = issuers.find((i) => i.id === selectedIssuerId) || null

  return (
    <IssuerContext.Provider
      value={{
        selectedIssuerId,
        setSelectedIssuerId,
        issuers,
        isLoading,
        selectedIssuer,
      }}
    >
      {children}
    </IssuerContext.Provider>
  )
}

export function useIssuer() {
  const context = useContext(IssuerContext)
  if (!context) {
    throw new Error('useIssuer must be used within IssuerProvider')
  }
  return context
}
