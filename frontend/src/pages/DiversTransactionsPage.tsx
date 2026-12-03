import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'
import { formatCurrency, formatDateNL } from '@/utils/format'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { useToast } from '@/components/ui/Toast'
import {
  listDiversTransactions,
  createDiversTransaction,
  updateDiversTransaction,
  deleteDiversTransaction,
  type DiversTransactionCreateInput,
  type DiversTransactionUpdateInput,
} from '@/services/diversService'
import type { DiversTransaction } from '@/types'
import { DiversTransactionType } from '@/types'

export function DiversTransactionsPage() {
  const { user } = useAuth()
  const { selectedIssuerId } = useIssuer()
  const { showToast } = useToast()
  const queryClient = useQueryClient()
  const issuerId = selectedIssuerId || user?.issuer_id || ''

  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [transactionType, setTransactionType] = useState<DiversTransactionType | ''>('')
  const [transactionModalOpen, setTransactionModalOpen] = useState(false)
  const [editTransaction, setEditTransaction] = useState<DiversTransaction | null>(null)
  const [newTransaction, setNewTransaction] = useState<Partial<DiversTransactionCreateInput>>({
    currency: 'EUR',
    transaction_type: DiversTransactionType.EXPENSE,
  })

  // Divers transactions
  const { data: transactions, isLoading } = useQuery({
    queryKey: ['divers-transactions', issuerId, dateFrom, dateTo, transactionType],
    queryFn: () =>
      listDiversTransactions(issuerId, {
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        transaction_type: transactionType || undefined,
      }),
    enabled: !!issuerId,
  })

  const createTransactionMutation = useMutation({
    mutationFn: (data: DiversTransactionCreateInput) =>
      createDiversTransaction(issuerId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['divers-transactions', issuerId] })
      showToast('success', 'Divers transactie opgeslagen')
      setTransactionModalOpen(false)
      setNewTransaction({ currency: 'EUR', transaction_type: DiversTransactionType.EXPENSE })
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij opslaan transactie')
    },
  })

  const updateTransactionMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: DiversTransactionUpdateInput }) =>
      updateDiversTransaction(id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['divers-transactions', issuerId] })
      showToast('success', 'Transactie bijgewerkt')
      setTransactionModalOpen(false)
      setEditTransaction(null)
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij bijwerken transactie')
    },
  })

  const deleteTransactionMutation = useMutation({
    mutationFn: (id: string) => deleteDiversTransaction(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['divers-transactions', issuerId] })
      showToast('success', 'Transactie verwijderd')
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij verwijderen transactie')
    },
  })

  const handleCreateTransaction = () => {
    if (
      !newTransaction.transaction_type ||
      !newTransaction.transaction_date ||
      !newTransaction.description
    ) {
      showToast('error', 'Type, datum en omschrijving zijn verplicht')
      return
    }
    if (
      !newTransaction.amount_excl_vat ||
      !newTransaction.vat_amount ||
      !newTransaction.amount_incl_vat
    ) {
      showToast('error', 'Bedragen zijn verplicht')
      return
    }

    createTransactionMutation.mutate({
      transaction_type: newTransaction.transaction_type,
      transaction_date: newTransaction.transaction_date,
      description: newTransaction.description,
      reference_number: newTransaction.reference_number,
      amount_excl_vat: newTransaction.amount_excl_vat,
      vat_amount: newTransaction.vat_amount,
      amount_incl_vat: newTransaction.amount_incl_vat,
      currency: newTransaction.currency || 'EUR',
      vat_code_id: newTransaction.vat_code_id,
      category: newTransaction.category,
      account_code: newTransaction.account_code,
      notes: newTransaction.notes,
      source_type: newTransaction.source_type || 'MANUAL',
      source_ref: newTransaction.source_ref,
    })
  }

  const handleUpdateTransaction = () => {
    if (!editTransaction) return

    const updateData: DiversTransactionUpdateInput = {}
    if (newTransaction.description) updateData.description = newTransaction.description
    if (newTransaction.transaction_date) updateData.transaction_date = newTransaction.transaction_date
    if (newTransaction.amount_excl_vat) updateData.amount_excl_vat = newTransaction.amount_excl_vat
    if (newTransaction.vat_amount) updateData.vat_amount = newTransaction.vat_amount
    if (newTransaction.amount_incl_vat) updateData.amount_incl_vat = newTransaction.amount_incl_vat
    if (newTransaction.category) updateData.category = newTransaction.category
    if (newTransaction.notes !== undefined) updateData.notes = newTransaction.notes

    updateTransactionMutation.mutate({ id: editTransaction.id, data: updateData })
  }

  const openEditModal = (transaction: DiversTransaction) => {
    setEditTransaction(transaction)
    setNewTransaction({
      transaction_type: transaction.transaction_type,
      transaction_date: transaction.transaction_date.split('T')[0],
      description: transaction.description,
      reference_number: transaction.reference_number,
      amount_excl_vat: transaction.amount_excl_vat,
      vat_amount: transaction.vat_amount,
      amount_incl_vat: transaction.amount_incl_vat,
      currency: transaction.currency,
      category: transaction.category,
      notes: transaction.notes,
    })
    setTransactionModalOpen(true)
  }

  const openNewModal = () => {
    setEditTransaction(null)
    setNewTransaction({ currency: 'EUR', transaction_type: DiversTransactionType.EXPENSE })
    setTransactionModalOpen(true)
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-gray-900">Diversendagboek</h1>
        <Button onClick={openNewModal}>Nieuwe transactie</Button>
      </div>

      {/* Filters */}
      <Card>
        <CardHeader>
          <CardTitle>Filters</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <Input
              label="Van datum"
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
            />
            <Input
              label="Tot datum"
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
            />
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Type</label>
              <select
                value={transactionType}
                onChange={(e) => setTransactionType(e.target.value as DiversTransactionType | '')}
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">Alle types</option>
                <option value={DiversTransactionType.EXPENSE}>Kosten</option>
                <option value={DiversTransactionType.INCOME}>Opbrengsten</option>
                <option value={DiversTransactionType.CORRECTION}>Correctie</option>
                <option value={DiversTransactionType.TRANSFER}>Overboeking</option>
                <option value={DiversTransactionType.OTHER}>Overige</option>
              </select>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Transactions table */}
      <Card>
        <CardHeader>
          <CardTitle>Divers transacties</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-6 space-y-2">
              {[1, 2, 3, 4, 5].map((i) => (
                <Skeleton key={i} className="h-16 w-full" />
              ))}
            </div>
          ) : !transactions || transactions.length === 0 ? (
            <div className="p-12 text-center text-gray-500">
              <p>Geen transacties gevonden voor de geselecteerde periode</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b border-gray-200">
                  <tr>
                    <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Datum
                    </th>
                    <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Omschrijving
                    </th>
                    <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Type
                    </th>
                    <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Referentie
                    </th>
                    <th className="text-right py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Excl. BTW
                    </th>
                    <th className="text-right py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      BTW
                    </th>
                    <th className="text-right py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Incl. BTW
                    </th>
                    <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Acties
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {transactions.map((tx) => (
                    <tr key={tx.id} className="border-b border-gray-100 hover:bg-gray-50">
                      <td className="py-3 px-4 text-sm text-gray-700">
                        {formatDateNL(tx.transaction_date)}
                      </td>
                      <td className="py-3 px-4 text-sm text-gray-900">{tx.description}</td>
                      <td className="py-3 px-4 text-sm text-gray-700">
                        <span className="px-2 py-1 text-xs rounded-full bg-gray-100">
                          {tx.transaction_type}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-sm text-gray-500">{tx.reference_number || '-'}</td>
                      <td className="py-3 px-4 text-sm text-right text-gray-700">
                        {formatCurrency(parseFloat(tx.amount_excl_vat))}
                      </td>
                      <td className="py-3 px-4 text-sm text-right text-gray-700">
                        {formatCurrency(parseFloat(tx.vat_amount))}
                      </td>
                      <td className="py-3 px-4 text-sm text-right font-semibold text-gray-900">
                        {formatCurrency(parseFloat(tx.amount_incl_vat))}
                      </td>
                      <td className="py-3 px-4 text-sm">
                        <div className="flex gap-2">
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => openEditModal(tx)}
                          >
                            Bewerken
                          </Button>
                          {tx.status !== 'LOCKED' && (
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => {
                                if (confirm('Weet je zeker dat je deze transactie wilt verwijderen?')) {
                                  deleteTransactionMutation.mutate(tx.id)
                                }
                              }}
                              isLoading={deleteTransactionMutation.isPending}
                            >
                              Verwijderen
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Transaction modal */}
      <Modal
        isOpen={transactionModalOpen}
        title={editTransaction ? 'Transactie bewerken' : 'Nieuwe divers transactie'}
        onClose={() => {
          setTransactionModalOpen(false)
          setEditTransaction(null)
          setNewTransaction({ currency: 'EUR', transaction_type: DiversTransactionType.EXPENSE })
        }}
      >
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Type</label>
            <select
              value={newTransaction.transaction_type || DiversTransactionType.EXPENSE}
              onChange={(e) =>
                setNewTransaction((prev) => ({
                  ...prev,
                  transaction_type: e.target.value as DiversTransactionType,
                }))
              }
              className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
              disabled={!!editTransaction}
            >
              <option value={DiversTransactionType.EXPENSE}>Kosten</option>
              <option value={DiversTransactionType.INCOME}>Opbrengsten</option>
              <option value={DiversTransactionType.CORRECTION}>Correctie</option>
              <option value={DiversTransactionType.TRANSFER}>Overboeking</option>
              <option value={DiversTransactionType.OTHER}>Overige</option>
            </select>
          </div>
          <Input
            label="Datum"
            type="date"
            value={newTransaction.transaction_date || ''}
            onChange={(e) =>
              setNewTransaction((prev) => ({ ...prev, transaction_date: e.target.value }))
            }
          />
          <Input
            label="Omschrijving"
            value={newTransaction.description || ''}
            onChange={(e) =>
              setNewTransaction((prev) => ({ ...prev, description: e.target.value }))
            }
          />
          <Input
            label="Referentie"
            value={newTransaction.reference_number || ''}
            onChange={(e) =>
              setNewTransaction((prev) => ({ ...prev, reference_number: e.target.value }))
            }
          />
          <Input
            label="Categorie"
            value={newTransaction.category || ''}
            onChange={(e) =>
              setNewTransaction((prev) => ({ ...prev, category: e.target.value }))
            }
          />
          <div className="grid grid-cols-3 gap-3">
            <Input
              label="Excl. BTW"
              type="number"
              step="0.01"
              value={newTransaction.amount_excl_vat?.toString() || ''}
              onChange={(e) =>
                setNewTransaction((prev) => ({ ...prev, amount_excl_vat: e.target.value }))
              }
            />
            <Input
              label="BTW"
              type="number"
              step="0.01"
              value={newTransaction.vat_amount?.toString() || ''}
              onChange={(e) =>
                setNewTransaction((prev) => ({ ...prev, vat_amount: e.target.value }))
              }
            />
            <Input
              label="Incl. BTW"
              type="number"
              step="0.01"
              value={newTransaction.amount_incl_vat?.toString() || ''}
              onChange={(e) =>
                setNewTransaction((prev) => ({ ...prev, amount_incl_vat: e.target.value }))
              }
            />
          </div>
          <Input
            label="Notities"
            type="textarea"
            value={newTransaction.notes || ''}
            onChange={(e) =>
              setNewTransaction((prev) => ({ ...prev, notes: e.target.value }))
            }
          />
          <div className="flex justify-end gap-3 mt-4">
            <Button
              variant="secondary"
              onClick={() => {
                setTransactionModalOpen(false)
                setEditTransaction(null)
                setNewTransaction({ currency: 'EUR', transaction_type: DiversTransactionType.EXPENSE })
              }}
            >
              Annuleren
            </Button>
            <Button
              onClick={editTransaction ? handleUpdateTransaction : handleCreateTransaction}
              isLoading={
                createTransactionMutation.isPending || updateTransactionMutation.isPending
              }
            >
              {editTransaction ? 'Bijwerken' : 'Opslaan'}
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  )
}
