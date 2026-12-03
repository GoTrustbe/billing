import { api } from './api'
import type {
  AccountingPeriod,
  GeneralLedger,
  Journal,
  JournalEntry,
  JournalEntryDetail,
  LedgerAccount,
  TrialBalance,
} from '@/types'

// ── Periods ──────────────────────────────────────────────────────────────

export async function listPeriods(issuerId: string): Promise<AccountingPeriod[]> {
  const r = await api.get<AccountingPeriod[]>(`/issuers/${issuerId}/accounting/periods`)
  return r.data
}

export interface CreatePeriodInput {
  name: string
  start_date: string
  end_date: string
  fiscal_year: number
}

export async function createPeriod(
  issuerId: string,
  data: CreatePeriodInput
): Promise<AccountingPeriod> {
  const r = await api.post<AccountingPeriod>(
    `/issuers/${issuerId}/accounting/periods`,
    data
  )
  return r.data
}

export async function closePeriod(periodId: string): Promise<AccountingPeriod> {
  const r = await api.post<AccountingPeriod>(`/accounting/periods/${periodId}/close`)
  return r.data
}

export async function reopenPeriod(periodId: string): Promise<AccountingPeriod> {
  const r = await api.post<AccountingPeriod>(`/accounting/periods/${periodId}/reopen`)
  return r.data
}

// ── Ledger accounts ──────────────────────────────────────────────────────

export interface LedgerAccountFilters {
  account_class?: number
  active_only?: boolean
  search?: string
}

export async function listLedgerAccounts(
  issuerId: string,
  filters: LedgerAccountFilters = {}
): Promise<LedgerAccount[]> {
  const params = new URLSearchParams()
  if (filters.account_class !== undefined) params.append('account_class', String(filters.account_class))
  if (filters.active_only) params.append('active_only', 'true')
  if (filters.search) params.append('search', filters.search)
  const r = await api.get<LedgerAccount[]>(
    `/issuers/${issuerId}/accounting/ledger-accounts?${params.toString()}`
  )
  return r.data
}

export interface UpdateLedgerAccountInput {
  account_name?: string
  description?: string
  is_active?: boolean
}

export async function updateLedgerAccount(
  accountId: string,
  data: UpdateLedgerAccountInput
): Promise<LedgerAccount> {
  const r = await api.patch<LedgerAccount>(`/accounting/ledger-accounts/${accountId}`, data)
  return r.data
}

// ── Journals ─────────────────────────────────────────────────────────────

export async function listJournals(issuerId: string): Promise<Journal[]> {
  const r = await api.get<Journal[]>(`/issuers/${issuerId}/accounting/journals`)
  return r.data
}

// ── Journal entries ──────────────────────────────────────────────────────

export interface JournalEntryFilters {
  journal_code?: string
  period_id?: string
  date_from?: string
  date_to?: string
  limit?: number
}

export async function listJournalEntries(
  issuerId: string,
  filters: JournalEntryFilters = {}
): Promise<JournalEntry[]> {
  const params = new URLSearchParams()
  if (filters.journal_code) params.append('journal_code', filters.journal_code)
  if (filters.period_id) params.append('period_id', filters.period_id)
  if (filters.date_from) params.append('date_from', filters.date_from)
  if (filters.date_to) params.append('date_to', filters.date_to)
  if (filters.limit) params.append('limit', String(filters.limit))
  const r = await api.get<JournalEntry[]>(
    `/issuers/${issuerId}/accounting/journal-entries?${params.toString()}`
  )
  return r.data
}

export async function getJournalEntry(entryId: string): Promise<JournalEntryDetail> {
  const r = await api.get<JournalEntryDetail>(`/accounting/journal-entries/${entryId}`)
  return r.data
}

// ── General ledger (grootboek) ───────────────────────────────────────────

export async function getGeneralLedger(
  issuerId: string,
  accountCode: string,
  periodId: string
): Promise<GeneralLedger> {
  const r = await api.get<GeneralLedger>(
    `/issuers/${issuerId}/accounting/general-ledger`,
    { params: { account_code: accountCode, period_id: periodId } }
  )
  return r.data
}

// ── Trial balance (proefbalans) ──────────────────────────────────────────

export async function getTrialBalance(
  issuerId: string,
  periodId: string,
  includeZero = false
): Promise<TrialBalance> {
  const r = await api.get<TrialBalance>(
    `/issuers/${issuerId}/accounting/trial-balance`,
    { params: { period_id: periodId, include_zero: includeZero } }
  )
  return r.data
}
