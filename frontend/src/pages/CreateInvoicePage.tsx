import { useNavigate, Link } from 'react-router-dom'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { createInvoice } from '@/services/invoicesService'
import { listAPIClients } from '@/services/issuersService'
import { listCustomers } from '@/services/customersService'
import { listProducts } from '@/services/productsService'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { useToast } from '@/components/ui/Toast'
import { useDebounce } from '@/hooks/useDebounce'
import { InvoiceCreate } from '@/types'

const invoiceSchema = z.object({
  customer_id: z.string().min(1, 'Klant is verplicht'),
  platform_code: z.string().min(1, 'Platform code is verplicht'),
  channel: z.string().min(1, 'Kanaal is verplicht'),
  issue_date: z.string().optional(),
  due_date: z.string().optional(),
  payment_terms_days: z.number().optional(),
  cost_center: z.string().optional(),
  campaign_code: z.string().optional(),
  notes: z.string().optional(),
  lines: z.array(z.object({
    description: z.string().min(1, 'Omschrijving is verplicht'),
    product_code: z.string().min(1, 'Productcode is verplicht'),
    quantity: z.string().min(1, 'Aantal is verplicht'),
    unit_price_excl_vat: z.string().min(1, 'Prijs is verplicht'),
    vat_rate: z.string().min(1, 'BTW-tarief is verplicht'),
  })).min(1, 'Minimaal één regel is verplicht'),
})

type InvoiceFormData = z.infer<typeof invoiceSchema>

export function CreateInvoicePage() {
  const navigate = useNavigate()
  const { user, isAdmin } = useAuth()
  const { selectedIssuerId } = useIssuer()
  const { showToast } = useToast()
  const issuerId = isAdmin ? selectedIssuerId || '' : user?.issuer_id || ''

  // Fetch API clients to get available platform codes
  const { data: apiClients = [] } = useQuery({
    queryKey: ['api-clients', issuerId],
    queryFn: () => listAPIClients(issuerId),
    enabled: !!issuerId && isAdmin,
  })

  const platformCodes = apiClients.map(c => c.platform_code).filter(Boolean)

  // Customer search for autocomplete
  const [customerSearch, setCustomerSearch] = useState('')
  const debouncedCustomerSearch = useDebounce(customerSearch, 300)
  const [showCustomerDropdown, setShowCustomerDropdown] = useState(false)

  const { data: customersData } = useQuery({
    queryKey: ['customers', issuerId, debouncedCustomerSearch],
    queryFn: () => listCustomers(issuerId, {
      search: debouncedCustomerSearch || undefined,
      limit: 20,
    }),
    enabled: !!issuerId && showCustomerDropdown,
  })

  const customers = customersData?.items || []

  // Fetch products for autocomplete
  const { data: products = [] } = useQuery({
    queryKey: ['products', issuerId],
    queryFn: () => listProducts(issuerId, { is_active: true }),
    enabled: !!issuerId,
  })

  const { register, handleSubmit, formState: { errors }, watch, setValue } = useForm<InvoiceFormData>({
    resolver: zodResolver(invoiceSchema),
    defaultValues: {
      customer_id: '',
      platform_code: '',
      channel: 'API',
      lines: [{ description: '', product_code: '', quantity: '1', unit_price_excl_vat: '', vat_rate: '0.21' }],
    },
  })

  const lines = watch('lines') || []
  const selectedCustomerId = watch('customer_id')
  
  // Find selected customer for display - also fetch all customers if needed
  const { data: allCustomersData } = useQuery({
    queryKey: ['customers', issuerId, 'all'],
    queryFn: () => listCustomers(issuerId, { limit: 100 }),
    enabled: !!issuerId && !!selectedCustomerId && !customers.find(c => c.id === selectedCustomerId),
  })
  
  const allCustomers = allCustomersData?.items || []
  const selectedCustomer = [...customers, ...allCustomers].find(c => c.id === selectedCustomerId)
  const selectedPlatformCode = watch('platform_code')
  const showCustomPlatformInput = selectedPlatformCode === '__CUSTOM__'

  const createMutation = useMutation({
    mutationFn: (data: InvoiceCreate) => createInvoice(issuerId, data),
    onSuccess: (invoice) => {
      showToast('success', 'Factuur aangemaakt')
      navigate(`/facturen/${invoice.id}`)
    },
    onError: () => {
      showToast('error', 'Fout bij aanmaken factuur')
    },
  })

  function addLine() {
    const currentLines = watch('lines') || []
    setValue('lines', [...currentLines, { description: '', product_code: '', quantity: '1', unit_price_excl_vat: '', vat_rate: '0.21' }])
  }

  function removeLine(index: number) {
    const currentLines = watch('lines') || []
    setValue('lines', currentLines.filter((_, i) => i !== index))
  }

  function calculateLineTotal(line: { quantity: string | number; unit_price_excl_vat: string | number; vat_rate: string | number }): number {
    const qty = typeof line.quantity === 'string' ? parseFloat(line.quantity) || 0 : line.quantity
    const price = typeof line.unit_price_excl_vat === 'string' ? parseFloat(line.unit_price_excl_vat) || 0 : line.unit_price_excl_vat
    const vatRate = typeof line.vat_rate === 'string' ? parseFloat(line.vat_rate) || 0 : line.vat_rate
    return qty * price * (1 + vatRate)
  }

  const totalExclVat = lines.reduce((sum, line) => {
    const qty = parseFloat(line.quantity) || 0
    const price = parseFloat(line.unit_price_excl_vat) || 0
    return sum + (qty * price)
  }, 0)

  const totalVat = lines.reduce((sum, line) => {
    const qty = parseFloat(line.quantity) || 0
    const price = parseFloat(line.unit_price_excl_vat) || 0
    const vatRate = parseFloat(line.vat_rate) || 0
    return sum + (qty * price * vatRate)
  }, 0)

  const totalInclVat = totalExclVat + totalVat

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-gray-900">Nieuwe factuur</h1>

      <form onSubmit={handleSubmit((data) => {
        // Transform data for API
        // Normalize platform_code to uppercase for consistency
        const submitData = {
          customer_id: data.customer_id,
          platform_code: data.platform_code.toUpperCase().trim(),
          channel: data.channel,
          cost_center: data.cost_center || undefined,
          campaign_code: data.campaign_code || undefined,
          due_date: data.due_date || undefined,
          payment_terms_days: data.payment_terms_days !== undefined && data.payment_terms_days !== null && !isNaN(Number(data.payment_terms_days)) ? Number(data.payment_terms_days) : undefined,
          notes: data.notes || undefined,
          lines: data.lines.map(line => ({
            description: line.description,
            product_code: line.product_code,
            quantity: Number(line.quantity),
            unit_price_excl_vat: Number(line.unit_price_excl_vat),
            vat_rate: Number(line.vat_rate),
            metadata_json: undefined,
          })),
        }
        createMutation.mutate(submitData)
      })}>
        <div className="space-y-6">
          {/* Basic Info */}
          <Card>
            <CardHeader>
              <CardTitle>Factuurgegevens</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-1">
                  Klant <span className="text-red-500">*</span>
                </label>
                <div className="relative">
                  <Input
                    value={selectedCustomer ? `${selectedCustomer.legal_name || selectedCustomer.person_name} (${selectedCustomer.id})` : customerSearch}
                    onChange={(e) => {
                      setCustomerSearch(e.target.value)
                      setShowCustomerDropdown(true)
                      if (!e.target.value) {
                        setValue('customer_id', '')
                      }
                    }}
                    onFocus={() => setShowCustomerDropdown(true)}
                    placeholder="Zoek op bedrijfsnaam, email of ID..."
                    error={errors.customer_id?.message}
                  />
                  {showCustomerDropdown && customers.length > 0 && (
                    <div className="absolute z-10 w-full mt-1 bg-white border border-gray-300 rounded-md shadow-lg max-h-60 overflow-auto">
                      {customers.map((customer) => (
                        <button
                          key={customer.id}
                          type="button"
                          onClick={() => {
                            setValue('customer_id', customer.id)
                            setCustomerSearch(customer.legal_name || customer.person_name || '')
                            setShowCustomerDropdown(false)
                          }}
                          className="w-full text-left px-4 py-2 hover:bg-gray-100 focus:bg-gray-100 focus:outline-none"
                        >
                          <div className="font-medium text-gray-900">
                            {customer.legal_name || customer.person_name}
                          </div>
                          <div className="text-sm text-gray-500">
                            {customer.email && `${customer.email} • `}
                            {customer.vat_number && `BTW: ${customer.vat_number} • `}
                            ID: {customer.id.substring(0, 8)}...
                          </div>
                        </button>
                      ))}
                    </div>
                  )}
                  {showCustomerDropdown && customers.length === 0 && debouncedCustomerSearch && (
                    <div className="absolute z-10 w-full mt-1 bg-white border border-gray-300 rounded-md shadow-lg p-4 text-sm text-gray-500">
                      Geen klanten gevonden. <Link to="/klanten" className="text-blue-600 hover:underline">Maak een nieuwe klant aan</Link>
                    </div>
                  )}
                </div>
                {selectedCustomer && (
                  <div className="mt-2 p-2 bg-blue-50 border border-blue-200 rounded text-sm">
                    <strong>Geselecteerd:</strong> {selectedCustomer.legal_name || selectedCustomer.person_name}
                    {selectedCustomer.email && ` • ${selectedCustomer.email}`}
                  </div>
                )}
                {errors.customer_id && (
                  <p className="mt-1 text-sm text-red-600">{errors.customer_id.message}</p>
                )}
                <p className="mt-1 text-xs text-gray-500">
                  Begin met typen om te zoeken op bedrijfsnaam, email of ID. 
                  <Link to="/klanten" className="text-blue-600 hover:underline ml-1">Nieuwe klant aanmaken</Link>
                </p>
                <input type="hidden" {...register('customer_id')} />
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Platform code <span className="text-red-500">*</span>
                  </label>
                  {isAdmin && platformCodes.length > 0 ? (
                    <>
                      <select
                        {...register('platform_code')}
                        className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                        onChange={(e) => {
                          if (e.target.value !== '__CUSTOM__') {
                            setValue('platform_code', e.target.value.toUpperCase().trim())
                          } else {
                            setValue('platform_code', '')
                          }
                        }}
                      >
                        <option value="">-- Selecteer platform --</option>
                        {platformCodes.map(code => (
                          <option key={code} value={code}>{code}</option>
                        ))}
                        <option value="__CUSTOM__">-- Aangepast --</option>
                      </select>
                      {showCustomPlatformInput && (
                        <Input
                          {...register('platform_code')}
                          error={errors.platform_code?.message}
                          placeholder="bijv. SAMENVEILIG, IKZOEKJOB, IMMO"
                          className="mt-2 uppercase"
                          onChange={(e) => {
                            setValue('platform_code', e.target.value.toUpperCase().trim())
                          }}
                        />
                      )}
                    </>
                  ) : (
                    <Input
                      {...register('platform_code')}
                      error={errors.platform_code?.message}
                      placeholder="bijv. SAMENVEILIG, IKZOEKJOB, IMMO"
                      className="uppercase"
                      onChange={(e) => {
                        setValue('platform_code', e.target.value.toUpperCase().trim())
                      }}
                    />
                  )}
                  {errors.platform_code && (
                    <p className="mt-1 text-sm text-red-600">{errors.platform_code.message}</p>
                  )}
                  <p className="mt-1 text-xs text-gray-500">
                    Code van het platform (bijv. SAMENVEILIG, IKZOEKJOB, IMMO)
                  </p>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Kanaal <span className="text-red-500">*</span>
                  </label>
                  <select
                    {...register('channel')}
                    className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="API">API</option>
                    <option value="WEB">WEB</option>
                    <option value="PARTNER">PARTNER</option>
                    <option value="MANUAL">MANUAL</option>
                  </select>
                  {errors.channel && (
                    <p className="mt-1 text-sm text-red-600">{errors.channel.message}</p>
                  )}
                </div>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <Input
                  label="Uitgavedatum"
                  type="date"
                  {...register('issue_date')}
                />
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">
                    Betaaltermijn
                  </label>
                  <select
                    {...register('payment_terms_days', { valueAsNumber: true })}
                    className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
                  >
                    <option value="">Selecteer betaaltermijn</option>
                    <option value="0">Onmiddellijk</option>
                    <option value="15">15 dagen netto</option>
                    <option value="30">30 dagen netto</option>
                    <option value="60">60 dagen netto</option>
                  </select>
                </div>
              </div>
              <Input
                label="Vervaldatum (optioneel, wordt automatisch berekend op basis van betaaltermijn)"
                type="date"
                {...register('due_date')}
              />
              <Input
                label="Notities"
                {...register('notes')}
                as="textarea"
                rows={3}
              />
            </CardContent>
          </Card>

          {/* Invoice Lines */}
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between">
                <CardTitle>Factuurregels</CardTitle>
                <Button type="button" variant="outline" onClick={addLine}>
                  Regel toevoegen
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              <div className="space-y-4">
                {lines.map((line, index) => (
                  <div key={index} className="p-4 border border-gray-200 rounded-lg space-y-3">
                    <div className="flex items-center justify-between">
                      <span className="text-sm font-medium">Regel {index + 1}</span>
                      {lines.length > 1 && (
                        <Button type="button" variant="ghost" size="sm" onClick={() => removeLine(index)}>
                          Verwijderen
                        </Button>
                      )}
                    </div>
                    <div className="grid grid-cols-2 gap-4">
                      <Input
                        label="Omschrijving"
                        {...register(`lines.${index}.description`)}
                        error={errors.lines?.[index]?.description?.message}
                      />
                      <div>
                        <label className="block text-sm font-medium text-gray-700 mb-1">
                          Productcode <span className="text-red-500">*</span>
                        </label>
                        {products.length > 0 ? (
                          <select
                            {...register(`lines.${index}.product_code`)}
                            className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
                            onChange={(e) => {
                              const product = products.find(p => p.product_code === e.target.value)
                              if (product) {
                                setValue(`lines.${index}.description`, product.description)
                                setValue(`lines.${index}.unit_price_excl_vat`, parseFloat(product.unit_price_excl_vat).toString())
                                setValue(`lines.${index}.vat_rate`, parseFloat(product.vat_rate).toString())
                              }
                              register(`lines.${index}.product_code`).onChange(e)
                            }}
                          >
                            <option value="">-- Selecteer productcode --</option>
                            {products.map((product) => (
                              <option key={product.id} value={product.product_code}>
                                {product.product_code} - {product.description} (€{parseFloat(product.unit_price_excl_vat).toFixed(2)})
                              </option>
                            ))}
                          </select>
                        ) : (
                          <div className="space-y-2">
                            <input
                              {...register(`lines.${index}.product_code`)}
                              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
                              placeholder="Type productcode"
                            />
                            <p className="text-xs text-gray-500">
                              Geen productcodes beschikbaar. <Link to="/productcodes" className="text-blue-600 hover:underline">Maak eerst een productcode aan</Link>
                            </p>
                          </div>
                        )}
                        {errors.lines?.[index]?.product_code && (
                          <p className="mt-1 text-sm text-red-600">{errors.lines[index]?.product_code?.message}</p>
                        )}
                      </div>
                    </div>
                    <div className="grid grid-cols-4 gap-4">
                      <Input
                        label="Aantal"
                        type="number"
                        step="0.01"
                        {...register(`lines.${index}.quantity`)}
                        error={errors.lines?.[index]?.quantity?.message}
                      />
                      <Input
                        label="Prijs excl. BTW"
                        type="number"
                        step="0.01"
                        {...register(`lines.${index}.unit_price_excl_vat`)}
                        error={errors.lines?.[index]?.unit_price_excl_vat?.message}
                      />
                      <Input
                        label="BTW-tarief"
                        type="number"
                        step="0.01"
                        {...register(`lines.${index}.vat_rate`)}
                        error={errors.lines?.[index]?.vat_rate?.message}
                      />
                      <div className="flex items-end">
                        <div className="w-full">
                          <label className="block text-sm font-medium text-gray-700 mb-1">Totaal incl. BTW</label>
                          <div className="h-10 flex items-center px-3 border border-gray-300 rounded-md bg-gray-50">
                            €{calculateLineTotal(line).toFixed(2)}
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>

          {/* Totals */}
          <Card>
            <CardContent className="p-6">
              <div className="space-y-2 text-right">
                <div className="flex justify-between">
                  <span className="text-gray-600">Subtotaal excl. BTW</span>
                  <span className="font-medium">€{totalExclVat.toFixed(2)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-gray-600">BTW</span>
                  <span className="font-medium">€{totalVat.toFixed(2)}</span>
                </div>
                <div className="flex justify-between text-lg font-bold pt-2 border-t">
                  <span>Totaal incl. BTW</span>
                  <span>€{totalInclVat.toFixed(2)}</span>
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Actions */}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={() => navigate('/facturen')}>
              Annuleren
            </Button>
            <Button type="submit" isLoading={createMutation.isPending}>
              Factuur aanmaken
            </Button>
          </div>
        </div>
      </form>
    </div>
  )
}

