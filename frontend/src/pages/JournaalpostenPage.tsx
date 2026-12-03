import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { formatCurrency, formatDateNL } from '@/utils/format'
import {
  listJournalEntries,
  listJournals,
  listPeriods,
  getJournalEntry,
} from '@/services/accountingService'

export function JournaalpostenPage() {
  const { user } = useAuth()
  const { selectedIssuer, selectedIssuerId } = useIssuer()
  const issuerId = selectedIssuerId || user?.issuer_id || ''

  const isDoubleEntry = selectedIssuer?.bookkeeping_mode === 'DOUBLE_ENTRY'

  const [periodId, setPeriodId] = useState('')
  const [journalCode, setJournalCode] = useState('')
  const [openEntryId, setOpenEntryId] = useState<string | null>(null)

  const { data: periods = [] } = useQuery({
    queryKey: ['periods', issuerId],
    queryFn: () => listPeriods(issuerId),
    enabled: !!issuerId && isDoubleEntry,
  })

  const { data: journals = [] } = useQuery({
    queryKey: ['journals', issuerId],
    queryFn: () => listJournals(issuerId),
    enabled: !!issuerId && isDoubleEntry,
  })

  useEffect(() => {
    if (!periodId && periods.length > 0) {
      setPeriodId((periods.find((p) => !p.closed_at) ?? periods[0]).id)
    }
  }, [periods, periodId])

  const { data: entries = [], isLoading } = useQuery({
    queryKey: ['journal-entries', issuerId, periodId, journalCode],
    queryFn: () =>
      listJournalEntries(issuerId, {
        period_id: periodId || undefined,
        journal_code: journalCode || undefined,
        limit: 500,
      }),
    enabled: !!issuerId && !!periodId && isDoubleEntry,
  })

  const { data: detail } = useQuery({
    queryKey: ['journal-entry', openEntryId],
    queryFn: () => getJournalEntry(openEntryId!),
    enabled: !!openEntryId,
  })

  if (selectedIssuer && !isDoubleEntry) {
    return (
      <div className="p-6">
        <Card>
          <CardContent className="p-6">
            Journaalposten zijn alleen beschikbaar voor issuers met dubbele boekhouding.
          </CardContent>
        </Card>
      </div>
    )
  }

  // Group entries by journal_code for the list view.
  const grouped = entries.reduce<Record<string, typeof entries>>((acc, e) => {
    ;(acc[e.journal_code] ||= []).push(e)
    return acc
  }, {})

  return (
    <div className="p-6 space-y-4">
      <h1 className="text-2xl font-bold">Journaalposten</h1>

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
          <div>
            <label className="block text-xs text-gray-600 mb-1">Dagboek</label>
            <select
              className="border rounded px-2 py-1 text-sm"
              value={journalCode}
              onChange={(e) => setJournalCode(e.target.value)}
            >
              <option value="">Alle dagboeken</option>
              {journals.map((j) => (
                <option key={j.code} value={j.code}>
                  {j.code} — {j.name}
                </option>
              ))}
            </select>
          </div>
          <span className="text-sm text-gray-500 pb-2 ml-auto">
            {entries.length} boeking(en)
          </span>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-64" />
      ) : (
        Object.keys(grouped)
          .sort()
          .map((code) => (
            <Card key={code}>
              <CardHeader>
                <CardTitle>{code} — {journals.find((j) => j.code === code)?.name}</CardTitle>
              </CardHeader>
              <CardContent className="p-0">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="px-4 py-2 text-left font-medium">Nr</th>
                      <th className="px-4 py-2 text-left font-medium">Datum</th>
                      <th className="px-4 py-2 text-left font-medium">Omschrijving</th>
                      <th className="px-4 py-2 text-right font-medium">Bedrag</th>
                      <th className="px-4 py-2 text-right"></th>
                    </tr>
                  </thead>
                  <tbody>
                    {grouped[code].map((e) => (
                      <tr key={e.id} className="border-t hover:bg-gray-50">
                        <td className="px-4 py-2 font-mono">{code}/{e.entry_number}</td>
                        <td className="px-4 py-2">{formatDateNL(e.entry_date)}</td>
                        <td className="px-4 py-2">{e.description}</td>
                        <td className="px-4 py-2 text-right">{formatCurrency(e.total_debit)}</td>
                        <td className="px-4 py-2 text-right">
                          <Button variant="ghost" size="sm" onClick={() => setOpenEntryId(e.id)}>
                            Open
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </CardContent>
            </Card>
          ))
      )}

      <Modal
        isOpen={!!openEntryId}
        onClose={() => setOpenEntryId(null)}
        title={detail ? `${detail.journal_code}/${detail.entry_number} — ${detail.description ?? ''}` : 'Journaalpost'}
      >
        {detail ? (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-2 text-sm">
              <div><span className="text-gray-500">Datum:</span> {formatDateNL(detail.entry_date)}</div>
              <div><span className="text-gray-500">Geboekt op:</span> {detail.posted_at ? formatDateNL(detail.posted_at) : '—'}</div>
              <div><span className="text-gray-500">Bron:</span> {detail.source_type ?? '—'}</div>
              <div><span className="text-gray-500">Bron-id:</span> <code className="text-xs">{detail.source_id?.slice(0, 8) ?? '—'}</code></div>
            </div>
            <table className="w-full text-sm">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-3 py-2 text-left font-medium">#</th>
                  <th className="px-3 py-2 text-left font-medium">Rekening</th>
                  <th className="px-3 py-2 text-left font-medium">Omschrijving</th>
                  <th className="px-3 py-2 text-right font-medium">Debet</th>
                  <th className="px-3 py-2 text-right font-medium">Credit</th>
                </tr>
              </thead>
              <tbody>
                {detail.lines.map((l) => (
                  <tr key={l.id} className="border-t">
                    <td className="px-3 py-2">{l.line_no}</td>
                    <td className="px-3 py-2"><span className="font-mono">{l.account_code}</span> {l.account_name}</td>
                    <td className="px-3 py-2">{l.description ?? '—'}</td>
                    <td className="px-3 py-2 text-right">{Number(l.debit) ? formatCurrency(l.debit) : '—'}</td>
                    <td className="px-3 py-2 text-right">{Number(l.credit) ? formatCurrency(l.credit) : '—'}</td>
                  </tr>
                ))}
                <tr className="border-t-2 bg-gray-50 font-medium">
                  <td className="px-3 py-2" colSpan={3}>Totaal</td>
                  <td className="px-3 py-2 text-right">{formatCurrency(detail.total_debit)}</td>
                  <td className="px-3 py-2 text-right">{formatCurrency(detail.total_credit)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        ) : (
          <Skeleton className="h-32" />
        )}
      </Modal>
    </div>
  )
}
