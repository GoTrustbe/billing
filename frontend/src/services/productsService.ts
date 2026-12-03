import { api } from './api'
import type { Product } from '@/types'

export interface ProductCreate {
  product_code: string
  description: string
  unit_price_excl_vat: number
  vat_rate: number
  currency?: string
  is_active?: boolean
}

export interface ProductUpdate {
  description?: string
  unit_price_excl_vat?: number
  vat_rate?: number
  currency?: string
  is_active?: boolean
}

export async function listProducts(issuerId: string, filters?: { is_active?: boolean; search?: string }): Promise<Product[]> {
  const params = new URLSearchParams()
  if (filters?.is_active !== undefined) params.append('is_active', filters.is_active.toString())
  if (filters?.search) params.append('search', filters.search)
  
  const response = await api.get<Product[]>(`/issuers/${issuerId}/products?${params.toString()}`)
  return response.data
}

export async function getProduct(productId: string): Promise<Product> {
  const response = await api.get<Product>(`/products/${productId}`)
  return response.data
}

export async function createProduct(issuerId: string, data: ProductCreate): Promise<Product> {
  const response = await api.post<Product>(`/issuers/${issuerId}/products`, data)
  return response.data
}

export async function updateProduct(productId: string, data: ProductUpdate): Promise<Product> {
  const response = await api.patch<Product>(`/products/${productId}`, data)
  return response.data
}

export async function deleteProduct(productId: string): Promise<void> {
  await api.delete(`/products/${productId}`)
}



