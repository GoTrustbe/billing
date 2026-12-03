import { api } from './api'
import type { Invoice, InvoiceCreate, InvoiceFilters, InvoiceStatus } from '@/types'

export async function listInvoices(issuerId: string, filters: InvoiceFilters = {}): Promise<{
  items: Invoice[]
  total: number
  page: number
  limit: number
}> {
  const params = new URLSearchParams()
  
  if (filters.status) params.append('status', filters.status)
  if (filters.type) params.append('type', filters.type)
  if (filters.date_from) params.append('date_from', filters.date_from)
  if (filters.date_to) params.append('date_to', filters.date_to)
  if (filters.platform_code) params.append('platform_code', filters.platform_code)
  if (filters.customer_id) params.append('customer_id', filters.customer_id)
  if (filters.source_type) params.append('source_type', filters.source_type)
  if (filters.search) params.append('search', filters.search)
  if (filters.page) params.append('page', filters.page.toString())
  if (filters.limit) params.append('limit', filters.limit.toString())
  if (filters.sort) params.append('sort', filters.sort)
  
  const response = await api.get<Invoice[]>(`/issuers/${issuerId}/invoices?${params.toString()}`)
  
  // Backend might return array directly, or paginated response
  // For now, assume array and wrap it
  return {
    items: Array.isArray(response.data) ? response.data : [],
    total: Array.isArray(response.data) ? response.data.length : 0,
    page: filters.page || 1,
    limit: filters.limit || 25,
  }
}

export async function getInvoice(invoiceId: string): Promise<Invoice> {
  const response = await api.get<Invoice>(`/invoices/${invoiceId}`)
  return response.data
}

export async function createInvoice(issuerId: string, data: InvoiceCreate): Promise<Invoice> {
  const response = await api.post<Invoice>(`/issuers/${issuerId}/invoices`, data)
  return response.data
}

export async function issueInvoice(invoiceId: string): Promise<Invoice> {
  const response = await api.post<Invoice>(`/invoices/${invoiceId}/issue`)
  return response.data
}

export async function sendInvoice(invoiceId: string): Promise<Invoice> {
  const response = await api.post<Invoice>(`/invoices/${invoiceId}/send`)
  return response.data
}

export async function markPaid(invoiceId: string): Promise<Invoice> {
  const response = await api.post<Invoice>(`/invoices/${invoiceId}/mark-paid`)
  return response.data
}

export async function cancelInvoice(invoiceId: string): Promise<Invoice> {
  const response = await api.post<Invoice>(`/invoices/${invoiceId}/cancel`)
  return response.data
}

export async function downloadInvoicePdf(invoiceId: string): Promise<Blob> {
  const response = await api.get(`/invoices/${invoiceId}/pdf`, {
    responseType: 'blob',
  })
  return response.data
}

export async function downloadInvoiceXml(invoiceId: string): Promise<Blob> {
  const response = await api.get(`/invoices/${invoiceId}/peppol-xml`, {
    responseType: 'blob',
  })
  return response.data
}

export async function updateInvoice(invoiceId: string, data: { due_date?: string; notes?: string; payment_terms_days?: number; status?: InvoiceStatus }): Promise<Invoice> {
  const response = await api.patch<Invoice>(`/invoices/${invoiceId}`, data)
  return response.data
}

export async function deleteInvoice(invoiceId: string): Promise<void> {
  await api.delete(`/invoices/${invoiceId}`)
}

export async function createCreditNote(invoiceId: string, data: { reason: string; lines: Array<{ description: string; product_code: string; quantity: string; unit_price_excl_vat: string; vat_rate: string }> }): Promise<Invoice> {
  const response = await api.post<Invoice>(`/invoices/${invoiceId}/credit-note`, data)
  return response.data
}

export async function regenerateInvoiceDocuments(invoiceId: string): Promise<Invoice> {
  const response = await api.post<Invoice>(`/invoices/${invoiceId}/regenerate`)
  return response.data
}

export async function resendInvoice(invoiceId: string): Promise<Invoice> {
  const response = await api.post<Invoice>(`/invoices/${invoiceId}/resend`)
  return response.data
}

