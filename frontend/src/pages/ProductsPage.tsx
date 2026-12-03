import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { listProducts, createProduct, updateProduct, deleteProduct, ProductCreate } from '@/services/productsService'
import { Card, CardContent } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Modal } from '@/components/ui/Modal'
import { formatCurrency } from '@/utils/format'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { useToast } from '@/components/ui/Toast'
import { useDebounce } from '@/hooks/useDebounce'

const productSchema = z.object({
  product_code: z.string().min(1, 'Productcode is verplicht'),
  description: z.string().min(1, 'Omschrijving is verplicht'),
  unit_price_excl_vat: z.string().min(1, 'Prijs is verplicht').refine(
    (val) => !isNaN(parseFloat(val)) && parseFloat(val) >= 0,
    'Prijs moet een geldig getal zijn'
  ),
  vat_rate: z.string().min(1, 'BTW percentage is verplicht').refine(
    (val) => !isNaN(parseFloat(val)) && parseFloat(val) >= 0 && parseFloat(val) <= 100,
    'BTW percentage moet tussen 0 en 100 zijn'
  ),
  currency: z.string().default('EUR'),
  is_active: z.boolean().default(true),
})

type ProductFormData = z.infer<typeof productSchema>

export function ProductsPage() {
  const { user, isAdmin } = useAuth()
  const { selectedIssuerId } = useIssuer()
  const { showToast } = useToast()
  const issuerId = isAdmin ? selectedIssuerId || '' : user?.issuer_id || ''
  
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false)
  const [editingProduct, setEditingProduct] = useState<string | null>(null)
  const [searchTerm, setSearchTerm] = useState('')
  const debouncedSearch = useDebounce(searchTerm, 300)
  const [showActiveOnly, setShowActiveOnly] = useState(true)
  
  const queryClient = useQueryClient()
  
  const { data: products = [], isLoading } = useQuery({
    queryKey: ['products', issuerId, debouncedSearch, showActiveOnly],
    queryFn: () => listProducts(issuerId, {
      search: debouncedSearch || undefined,
      is_active: showActiveOnly ? true : undefined,
    }),
    enabled: !!issuerId,
  })
  
  const createMutation = useMutation({
    mutationFn: (data: ProductCreate) => createProduct(issuerId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['products', issuerId] })
      setIsCreateModalOpen(false)
      showToast('success', 'Product aangemaakt')
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij aanmaken product')
    },
  })
  
  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<ProductCreate> }) => updateProduct(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['products', issuerId] })
      setEditingProduct(null)
      showToast('success', 'Product bijgewerkt')
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij bijwerken product')
    },
  })
  
  const deleteMutation = useMutation({
    mutationFn: deleteProduct,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['products', issuerId] })
      showToast('success', 'Product verwijderd')
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij verwijderen product')
    },
  })
  
  const { register, handleSubmit, formState: { errors }, reset, setValue } = useForm<ProductFormData>({
    resolver: zodResolver(productSchema),
    defaultValues: {
      product_code: '',
      description: '',
      unit_price_excl_vat: '',
      vat_rate: '21',
      currency: 'EUR',
      is_active: true,
    },
  })
  
  const onSubmit = (data: ProductFormData) => {
    const productData: ProductCreate = {
      product_code: data.product_code,
      description: data.description,
      unit_price_excl_vat: parseFloat(data.unit_price_excl_vat),
      vat_rate: parseFloat(data.vat_rate) / 100, // Convert percentage to decimal
      currency: data.currency,
      is_active: data.is_active,
    }
    
    if (editingProduct) {
      updateMutation.mutate({ id: editingProduct, data: productData })
    } else {
      createMutation.mutate(productData)
    }
  }
  
  const handleEdit = (productId: string) => {
    const product = products.find(p => p.id === productId)
    if (product) {
      setValue('product_code', product.product_code)
      setValue('description', product.description)
      setValue('unit_price_excl_vat', product.unit_price_excl_vat)
      setValue('vat_rate', (parseFloat(product.vat_rate) * 100).toString()) // Convert decimal to percentage
      setValue('currency', product.currency)
      setValue('is_active', product.is_active)
      setEditingProduct(productId)
      setIsCreateModalOpen(true)
    }
  }
  
  const handleDelete = (productId: string) => {
    if (confirm('Weet je zeker dat je dit product wilt verwijderen?')) {
      deleteMutation.mutate(productId)
    }
  }
  
  const handleCloseModal = () => {
    setIsCreateModalOpen(false)
    setEditingProduct(null)
    reset()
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
        <h1 className="text-2xl font-bold text-gray-900">Productcodes</h1>
        <Button onClick={() => setIsCreateModalOpen(true)}>
          + Nieuw product
        </Button>
      </div>
      
      <Card>
        <CardContent className="p-6">
          <div className="flex gap-4 mb-4">
            <Input
              placeholder="Zoek op productcode of omschrijving..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="flex-1"
            />
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={showActiveOnly}
                onChange={(e) => setShowActiveOnly(e.target.checked)}
                className="rounded"
              />
              <span className="text-sm text-gray-700">Alleen actieve</span>
            </label>
          </div>
          
          {isLoading ? (
            <div className="text-center py-8 text-gray-500">Laden...</div>
          ) : products.length === 0 ? (
            <div className="text-center py-8 text-gray-500">
              Geen producten gevonden. Maak je eerste product aan.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-gray-200">
                    <th className="text-left py-3 px-4 font-semibold text-gray-700">Productcode</th>
                    <th className="text-left py-3 px-4 font-semibold text-gray-700">Omschrijving</th>
                    <th className="text-right py-3 px-4 font-semibold text-gray-700">Prijs (excl. BTW)</th>
                    <th className="text-right py-3 px-4 font-semibold text-gray-700">BTW %</th>
                    <th className="text-left py-3 px-4 font-semibold text-gray-700">Valuta</th>
                    <th className="text-center py-3 px-4 font-semibold text-gray-700">Status</th>
                    <th className="text-right py-3 px-4 font-semibold text-gray-700">Acties</th>
                  </tr>
                </thead>
                <tbody>
                  {products.map((product) => (
                    <tr key={product.id} className="border-b border-gray-100 hover:bg-gray-50">
                      <td className="py-3 px-4 font-mono text-sm">{product.product_code}</td>
                      <td className="py-3 px-4">{product.description}</td>
                      <td className="py-3 px-4 text-right">{formatCurrency(parseFloat(product.unit_price_excl_vat))}</td>
                      <td className="py-3 px-4 text-right">{(parseFloat(product.vat_rate) * 100).toFixed(1)}%</td>
                      <td className="py-3 px-4">{product.currency}</td>
                      <td className="py-3 px-4 text-center">
                        <span className={`inline-flex px-2 py-1 rounded-full text-xs font-medium ${
                          product.is_active
                            ? 'bg-green-100 text-green-800'
                            : 'bg-gray-100 text-gray-800'
                        }`}>
                          {product.is_active ? 'Actief' : 'Inactief'}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-right">
                        <div className="flex justify-end gap-2">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => handleEdit(product.id)}
                          >
                            Bewerken
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => handleDelete(product.id)}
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
      
      <Modal
        isOpen={isCreateModalOpen}
        onClose={handleCloseModal}
        title={editingProduct ? 'Product bewerken' : 'Nieuw product'}
      >
        <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Productcode <span className="text-red-500">*</span>
            </label>
            <Input
              {...register('product_code')}
              error={errors.product_code?.message}
              placeholder="bijv. EDUCLOUD, HOSTING"
              disabled={!!editingProduct}
            />
          </div>
          
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Omschrijving <span className="text-red-500">*</span>
            </label>
            <Input
              {...register('description')}
              error={errors.description?.message}
              placeholder="bijv. EduCloud hosting pakket"
            />
          </div>
          
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Prijs (excl. BTW) <span className="text-red-500">*</span>
              </label>
              <Input
                type="number"
                step="0.01"
                {...register('unit_price_excl_vat')}
                error={errors.unit_price_excl_vat?.message}
                placeholder="0.00"
              />
            </div>
            
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                BTW % <span className="text-red-500">*</span>
              </label>
              <Input
                type="number"
                step="0.1"
                {...register('vat_rate')}
                error={errors.vat_rate?.message}
                placeholder="21"
              />
            </div>
          </div>
          
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Valuta
              </label>
              <select
                {...register('currency')}
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                <option value="EUR">EUR</option>
                <option value="USD">USD</option>
                <option value="GBP">GBP</option>
              </select>
            </div>
            
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Status
              </label>
              <select
                {...register('is_active', { valueAsNumber: false })}
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              >
                <option value="true">Actief</option>
                <option value="false">Inactief</option>
              </select>
            </div>
          </div>
          
          <div className="flex justify-end gap-2 pt-4">
            <Button type="button" variant="outline" onClick={handleCloseModal}>
              Annuleren
            </Button>
            <Button type="submit" disabled={createMutation.isPending || updateMutation.isPending}>
              {editingProduct ? 'Bijwerken' : 'Aanmaken'}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  )
}

