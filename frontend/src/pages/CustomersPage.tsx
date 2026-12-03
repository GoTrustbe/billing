import { useState, useEffect } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { listCustomers, createCustomer, updateCustomer, deleteCustomer } from '@/services/customersService'
import { Card, CardContent } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Skeleton } from '@/components/ui/Skeleton'
import { Modal } from '@/components/ui/Modal'
import { formatDateNL } from '@/utils/format'
import { CustomerType, CustomerCreate } from '@/types'
import { useDebounce } from '@/hooks/useDebounce'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { useToast } from '@/components/ui/Toast'

const customerSchema = z.object({
  type: z.nativeEnum(CustomerType),
  legal_name: z.string().optional(),
  person_name: z.string().optional(),
  email: z.string().email().optional().or(z.literal('')),
  phone: z.string().optional(),
  address_street: z.string().optional(),
  address_city: z.string().optional(),
  address_postal_code: z.string().optional(),
  address_country_code: z.string().optional(),
  vat_number: z.string().optional(),
  peppol_participant_id: z.string().optional(),
  external_id: z.string().optional(),
}).refine(
  (data) => {
    // B2B moet legal_name hebben, B2C moet person_name hebben
    if (data.type === CustomerType.B2B) {
      return !!data.legal_name
    } else {
      return !!data.person_name
    }
  },
  {
    message: 'B2B vereist bedrijfsnaam, B2C vereist persoonsnaam',
  }
)

type CustomerFormData = z.infer<typeof customerSchema>

export function CustomersPage() {
  const { user } = useAuth()
  const { selectedIssuerId } = useIssuer()
  const issuerId = selectedIssuerId || user?.issuer_id || ''
  const [search, setSearch] = useState('')
  const [typeFilter, setTypeFilter] = useState<CustomerType | ''>('')
  const [isModalOpen, setIsModalOpen] = useState(false)
  const [editingCustomer, setEditingCustomer] = useState<any>(null)
  const [deletingCustomer, setDeletingCustomer] = useState<any>(null)
  const debouncedSearch = useDebounce(search, 300)
  const queryClient = useQueryClient()
  const { showToast } = useToast()

  const { register, handleSubmit, formState: { errors }, reset, watch, setValue } = useForm<CustomerFormData>({
    resolver: zodResolver(customerSchema),
    defaultValues: {
      type: CustomerType.B2B,
      address_country_code: 'BE',
    },
  })

  const customerType = watch('type')
  const vatNumber = watch('vat_number')
  const countryCode = watch('address_country_code')
  const currentPeppolId = watch('peppol_participant_id')

  // Auto-generate Peppol Participant ID from VAT number and country code
  useEffect(() => {
    if (vatNumber && countryCode && !currentPeppolId) {
      let cleanVat = vatNumber.trim().toUpperCase()
      // Remove country code if already present
      if (cleanVat.startsWith(countryCode)) {
        cleanVat = cleanVat.substring(countryCode.length)
      }
      // Format: 0208:1037576138 (scheme 0208 = Belgisch KBO, nummer zónder landprefix)
      const peppolId = `0208:${cleanVat}`
      setValue('peppol_participant_id', peppolId, { shouldValidate: false })
    }
  }, [vatNumber, countryCode, currentPeppolId, setValue])

  const { data, isLoading } = useQuery({
    queryKey: ['customers', issuerId, typeFilter, debouncedSearch],
    queryFn: () => listCustomers(issuerId, {
      type: typeFilter || undefined,
      search: debouncedSearch || undefined,
      limit: 50,
    }),
    enabled: !!issuerId,
  })

  const createMutation = useMutation({
    mutationFn: (data: CustomerFormData) => {
      if (!issuerId) {
        throw new Error('Geen issuer geselecteerd. Selecteer eerst een issuer in de topbar.')
      }
      
      const customerData: CustomerCreate = {
        type: data.type,
        legal_name: data.legal_name || undefined,
        person_name: data.person_name || undefined,
        email: data.email || undefined,
        phone: data.phone || undefined,
        address_street: data.address_street || undefined,
        address_city: data.address_city || undefined,
        address_postal_code: data.address_postal_code || undefined,
        address_country_code: data.address_country_code || undefined,
        vat_number: data.vat_number || undefined,
        peppol_participant_id: data.peppol_participant_id || undefined,
        external_id: data.external_id || undefined,
      }
      return createCustomer(issuerId, customerData)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['customers', issuerId] })
      showToast('success', 'Klant succesvol aangemaakt')
      setIsModalOpen(false)
      reset()
    },
    onError: (error: any) => {
      const message = error.message || error.response?.data?.detail || 'Fout bij aanmaken klant'
      showToast('error', message)
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ customerId, data }: { customerId: string; data: Partial<CustomerFormData> }) => {
      const customerData: any = {
        type: data.type,
        legal_name: data.legal_name || undefined,
        person_name: data.person_name || undefined,
        email: data.email || undefined,
        phone: data.phone || undefined,
        address_street: data.address_street || undefined,
        address_city: data.address_city || undefined,
        address_postal_code: data.address_postal_code || undefined,
        address_country_code: data.address_country_code || undefined,
        vat_number: data.vat_number || undefined,
        peppol_participant_id: data.peppol_participant_id || undefined,
        external_id: data.external_id || undefined,
      }
      return updateCustomer(customerId, customerData)
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['customers', issuerId] })
      showToast('success', 'Klant succesvol bijgewerkt')
      setEditingCustomer(null)
      setIsModalOpen(false)
      reset()
    },
    onError: (error: any) => {
      const message = error.response?.data?.detail || 'Fout bij bijwerken klant'
      showToast('error', message)
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (customerId: string) => deleteCustomer(customerId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['customers', issuerId] })
      showToast('success', 'Klant verwijderd')
      setDeletingCustomer(null)
    },
    onError: (error: any) => {
      const message = error.response?.data?.detail || 'Fout bij verwijderen klant'
      showToast('error', message)
      setDeletingCustomer(null)
    },
  })

  const onSubmit = (data: CustomerFormData) => {
    if (editingCustomer) {
      updateMutation.mutate({ customerId: editingCustomer.id, data })
    } else {
      createMutation.mutate(data)
    }
  }

  const handleEditClick = (customer: any) => {
    setEditingCustomer(customer)
    setValue('type', customer.type)
    setValue('legal_name', customer.legal_name || '')
    setValue('person_name', customer.person_name || '')
    setValue('email', customer.email || '')
    setValue('phone', customer.phone || '')
    setValue('address_street', customer.address_street || '')
    setValue('address_city', customer.address_city || '')
    setValue('address_postal_code', customer.address_postal_code || '')
    setValue('address_country_code', customer.address_country_code || 'BE')
    setValue('vat_number', customer.vat_number || '')
    setValue('peppol_participant_id', customer.peppol_participant_id || '')
    setValue('external_id', customer.external_id || '')
    setIsModalOpen(true)
  }

  const handleDeleteClick = (customer: any) => {
    setDeletingCustomer(customer)
  }

  const handleDeleteConfirm = () => {
    if (deletingCustomer) {
      deleteMutation.mutate(deletingCustomer.id)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-gray-900">Klanten</h1>
        <Button 
          onClick={() => setIsModalOpen(true)}
          disabled={!issuerId}
          title={!issuerId ? 'Selecteer eerst een issuer in de topbar' : ''}
        >
          Nieuwe klant
        </Button>
      </div>
      
      {!issuerId && (
        <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-4">
          <p className="text-yellow-800 text-sm">
            <strong>Let op:</strong> Selecteer eerst een issuer in de topbar om klanten aan te maken.
          </p>
        </div>
      )}

      {/* Create/Edit Customer Modal */}
      <Modal
        isOpen={isModalOpen}
        onClose={() => {
          setIsModalOpen(false)
          setEditingCustomer(null)
          reset()
        }}
        title={editingCustomer ? 'Klant bewerken' : 'Nieuwe klant aanmaken'}
        footer={
          <>
            <Button
              variant="ghost"
              onClick={() => {
                setIsModalOpen(false)
                setEditingCustomer(null)
                reset()
              }}
            >
              Annuleren
            </Button>
            <Button
              onClick={handleSubmit(onSubmit)}
              disabled={(createMutation.isPending || updateMutation.isPending) || !issuerId}
              title={!issuerId ? 'Selecteer eerst een issuer in de topbar' : ''}
            >
              {createMutation.isPending || updateMutation.isPending
                ? 'Opslaan...'
                : editingCustomer
                ? 'Bijwerken'
                : 'Aanmaken'}
            </Button>
          </>
        }
      >
        {!issuerId && (
          <div className="mb-4 bg-red-50 border border-red-200 rounded-lg p-4">
            <p className="text-red-800 text-sm">
              <strong>Fout:</strong> Geen issuer geselecteerd. Selecteer eerst een issuer in de topbar.
            </p>
          </div>
        )}
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Type <span className="text-red-500">*</span>
            </label>
            <select
              {...register('type')}
              className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
            >
              <option value={CustomerType.B2B}>B2B (Bedrijf)</option>
              <option value={CustomerType.B2C}>B2C (Particulier)</option>
            </select>
            {errors.type && (
              <p className="mt-1 text-sm text-red-600">{errors.type.message}</p>
            )}
          </div>

          {customerType === CustomerType.B2B ? (
            <Input
              label="Bedrijfsnaam"
              {...register('legal_name')}
              error={errors.legal_name?.message}
              required
            />
          ) : (
            <Input
              label="Persoonsnaam"
              {...register('person_name')}
              error={errors.person_name?.message}
              required
            />
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Input
              label="Email"
              type="email"
              {...register('email')}
              error={errors.email?.message}
            />
            <Input
              label="Telefoon"
              type="tel"
              {...register('phone')}
              error={errors.phone?.message}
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
            />
            <div className="grid grid-cols-2 gap-2">
              <Input
                placeholder="Postcode"
                {...register('address_postal_code')}
                error={errors.address_postal_code?.message}
              />
              <Input
                placeholder="Stad"
                {...register('address_city')}
                error={errors.address_city?.message}
              />
            </div>
            <select
              {...register('address_country_code')}
              className="mt-2 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm shadow-sm focus:border-blue-500 focus:outline-none focus:ring-1 focus:ring-blue-500"
            >
              <option value="BE">België (BE)</option>
              <option value="NL">Nederland (NL)</option>
              <option value="DE">Duitsland (DE)</option>
              <option value="FR">Frankrijk (FR)</option>
              <option value="LU">Luxemburg (LU)</option>
              <option value="GB">Verenigd Koninkrijk (GB)</option>
              <option value="US">Verenigde Staten (US)</option>
            </select>
            {errors.address_country_code && (
              <p className="mt-1 text-xs text-red-500">{errors.address_country_code.message}</p>
            )}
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
                Format: <code className="text-xs">0208:1037576138</code> (schema:kbo-nummer)
              </p>
            </div>
          </div>

          <Input
            label="Externe ID (optioneel)"
            placeholder="ID uit extern systeem"
            {...register('external_id')}
            error={errors.external_id?.message}
          />
        </form>
      </Modal>

      {/* Filters */}
      <Card>
        <CardContent className="p-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <Input
              label="Zoeken"
              placeholder="Naam, email, BTW-nummer..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Type
              </label>
              <select
                value={typeFilter}
                onChange={(e) => setTypeFilter(e.target.value as CustomerType | '')}
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">Alle types</option>
                <option value={CustomerType.B2B}>B2B</option>
                <option value={CustomerType.B2C}>B2C</option>
              </select>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Table */}
      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-6 space-y-2">
              {[1, 2, 3, 4, 5].map((i) => (
                <Skeleton key={i} className="h-16 w-full" />
              ))}
            </div>
          ) : data?.items.length === 0 ? (
            <div className="p-12 text-center text-gray-500">
              <p>Geen klanten gevonden</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b border-gray-200">
                  <tr>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Naam</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Email</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Type</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">BTW-nummer</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Aangemaakt</th>
                    <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase">Acties</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-200">
                  {data?.items.map((customer) => (
                    <tr key={customer.id} className="hover:bg-gray-50">
                      <td className="px-6 py-4 whitespace-nowrap">
                        <Link to={`/klanten/${customer.id}`} className="text-sm font-medium text-primary-600 hover:text-primary-700">
                          {customer.legal_name || customer.person_name || '-'}
                        </Link>
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-900">
                        {customer.email || '-'}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap">
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-blue-100 text-blue-800">
                          {customer.type}
                        </span>
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        {customer.vat_number || '-'}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        {formatDateNL(customer.created_at)}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-right text-sm">
                        <div className="flex items-center justify-end gap-2">
                          <Link to={`/klanten/${customer.id}`}>
                            <Button variant="ghost" size="sm">Bekijken</Button>
                          </Link>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => handleEditClick(customer)}
                          >
                            Bewerken
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => handleDeleteClick(customer)}
                            className="text-red-600 hover:text-red-700"
                          >
                            Verwijderen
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

      {/* Delete Confirmation Modal */}
      <Modal
        isOpen={!!deletingCustomer}
        onClose={() => setDeletingCustomer(null)}
        title="Klant verwijderen"
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeletingCustomer(null)}>
              Annuleren
            </Button>
            <Button
              variant="outline"
              onClick={handleDeleteConfirm}
              disabled={deleteMutation.isPending}
              className="text-red-600 hover:text-red-700"
            >
              {deleteMutation.isPending ? 'Verwijderen...' : 'Verwijderen'}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <p className="text-gray-700">
            Weet je zeker dat je <strong>{deletingCustomer?.legal_name || deletingCustomer?.person_name}</strong> wilt verwijderen?
          </p>
          <p className="text-sm text-gray-500">
            Klanten met bestaande facturen kunnen niet worden verwijderd. Deze actie kan niet ongedaan worden gemaakt.
          </p>
        </div>
      </Modal>
    </div>
  )
}

