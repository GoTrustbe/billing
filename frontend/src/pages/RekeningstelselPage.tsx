import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { useToast } from '@/components/ui/Toast'
import {
  listLedgerAccounts,
  updateLedgerAccount,
  type UpdateLedgerAccountInput,
} from '@/services/accountingService'
import type { LedgerAccount } from '@/types'

const CLASS_LABELS: Record<number, string> = {
  1: '1 — Eigen vermogen, voorzieningen, schulden > 1 jaar',
  2: '2 — Vaste activa',
  3: '3 — Voorraden',
  4: '4 — Vorderingen en schulden ≤ 1 jaar',
  5: '5 — Geldbeleggingen en liquide middelen',
  6: '6 — Kosten',
  7: '7 — Opbrengsten',
}

export function RekeningstelselPage() {
  const { user } = useAuth()
  const { selectedIssuer, selectedIssuerId } = useIssuer()
  const { showToast } = useToast()
  const queryClient = useQueryClient()
  const issuerId = selectedIssuerId || user?.issuer_id || ''

  const [classFilter, setClassFilter] = useState<number | ''>('')
  const [search, setSearch] = useState('')
  const [activeOnly, setActiveOnly] = useState(false)
  const [editing, setEditing] = useState<LedgerAccount | null>(null)
  const [editForm, setEditForm] = useState<UpdateLedgerAccountInput>({})

  const { data: accounts = [], isLoading } = useQuery({
    queryKey: ['ledger-accounts', issuerId, classFilter, search, activeOnly],
    queryFn: () =>
      listLedgerAccounts(issuerId, {
        account_class: classFilter || undefined,
        search: search || undefined,
        active_only: activeOnly,
      }),
    enabled: !!issuerId && selectedIssuer?.bookkeeping_mode === 'DOUBLE_ENTRY',
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: UpdateLedgerAccountInput }) =>
      updateLedgerAccount(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['ledger-accounts', issuerId] })
      showToast('success', 'Rekening bijgewerkt')
      setEditing(null)
    },
    onError: (e: any) => showToast('error', e.response?.data?.detail || 'Fout bij bijwerken'),
  })

  if (selectedIssuer && selectedIssuer.bookkeeping_mode !== 'DOUBLE_ENTRY') {
    return (
      <div className="p-6">
        <Card>
          <CardContent className="p-6 text-gray-700">
            Deze issuer voert vereenvoudigde boekhouding. Het rekeningstelsel is
            alleen beschikbaar voor issuers met dubbele boekhouding.
          </CardContent>
        </Card>
      </div>
    )
  }

  const grouped = accounts.reduce<Record<number, LedgerAccount[]>>((acc, a) => {
    ;(acc[a.account_class] ||= []).push(a)
    return acc
  }, {})

  return (
    <div className="p-6 space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Rekeningstelsel</h1>
        <span className="text-sm text-gray-500">{accounts.length} rekening(en)</span>
      </div>

      <Card>
        <CardContent className="p-4 flex flex-wrap gap-3 items-end">
          <div>
            <label className="block text-xs text-gray-600 mb-1">Klasse</label>
            <select
              className="border rounded px-2 py-1 text-sm"
              value={classFilter}
              onChange={(e) => setClassFilter(e.target.value ? Number(e.target.value) : '')}
            >
              <option value="">Alle klassen</option>
              {[1, 2, 3, 4, 5, 6, 7].map((k) => (
                <option key={k} value={k}>
                  {CLASS_LABELS[k]}
                </option>
              ))}
            </select>
          </div>
          <div className="flex-1 min-w-[200px]">
            <label className="block text-xs text-gray-600 mb-1">Zoeken</label>
            <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Code of naam" />
          </div>
          <label className="flex items-center gap-2 text-sm pb-2">
            <input type="checkbox" checked={activeOnly} onChange={(e) => setActiveOnly(e.target.checked)} />
            Alleen actief
          </label>
        </CardContent>
      </Card>

      {isLoading ? (
        <Skeleton className="h-64" />
      ) : (
        Object.keys(grouped)
          .map(Number)
          .sort((a, b) => a - b)
          .map((klasse) => (
            <Card key={klasse}>
              <CardHeader>
                <CardTitle>{CLASS_LABELS[klasse]}</CardTitle>
              </CardHeader>
              <CardContent className="p-0">
                <table className="w-full text-sm">
                  <thead className="bg-gray-50">
                    <tr>
                      <th className="px-4 py-2 text-left font-medium">Code</th>
                      <th className="px-4 py-2 text-left font-medium">Naam</th>
                      <th className="px-4 py-2 text-left font-medium">Zijde</th>
                      <th className="px-4 py-2 text-left font-medium">BTW%</th>
                      <th className="px-4 py-2 text-left font-medium">Status</th>
                      <th className="px-4 py-2 text-right"></th>
                    </tr>
                  </thead>
                  <tbody>
                    {grouped[klasse].map((a) => (
                      <tr key={a.id} className="border-t">
                        <td className="px-4 py-2 font-mono">{a.account_code}</td>
                        <td className="px-4 py-2">{a.account_name}</td>
                        <td className="px-4 py-2">
                          {a.balance_side === 'D' ? 'Debet' : 'Credit'}
                        </td>
                        <td className="px-4 py-2">
                          {a.vat_rate_default ? `${(Number(a.vat_rate_default) * 100).toFixed(0)}%` : '—'}
                        </td>
                        <td className="px-4 py-2">
                          {a.is_active ? (
                            <span className="text-green-700">Actief</span>
                          ) : (
                            <span className="text-gray-500">Inactief</span>
                          )}
                        </td>
                        <td className="px-4 py-2 text-right">
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => {
                              setEditing(a)
                              setEditForm({
                                account_name: a.account_name,
                                description: a.description ?? '',
                                is_active: a.is_active,
                              })
                            }}
                          >
                            Bewerken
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

      <Modal isOpen={!!editing} onClose={() => setEditing(null)} title={`Rekening ${editing?.account_code} bewerken`}>
        {editing && (
          <div className="space-y-3">
            <div>
              <label className="block text-sm font-medium mb-1">Naam</label>
              <Input
                value={editForm.account_name ?? ''}
                onChange={(e) => setEditForm({ ...editForm, account_name: e.target.value })}
              />
            </div>
            <div>
              <label className="block text-sm font-medium mb-1">Omschrijving</label>
              <textarea
                className="w-full border rounded px-2 py-1 text-sm"
                rows={3}
                value={editForm.description ?? ''}
                onChange={(e) => setEditForm({ ...editForm, description: e.target.value })}
              />
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={editForm.is_active ?? true}
                onChange={(e) => setEditForm({ ...editForm, is_active: e.target.checked })}
              />
              Actief
            </label>
            <div className="flex justify-end gap-2 pt-3">
              <Button variant="ghost" onClick={() => setEditing(null)}>
                Annuleren
              </Button>
              <Button
                onClick={() => updateMutation.mutate({ id: editing.id, data: editForm })}
                disabled={updateMutation.isPending}
              >
                Opslaan
              </Button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
