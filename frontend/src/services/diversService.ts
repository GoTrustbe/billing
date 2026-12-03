import { api } from './api'
import type { DiversTransaction, DiversTransactionType, DiversTransactionStatus } from '@/types'

export interface DiversTransactionCreateInput {
  transaction_type: DiversTransactionType
  transaction_date: string
  description: string
  reference_number?: string
  amount_excl_vat: string | number
  vat_amount: string | number
  amount_incl_vat: string | number
  currency?: string
  vat_code_id?: string
  category?: string
  account_code?: string
  notes?: string
  source_type?: string
  source_ref?: string
}

export interface DiversTransactionUpdateInput {
  transaction_type?: DiversTransactionType
  transaction_date?: string
  description?: string
  reference_number?: string
  amount_excl_vat?: string | number
  vat_amount?: string | number
  amount_incl_vat?: string | number
  currency?: string
  vat_code_id?: string
  category?: string
  account_code?: string
  notes?: string
  status?: DiversTransactionStatus
}

export async function listDiversTransactions(
  issuerId: string,
  filters: {
    transaction_type?: DiversTransactionType
    date_from?: string
    date_to?: string
    category?: string
    search?: string
  } = {}
): Promise<DiversTransaction[]> {
  const params = new URLSearchParams()
  if (filters.transaction_type) params.append('transaction_type', filters.transaction_type)
  if (filters.date_from) params.append('date_from', filters.date_from)
  if (filters.date_to) params.append('date_to', filters.date_to)
  if (filters.category) params.append('category', filters.category)
  if (filters.search) params.append('search', filters.search)

  const response = await api.get<DiversTransaction[]>(
    `/issuers/${issuerId}/divers-transactions?${params.toString()}`
  )
  return response.data
}

export async function createDiversTransaction(
  issuerId: string,
  data: DiversTransactionCreateInput
): Promise<DiversTransaction> {
  const response = await api.post<DiversTransaction>(
    `/issuers/${issuerId}/divers-transactions`,
    data
  )
  return response.data
}

export async function getDiversTransaction(
  transactionId: string
): Promise<DiversTransaction> {
  const response = await api.get<DiversTransaction>(
    `/divers-transactions/${transactionId}`
  )
  return response.data
}

export async function updateDiversTransaction(
  transactionId: string,
  data: DiversTransactionUpdateInput
): Promise<DiversTransaction> {
  const response = await api.patch<DiversTransaction>(
    `/divers-transactions/${transactionId}`,
    data
  )
  return response.data
}

export async function deleteDiversTransaction(
  transactionId: string
): Promise<void> {
  await api.delete(`/divers-transactions/${transactionId}`)
}
