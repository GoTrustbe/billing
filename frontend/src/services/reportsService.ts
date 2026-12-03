import { api } from './api'
import type { RevenueReport, MonthlyRevenueReport, VatReport, Resultatenbalans } from '@/types'

export async function getRevenueReport(
  issuerId: string,
  filters: {
    date_from?: string
    date_to?: string
    platform_code?: string
    source_type?: string
  } = {}
): Promise<RevenueReport> {
  const params = new URLSearchParams()
  if (filters.date_from) params.append('date_from', filters.date_from)
  if (filters.date_to) params.append('date_to', filters.date_to)
  if (filters.platform_code) params.append('platform_code', filters.platform_code)
  if (filters.source_type) params.append('source_type', filters.source_type)
  
  const response = await api.get<RevenueReport>(
    `/issuers/${issuerId}/reports/revenue?${params.toString()}`
  )
  return response.data
}

export async function getMonthlyRevenue(
  issuerId: string,
  filters: {
    year: number
    platform_code?: string
  }
): Promise<MonthlyRevenueReport> {
  const params = new URLSearchParams()
  params.append('year', filters.year.toString())
  if (filters.platform_code) params.append('platform_code', filters.platform_code)
  
  const response = await api.get<MonthlyRevenueReport>(
    `/issuers/${issuerId}/reports/revenue/monthly?${params.toString()}`
  )
  return response.data
}

export async function getVatReport(
  issuerId: string,
  filters: {
    date_from: string
    date_to: string
  }
): Promise<VatReport> {
  const params = new URLSearchParams()
  params.append('date_from', filters.date_from)
  params.append('date_to', filters.date_to)
  
  const response = await api.get<VatReport>(
    `/issuers/${issuerId}/reports/vat?${params.toString()}`
  )
  return response.data
}

export async function getResultatenbalans(
  issuerId: string,
  filters: {
    date_from: string
    date_to: string
  }
): Promise<Resultatenbalans> {
  const params = new URLSearchParams()
  params.append('date_from', filters.date_from)
  params.append('date_to', filters.date_to)
  
  const response = await api.get<Resultatenbalans>(
    `/issuers/${issuerId}/reports/resultatenbalans?${params.toString()}`
  )
  return response.data
}

export async function exportVatListingPdf(
  issuerId: string,
  dateFrom: string,
  dateTo: string
): Promise<Blob> {
  const params = new URLSearchParams()
  params.append('date_from', dateFrom)
  params.append('date_to', dateTo)
  
  const response = await api.get(
    `/issuers/${issuerId}/exports/vat-listing.pdf?${params.toString()}`,
    {
      responseType: 'blob',
    }
  )
  return response.data
}

export async function exportDagboekPdf(
  issuerId: string,
  dagboekType: 'aankoop' | 'verkoop' | 'divers',
  year: number,
  dateFrom?: string,
  dateTo?: string
): Promise<Blob> {
  const params = new URLSearchParams()
  params.append('year', year.toString())
  if (dateFrom) params.append('date_from', dateFrom)
  if (dateTo) params.append('date_to', dateTo)
  
  const response = await api.get(
    `/issuers/${issuerId}/exports/dagboek/${dagboekType}?${params.toString()}`,
    {
      responseType: 'blob',
    }
  )
  return response.data
}

export async function exportResultatenbalansPdf(
  issuerId: string,
  dateFrom: string,
  dateTo: string
): Promise<Blob> {
  const params = new URLSearchParams()
  params.append('date_from', dateFrom)
  params.append('date_to', dateTo)
  
  const response = await api.get(
    `/issuers/${issuerId}/exports/resultatenbalans.pdf?${params.toString()}`,
    {
      responseType: 'blob',
    }
  )
  return response.data
}

export async function getBtwAangifte(
  issuerId: string,
  quarter: number,
  year: number
): Promise<any> {
  const response = await api.get(
    `/issuers/${issuerId}/reports/btw-aangifte?quarter=${quarter}&year=${year}`
  )
  return response.data
}

export async function exportIntervatXml(
  issuerId: string,
  quarter: number,
  year: number
): Promise<Blob> {
  const response = await api.get(
    `/issuers/${issuerId}/exports/intervat-xml?quarter=${quarter}&year=${year}`,
    { responseType: 'blob' }
  )
  return response.data
}


export async function exportBalansPdf(
  issuerId: string,
  periodId: string
): Promise<Blob> {
  const response = await api.get(
    `/issuers/${issuerId}/exports/balans.pdf?period_id=${encodeURIComponent(periodId)}`,
    {
      responseType: 'blob',
    }
  )
  return response.data
}
