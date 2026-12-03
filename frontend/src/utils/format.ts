import { format as formatDate, parseISO } from 'date-fns'
import { nl } from 'date-fns/locale'

export function formatCurrency(amount: string | number, currency = 'EUR'): string {
  const num = typeof amount === 'string' ? parseFloat(amount) : amount
  return new Intl.NumberFormat('nl-NL', {
    style: 'currency',
    currency,
  }).format(num)
}

export function formatDateNL(date: string | Date): string {
  const d = typeof date === 'string' ? parseISO(date) : date
  return formatDate(d, 'dd-MM-yyyy', { locale: nl })
}

export function formatDateTimeNL(date: string | Date): string {
  const d = typeof date === 'string' ? parseISO(date) : date
  return formatDate(d, 'dd-MM-yyyy HH:mm', { locale: nl })
}

export function formatMonthYear(date: string | Date): string {
  const d = typeof date === 'string' ? parseISO(date) : date
  return formatDate(d, 'MMMM yyyy', { locale: nl })
}



