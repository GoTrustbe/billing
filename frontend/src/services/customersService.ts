import { api } from './api'
import type { Customer, CustomerCreate, CustomerFilters } from '@/types'

export async function listCustomers(issuerId: string, filters: CustomerFilters = {}): Promise<{
  items: Customer[]
  total: number
  page: number
  limit: number
}> {
  const params = new URLSearchParams()
  
  if (filters.type) params.append('type', filters.type)
  if (filters.country_code) params.append('country_code', filters.country_code)
  if (filters.search) params.append('search', filters.search)
  if (filters.page) params.append('page', filters.page.toString())
  if (filters.limit) params.append('limit', filters.limit.toString())
  
  const response = await api.get<Customer[]>(`/issuers/${issuerId}/customers?${params.toString()}`)
  
  return {
    items: Array.isArray(response.data) ? response.data : [],
    total: Array.isArray(response.data) ? response.data.length : 0,
    page: filters.page || 1,
    limit: filters.limit || 25,
  }
}

export async function getCustomer(customerId: string): Promise<Customer> {
  const response = await api.get<Customer>(`/customers/${customerId}`)
  return response.data
}

export async function createCustomer(issuerId: string, data: CustomerCreate): Promise<Customer> {
  const response = await api.post<Customer>(`/issuers/${issuerId}/customers`, data)
  return response.data
}

export async function updateCustomer(customerId: string, data: Partial<CustomerCreate>): Promise<Customer> {
  const response = await api.patch<Customer>(`/customers/${customerId}`, data)
  return response.data
}

export async function deleteCustomer(customerId: string): Promise<void> {
  await api.delete(`/customers/${customerId}`)
}

