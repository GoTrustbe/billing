import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { listAPIClients, createAPIClient, regenerateAPIClientKey, getAPIClientKey, type APIClientCreateResponse } from '@/services/issuersService'
import { Card, CardContent } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Modal } from '@/components/ui/Modal'
import { formatDateNL } from '@/utils/format'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { useToast } from '@/components/ui/Toast'

// Generate a secure random API key (similar to secrets.token_urlsafe(32))
function generateAPIKey(): string {
  // Generate 32 random bytes and convert to base64url (URL-safe)
  const array = new Uint8Array(32)
  crypto.getRandomValues(array)
  // Convert to base64url (URL-safe base64)
  return btoa(String.fromCharCode(...array))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=/g, '')
    .substring(0, 43) // ~43 characters for 32 bytes in base64url
}

const platformCodeSchema = z.object({
  name: z.string().min(1, 'Naam is verplicht'),
  platform_code: z.string().min(1, 'Platform code is verplicht').regex(/^[A-Z0-9_-]+$/, 'Platform code mag alleen hoofdletters, cijfers, underscores en streepjes bevatten'),
  api_key: z.string().min(1, 'API key is verplicht'),
})

type PlatformCodeFormData = z.infer<typeof platformCodeSchema>

export function PlatformCodesPage() {
  const { user, isAdmin } = useAuth()
  const { selectedIssuerId } = useIssuer()
  const { showToast } = useToast()
  const issuerId = isAdmin ? selectedIssuerId || '' : user?.issuer_id || ''
  
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false)
  const [regeneratingClientId, setRegeneratingClientId] = useState<string | null>(null)
  const [regeneratedKey, setRegeneratedKey] = useState<string | null>(null)
  const [viewingKeyClientId, setViewingKeyClientId] = useState<string | null>(null)
  const [viewedKey, setViewedKey] = useState<string | null>(null)
  const queryClient = useQueryClient()
  
  const { data: apiClients = [], isLoading } = useQuery({
    queryKey: ['api-clients', issuerId],
    queryFn: () => listAPIClients(issuerId),
    enabled: !!issuerId && isAdmin,
  })
  
  const createMutation = useMutation({
    mutationFn: (data: { name: string; platform_code: string; api_key: string }) => 
      createAPIClient(issuerId, data),
    onSuccess: (data: APIClientCreateResponse) => {
      queryClient.invalidateQueries({ queryKey: ['api-clients', issuerId] })
      queryClient.invalidateQueries({ queryKey: ['api-clients'] })
      setIsCreateModalOpen(false)
      reset()
      showToast('success', `Platform code aangemaakt. API Key: ${data.api_key}`)
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij aanmaken platform code')
    },
  })
  
  const regenerateMutation = useMutation({
    mutationFn: regenerateAPIClientKey,
    onSuccess: (data: APIClientCreateResponse) => {
      queryClient.invalidateQueries({ queryKey: ['api-clients', issuerId] })
      setRegeneratingClientId(null)
      setRegeneratedKey(data.api_key)
      showToast('success', 'API key opnieuw gegenereerd')
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij regenereren API key')
      setRegeneratingClientId(null)
    },
  })
  
  const viewKeyMutation = useMutation({
    mutationFn: getAPIClientKey,
    onSuccess: (data: APIClientCreateResponse) => {
      setViewedKey(data.api_key)
      setViewingKeyClientId(data.id)
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij ophalen API key')
      setViewingKeyClientId(null)
    },
  })
  
  const handleRegenerate = (clientId: string) => {
    if (confirm('Weet je zeker dat je de API key wilt regenereren? De oude key werkt dan niet meer.')) {
      setRegeneratingClientId(clientId)
      regenerateMutation.mutate(clientId)
    }
  }
  
  const handleViewKey = (clientId: string) => {
    setViewingKeyClientId(clientId)
    viewKeyMutation.mutate(clientId)
  }
  
  const { register, handleSubmit, formState: { errors }, reset, setValue } = useForm<PlatformCodeFormData>({
    resolver: zodResolver(platformCodeSchema),
    defaultValues: {
      name: '',
      platform_code: '',
      api_key: '',
    },
  })
  
  const onSubmit = (data: PlatformCodeFormData) => {
    createMutation.mutate({
      name: data.name,
      platform_code: data.platform_code.toUpperCase(),
      api_key: data.api_key,
    })
  }
  
  const handleCloseModal = () => {
    setIsCreateModalOpen(false)
    reset()
  }
  
  if (!isAdmin) {
    return (
      <div className="flex items-center justify-center h-64">
        <p className="text-gray-500">Alleen beheerders kunnen platform codes beheren</p>
      </div>
    )
  }
  
  if (!issuerId) {
    return (
      <div className="flex items-center justify-center h-64">
        <p className="text-gray-500">Selecteer eerst een issuer</p>
      </div>
    )
  }
  
  return (
    <div className="space-y-6">
      <div className="flex justify-between items-center">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Platform Codes</h1>
          <p className="text-sm text-gray-500 mt-1">
            Beheer platform codes voor factuurnummering per platform
          </p>
        </div>
        <Button onClick={() => setIsCreateModalOpen(true)}>
          + Nieuw platform code
        </Button>
      </div>
      
      <Card>
        <CardContent className="p-6">
          {isLoading ? (
            <div className="text-center py-8 text-gray-500">Laden...</div>
          ) : apiClients.length === 0 ? (
            <div className="text-center py-8 text-gray-500">
              Geen platform codes gevonden. Maak je eerste platform code aan.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-gray-200">
                    <th className="text-left py-3 px-4 font-semibold text-gray-700">Naam</th>
                    <th className="text-left py-3 px-4 font-semibold text-gray-700">Platform Code</th>
                    <th className="text-center py-3 px-4 font-semibold text-gray-700">Status</th>
                    <th className="text-left py-3 px-4 font-semibold text-gray-700">Aangemaakt</th>
                    <th className="text-right py-3 px-4 font-semibold text-gray-700">Acties</th>
                  </tr>
                </thead>
                <tbody>
                  {apiClients.map((client) => (
                    <tr key={client.id} className="border-b border-gray-100 hover:bg-gray-50">
                      <td className="py-3 px-4">{client.name}</td>
                      <td className="py-3 px-4 font-mono text-sm font-semibold">{client.platform_code}</td>
                      <td className="py-3 px-4 text-center">
                        <span className={`inline-flex px-2 py-1 rounded-full text-xs font-medium ${
                          client.is_enabled
                            ? 'bg-green-100 text-green-800'
                            : 'bg-gray-100 text-gray-800'
                        }`}>
                          {client.is_enabled ? 'Actief' : 'Inactief'}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-sm text-gray-500">
                        {formatDateNL(client.created_at)}
                      </td>
                      <td className="py-3 px-4 text-right">
                        <div className="flex justify-end gap-2">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => handleViewKey(client.id)}
                            disabled={viewKeyMutation.isPending}
                          >
                            {viewKeyMutation.isPending && viewingKeyClientId === client.id ? 'Laden...' : '👁️ Toon key'}
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => handleRegenerate(client.id)}
                            disabled={regenerateMutation.isPending}
                          >
                            {regenerateMutation.isPending && regeneratingClientId === client.id ? 'Regenereren...' : '🔑 Key regenereren'}
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
      
      {/* Modal to show API key (from view or regenerate) */}
      <Modal
        isOpen={!!regeneratedKey || !!viewedKey}
        onClose={() => {
          setRegeneratedKey(null)
          setViewedKey(null)
          setRegeneratingClientId(null)
          setViewingKeyClientId(null)
        }}
        title={regeneratedKey ? "Nieuwe API Key gegenereerd" : "API Key"}
      >
        <div className="space-y-4">
          {regeneratedKey && (
            <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-4">
              <p className="text-sm text-yellow-800 font-semibold mb-2">
                ⚠️ Belangrijk: Bewaar deze API key nu!
              </p>
              <p className="text-sm text-yellow-800">
                Deze key wordt alleen nu getoond. De oude API key werkt niet meer. Update alle systemen die deze key gebruiken.
              </p>
            </div>
          )}
          
          {viewedKey && (
            <div className="bg-blue-50 border border-blue-200 rounded-lg p-4">
              <p className="text-sm text-blue-800 font-semibold mb-2">
                ℹ️ API Key
              </p>
              <p className="text-sm text-blue-800">
                Dit is de huidige API key voor dit platform. Bewaar deze veilig.
              </p>
            </div>
          )}
          
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              {regeneratedKey ? 'Nieuwe API Key' : 'API Key'}
            </label>
            <div className="flex gap-2">
              <Input
                value={regeneratedKey || viewedKey || ''}
                readOnly
                className="flex-1 font-mono text-sm bg-gray-50"
              />
              <Button
                variant="outline"
                onClick={() => {
                  const keyToCopy = regeneratedKey || viewedKey
                  if (keyToCopy) {
                    navigator.clipboard.writeText(keyToCopy)
                    showToast('success', 'API key gekopieerd naar klembord')
                  }
                }}
              >
                📋 Kopieer
              </Button>
            </div>
          </div>
          
          <div className="flex justify-end pt-4">
            <Button onClick={() => {
              setRegeneratedKey(null)
              setViewedKey(null)
              setRegeneratingClientId(null)
              setViewingKeyClientId(null)
            }}>
              Sluiten
            </Button>
          </div>
        </div>
      </Modal>
      
      <Modal
        isOpen={isCreateModalOpen}
        onClose={handleCloseModal}
        title="Nieuw platform code"
      >
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Naam <span className="text-red-500">*</span>
            </label>
            <Input
              {...register('name')}
              error={errors.name?.message}
              placeholder="bijv. Samen Veilig Platform"
            />
            <p className="mt-1 text-xs text-gray-500">
              Beschrijvende naam voor dit platform
            </p>
          </div>
          
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Platform Code <span className="text-red-500">*</span>
            </label>
            <Input
              {...register('platform_code')}
              error={errors.platform_code?.message}
              placeholder="bijv. SAMENVEILIG"
              className="uppercase"
              onChange={(e) => {
                e.target.value = e.target.value.toUpperCase()
                register('platform_code').onChange(e)
              }}
            />
            <p className="mt-1 text-xs text-gray-500">
              Unieke code voor dit platform (alleen hoofdletters, cijfers, underscores en streepjes)
            </p>
          </div>
          
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              API Key <span className="text-red-500">*</span>
            </label>
            <div className="flex gap-2">
              <Input
                type="text"
                {...register('api_key')}
                error={errors.api_key?.message}
                placeholder="Genereer een veilige API key"
                className="flex-1 font-mono text-sm"
              />
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  const newKey = generateAPIKey()
                  setValue('api_key', newKey)
                }}
              >
                🔑 Genereren
              </Button>
            </div>
            <p className="mt-1 text-xs text-gray-500">
              Deze API key wordt gebruikt voor authenticatie. Bewaar deze veilig - hij wordt alleen bij aanmaak getoond.
            </p>
          </div>
          
          <div className="bg-blue-50 border border-blue-200 rounded-lg p-4">
            <p className="text-sm text-blue-800">
              <strong>Let op:</strong> De API key wordt alleen bij aanmaak getoond. Zorg dat je deze veilig bewaart.
            </p>
          </div>
          
          <div className="flex justify-end gap-2 pt-4">
            <Button type="button" variant="outline" onClick={handleCloseModal}>
              Annuleren
            </Button>
            <Button type="submit" disabled={createMutation.isPending}>
              {createMutation.isPending ? 'Aanmaken...' : 'Aanmaken'}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

