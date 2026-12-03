import { api } from './api'
import type { Document } from '@/types'

export interface DocumentsListParams {
  issuer_id?: string
  invoice_id?: string
  kind?: string
  page?: number
  limit?: number
}

export async function listDocuments(
  params: DocumentsListParams = {}
): Promise<Document[]> {
  const searchParams = new URLSearchParams()
  if (params.issuer_id) searchParams.append('issuer_id', params.issuer_id)
  if (params.invoice_id) searchParams.append('invoice_id', params.invoice_id)
  if (params.kind) searchParams.append('kind', params.kind)
  if (params.page) searchParams.append('page', params.page.toString())
  if (params.limit) searchParams.append('limit', params.limit.toString())
  
  const response = await api.get<Document[]>(
    `/documents?${searchParams.toString()}`
  )
  return response.data
}

export function getDocumentUrl(documentId: string): string {
  return `/api/v1/documents/${documentId}`
}

export function getInvoicePdfUrl(invoiceId: string): string {
  return `/api/v1/invoices/${invoiceId}/pdf`
}

export function getInvoicePeppolXmlUrl(invoiceId: string): string {
  return `/api/v1/invoices/${invoiceId}/peppol-xml`
}

