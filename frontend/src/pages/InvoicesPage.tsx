import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { listInvoices, downloadInvoicePdf, downloadInvoiceXml, deleteInvoice } from '@/services/invoicesService'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Modal } from '@/components/ui/Modal'
import { InvoiceStatusBadge, PeppolStatusBadge } from '@/components/ui/StatusBadge'
import { Skeleton } from '@/components/ui/Skeleton'
import { formatCurrency, formatDateNL } from '@/utils/format'
import { InvoiceStatus, InvoiceType, Invoice, InvoiceSourceType } from '@/types'
import { useDebounce } from '@/hooks/useDebounce'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { useToast } from '@/components/ui/Toast'

export function InvoicesPage() {
  const { user } = useAuth()
  const { selectedIssuerId } = useIssuer()
  const { showToast } = useToast()
  const queryClient = useQueryClient()
  const issuerId = selectedIssuerId || user?.issuer_id || ''
  const [statusFilter, setStatusFilter] = useState<InvoiceStatus | ''>('')
  const [typeFilter, setTypeFilter] = useState<InvoiceType | ''>('')
  const [sourceTypeFilter, setSourceTypeFilter] = useState<InvoiceSourceType | ''>('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [deleteModalInvoice, setDeleteModalInvoice] = useState<Invoice | null>(null)
  const debouncedSearch = useDebounce(search, 300)

  async function handleDownloadPdf(invoiceId: string, invoiceNumber?: string) {
    try {
      const blob = await downloadInvoicePdf(invoiceId)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `factuur-${invoiceNumber || invoiceId}.pdf`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      window.URL.revokeObjectURL(url)
    } catch (error) {
      showToast('error', 'Fout bij downloaden PDF')
    }
  }

  async function handleDownloadXml(invoiceId: string, invoiceNumber?: string) {
    try {
      const blob = await downloadInvoiceXml(invoiceId)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `factuur-${invoiceNumber || invoiceId}.xml`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      window.URL.revokeObjectURL(url)
    } catch (error) {
      showToast('error', 'Fout bij downloaden UBL XML')
    }
  }

  const { data, isLoading } = useQuery({
    queryKey: ['invoices', issuerId, statusFilter, typeFilter, sourceTypeFilter, debouncedSearch, page],
    queryFn: () => listInvoices(issuerId, {
      status: statusFilter || undefined,
      type: typeFilter || undefined,
      source_type: sourceTypeFilter || undefined,
      search: debouncedSearch || undefined,
      page,
      limit: 25,
      sort: '-created_at',
    }),
    enabled: !!issuerId,
  })

  const deleteMutation = useMutation({
    mutationFn: (invoiceId: string) => deleteInvoice(invoiceId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoices'] })
      showToast('success', 'Factuur verwijderd')
      setDeleteModalInvoice(null)
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij verwijderen factuur')
    },
  })

  const handleDeleteClick = (invoice: Invoice) => {
    setDeleteModalInvoice(invoice)
  }

  const handleDeleteConfirm = () => {
    if (deleteModalInvoice) {
      deleteMutation.mutate(deleteModalInvoice.id)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-gray-900">Facturen</h1>
        <Link to="/facturen/nieuw">
          <Button>Nieuwe factuur</Button>
        </Link>
      </div>

      {/* Filters */}
      <Card>
        <CardHeader>
          <CardTitle>Filters</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-5 gap-4">
            <Input
              label="Zoeken"
              placeholder="Factuurnummer, klant..."
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setPage(1)
              }}
            />
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Type
              </label>
              <select
                value={typeFilter}
                onChange={(e) => {
                  setTypeFilter(e.target.value as InvoiceType | '')
                  setPage(1)
                }}
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">Alle types</option>
                <option value={InvoiceType.INVOICE}>Factuur</option>
                <option value={InvoiceType.CREDIT_NOTE}>Creditnota</option>
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Status
              </label>
              <select
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value as InvoiceStatus | '')
                  setPage(1)
                }}
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">Alle statussen</option>
                <option value={InvoiceStatus.DRAFT}>Concept</option>
                <option value={InvoiceStatus.ISSUED}>Uitgegeven</option>
                <option value={InvoiceStatus.SENT}>Verzonden</option>
                <option value={InvoiceStatus.PAID}>Betaald</option>
                <option value={InvoiceStatus.CANCELLED}>Geannuleerd</option>
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Bron
              </label>
              <select
                value={sourceTypeFilter}
                onChange={(e) => {
                  setSourceTypeFilter(e.target.value as InvoiceSourceType | '')
                  setPage(1)
                }}
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">Alle bronnen</option>
                <option value={InvoiceSourceType.PLATFORM_API}>Platform API</option>
                <option value={InvoiceSourceType.MANUAL_ADMIN}>Handmatig (Admin)</option>
                <option value={InvoiceSourceType.PEPPOL_INBOUND}>Peppol Inbound</option>
              </select>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Table */}
      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-6 space-y-2">
              {[1, 2, 3, 4, 5].map((i) => (
                <Skeleton key={i} className="h-16 w-full" />
              ))}
            </div>
          ) : data?.items.length === 0 ? (
            <div className="p-12 text-center text-gray-500">
              <p>Geen facturen gevonden</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50 border-b border-gray-200">
                  <tr>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Factuurnummer</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Klant</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Datum</th>
                    <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase">Bedrag</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Status</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Platform</th>
                    <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase">Peppol</th>
                    <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase">Acties</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-200">
                  {data?.items.map((invoice) => (
                    <tr key={invoice.id} className="hover:bg-gray-50">
                      <td className="px-6 py-4 whitespace-nowrap">
                        <div className="flex items-center gap-2">
                          <Link 
                            to={`/facturen/${invoice.id}`} 
                            className="text-sm font-medium text-primary-600 hover:text-primary-700"
                            onClick={(e) => e.stopPropagation()}
                          >
                            {invoice.invoice_number || `#${invoice.id.slice(0, 8)}`}
                          </Link>
                          {invoice.type === InvoiceType.CREDIT_NOTE && (
                            <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-orange-100 text-orange-800">
                              CN
                            </span>
                          )}
                          {invoice.source_type === InvoiceSourceType.PEPPOL_INBOUND && (
                            <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-blue-100 text-blue-800" title="Ontvangen via Peppol">
                              📥 Inbound
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-900">
                        {invoice.customer?.legal_name || invoice.customer?.person_name || '-'}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        {invoice.issue_date ? formatDateNL(invoice.issue_date) : formatDateNL(invoice.created_at)}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-right font-medium">
                        {formatCurrency(invoice.total_incl_vat)}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap">
                        <InvoiceStatusBadge status={invoice.status} />
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                        {invoice.platform_code}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap">
                        {invoice.peppol_status !== 'NOT_SENT' && (
                          <PeppolStatusBadge status={invoice.peppol_status} />
                        )}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap text-right text-sm">
                        <div className="flex items-center justify-end gap-2">
                          <Link to={`/facturen/${invoice.id}`}>
                            <Button variant="ghost" size="sm">Bekijken</Button>
                          </Link>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={(e) => {
                              e.preventDefault()
                              e.stopPropagation()
                              handleDeleteClick(invoice)
                            }}
                            className="text-red-600 hover:text-red-700"
                            title="Verwijderen"
                          >
                            Verwijderen
                          </Button>
                          {invoice.status === InvoiceStatus.DRAFT && (
                            <Button
                              variant="ghost"
                              size="sm"
                              onClick={(e) => {
                                e.preventDefault()
                                e.stopPropagation()
                                handleDownloadXml(invoice.id, invoice.invoice_number || undefined)
                              }}
                              title="UBL/Peppol XML downloaden (voor validatie)"
                            >
                              UBL
                            </Button>
                          )}
                          {invoice.status !== InvoiceStatus.DRAFT && (
                            <>
                              {invoice.pdf_storage_path && (
                                <Button
                                  variant="ghost"
                                  size="sm"
                                  onClick={(e) => {
                                    e.preventDefault()
                                    e.stopPropagation()
                                    handleDownloadPdf(invoice.id, invoice.invoice_number || undefined)
                                  }}
                                  title="PDF downloaden"
                                >
                                  PDF
                                </Button>
                              )}
                              <Button
                                variant="ghost"
                                size="sm"
                                onClick={(e) => {
                                  e.preventDefault()
                                  e.stopPropagation()
                                  handleDownloadXml(invoice.id, invoice.invoice_number || undefined)
                                }}
                                title="UBL/Peppol XML downloaden"
                              >
                                UBL
                              </Button>
                            </>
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

      {/* Pagination */}
      {data && data.total > data.limit && (
        <div className="flex items-center justify-between">
          <div className="text-sm text-gray-500">
            Toon {((page - 1) * data.limit) + 1} - {Math.min(page * data.limit, data.total)} van {data.total}
          </div>
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              disabled={page === 1}
            >
              Vorige
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setPage((p) => p + 1)}
              disabled={page * data.limit >= data.total}
            >
              Volgende
            </Button>
          </div>
        </div>
      )}

      {/* Delete Confirmation Modal */}
      <Modal
        isOpen={!!deleteModalInvoice}
        onClose={() => setDeleteModalInvoice(null)}
        title="Factuur verwijderen"
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleteModalInvoice(null)}>
              Annuleren
            </Button>
            <Button
              variant="outline"
              onClick={handleDeleteConfirm}
              disabled={deleteMutation.isPending}
              className="text-red-600 hover:text-red-700"
            >
              {deleteMutation.isPending ? 'Verwijderen...' : 'Verwijderen'}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <p className="text-gray-700">
            Weet je zeker dat je deze factuur wilt verwijderen?
          </p>
          {deleteModalInvoice && (
            <div className="bg-gray-50 p-4 rounded-md">
              <p className="text-sm font-medium text-gray-900">
                Factuur: {deleteModalInvoice.invoice_number || `#${deleteModalInvoice.id.slice(0, 8)}`}
              </p>
              {deleteModalInvoice.customer && (
                <p className="text-sm text-gray-600 mt-1">
                  Klant: {deleteModalInvoice.customer.legal_name || deleteModalInvoice.customer.person_name}
                </p>
              )}
            </div>
          )}
          <p className="text-sm text-gray-500">
            Deze actie kan niet ongedaan worden gemaakt. Alle facturen kunnen worden verwijderd, inclusief verzonden facturen.
          </p>
        </div>
      </Modal>
    </div>
  )
}

