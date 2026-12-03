import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { Button } from '../ui/Button'

export function Topbar() {
  const { user, logout, isAdmin } = useAuth()
  const { selectedIssuerId, setSelectedIssuerId, issuers, isLoading, selectedIssuer } = useIssuer()

  return (
    <header className="bg-white border-b border-gray-200 px-6 py-4 flex items-center justify-between">
      <div className="flex-1">
        {/* Global search placeholder */}
      </div>
      <div className="flex items-center gap-4">
        {/* Issuer selector for admin */}
        {isAdmin && (
          <div className="flex items-center gap-2">
            <label className="text-sm text-gray-600">Issuer:</label>
            {isLoading ? (
              <span className="text-sm text-gray-400">Laden...</span>
            ) : (
              <select
                value={selectedIssuerId || ''}
                onChange={(e) => setSelectedIssuerId(e.target.value || null)}
                className="flex h-9 rounded-md border border-gray-300 bg-white px-3 py-1 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
              >
                <option value="">-- Selecteer issuer --</option>
                {issuers.map((issuer) => (
                  <option key={issuer.id} value={issuer.id}>
                    {issuer.trade_name || issuer.legal_name}
                  </option>
                ))}
              </select>
            )}
          </div>
        )}
        {!isAdmin && selectedIssuer && (
          <span className="text-sm text-gray-600">
            {selectedIssuer.trade_name || selectedIssuer.legal_name}
          </span>
        )}
        <span className="text-sm text-gray-600">
          {user?.role === 'admin' ? 'Admin' : 'Client'}
        </span>
        <Button variant="ghost" size="sm" onClick={logout}>
          Uitloggen
        </Button>
      </div>
    </header>
  )
}

