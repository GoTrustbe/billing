import { api } from './api'
import type { Supplier, PurchaseInvoice } from '@/types'

export interface PurchaseInvoiceCreateInput {
  supplier_id: string
  invoice_number: string
  document_type?: string
  issue_date: string
  due_date?: string
  invoice_period_start?: string
  invoice_period_end?: string
  currency?: string
  subtotal_excl_vat?: string | number
  amount_excl_vat?: string | number
  vat_total: string | number
  total_incl_vat: string | number
  paid_amount?: string | number
  amount_payable?: string | number
  payment_method?: string
  payment_status?: string
  payment_iban?: string
  payment_bic?: string
  payment_structured_reference?: string
  suggested_ledger_account?: string
  confirmed_ledger_account?: string
  vat_regime?: string
  is_non_eu_supplier?: boolean
  requires_reverse_charge?: boolean
  needs_review?: boolean
  vat_code_id?: string
  source_type?: string
  source_ref?: string
}

export async function listSuppliers(
  issuerId: string,
  search?: string
): Promise<Supplier[]> {
  const params = new URLSearchParams()
  if (search) params.append('search', search)

  const response = await api.get<Supplier[]>(
    `/issuers/${issuerId}/suppliers?${params.toString()}`
  )
  return response.data
}

export async function createOrUpdateSupplier(
  issuerId: string,
  data: Pick<Supplier, 'legal_name'> & Partial<Omit<Supplier, 'id' | 'issuer_id' | 'created_at' | 'updated_at'>>
): Promise<Supplier> {
  const payload = {
    legal_name: data.legal_name,
    email: data.email,
    phone: data.phone,
    address_street: data.address_street,
    address_city: data.address_city,
    address_postal_code: data.address_postal_code,
    address_country_code: data.address_country_code,
    vat_number: data.vat_number,
  }
  const response = await api.post<Supplier>(
    `/issuers/${issuerId}/suppliers`,
    payload
  )
  return response.data
}

export async function updateSupplier(
  issuerId: string,
  supplierId: string,
  data: Partial<Supplier>
): Promise<Supplier> {
  const response = await api.patch<Supplier>(
    `/issuers/${issuerId}/suppliers/${supplierId}`,
    data
  )
  return response.data
}

export async function deleteSupplier(
  issuerId: string,
  supplierId: string
): Promise<void> {
  await api.delete(`/issuers/${issuerId}/suppliers/${supplierId}`)
}

export async function listPurchaseInvoices(
  issuerId: string,
  filters: { date_from?: string; date_to?: string; supplier_id?: string } = {}
): Promise<PurchaseInvoice[]> {
  const params = new URLSearchParams()
  if (filters.date_from) params.append('date_from', filters.date_from)
  if (filters.date_to) params.append('date_to', filters.date_to)
  if (filters.supplier_id) params.append('supplier_id', filters.supplier_id)

  const response = await api.get<PurchaseInvoice[]>(
    `/issuers/${issuerId}/purchase-invoices?${params.toString()}`
  )
  return response.data
}

export async function createPurchaseInvoice(
  issuerId: string,
  data: PurchaseInvoiceCreateInput
): Promise<PurchaseInvoice> {
  const response = await api.post<PurchaseInvoice>(
    `/issuers/${issuerId}/purchase-invoices`,
    data
  )
  return response.data
}

export async function getPurchaseInvoice(
  purchaseInvoiceId: string
): Promise<PurchaseInvoice> {
  const response = await api.get<PurchaseInvoice>(
    `/purchase-invoices/${purchaseInvoiceId}`
  )
  return response.data
}

export interface VatLineInput {
  vat_rate: string | number
  taxable_amount: string | number
  vat_amount: string | number
}

export interface PurchaseInvoiceUpdateInput {
  invoice_number?: string
  issue_date?: string
  amount_excl_vat?: string | number
  subtotal_excl_vat?: string | number
  vat_total?: string | number
  total_incl_vat?: string | number
  payment_status?: string
  payment_method?: string
  paid_amount?: string | number
  amount_payable?: string | number
  confirmed_ledger_account?: string
  suggested_ledger_account?: string
  vat_deductibility_pct?: string | number
  due_date?: string
  invoice_period_start?: string
  invoice_period_end?: string
  payment_iban?: string
  payment_bic?: string
  payment_structured_reference?: string
  vat_regime?: string
  is_non_eu_supplier?: boolean
  requires_reverse_charge?: boolean
  needs_review?: boolean
  source_ref?: string
  vat_lines?: VatLineInput[]
}

export async function updatePurchaseInvoice(
  purchaseInvoiceId: string,
  data: PurchaseInvoiceUpdateInput
): Promise<PurchaseInvoice> {
  const response = await api.patch<PurchaseInvoice>(
    `/purchase-invoices/${purchaseInvoiceId}`,
    data
  )
  return response.data
}

export async function reprocessPurchaseInvoice(
  purchaseInvoiceId: string
): Promise<PurchaseInvoice> {
  const response = await api.post<PurchaseInvoice>(
    `/purchase-invoices/${purchaseInvoiceId}/reprocess`
  )
  return response.data
}

export async function deletePurchaseInvoice(
  purchaseInvoiceId: string
): Promise<void> {
  await api.delete(`/purchase-invoices/${purchaseInvoiceId}`)
}

export async function uploadPurchaseInvoiceDocuments(
  purchaseInvoiceId: string,
  files: File[]
): Promise<any[]> {
  const results = []
  for (const file of files) {
    const formData = new FormData()
    formData.append('file', file)
    const response = await api.post(
      `/purchase-invoices/${purchaseInvoiceId}/documents`,
      formData,
      { headers: { 'Content-Type': 'multipart/form-data' } }
    )
    results.push(response.data)
  }
  return results
}

export async function uploadPurchaseInvoiceDocument(
  purchaseInvoiceId: string,
  file: File
): Promise<any> {
  const formData = new FormData()
  formData.append('file', file)
  
  const response = await api.post(
    `/purchase-invoices/${purchaseInvoiceId}/documents`,
    formData,
    {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    }
  )
  return response.data
}

export async function listPurchaseInvoiceDocuments(
  purchaseInvoiceId: string
): Promise<any[]> {
  const response = await api.get(
    `/purchase-invoices/${purchaseInvoiceId}/documents`
  )
  return response.data
}

export async function fetchDocumentBlob(documentId: string): Promise<{ blob: Blob; contentType: string }> {
  const response = await api.get(`/documents/${documentId}`, { responseType: 'blob' })
  const contentType = response.headers['content-type'] || response.data.type || 'application/octet-stream'
  return { blob: response.data, contentType }
}

export async function batchImportInvoices(
  issuerId: string,
  files: File[],
  useAi: boolean = true
): Promise<{ job_id: string; total: number; status: string }> {
  const formData = new FormData()
  for (const file of files) {
    formData.append('files', file)
  }
  const response = await api.post(
    `/issuers/${issuerId}/purchase-invoices/batch-import?use_ai=${useAi}`,
    formData,
    { headers: { 'Content-Type': 'multipart/form-data' } }
  )
  return response.data
}

export async function getBatchImportJob(issuerId: string, jobId: string): Promise<any> {
  const response = await api.get(
    `/issuers/${issuerId}/purchase-invoices/batch-import/${jobId}`
  )
  return response.data
}

export async function extractInvoiceFromDocument(
  file: File,
  useAi: boolean = true
): Promise<any> {
  const formData = new FormData()
  formData.append('file', file)
  
  const response = await api.post(
    `/purchase-invoices/extract-from-document?use_ai=${useAi}`,
    formData,
    {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    }
  )
  return response.data
}
