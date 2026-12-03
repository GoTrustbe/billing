import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Skeleton } from '@/components/ui/Skeleton'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { formatCurrency, formatDateNL } from '@/utils/format'
import {
  listLedgerAccounts,
  listPeriods,
  getGeneralLedger,
} from '@/services/accountingService'

export function GrootboekPage() {
  const { user } = useAuth()
  const { selectedIssuer, selectedIssuerId } = useIssuer()
  const issuerId = selectedIssuerId || user?.issuer_id || ''

  const isDoubleEntry = selectedIssuer?.bookkeeping_mode === 'DOUBLE_ENTRY'

  const [periodId, setPeriodId] = useState('')
  const [accountCode, setAccountCode] = useState('')

  const { data: periods = [] } = useQuery({
    queryKey: ['periods', issuerId],
    queryFn: () => listPeriods(issuerId),
    enabled: !!issuerId && isDoubleEntry,
  })

  const { data: accounts = [] } = useQuery({
    queryKey: ['ledger-accounts', issuerId, 'all'],
    queryFn: () => listLedgerAccounts(issuerId, { active_only: true }),
    enabled: !!issuerId && isDoubleEntry,
  })

  useEffect(() => {
    if (!periodId && periods.length > 0) {
      setPeriodId((periods.find((p) => !p.closed_at) ?? periods[0]).id)
    }
  }, [periods, periodId])

  const { data: ledger, isLoading } = useQuery({
    queryKey: ['general-ledger', issuerId, accountCode, periodId],
    queryFn: () => getGeneralLedger(issuerId, accountCode, periodId),
    enabled: !!issuerId && !!accountCode && !!periodId && isDoubleEntry,
  })

  if (selectedIssuer && !isDoubleEntry) {
    return (
      <div className="p-6">
        <Card>
          <CardContent className="p-6">
            Grootboek is alleen beschikbaar voor issuers met dubbele boekhouding.
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="p-6 space-y-4">
      <h1 className="text-2xl font-bold">Grootboek</h1>

      <Card>
        <CardContent className="p-4 flex flex-wrap gap-3 items-end">
          <div>
            <label className="block text-xs text-gray-600 mb-1">Periode</label>
            <select
              className="border rounded px-2 py-1 text-sm"
              value={periodId}
              onChange={(e) => setPeriodId(e.target.value)}
            >
              {periods.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
          <div className="flex-1 min-w-[300px]">
            <label className="block text-xs text-gray-600 mb-1">Rekening</label>
            <select
              className="border rounded px-2 py-1 text-sm w-full"
              value={accountCode}
              onChange={(e) => setAccountCode(e.target.value)}
            >
              <option value="">Kies een rekening…</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.account_code}>
                  {a.account_code} — {a.account_name}
                </option>
              ))}
            </select>
          </div>
        </CardContent>
      </Card>

      {!accountCode ? (
        <Card>
          <CardContent className="p-6 text-gray-600">
            Selecteer een rekening om het grootboek te zien.
          </CardContent>
        </Card>
      ) : isLoading ? (
        <Skeleton className="h-64" />
      ) : ledger ? (
        <Card>
          <CardHeader>
            <CardTitle>
              {ledger.account_code} — {ledger.account_name}{' '}
              <span className="text-sm font-normal text-gray-500">
                (klasse {ledger.account_class}, zijde {ledger.balance_side})
              </span>
            </CardTitle>
          </CardHeader>
          <CardContent className="p-0">
            <table className="w-full text-sm">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-2 text-left font-medium">Datum</th>
                  <th className="px-4 py-2 text-left font-medium">Dagboek</th>
                  <th className="px-4 py-2 text-left font-medium">Nr</th>
                  <th className="px-4 py-2 text-left font-medium">Omschrijving</th>
                  <th className="px-4 py-2 text-right font-medium">Debet</th>
                  <th className="px-4 py-2 text-right font-medium">Credit</th>
                  <th className="px-4 py-2 text-right font-medium">Saldo</th>
                </tr>
              </thead>
              <tbody>
                {ledger.lines.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="px-4 py-4 text-center text-gray-500">
                      Geen boekingen op deze rekening in deze periode.
                    </td>
                  </tr>
                ) : (
                  ledger.lines.map((l) => (
                    <tr key={`${l.entry_id}-${l.entry_number}-${l.line_description ?? ''}`} className="border-t">
                      <td className="px-4 py-2">{formatDateNL(l.entry_date)}</td>
                      <td className="px-4 py-2 font-mono">{l.journal_code}</td>
                      <td className="px-4 py-2">{l.entry_number}</td>
                      <td className="px-4 py-2">
                        {l.line_description || l.description || '—'}
                      </td>
                      <td className="px-4 py-2 text-right">
                        {Number(l.debit) ? formatCurrency(l.debit) : '—'}
                      </td>
                      <td className="px-4 py-2 text-right">
                        {Number(l.credit) ? formatCurrency(l.credit) : '—'}
                      </td>
                      <td className="px-4 py-2 text-right font-medium">
                        {formatCurrency(l.balance)}
                      </td>
                    </tr>
                  ))
                )}
                <tr className="border-t-2 bg-gray-50 font-medium">
                  <td className="px-4 py-2" colSpan={4}>
                    Totaal
                  </td>
                  <td className="px-4 py-2 text-right">{formatCurrency(ledger.total_debit)}</td>
                  <td className="px-4 py-2 text-right">{formatCurrency(ledger.total_credit)}</td>
                  <td className="px-4 py-2 text-right">{formatCurrency(ledger.closing_balance)}</td>
                </tr>
              </tbody>
            </table>
          </CardContent>
        </Card>
      ) : null}
    </div>
  )
}
