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
import { formatDateNL } from '@/utils/format'
import {
  listPeriods,
  createPeriod,
  closePeriod,
  reopenPeriod,
  type CreatePeriodInput,
} from '@/services/accountingService'

export function BoekjaarPage() {
  const { user, isAdmin } = useAuth()
  const { selectedIssuer, selectedIssuerId } = useIssuer()
  const { showToast } = useToast()
  const queryClient = useQueryClient()
  const issuerId = selectedIssuerId || user?.issuer_id || ''

  const isDoubleEntry = selectedIssuer?.bookkeeping_mode === 'DOUBLE_ENTRY'

  const [createOpen, setCreateOpen] = useState(false)
  const [form, setForm] = useState<CreatePeriodInput>({
    name: '',
    start_date: '',
    end_date: '',
    fiscal_year: new Date().getFullYear(),
  })

  const { data: periods = [], isLoading } = useQuery({
    queryKey: ['periods', issuerId],
    queryFn: () => listPeriods(issuerId),
    enabled: !!issuerId && isDoubleEntry,
  })

  const createMutation = useMutation({
    mutationFn: (data: CreatePeriodInput) => createPeriod(issuerId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['periods', issuerId] })
      showToast('success', 'Periode aangemaakt')
      setCreateOpen(false)
      setForm({ name: '', start_date: '', end_date: '', fiscal_year: new Date().getFullYear() })
    },
    onError: (e: any) => showToast('error', e.response?.data?.detail || 'Fout bij aanmaken'),
  })

  const closeMutation = useMutation({
    mutationFn: (id: string) => closePeriod(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['periods', issuerId] })
      showToast('success', 'Periode afgesloten')
    },
    onError: (e: any) => showToast('error', e.response?.data?.detail || 'Fout bij afsluiten'),
  })

  const reopenMutation = useMutation({
    mutationFn: (id: string) => reopenPeriod(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['periods', issuerId] })
      showToast('success', 'Periode heropend')
    },
    onError: (e: any) => showToast('error', e.response?.data?.detail || 'Fout bij heropenen'),
  })

  if (selectedIssuer && !isDoubleEntry) {
    return (
      <div className="p-6">
        <Card>
          <CardContent className="p-6">
            Boekjaarbeheer is alleen beschikbaar voor issuers met dubbele boekhouding.
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="p-6 space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold">Boekjaarperiodes</h1>
        <Button onClick={() => setCreateOpen(true)}>+ Nieuwe periode</Button>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Periodes</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-4">
              <Skeleton className="h-32" />
            </div>
          ) : periods.length === 0 ? (
            <div className="p-4 text-gray-500">Nog geen periodes aangemaakt.</div>
          ) : (
            <table className="w-full text-sm">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-2 text-left font-medium">Naam</th>
                  <th className="px-4 py-2 text-left font-medium">Boekjaar</th>
                  <th className="px-4 py-2 text-left font-medium">Van</th>
                  <th className="px-4 py-2 text-left font-medium">Tot</th>
                  <th className="px-4 py-2 text-left font-medium">Status</th>
                  <th className="px-4 py-2 text-right"></th>
                </tr>
              </thead>
              <tbody>
                {periods.map((p) => (
                  <tr key={p.id} className="border-t">
                    <td className="px-4 py-2">{p.name}</td>
                    <td className="px-4 py-2">{p.fiscal_year}</td>
                    <td className="px-4 py-2">{formatDateNL(p.start_date)}</td>
                    <td className="px-4 py-2">{formatDateNL(p.end_date)}</td>
                    <td className="px-4 py-2">
                      {p.closed_at ? (
                        <span className="text-gray-500">Afgesloten op {formatDateNL(p.closed_at)}</span>
                      ) : (
                        <span className="text-green-700">Open</span>
                      )}
                    </td>
                    <td className="px-4 py-2 text-right">
                      {p.closed_at ? (
                        isAdmin && (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => {
                              if (confirm('Periode heropenen? Dit zou alleen administratief mogen.')) {
                                reopenMutation.mutate(p.id)
                              }
                            }}
                          >
                            Heropen
                          </Button>
                        )
                      ) : (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => {
                            if (confirm(`Periode "${p.name}" afsluiten? Hierna kunnen er geen boekingen meer bij.`)) {
                              closeMutation.mutate(p.id)
                            }
                          }}
                        >
                          Afsluiten
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>

      <Modal isOpen={createOpen} onClose={() => setCreateOpen(false)} title="Nieuwe boekjaarperiode">
        <div className="space-y-3">
          <div>
            <label className="block text-sm font-medium mb-1">Naam</label>
            <Input
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              placeholder="Boekjaar 2027"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm font-medium mb-1">Start</label>
              <Input
                type="date"
                value={form.start_date}
                onChange={(e) => setForm({ ...form, start_date: e.target.value })}
              />
            </div>
            <div>
              <label className="block text-sm font-medium mb-1">Eind</label>
              <Input
                type="date"
                value={form.end_date}
                onChange={(e) => setForm({ ...form, end_date: e.target.value })}
              />
            </div>
          </div>
          <div>
            <label className="block text-sm font-medium mb-1">Boekjaar (jaar)</label>
            <Input
              type="number"
              value={form.fiscal_year}
              onChange={(e) => setForm({ ...form, fiscal_year: Number(e.target.value) })}
            />
          </div>
          <div className="flex justify-end gap-2 pt-3">
            <Button variant="ghost" onClick={() => setCreateOpen(false)}>
              Annuleren
            </Button>
            <Button
              onClick={() => createMutation.mutate(form)}
              disabled={!form.name || !form.start_date || !form.end_date || createMutation.isPending}
            >
              Aanmaken
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
