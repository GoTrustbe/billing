import { useState, useEffect } from 'react'
import { useParams, Link, useNavigate } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { getInvoice, sendInvoice, markPaid, downloadInvoicePdf, downloadInvoiceXml, updateInvoice, deleteInvoice, issueInvoice, createCreditNote, regenerateInvoiceDocuments, resendInvoice } from '@/services/invoicesService'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Modal } from '@/components/ui/Modal'
import { InvoiceStatusBadge, PeppolStatusBadge } from '@/components/ui/StatusBadge'
import { Skeleton } from '@/components/ui/Skeleton'
import { formatCurrency, formatDateNL } from '@/utils/format'
import { useToast } from '@/components/ui/Toast'
import { InvoiceStatus, InvoiceType, Invoice, InvoiceSourceType } from '@/types'
import { useAuth } from '@/contexts/AuthContext'
import { getIssuer } from '@/services/issuersService'

export function InvoiceDetailPage() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showToast } = useToast()
  const [isEditModalOpen, setIsEditModalOpen] = useState(false)
  const [isDeleteModalOpen, setIsDeleteModalOpen] = useState(false)
  const [isStatusModalOpen, setIsStatusModalOpen] = useState(false)
  const [isCreditNoteModalOpen, setIsCreditNoteModalOpen] = useState(false)
  const [dueDate, setDueDate] = useState('')
  const [notes, setNotes] = useState('')
  const [paymentTermsDays, setPaymentTermsDays] = useState<number | undefined>(undefined)
  const [selectedStatus, setSelectedStatus] = useState<InvoiceStatus | ''>('')
  const [creditReason, setCreditReason] = useState('')
  const [creditLines, setCreditLines] = useState([{ description: '', product_code: '', quantity: '1', unit_price_excl_vat: '', vat_rate: '0.21' }])

  const { isAdmin } = useAuth()
  const { data: invoice, isLoading } = useQuery({
    queryKey: ['invoice', id],
    queryFn: () => getInvoice(id!),
    enabled: !!id,
  })

  // Use issuer from invoice response if available, otherwise fetch separately
  const issuerFromInvoice = invoice?.issuer
  const { data: issuerFetched } = useQuery({
    queryKey: ['issuer', invoice?.issuer_id],
    queryFn: () => getIssuer(invoice!.issuer_id),
    enabled: !!invoice?.issuer_id && !issuerFromInvoice,
  })
  const issuer = issuerFromInvoice || issuerFetched

  // Get original invoice if this is a credit note
  const { data: originalInvoice } = useQuery<Invoice | null>({
    queryKey: ['invoice', invoice?.credit_note_for],
    queryFn: () => invoice?.credit_note_for ? getInvoice(invoice.credit_note_for) : null,
    enabled: !!invoice?.credit_note_for,
  })

  // Initialize form state when invoice loads - MUST be before early returns
  useEffect(() => {
    if (invoice) {
      setDueDate(invoice.due_date ? invoice.due_date.split('T')[0] : '')
      setNotes(invoice.notes || '')
      setPaymentTermsDays(invoice.payment_terms_days)
      setSelectedStatus(invoice.status)
    }
  }, [invoice])

  const sendMutation = useMutation({
    mutationFn: () => sendInvoice(id!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoice', id] })
      showToast('success', 'Factuur verzonden')
    },
    onError: (error: any) => {
      const errorMessage = error?.response?.data?.detail || error?.message || 'Fout bij verzenden factuur'
      showToast('error', errorMessage)
    },
  })

  const markPaidMutation = useMutation({
    mutationFn: () => markPaid(id!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoice', id] })
      showToast('success', 'Factuur gemarkeerd als betaald')
    },
    onError: () => {
      showToast('error', 'Fout bij markeren als betaald')
    },
  })

  const creditNoteMutation = useMutation({
    mutationFn: (data: { reason: string; lines: Array<{ description: string; product_code: string; quantity: string; unit_price_excl_vat: string; vat_rate: string }> }) => createCreditNote(id!, data),
    onSuccess: (creditNote) => {
      queryClient.invalidateQueries({ queryKey: ['invoices'] })
      showToast('success', 'Creditnota aangemaakt')
      navigate(`/facturen/${creditNote.id}`)
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij aanmaken creditnota')
    },
  })

  const updateMutation = useMutation({
    mutationFn: (data: { due_date?: string; notes?: string; payment_terms_days?: number; status?: InvoiceStatus }) => updateInvoice(id!, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoice', id] })
      queryClient.invalidateQueries({ queryKey: ['invoices'] })
      showToast('success', 'Factuur bijgewerkt')
      setIsEditModalOpen(false)
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij bijwerken factuur')
    },
  })

  const deleteMutation = useMutation({
    mutationFn: () => deleteInvoice(id!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoices'] })
      showToast('success', 'Factuur verwijderd')
      navigate('/facturen')
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij verwijderen factuur')
      setIsDeleteModalOpen(false)
    },
  })

  const issueMutation = useMutation({
    mutationFn: () => issueInvoice(id!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoice', id] })
      queryClient.invalidateQueries({ queryKey: ['invoices'] })
      showToast('success', 'Factuur uitgegeven')
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij uitgeven factuur')
    },
  })

  const regenerateMutation = useMutation({
    mutationFn: () => regenerateInvoiceDocuments(id!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoice', id] })
      showToast('success', 'UBL XML en PDF opnieuw gegenereerd met huidige klantgegevens')
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij regenereren documenten')
    },
  })

  const resendMutation = useMutation({
    mutationFn: () => resendInvoice(id!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['invoice', id] })
      queryClient.invalidateQueries({ queryKey: ['invoices'] })
      showToast('success', 'Factuur opnieuw verzonden via Peppol')
    },
    onError: (error: any) => {
      showToast('error', error.response?.data?.detail || 'Fout bij opnieuw verzenden factuur')
    },
  })

  async function handleDownloadPdf() {
    try {
      const blob = await downloadInvoicePdf(id!)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `factuur-${invoice?.invoice_number || id}.pdf`
      document.body.appendChild(a)
      a.click()
      window.URL.revokeObjectURL(url)
      document.body.removeChild(a)
    } catch (error) {
      showToast('error', 'Fout bij downloaden PDF')
    }
  }

  async function handleDownloadXml() {
    try {
      const blob = await downloadInvoiceXml(id!)
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `factuur-${invoice?.invoice_number || id}.xml`
      document.body.appendChild(a)
      a.click()
      window.URL.revokeObjectURL(url)
      document.body.removeChild(a)
    } catch (error) {
      showToast('error', 'Fout bij downloaden XML')
    }
  }

  if (isLoading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-96 w-full" />
      </div>
    )
  }

  if (!invoice) {
    return (
      <div className="text-center py-12">
        <p className="text-gray-500">Factuur niet gevonden</p>
        <Link to="/facturen">
          <Button variant="outline" className="mt-4">Terug naar facturen</Button>
        </Link>
      </div>
    )
  }

  const handleEditClick = () => {
    setDueDate(invoice.due_date ? invoice.due_date.split('T')[0] : '')
    setNotes(invoice.notes || '')
    setIsEditModalOpen(true)
  }

  const handleEditSubmit = () => {
    updateMutation.mutate({
      due_date: dueDate || undefined,
      notes: notes || undefined,
      payment_terms_days: paymentTermsDays,
    })
  }

  const handleStatusSubmit = () => {
    if (selectedStatus && selectedStatus !== invoice?.status) {
      updateMutation.mutate({
        status: selectedStatus as InvoiceStatus,
      })
      setIsStatusModalOpen(false)
    }
  }

  const handleDeleteConfirm = () => {
    deleteMutation.mutate()
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold text-gray-900">
              {invoice.type === InvoiceType.CREDIT_NOTE ? 'Creditnota' : 'Factuur'} {invoice.invoice_number || `#${invoice.id.slice(0, 8)}`}
            </h1>
            {invoice.type === InvoiceType.CREDIT_NOTE && (
              <span className="inline-flex items-center px-2.5 py-0.5 rounded text-xs font-medium bg-orange-100 text-orange-800">
                Creditnota
              </span>
            )}
            {invoice.source_type === InvoiceSourceType.PEPPOL_INBOUND && (
              <span className="inline-flex items-center px-2.5 py-0.5 rounded text-xs font-medium bg-blue-100 text-blue-800" title="Ontvangen via Peppol">
                📥 Inbound
              </span>
            )}
          </div>
          {invoice.type === InvoiceType.CREDIT_NOTE && originalInvoice && (
            <div className="mt-1 text-sm text-gray-600">
              Creditnota bij factuur{' '}
              <Link 
                to={`/facturen/${originalInvoice.id}`}
                className="text-primary-600 hover:text-primary-700 font-medium"
              >
                {originalInvoice.invoice_number || `#${originalInvoice.id.slice(0, 8)}`}
              </Link>
              {originalInvoice.issue_date && (
                <span className="text-gray-500">
                  {' '}({formatDateNL(originalInvoice.issue_date)})
                </span>
              )}
            </div>
          )}
          <div className="mt-2 flex items-center gap-2">
            <InvoiceStatusBadge status={invoice.status} />
            {invoice.peppol_status !== 'NOT_SENT' && (
              <PeppolStatusBadge status={invoice.peppol_status} />
            )}
          </div>
        </div>
        <div className="flex gap-2">
          {invoice.status === InvoiceStatus.DRAFT && (
            <>
              <Button variant="outline" onClick={handleEditClick}>
                Bewerken
              </Button>
              <Button variant="outline" onClick={() => setIsDeleteModalOpen(true)} className="text-red-600 hover:text-red-700">
                Verwijderen
              </Button>
              <Button variant="outline" onClick={handleDownloadXml}>
                Download UBL
              </Button>
              <Button onClick={() => issueMutation.mutate()} isLoading={issueMutation.isPending}>
                Uitgeven
              </Button>
            </>
          )}
          {invoice.status === InvoiceStatus.ISSUED && (
            <>
              <Button onClick={() => sendMutation.mutate()} isLoading={sendMutation.isPending}>
                Verzenden
              </Button>
              {invoice.peppol_status === 'FAILED' && (
                <Button 
                  variant="outline" 
                  onClick={() => resendMutation.mutate()} 
                  isLoading={resendMutation.isPending}
                  className="text-orange-600 hover:text-orange-700"
                >
                  Opnieuw verzenden
                </Button>
              )}
              <Button variant="outline" onClick={handleDownloadPdf}>
                PDF downloaden
              </Button>
              <Button variant="outline" onClick={handleDownloadXml}>
                Download UBL
              </Button>
              <Button 
                variant="outline" 
                onClick={() => regenerateMutation.mutate()} 
                isLoading={regenerateMutation.isPending}
                title="Regenereer UBL en PDF met huidige klantgegevens"
              >
                Documenten regenereren
              </Button>
            </>
          )}
          {invoice.status === InvoiceStatus.SENT && (
            <>
              <Button onClick={() => markPaidMutation.mutate()} isLoading={markPaidMutation.isPending}>
                Markeer betaald
              </Button>
              {invoice.peppol_status === 'FAILED' && (
                <Button 
                  variant="outline" 
                  onClick={() => resendMutation.mutate()} 
                  isLoading={resendMutation.isPending}
                  className="text-orange-600 hover:text-orange-700"
                >
                  Opnieuw verzenden
                </Button>
              )}
              <Button variant="outline" onClick={handleDownloadPdf}>
                PDF downloaden
              </Button>
              <Button variant="outline" onClick={handleDownloadXml}>
                Download UBL
              </Button>
              <Button 
                variant="outline" 
                onClick={() => regenerateMutation.mutate()} 
                isLoading={regenerateMutation.isPending}
                title="Regenereer UBL en PDF met huidige klantgegevens"
              >
                Documenten regenereren
              </Button>
            </>
          )}
          {(invoice.status === InvoiceStatus.PAID) && (
            <>
              <Button variant="outline" onClick={handleDownloadPdf}>
                PDF downloaden
              </Button>
              <Button variant="outline" onClick={handleDownloadXml}>
                Download UBL
              </Button>
            </>
          )}
          {isAdmin && (
            <>
              <Button variant="outline" onClick={() => setIsStatusModalOpen(true)}>
                Status wijzigen
              </Button>
              {invoice.status !== InvoiceStatus.CANCELLED && invoice.type !== 'CREDIT_NOTE' && (
                <Button variant="outline" onClick={() => setIsCreditNoteModalOpen(true)} className="text-orange-600 hover:text-orange-700">
                  Creditnota
                </Button>
              )}
            </>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Customer Info */}
        <Card>
          <CardHeader>
            <CardTitle>Klant</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            <div>
              <div className="text-sm text-gray-500">Naam</div>
              <div className="font-medium">
                {invoice.customer?.legal_name || invoice.customer?.person_name || '-'}
              </div>
            </div>
            {invoice.customer?.email && (
              <div>
                <div className="text-sm text-gray-500">Email</div>
                <div>{invoice.customer.email}</div>
              </div>
            )}
            {invoice.customer?.address_street && (
              <div>
                <div className="text-sm text-gray-500">Adres</div>
                <div>
                  {invoice.customer.address_street}
                  <br />
                  {invoice.customer.address_postal_code} {invoice.customer.address_city}
                </div>
              </div>
            )}
            {invoice.customer?.vat_number && (
              <div>
                <div className="text-sm text-gray-500">BTW-nummer</div>
                <div>{invoice.customer.vat_number}</div>
              </div>
            )}
            {invoice.customer?.peppol_participant_id && (
              <div>
                <div className="text-sm text-gray-500">Peppol ID</div>
                <div>{invoice.customer.peppol_participant_id}</div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* Issuer Info */}
        {issuer && (
          <Card>
            <CardHeader>
              <CardTitle>Uitgever</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              <div>
                <div className="text-sm text-gray-500">Naam</div>
                <div className="font-medium">{issuer.legal_name}</div>
              </div>
              {issuer.trade_name && (
                <div>
                  <div className="text-sm text-gray-500">Handelsnaam</div>
                  <div>{issuer.trade_name}</div>
                </div>
              )}
              <div>
                <div className="text-sm text-gray-500">Adres</div>
                <div>
                  {issuer.address_street}
                  <br />
                  {issuer.address_postal_code} {issuer.address_city}
                </div>
              </div>
              {issuer.vat_number && (
                <div>
                  <div className="text-sm text-gray-500">BTW-nummer</div>
                  <div>{issuer.vat_number}</div>
                </div>
              )}
              {issuer.peppol_participant_id && (
                <div>
                  <div className="text-sm text-gray-500">Peppol ID</div>
                  <div>{issuer.peppol_participant_id}</div>
                </div>
              )}
              {issuer.bank_iban && (
                <div>
                  <div className="text-sm text-gray-500">IBAN</div>
                  <div>{issuer.bank_iban}</div>
                </div>
              )}
            </CardContent>
          </Card>
        )}
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Invoice Details */}
        <Card>
          <CardHeader>
            <CardTitle>Factuurdetails</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            <div>
              <div className="text-sm text-gray-500">Factuurnummer</div>
              <div className="font-medium">
                {invoice.invoice_number || (issuer ? `${issuer.invoice_prefix}-...` : '-')}
              </div>
            </div>
            {invoice.platform_invoice_number && (
              <div>
                <div className="text-sm text-gray-500">Platform nummer</div>
                <div className="font-medium">{invoice.platform_invoice_number}</div>
              </div>
            )}
            <div>
              <div className="text-sm text-gray-500">Platform code</div>
              <div className="font-medium">{invoice.platform_code}</div>
            </div>
            <div>
              <div className="text-sm text-gray-500">Uitgavedatum</div>
              <div>{invoice.issue_date ? formatDateNL(invoice.issue_date) : invoice.status === InvoiceStatus.DRAFT ? 'Nog niet uitgegeven' : '-'}</div>
            </div>
            <div>
              <div className="text-sm text-gray-500">Vervaldatum</div>
              <div>{invoice.due_date ? formatDateNL(invoice.due_date) : invoice.status === InvoiceStatus.DRAFT ? 'Wordt berekend bij uitgifte' : '-'}</div>
            </div>
            {invoice.payment_terms_days !== undefined && invoice.payment_terms_days !== null && (
              <div>
                <div className="text-sm text-gray-500">Betaaltermijn</div>
                <div>
                  {invoice.payment_terms_days === 0 && 'Onmiddellijk'}
                  {invoice.payment_terms_days === 15 && '15 dagen netto'}
                  {invoice.payment_terms_days === 30 && '30 dagen netto'}
                  {invoice.payment_terms_days === 60 && '60 dagen netto'}
                  {![0, 15, 30, 60].includes(invoice.payment_terms_days) && `${invoice.payment_terms_days} dagen`}
                </div>
              </div>
            )}
            <div>
              <div className="text-sm text-gray-500">Platform</div>
              <div>{invoice.platform_code}</div>
            </div>
            <div>
              <div className="text-sm text-gray-500">Kanaal</div>
              <div>{invoice.channel}</div>
            </div>
            {invoice.cost_center && (
              <div>
                <div className="text-sm text-gray-500">Kostenplaats</div>
                <div>{invoice.cost_center}</div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Invoice Lines */}
      <Card>
        <CardHeader>
          <CardTitle>Factuurregels</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead className="bg-gray-50">
                <tr>
                  <th className="px-4 py-2 text-left text-xs font-medium text-gray-500">#</th>
                  <th className="px-4 py-2 text-left text-xs font-medium text-gray-500">Omschrijving</th>
                  <th className="px-4 py-2 text-left text-xs font-medium text-gray-500">Productcode</th>
                  <th className="px-4 py-2 text-right text-xs font-medium text-gray-500">Aantal</th>
                  <th className="px-4 py-2 text-right text-xs font-medium text-gray-500">Prijs excl. BTW</th>
                  <th className="px-4 py-2 text-right text-xs font-medium text-gray-500">BTW%</th>
                  <th className="px-4 py-2 text-right text-xs font-medium text-gray-500">Totaal incl. BTW</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-200">
                {invoice.lines?.map((line) => (
                  <tr key={line.id}>
                    <td className="px-4 py-2 text-sm">{line.line_no}</td>
                    <td className="px-4 py-2 text-sm">{line.description}</td>
                    <td className="px-4 py-2 text-sm text-gray-500">{line.product_code}</td>
                    <td className="px-4 py-2 text-sm text-right">{line.quantity}</td>
                    <td className="px-4 py-2 text-sm text-right">{formatCurrency(line.unit_price_excl_vat)}</td>
                    <td className="px-4 py-2 text-sm text-right">{(parseFloat(line.vat_rate) * 100).toFixed(0)}%</td>
                    <td className="px-4 py-2 text-sm text-right font-medium">{formatCurrency(line.line_total_incl_vat)}</td>
                  </tr>
                ))}
              </tbody>
              <tfoot className="bg-gray-50">
                <tr>
                  <td colSpan={6} className="px-4 py-2 text-sm font-medium text-right">Subtotaal excl. BTW</td>
                  <td className="px-4 py-2 text-sm font-medium text-right">{formatCurrency(invoice.subtotal_excl_vat)}</td>
                </tr>
                <tr>
                  <td colSpan={6} className="px-4 py-2 text-sm font-medium text-right">BTW</td>
                  <td className="px-4 py-2 text-sm font-medium text-right">{formatCurrency(invoice.vat_total)}</td>
                </tr>
                <tr>
                  <td colSpan={6} className="px-4 py-2 text-lg font-bold text-right">Totaal incl. BTW</td>
                  <td className="px-4 py-2 text-lg font-bold text-right">{formatCurrency(invoice.total_incl_vat)}</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </CardContent>
      </Card>

      {/* Edit Modal */}
      <Modal
        isOpen={isEditModalOpen}
        onClose={() => setIsEditModalOpen(false)}
        title="Factuur bewerken"
        footer={
          <>
            <Button variant="ghost" onClick={() => setIsEditModalOpen(false)}>
              Annuleren
            </Button>
            <Button onClick={handleEditSubmit} disabled={updateMutation.isPending}>
              {updateMutation.isPending ? 'Opslaan...' : 'Opslaan'}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Input
            label="Vervaldatum"
            type="date"
            value={dueDate}
            onChange={(e: React.ChangeEvent<HTMLInputElement>) => setDueDate(e.target.value)}
          />
          <Input
            label="Notities"
            as="textarea"
            rows={4}
            value={notes}
            onChange={(e: React.ChangeEvent<HTMLTextAreaElement>) => setNotes(e.target.value)}
          />
          <p className="text-sm text-gray-500">
            Alleen concept facturen kunnen worden bewerkt. Na uitgifte kunnen alleen vervaldatum en notities worden aangepast.
          </p>
        </div>
      </Modal>

      {/* Delete Confirmation Modal */}
      <Modal
        isOpen={isDeleteModalOpen}
        onClose={() => setIsDeleteModalOpen(false)}
        title="Factuur verwijderen"
        footer={
          <>
            <Button variant="ghost" onClick={() => setIsDeleteModalOpen(false)}>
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
          <p className="text-sm text-gray-500">
            Alleen concept facturen kunnen worden verwijderd. Deze actie kan niet ongedaan worden gemaakt.
          </p>
        </div>
      </Modal>

      {/* Status Change Modal */}
      <Modal
        isOpen={isStatusModalOpen}
        onClose={() => setIsStatusModalOpen(false)}
        title="Status wijzigen"
        footer={
          <>
            <Button variant="ghost" onClick={() => setIsStatusModalOpen(false)}>
              Annuleren
            </Button>
            <Button onClick={handleStatusSubmit} disabled={updateMutation.isPending || !selectedStatus || selectedStatus === invoice?.status}>
              {updateMutation.isPending ? 'Opslaan...' : 'Opslaan'}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Nieuwe status
            </label>
            <select
              value={selectedStatus}
              onChange={(e: React.ChangeEvent<HTMLSelectElement>) => setSelectedStatus(e.target.value as InvoiceStatus)}
              className="w-full px-3 py-2 border border-gray-300 rounded-md focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              <option value="">Selecteer status</option>
              {Object.values(InvoiceStatus).map((status) => (
                <option key={status} value={status}>
                  {status === InvoiceStatus.DRAFT && 'Concept'}
                  {status === InvoiceStatus.ISSUED && 'Uitgegeven'}
                  {status === InvoiceStatus.SENT && 'Verzonden'}
                  {status === InvoiceStatus.PAID && 'Betaald'}
                  {status === InvoiceStatus.CANCELLED && 'Geannuleerd'}
                </option>
              ))}
            </select>
          </div>
          <p className="text-sm text-gray-500">
            Huidige status: <strong>{invoice?.status}</strong>
          </p>
        </div>
      </Modal>

      {/* Credit Note Modal */}
      <Modal
        isOpen={isCreditNoteModalOpen}
        onClose={() => setIsCreditNoteModalOpen(false)}
        title="Creditnota aanmaken"
        footer={
          <>
            <Button variant="ghost" onClick={() => setIsCreditNoteModalOpen(false)}>
              Annuleren
            </Button>
            <Button onClick={() => creditNoteMutation.mutate({ reason: creditReason, lines: creditLines })} disabled={creditNoteMutation.isPending || !creditReason || creditLines.length === 0}>
              {creditNoteMutation.isPending ? 'Aanmaken...' : 'Creditnota aanmaken'}
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">
              Reden <span className="text-red-500">*</span>
            </label>
            <Input
              as="textarea"
              rows={3}
              value={creditReason}
              onChange={(e: React.ChangeEvent<HTMLTextAreaElement>) => setCreditReason(e.target.value)}
              placeholder="Reden voor creditnota..."
            />
          </div>
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Creditnota regels
            </label>
            <div className="space-y-3">
              {creditLines.map((line, idx) => (
                <div key={idx} className="p-3 border border-gray-200 rounded-lg space-y-2">
                  <div className="grid grid-cols-2 gap-2">
                    <Input
                      placeholder="Omschrijving"
                      value={line.description}
                      onChange={(e: React.ChangeEvent<HTMLInputElement>) => {
                        const newLines = [...creditLines]
                        newLines[idx].description = e.target.value
                        setCreditLines(newLines)
                      }}
                    />
                    <Input
                      placeholder="Productcode"
                      value={line.product_code}
                      onChange={(e: React.ChangeEvent<HTMLInputElement>) => {
                        const newLines = [...creditLines]
                        newLines[idx].product_code = e.target.value
                        setCreditLines(newLines)
                      }}
                    />
                  </div>
                  <div className="grid grid-cols-4 gap-2">
                    <Input
                      type="number"
                      step="0.01"
                      placeholder="Aantal"
                      value={line.quantity}
                      onChange={(e: React.ChangeEvent<HTMLInputElement>) => {
                        const newLines = [...creditLines]
                        newLines[idx].quantity = e.target.value
                        setCreditLines(newLines)
                      }}
                    />
                    <Input
                      type="number"
                      step="0.01"
                      placeholder="Prijs excl. BTW"
                      value={line.unit_price_excl_vat}
                      onChange={(e: React.ChangeEvent<HTMLInputElement>) => {
                        const newLines = [...creditLines]
                        newLines[idx].unit_price_excl_vat = e.target.value
                        setCreditLines(newLines)
                      }}
                    />
                    <Input
                      type="number"
                      step="0.01"
                      placeholder="BTW%"
                      value={line.vat_rate}
                      onChange={(e: React.ChangeEvent<HTMLInputElement>) => {
                        const newLines = [...creditLines]
                        newLines[idx].vat_rate = e.target.value
                        setCreditLines(newLines)
                      }}
                    />
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setCreditLines(creditLines.filter((_, i) => i !== idx))}
                    >
                      Verwijderen
                    </Button>
                  </div>
                </div>
              ))}
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setCreditLines([...creditLines, { description: '', product_code: '', quantity: '1', unit_price_excl_vat: '', vat_rate: '0.21' }])}
              >
                Regel toevoegen
              </Button>
            </div>
          </div>
          <p className="text-sm text-gray-500">
            De creditnota wordt aangemaakt als concept en kan daarna worden uitgegeven en verzonden.
          </p>
        </div>
      </Modal>
    </div>
  )
}

