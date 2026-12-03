import { InvoiceStatus, PeppolStatus, TransmissionStatus, CustomerType } from '@/types'

export function getInvoiceStatusLabel(status: InvoiceStatus): string {
  const labels: Record<InvoiceStatus, string> = {
    [InvoiceStatus.DRAFT]: 'Concept',
    [InvoiceStatus.ISSUED]: 'Uitgegeven',
    [InvoiceStatus.SENT]: 'Verzonden',
    [InvoiceStatus.PAID]: 'Betaald',
    [InvoiceStatus.CANCELLED]: 'Geannuleerd',
  }
  return labels[status] || status
}

export function getInvoiceStatusColor(status: InvoiceStatus): string {
  const colors: Record<InvoiceStatus, string> = {
    [InvoiceStatus.DRAFT]: 'bg-gray-100 text-gray-800',
    [InvoiceStatus.ISSUED]: 'bg-blue-100 text-blue-800',
    [InvoiceStatus.SENT]: 'bg-indigo-100 text-indigo-800',
    [InvoiceStatus.PAID]: 'bg-green-100 text-green-800',
    [InvoiceStatus.CANCELLED]: 'bg-red-100 text-red-800',
  }
  return colors[status] || 'bg-gray-100 text-gray-800'
}

export function getPeppolStatusLabel(status: PeppolStatus): string {
  const labels: Record<PeppolStatus, string> = {
    [PeppolStatus.NOT_SENT]: 'Niet verzonden',
    [PeppolStatus.SENT]: 'Verzonden',
    [PeppolStatus.DELIVERED]: 'Afgeleverd',
    [PeppolStatus.FAILED]: 'Mislukt',
  }
  return labels[status] || status
}

export function getPeppolStatusColor(status: PeppolStatus): string {
  const colors: Record<PeppolStatus, string> = {
    [PeppolStatus.NOT_SENT]: 'bg-gray-100 text-gray-800',
    [PeppolStatus.SENT]: 'bg-blue-100 text-blue-800',
    [PeppolStatus.DELIVERED]: 'bg-green-100 text-green-800',
    [PeppolStatus.FAILED]: 'bg-red-100 text-red-800',
  }
  return colors[status] || 'bg-gray-100 text-gray-800'
}

export function getTransmissionStatusLabel(status: TransmissionStatus): string {
  const labels: Record<TransmissionStatus, string> = {
    [TransmissionStatus.QUEUED]: 'In wachtrij',
    [TransmissionStatus.SENT]: 'Verzonden',
    [TransmissionStatus.DELIVERED]: 'Afgeleverd',
    [TransmissionStatus.FAILED]: 'Mislukt',
    [TransmissionStatus.RECEIVED]: 'Ontvangen',
    [TransmissionStatus.PROCESSED]: 'Verwerkt',
  }
  return labels[status] || status
}

export function getCustomerTypeLabel(type: CustomerType): string {
  return type === CustomerType.B2B ? 'B2B' : 'B2C'
}



