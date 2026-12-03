import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Skeleton } from '@/components/ui/Skeleton'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { formatCurrency } from '@/utils/format'
import { listPeriods, getTrialBalance } from '@/services/accountingService'
import { exportBalansPdf } from '@/services/reportsService'
import type { TrialBalanceRow } from '@/types'

export function ProefbalansPage() {
  const { user } = useAuth()
  const { selectedIssuer, selectedIssuerId } = useIssuer()
  const issuerId = selectedIssuerId || user?.issuer_id || ''

  const [periodId, setPeriodId] = useState<string>('')
  const [includeZero, setIncludeZero] = useState(false)

  const isDoubleEntry = selectedIssuer?.bookkeeping_mode === 'DOUBLE_ENTRY'

  const { data: periods = [] } = useQuery({
    queryKey: ['periods', issuerId],
    queryFn: () => listPeriods(issuerId),
    enabled: !!issuerId && isDoubleEntry,
  })

  // Default to the most-recent open period.
  useEffect(() => {
    if (!periodId && periods.length > 0) {
      const open = periods.find((p) => !p.closed_at) ?? periods[0]
      setPeriodId(open.id)
    }
  }, [periods, periodId])

  const { data: balance, isLoading } = useQuery({
    queryKey: ['trial-balance', issuerId, periodId, includeZero],
    queryFn: () => getTrialBalance(issuerId, periodId, includeZero),
    enabled: !!issuerId && !!periodId && isDoubleEntry,
  })

  if (selectedIssuer && !isDoubleEntry) {
    return (
      <div className="p-6">
        <Card>
          <CardContent className="p-6">
            Proefbalans is alleen beschikbaar voor issuers met dubbele boekhouding.
          </CardContent>
        </Card>
      </div>
    )
  }

  // Group rows by class for clarity.
  const grouped = (balance?.rows ?? []).reduce<Record<number, TrialBalanceRow[]>>(
    (acc, r) => {
      ;(acc[r.account_class] ||= []).push(r)
      return acc
    },
    {}
  )

  const [downloadingBalans, setDownloadingBalans] = useState(false)
  const handleDownloadBalans = async () => {
    if (!periodId) return
    setDownloadingBalans(true)
    try {
      const blob = await exportBalansPdf(issuerId, periodId)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `balans_${periodId}.pdf`
      document.body.appendChild(a)
      a.click()
      a.remove()
      window.URL.revokeObjectURL(url)
    } finally {
      setDownloadingBalans(false)
    }
  }

  return (
    <div className="p-6 space-y-4">
      <h1 className="text-2xl font-bold">Proefbalans</h1>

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
                  {p.name} {p.closed_at ? '(afgesloten)' : ''}
                </option>
              ))}
            </select>
          </div>
          <label className="flex items-center gap-2 text-sm pb-2">
            <input
              type="checkbox"
              checked={includeZero}
              onChange={(e) => setIncludeZero(e.target.checked)}
            />
            Toon nul-saldo's
          </label>
          <button
            type="button"
            onClick={handleDownloadBalans}
            disabled={!periodId || downloadingBalans}
            className="ml-auto border rounded px-3 py-1 text-sm bg-blue-600 text-white disabled:opacity-50"
          >
            {downloadingBalans ? 'Bezig...' : 'Balans downloaden (PDF)'}
          </button>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-64" />
      ) : balance ? (
        <>
          {Object.keys(grouped)
            .map(Number)
            .sort((a, b) => a - b)
            .map((klasse) => {
              const rows = grouped[klasse]
              const sumD = rows.reduce((s, r) => s + Number(r.total_debit), 0)
              const sumC = rows.reduce((s, r) => s + Number(r.total_credit), 0)
              return (
                <Card key={klasse}>
                  <CardHeader>
                    <CardTitle>Klasse {klasse}</CardTitle>
                  </CardHeader>
                  <CardContent className="p-0">
                    <table className="w-full text-sm">
                      <thead className="bg-gray-50">
                        <tr>
                          <th className="px-4 py-2 text-left font-medium">Code</th>
                          <th className="px-4 py-2 text-left font-medium">Naam</th>
                          <th className="px-4 py-2 text-right font-medium">Debet</th>
                          <th className="px-4 py-2 text-right font-medium">Credit</th>
                          <th className="px-4 py-2 text-right font-medium">Saldo</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((r) => (
                          <tr key={r.account_code} className="border-t">
                            <td className="px-4 py-2 font-mono">{r.account_code}</td>
                            <td className="px-4 py-2">{r.account_name}</td>
                            <td className="px-4 py-2 text-right">
                              {Number(r.total_debit) ? formatCurrency(r.total_debit) : '—'}
                            </td>
                            <td className="px-4 py-2 text-right">
                              {Number(r.total_credit) ? formatCurrency(r.total_credit) : '—'}
                            </td>
                            <td className="px-4 py-2 text-right font-medium">
                              {formatCurrency(r.balance)}{' '}
                              <span className="text-xs text-gray-500">{r.balance_side}</span>
                            </td>
                          </tr>
                        ))}
                        <tr className="border-t bg-gray-50 font-medium">
                          <td className="px-4 py-2" colSpan={2}>
                            Subtotaal klasse {klasse}
                          </td>
                          <td className="px-4 py-2 text-right">{formatCurrency(sumD)}</td>
                          <td className="px-4 py-2 text-right">{formatCurrency(sumC)}</td>
                          <td className="px-4 py-2"></td>
                        </tr>
                      </tbody>
                    </table>
                  </CardContent>
                </Card>
              )
            })}

          <Card>
            <CardContent className="p-4">
              <div className="flex justify-between font-bold">
                <span>Totaal</span>
                <span>
                  D {formatCurrency(balance.total_debit)} / C {formatCurrency(balance.total_credit)}
                </span>
              </div>
              {Number(balance.total_debit) !== Number(balance.total_credit) && (
                <div className="text-red-600 text-sm mt-1">
                  ⚠ Niet in evenwicht — verschil:{' '}
                  {formatCurrency(Number(balance.total_debit) - Number(balance.total_credit))}
                </div>
              )}
            </CardContent>
          </Card>
        </>
      ) : null}
    </div>
  )
}
