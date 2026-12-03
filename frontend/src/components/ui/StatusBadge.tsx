import { InvoiceStatus, PeppolStatus } from '@/types'
import { getInvoiceStatusLabel, getInvoiceStatusColor, getPeppolStatusLabel, getPeppolStatusColor } from '@/utils/status'

interface InvoiceStatusBadgeProps {
  status: InvoiceStatus
}

export function InvoiceStatusBadge({ status }: InvoiceStatusBadgeProps) {
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${getInvoiceStatusColor(status)}`}>
      {getInvoiceStatusLabel(status)}
    </span>
  )
}

interface PeppolStatusBadgeProps {
  status: PeppolStatus
}

export function PeppolStatusBadge({ status }: PeppolStatusBadgeProps) {
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium ${getPeppolStatusColor(status)}`}>
      {getPeppolStatusLabel(status)}
    </span>
  )
}

