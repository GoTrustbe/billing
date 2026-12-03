import { api } from './api'
import type { Issuer, APIClient } from '@/types'

export async function listIssuers(): Promise<Issuer[]> {
  const response = await api.get<Issuer[]>('/issuers')
  return response.data
}

export async function getIssuer(issuerId: string): Promise<Issuer> {
  const response = await api.get<Issuer>(`/issuers/${issuerId}`)
  return response.data
}

export interface IssuerCreate {
  legal_name: string
  trade_name?: string
  address_street: string
  address_city: string
  address_postal_code: string
  address_country_code: string
  vat_number?: string
  bank_iban?: string
  bank_bic?: string
  bank_name?: string
  invoice_prefix: string
  invoice_sequence_scope: 'YEARLY' | 'GLOBAL'
  peppol_participant_id?: string
  peppol_endpoint_id?: string
  maventa_company_uuid?: string
  maventa_api_key_encrypted?: string
}

export async function createIssuer(data: IssuerCreate): Promise<Issuer> {
  const response = await api.post<Issuer>('/issuers', data)
  return response.data
}

export async function updateIssuer(issuerId: string, data: Partial<IssuerCreate>): Promise<Issuer> {
  const response = await api.patch<Issuer>(`/issuers/${issuerId}`, data)
  return response.data
}

export async function listAPIClients(issuerId: string): Promise<APIClient[]> {
  const response = await api.get<APIClient[]>(`/issuers/${issuerId}/clients`)
  return response.data
}

export interface APIClientCreateResponse extends APIClient {
  api_key: string
}

export async function createAPIClient(
  issuerId: string,
  data: {
    name: string
    platform_code: string
    api_key: string
  }
): Promise<APIClientCreateResponse> {
  const response = await api.post<APIClientCreateResponse>(`/issuers/${issuerId}/clients`, data)
  return response.data
}

export async function regenerateAPIClientKey(clientId: string): Promise<APIClientCreateResponse> {
  const response = await api.post<APIClientCreateResponse>(`/clients/${clientId}/regenerate-api-key`)
  return response.data
}

export async function getAPIClientKey(clientId: string): Promise<APIClientCreateResponse> {
  const response = await api.get<APIClientCreateResponse>(`/clients/${clientId}/api-key`)
  return response.data
}

export async function resetSequences(issuerId: string): Promise<{ success: boolean; message: string; reset_count: number }> {
  const response = await api.post<{ success: boolean; message: string; reset_count: number }>(
    `/admin/issuers/${issuerId}/reset-sequences`
  )
  return response.data
}

export async function registerMaventaWebhook(
  issuerId: string,
  webhookUrl?: string
): Promise<{ success: boolean; message: string; webhook_url: string }> {
  const response = await api.post<{ success: boolean; message: string; webhook_url: string }>(
    `/admin/issuers/${issuerId}/register-webhook`,
    webhookUrl ? { webhook_url: webhookUrl } : undefined
  )
  return response.data
}

