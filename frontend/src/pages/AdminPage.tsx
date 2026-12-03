import { useState, useEffect } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'
import { useAuth } from '@/contexts/AuthContext'
import { Navigate } from 'react-router-dom'
import { listIssuers, createIssuer, updateIssuer, resetSequences, registerMaventaWebhook } from '@/services/issuersService'
import { useToast } from '@/components/ui/Toast'
import { useIssuer } from '@/contexts/IssuerContext'
import type { Issuer } from '@/types'

const issuerSchema = z.object({
  legal_name: z.string().min(1, 'Bedrijfsnaam is verplicht'),
  trade_name: z.string().optional(),
  address_street: z.string().min(1, 'Straat is verplicht'),
  address_city: z.string().min(1, 'Stad is verplicht'),
  address_postal_code: z.string().min(1, 'Postcode is verplicht'),
  address_country_code: z.string().length(2, 'Landcode moet 2 karakters zijn').default('BE'),
  vat_number: z.string().optional(),
  bank_iban: z.string().optional(),
  bank_bic: z.string().optional(),
  bank_name: z.string().optional(),
  invoice_prefix: z.string().min(1, 'Prefix is verplicht').max(50, 'Prefix mag maximaal 50 karakters zijn').default('GT'),
  invoice_sequence_scope: z.enum(['YEARLY', 'GLOBAL']).default('YEARLY'),
  peppol_participant_id: z.string().optional(),
  peppol_endpoint_id: z.string().optional(),
  maventa_company_uuid: z.string().optional(),
  maventa_api_key_encrypted: z.string().optional(),
})

type IssuerFormData = z.infer<typeof issuerSchema>

export function AdminPage() {
  const { isAdmin } = useAuth()
  const { setSelectedIssuerId } = useIssuer()
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false)
  const [editingIssuer, setEditingIssuer] = useState<Issuer | null>(null)
  const [resettingIssuer, setResettingIssuer] = useState<Issuer | null>(null)
  const [registeringWebhookIssuer, setRegisteringWebhookIssuer] = useState<Issuer | null>(null)
  const queryClient = useQueryClient()
  const { showToast } = useToast()

  const { data: issuers = [], isLoading } = useQuery({
    queryKey: ['issuers'],
    queryFn: listIssuers,
    enabled: isAdmin,
  })

  const { register, handleSubmit, formState: { errors }, reset, setValue, watch } = useForm<IssuerFormData>({
    resolver: zodResolver(issuerSchema),
    defaultValues: {
      address_country_code: 'BE',
      invoice_prefix: 'GT',
      invoice_sequence_scope: 'YEARLY',
    },
  })

  const vatNumber = watch('vat_number')
  const countryCode = watch('address_country_code')
  const currentPeppolId = watch('peppol_participant_id')

  // Auto-generate Peppol Participant ID from VAT number and country code (same logic as customers)
  useEffect(() => {
    if (vatNumber && countryCode && !currentPeppolId) {
      let cleanVat = vatNumber.trim().toUpperCase()
      // Remove country code if already present
      if (cleanVat.startsWith(countryCode)) {
        cleanVat = cleanVat.substring(countryCode.length)
      }
      // Format: 0208:BE0123456789 (scheme 0208 = GLN/VAT)
      const peppolId = `0208:${countryCode}${cleanVat}`
      setValue('peppol_participant_id', peppolId, { shouldValidate: false })
    }
  }, [vatNumber, countryCode, currentPeppolId, setValue])

  const createMutation = useMutation({
    mutationFn: (data: IssuerFormData) => createIssuer(data),
    onSuccess: (issuer) => {
      queryClient.invalidateQueries({ queryKey: ['issuers'] })
      showToast('success', 'Issuer succesvol aangemaakt')
      setIsCreateModalOpen(false)
      reset()
      // Auto-select the new issuer
      setSelectedIssuerId(issuer.id)
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij aanmaken issuer')
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<IssuerFormData> }) => 
      updateIssuer(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['issuers'] })
      showToast('success', 'Issuer succesvol bijgewerkt')
      setEditingIssuer(null)
      reset()
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij bijwerken issuer')
    },
  })

  const resetSequencesMutation = useMutation({
    mutationFn: (issuerId: string) => resetSequences(issuerId),
    onSuccess: (data) => {
      showToast('success', `Sequence nummers gereset (${data.reset_count} sequence(s))`)
      setResettingIssuer(null)
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij resetten sequence nummers')
    },
  })

  const registerWebhookMutation = useMutation({
    mutationFn: (issuerId: string) => registerMaventaWebhook(issuerId),
    onSuccess: (data) => {
      showToast('success', `Webhook geregistreerd: ${data.webhook_url}`)
      setRegisteringWebhookIssuer(null)
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij registreren webhook')
    },
  })

  const onSubmit = (data: IssuerFormData) => {
    if (editingIssuer) {
      updateMutation.mutate({ id: editingIssuer.id, data })
    } else {
      createMutation.mutate(data)
    }
  }

  const openEditModal = (issuer: Issuer) => {
    setEditingIssuer(issuer)
    setValue('legal_name', issuer.legal_name)
    setValue('trade_name', issuer.trade_name || '')
    setValue('address_street', issuer.address_street)
    setValue('address_city', issuer.address_city)
    setValue('address_postal_code', issuer.address_postal_code)
    setValue('address_country_code', issuer.address_country_code)
    setValue('vat_number', issuer.vat_number || '')
    setValue('bank_iban', issuer.bank_iban || '')
    setValue('bank_bic', issuer.bank_bic || '')
    setValue('bank_name', issuer.bank_name || '')
    setValue('invoice_prefix', issuer.invoice_prefix)
    setValue('invoice_sequence_scope', issuer.invoice_sequence_scope)
    setValue('peppol_participant_id', issuer.peppol_participant_id || '')
    setValue('peppol_endpoint_id', issuer.peppol_endpoint_id || '')
    setValue('maventa_company_uuid', issuer.maventa_company_uuid || '')
    // Maventa API key is intentionally not echoed back; admin must re-enter
    // to change it. Leave the field blank on edit; the backend keeps the
    // existing encrypted value when the field is omitted.
    setValue('maventa_api_key_encrypted', '')
  }

  if (!isAdmin) {
    return <Navigate to="/" replace />
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-gray-900">Admin Panel</h1>
        <Button onClick={() => {
          setEditingIssuer(null)
          reset()
          setIsCreateModalOpen(true)
        }}>
          Nieuwe Issuer
        </Button>
      </div>

      {/* Issuers List */}
      <Card>
        <CardHeader>
          <CardTitle>Issuers</CardTitle>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <div className="space-y-2">
              {[1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-16 w-full" />
              ))}
            </div>
          ) : issuers.length === 0 ? (
            <div className="text-center py-12 text-gray-500">
              <p>Geen issuers gevonden.</p>
              <p className="text-sm mt-2">Klik op "Nieuwe Issuer" om er een aan te maken.</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b border-gray-200">
                  <tr>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Naam</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">BTW-nummer</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Prefix</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Peppol ID</th>
                    <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase">Acties</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-200">
                  {issuers.map((issuer) => (
                    <tr key={issuer.id} className="hover:bg-gray-50">
                      <td className="px-6 py-4 whitespace-nowrap">
                        <div className="text-sm font-medium text-gray-900">
                          {issuer.trade_name || issuer.legal_name}
                        </div>
                        {issuer.trade_name && (
                          <div className="text-sm text-gray-500">{issuer.legal_name}</div>
                        )}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        {issuer.vat_number || '-'}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        {issuer.invoice_prefix}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        {issuer.peppol_participant_id || '-'}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-right text-sm">
                        <div className="flex items-center justify-end gap-2">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => openEditModal(issuer)}
                          >
                            Bewerken
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setResettingIssuer(issuer)}
                            className="text-orange-600 hover:text-orange-700"
                            title="Reset sequence nummers"
                          >
                            Reset Sequences
                          </Button>
                          {issuer.maventa_company_uuid && (
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={() => setRegisteringWebhookIssuer(issuer)}
                              className="text-blue-600 hover:text-blue-700"
                              title="Registreer Maventa webhook voor inbound invoices"
                              disabled={!issuer.maventa_configured}
                            >
                              📥 Webhook
                            </Button>
                          )}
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

      {/* Create/Edit Issuer Modal */}
      <Modal
        isOpen={isCreateModalOpen || !!editingIssuer}
        onClose={() => {
          setIsCreateModalOpen(false)
          setEditingIssuer(null)
          reset()
        }}
        title={editingIssuer ? 'Issuer bewerken' : 'Nieuwe Issuer aanmaken'}
        footer={
          <>
            <Button
              variant="ghost"
              onClick={() => {
                setIsCreateModalOpen(false)
                setEditingIssuer(null)
                reset()
              }}
            >
              Annuleren
            </Button>
            <Button
              onClick={handleSubmit(onSubmit)}
              disabled={createMutation.isPending || updateMutation.isPending}
            >
              {createMutation.isPending || updateMutation.isPending
                ? 'Opslaan...'
                : editingIssuer
                ? 'Bijwerken'
                : 'Aanmaken'}
            </Button>
          </>
        }
      >
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Input
              label="Bedrijfsnaam (juridisch)"
              {...register('legal_name')}
              error={errors.legal_name?.message}
              required
            />
            <Input
              label="Handelsnaam (optioneel)"
              {...register('trade_name')}
              error={errors.trade_name?.message}
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Adres
            </label>
            <Input
              placeholder="Straat en nummer"
              {...register('address_street')}
              error={errors.address_street?.message}
              className="mb-2"
              required
            />
            <div className="grid grid-cols-2 gap-2">
              <Input
                placeholder="Postcode"
                {...register('address_postal_code')}
                error={errors.address_postal_code?.message}
                required
              />
              <Input
                placeholder="Stad"
                {...register('address_city')}
                error={errors.address_city?.message}
                required
              />
            </div>
            <Input
              placeholder="Land (bijv. BE)"
              {...register('address_country_code')}
              error={errors.address_country_code?.message}
              className="mt-2"
              required
            />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Input
              label="BTW-nummer"
              placeholder="BE0123456789"
              {...register('vat_number')}
              error={errors.vat_number?.message}
            />
            <div>
              <Input
                label="Peppol Participant ID"
                placeholder="0208:BE0123456789 (auto gegenereerd)"
                {...register('peppol_participant_id')}
                error={errors.peppol_participant_id?.message}
              />
              <p className="mt-1 text-xs text-gray-500">
                Wordt automatisch gegenereerd uit BTW-nummer en landcode.
                <br />
                Format: <code className="text-xs">0208:BE0123456789</code> (scheme:landcode+btw)
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Input
              label="Bank IBAN"
              placeholder="BE68539007547034"
              {...register('bank_iban')}
              error={errors.bank_iban?.message}
            />
            <Input
              label="Bank BIC"
              placeholder="GKCCBEBB"
              {...register('bank_bic')}
              error={errors.bank_bic?.message}
            />
          </div>

          <Input
            label="Bank naam"
            {...register('bank_name')}
            error={errors.bank_name?.message}
          />

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Input
              label="Factuur prefix"
              placeholder="GT"
              {...register('invoice_prefix')}
              error={errors.invoice_prefix?.message}
              required
            />
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Nummering scope
              </label>
              <select
                {...register('invoice_sequence_scope')}
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
              >
                <option value="YEARLY">Jaarlijks (reset per jaar)</option>
                <option value="GLOBAL">Globaal (doorlopend)</option>
              </select>
              {errors.invoice_sequence_scope && (
                <p className="mt-1 text-sm text-red-600">
                  {errors.invoice_sequence_scope.message}
                </p>
              )}
            </div>
          </div>

          <Input
            label="Peppol Endpoint ID (optioneel)"
            {...register('peppol_endpoint_id')}
            error={errors.peppol_endpoint_id?.message}
          />

          <div className="border-t pt-4 mt-4">
            <h3 className="text-sm font-medium text-gray-700 mb-3">Maventa Configuratie (voor Peppol verzending)</h3>
            <div className="space-y-4">
              <Input
                label="Maventa Company UUID"
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                {...register('maventa_company_uuid')}
                error={errors.maventa_company_uuid?.message}
              />
              <Input
                label="Maventa API Key (User API Key)"
                type="password"
                placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                {...register('maventa_api_key_encrypted')}
                error={errors.maventa_api_key_encrypted?.message}
              />
              <p className="text-xs text-gray-500">
                Deze credentials zijn nodig om facturen via Peppol te verzenden via Maventa.
                <br />
                Zie <code className="text-xs">MAVENTA_SETUP.md</code> voor meer informatie.
              </p>
            </div>
          </div>
        </form>
      </Modal>

      {/* Reset Sequences Confirmation Modal */}
      <Modal
        isOpen={!!resettingIssuer}
        onClose={() => setResettingIssuer(null)}
        title="Sequence nummers resetten"
        footer={
          <>
            <Button variant="ghost" onClick={() => setResettingIssuer(null)}>
              Annuleren
            </Button>
            <Button
              variant="outline"
              onClick={() => resettingIssuer && resetSequencesMutation.mutate(resettingIssuer.id)}
              disabled={resetSequencesMutation.isPending}
              className="text-orange-600 hover:text-orange-700"
            >
              {resetSequencesMutation.isPending ? 'Resetten...' : 'Resetten'}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <p className="text-gray-700">
            Weet je zeker dat je de sequence nummers wilt resetten voor deze issuer?
          </p>
          {resettingIssuer && (
            <div className="bg-gray-50 p-4 rounded-md">
              <p className="text-sm font-medium text-gray-900">
                Issuer: {resettingIssuer.trade_name || resettingIssuer.legal_name}
              </p>
              <p className="text-sm text-gray-600 mt-1">
                Prefix: {resettingIssuer.invoice_prefix}
              </p>
            </div>
          )}
          <p className="text-sm text-gray-500">
            Alle sequence nummers voor deze issuer worden gereset naar 0. De volgende factuur zal nummer 1 krijgen.
            Deze actie kan niet ongedaan worden gemaakt.
          </p>
        </div>
      </Modal>

      {/* Register Webhook Confirmation Modal */}
      <Modal
        isOpen={!!registeringWebhookIssuer}
        onClose={() => setRegisteringWebhookIssuer(null)}
        title="Maventa Webhook registreren"
        footer={
          <>
            <Button variant="ghost" onClick={() => setRegisteringWebhookIssuer(null)}>
              Annuleren
            </Button>
            <Button
              variant="outline"
              onClick={() => registeringWebhookIssuer && registerWebhookMutation.mutate(registeringWebhookIssuer.id)}
              disabled={registerWebhookMutation.isPending}
              className="text-blue-600 hover:text-blue-700"
            >
              {registerWebhookMutation.isPending ? 'Registreren...' : 'Registreren'}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <p className="text-gray-700">
            Registreer een Maventa webhook voor deze issuer om Peppol facturen te ontvangen?
          </p>
          {registeringWebhookIssuer && (
            <div className="bg-gray-50 p-4 rounded-md">
              <p className="text-sm font-medium text-gray-900">
                Issuer: {registeringWebhookIssuer.trade_name || registeringWebhookIssuer.legal_name}
              </p>
              {registeringWebhookIssuer.maventa_company_uuid && (
                <p className="text-sm text-gray-600 mt-1">
                  Company UUID: {registeringWebhookIssuer.maventa_company_uuid.slice(0, 8)}...
                </p>
              )}
              {!registeringWebhookIssuer.maventa_configured && (
                <div className="mt-2 p-2 bg-yellow-50 border border-yellow-200 rounded">
                  <p className="text-sm text-yellow-800">
                    ⚠️ <strong>Waarschuwing:</strong> Maventa API Key ontbreekt. Vul eerst de Maventa API Key in bij het bewerken van deze issuer.
                  </p>
                </div>
              )}
            </div>
          )}
          <div className="bg-blue-50 p-4 rounded-md">
            <p className="text-sm text-gray-700">
              <strong>Wat gebeurt er:</strong>
            </p>
            <ul className="text-sm text-gray-600 mt-2 list-disc list-inside space-y-1">
              <li>Webhook wordt geregistreerd bij Maventa</li>
              <li>Inbound Peppol facturen worden automatisch ontvangen</li>
              <li>Facturen worden automatisch aangemaakt in het systeem</li>
              <li>Webhook URL: <code className="text-xs bg-white px-1 rounded">/api/v1/webhooks/maventa/inbound</code></li>
            </ul>
          </div>
        </div>
      </Modal>
    </div>
  )
}
