import { useState, useEffect, useRef } from 'react'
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
import { listSuppliers, listPurchaseInvoices, createOrUpdateSupplier, updateSupplier, deleteSupplier, createPurchaseInvoice, getPurchaseInvoice, updatePurchaseInvoice, reprocessPurchaseInvoice, deletePurchaseInvoice, uploadPurchaseInvoiceDocuments, listPurchaseInvoiceDocuments, fetchDocumentBlob, extractInvoiceFromDocument, batchImportInvoices, getBatchImportJob, type PurchaseInvoiceCreateInput, type PurchaseInvoiceUpdateInput } from '@/services/purchasesService'
import { listLedgerAccounts } from '@/services/accountingService'
import type { Supplier, PurchaseInvoice, DocumentType, PaymentMethod, PaymentStatus } from '@/types'
import { DocumentType as DocType, PaymentMethod as PayMethod, PaymentStatus as PayStatus, VatRegime as VatReg } from '@/types'

// Legacy hardcoded MAR — used as fallback for SIMPLE issuers (eenmanszaak)
// who do not have a `ledger_accounts` table populated.
const LEGACY_LEDGER_ACCOUNTS: { code: string; label: string; hint: string; category: string }[] = [
  { code: '6000', label: 'Aankopen handelsgoederen', hint: 'Goederen die je doorverkoopt', category: 'Aankopen' },
  { code: '6001', label: 'Aankopen grondstoffen', hint: 'Materialen voor productie', category: 'Aankopen' },
  { code: '6040', label: 'Diensten en diverse goederen', hint: 'Onderaannemers, freelancers, diensten van derden', category: 'Aankopen' },
  { code: '6100', label: 'Kantoorbenodigdheden', hint: 'Papier, toner, pennen, bureaumateriaal', category: 'Bedrijfskosten' },
  { code: '6110', label: 'Huur, energie & nutsvoorzieningen', hint: 'Elektriciteit, gas, water, huur van gebouwen', category: 'Bedrijfskosten' },
  { code: '6120', label: 'Onderhoud & herstellingen', hint: 'Reparaties, poetsbedrijf, gebouwonderhoud', category: 'Bedrijfskosten' },
  { code: '6122', label: 'Telecommunicatie', hint: 'Proximus, Telenet, Orange, gsm-abonnement, internet', category: 'Bedrijfskosten' },
  { code: '6124', label: 'Autokosten & voertuigen', hint: 'Brandstof, autoonderhoud, parkeergeld, nummerplaat', category: 'Bedrijfskosten' },
  { code: '6130', label: 'Verzekeringen', hint: 'BA, brand, vloot, arbeidsongevallen', category: 'Bedrijfskosten' },
  { code: '6140', label: 'Commissies & marketplace-kosten', hint: 'Amazon, Bol.com, platform- en verkoopcommissies', category: 'Bedrijfskosten' },
  { code: '6160', label: 'Boekhoudkundige & juridische kosten', hint: 'Accountant, notaris, advocaat, consultancy', category: 'Bedrijfskosten' },
  { code: '6162', label: 'Informatica, software & cloud', hint: 'Hosting, SaaS-licenties, IT-diensten, cloudopslag', category: 'Bedrijfskosten' },
  { code: '6170', label: 'Port & leveringskosten', hint: 'Verzending, koerierdiensten, douanekosten', category: 'Bedrijfskosten' },
  { code: '6200', label: 'Publiciteit & reclame', hint: 'Google Ads, drukwerk, advertenties, marketing', category: 'Bedrijfskosten' },
  { code: '6210', label: 'Bezoldigingen & sociale lasten', hint: 'Lonen, RSZ, sociaal secretariaat', category: 'Personeel' },
  { code: '6300', label: 'Diverse bedrijfskosten', hint: 'Alles wat nergens anders past — twijfel? Vraag je boekhouder', category: 'Divers' },
  { code: '6350', label: 'Reis- & verblijfkosten', hint: 'Hotel overnachting, trein, vliegtuig, taxi', category: 'Divers' },
  { code: '6352', label: 'Representatiekosten', hint: 'Restaurantbezoek, banqueting, maaltijden met klanten, events', category: 'Divers' },
]

type LedgerEntry = { code: string; label: string; hint: string; category: string }

const ACCOUNT_CLASS_LABELS: Record<number, string> = {
  1: 'Eigen vermogen',
  2: 'Vaste activa',
  3: 'Voorraden',
  4: 'Vorderingen / schulden',
  5: 'Liquide middelen',
  6: 'Kosten',
  7: 'Opbrengsten',
}

interface LedgerAccountSelectProps {
  label: string
  value: string
  onChange: (value: string) => void
  suggestion?: string
  disabled?: boolean
}

function LedgerAccountSelect({ label, value, onChange, suggestion, disabled }: LedgerAccountSelectProps) {
  const { selectedIssuer, selectedIssuerId } = useIssuer()
  const isDoubleEntry = selectedIssuer?.bookkeeping_mode === 'DOUBLE_ENTRY'

  // Fetch live MAR for DOUBLE_ENTRY issuers; fall back to legacy hardcoded
  // list for SIMPLE issuers (or while loading).
  const { data: dynamicAccounts } = useQuery({
    queryKey: ['ledger-accounts-options', selectedIssuerId],
    queryFn: () => listLedgerAccounts(selectedIssuerId!, { active_only: true }),
    enabled: !!selectedIssuerId && isDoubleEntry,
  })

  const accounts: LedgerEntry[] = (() => {
    if (isDoubleEntry && dynamicAccounts && dynamicAccounts.length > 0) {
      // Show only expense (klasse 6) and capital (klasse 2) — relevant for purchases.
      return dynamicAccounts
        .filter((a) => a.account_class === 6 || a.account_class === 2)
        .map((a) => ({
          code: a.account_code,
          label: a.account_name,
          hint: a.description ?? '',
          category: ACCOUNT_CLASS_LABELS[a.account_class] ?? `Klasse ${a.account_class}`,
        }))
    }
    return LEGACY_LEDGER_ACCOUNTS
  })()

  const getEntry = (code: string) => accounts.find((a) => a.code === code)
  const selectedEntry = value ? getEntry(value) : null
  const suggestionEntry = suggestion ? getEntry(suggestion) : null
  const categories = [...new Set(accounts.map((a) => a.category))]

  return (
    <div className="w-full">
      <label className="block text-sm font-medium text-gray-700 mb-2">{label}</label>

      {/* AI-suggestie banner */}
      {suggestionEntry && suggestion !== value && (
        <div className="mb-2 flex items-center gap-2 text-xs text-blue-700 bg-blue-50 border border-blue-200 rounded-md px-3 py-2">
          <span>✦ AI-suggestie:</span>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onChange(suggestion!)}
            className="font-semibold text-blue-800 hover:underline disabled:opacity-50"
          >
            {suggestion} — {suggestionEntry.label}
          </button>
          <span className="text-blue-500 ml-1">← klik om te gebruiken</span>
        </div>
      )}

      {/* Visuele tegels per categorie */}
      <div className="space-y-3">
        {categories.map((cat) => (
          <div key={cat}>
            <p className="text-xs font-semibold text-gray-400 uppercase tracking-wide mb-1">{cat}</p>
            <div className="flex flex-wrap gap-2">
              {accounts.filter((a) => a.category === cat).map((a) => {
                const isSelected = value === a.code
                const isSuggested = suggestion === a.code && !isSelected
                return (
                  <button
                    key={a.code}
                    type="button"
                    disabled={disabled}
                    title={a.hint}
                    onClick={() => onChange(a.code)}
                    className={[
                      'group relative px-3 py-1.5 rounded-md border text-xs font-medium transition-all',
                      isSelected
                        ? 'bg-primary-600 border-primary-600 text-white shadow-sm'
                        : isSuggested
                        ? 'bg-blue-50 border-blue-400 text-blue-800 hover:bg-blue-100'
                        : 'bg-white border-gray-200 text-gray-700 hover:border-gray-400 hover:bg-gray-50',
                      disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer',
                    ].join(' ')}
                  >
                    <span className="font-mono mr-1">{a.code}</span>
                    <span>{a.label}</span>
                    {isSuggested && <span className="ml-1 text-blue-500 text-[10px]">AI</span>}
                    {/* Tooltip met hint */}
                    <span className="pointer-events-none absolute bottom-full left-1/2 -translate-x-1/2 mb-1.5 w-48 rounded bg-gray-800 px-2 py-1 text-[11px] text-white opacity-0 group-hover:opacity-100 transition-opacity z-10 text-center leading-tight">
                      {a.hint}
                    </span>
                  </button>
                )
              })}
            </div>
          </div>
        ))}
      </div>

      {/* Uitleg van de huidig geselecteerde rekening */}
      {selectedEntry && (
        <p className="mt-2 text-xs text-gray-500 bg-gray-50 rounded px-2 py-1">
          <span className="font-semibold text-gray-700">{selectedEntry.code} — {selectedEntry.label}:</span> {selectedEntry.hint}
        </p>
      )}
    </div>
  )
}

function formatApiError(error: any, fallback: string): string {
  const detail = error?.response?.data?.detail
  if (Array.isArray(detail)) {
    return detail
      .map((e: any) => {
        const field = Array.isArray(e.loc) ? e.loc.filter((s: any) => s !== 'body').join('.') : ''
        return field ? `${field}: ${e.msg}` : e.msg
      })
      .join(' | ')
  }
  if (typeof detail === 'string') return detail
  return fallback
}

export function PurchaseInvoicesPage() {
  const { user } = useAuth()
  const { selectedIssuerId } = useIssuer()
  const { showToast } = useToast()
  const queryClient = useQueryClient()
  const issuerId = selectedIssuerId || user?.issuer_id || ''

  const [pageTab, setPageTab] = useState<'facturen' | 'leveranciers'>('facturen')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [supplierFilter, setSupplierFilter] = useState('')
  const [supplierModalOpen, setSupplierModalOpen] = useState(false)
  const [editSupplierModalOpen, setEditSupplierModalOpen] = useState(false)
  const [editingSupplier, setEditingSupplier] = useState<Partial<Supplier> & { id?: string }>({})
  const [supplierSearch, setSupplierSearch] = useState('')
  const [invoiceModalOpen, setInvoiceModalOpen] = useState(false)
  const [selectedInvoice, setSelectedInvoice] = useState<PurchaseInvoice | null>(null)
  const [detailModalOpen, setDetailModalOpen] = useState(false)
  const [detailTab, setDetailTab] = useState<'details' | 'documents'>('details')
  const [editInvoice, setEditInvoice] = useState<Partial<PurchaseInvoiceUpdateInput>>({})
  const [vatLines, setVatLines] = useState<Array<{ vat_rate: string; taxable_amount: string; vat_amount: string }>>([])
  const [uploadFiles, setUploadFiles] = useState<File[]>([])
  const [previewDocId, setPreviewDocId] = useState<string | null>(null)
  const [previewBlobUrl, setPreviewBlobUrl] = useState<string | null>(null)
  const [previewContentType, setPreviewContentType] = useState<string | null>(null)
  const prevBlobUrlRef = useRef<string | null>(null)
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false)
  const [batchModalOpen, setBatchModalOpen] = useState(false)
  const [batchFiles, setBatchFiles] = useState<File[]>([])
  const [batchResults, setBatchResults] = useState<any>(null)
  const [batchDragging, setBatchDragging] = useState(false)
  const [batchJobId, setBatchJobId] = useState<string | null>(null)
  const [batchJobStatus, setBatchJobStatus] = useState<any>(null)
  const batchPollRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const [ocrModalOpen, setOcrModalOpen] = useState(false)
  const [ocrFile, setOcrFile] = useState<File | null>(null)
  const [extractedData, setExtractedData] = useState<any>(null)
  const [newSupplier, setNewSupplier] = useState<Partial<Supplier>>({ legal_name: '' })
  const [newInvoice, setNewInvoice] = useState<Partial<PurchaseInvoiceCreateInput>>({
    currency: 'EUR',
  })
  const [pendingOcrData, setPendingOcrData] = useState<any>(null)

  // Fetch document as authenticated blob to avoid 401 when using direct API URLs
  useEffect(() => {
    // Revoke previous blob URL to avoid memory leaks
    if (prevBlobUrlRef.current) {
      URL.revokeObjectURL(prevBlobUrlRef.current)
      prevBlobUrlRef.current = null
    }
    setPreviewBlobUrl(null)
    setPreviewContentType(null)

    if (!previewDocId) return

    let cancelled = false
    fetchDocumentBlob(previewDocId)
      .then(({ blob, contentType }) => {
        if (cancelled) return
        const url = URL.createObjectURL(blob)
        prevBlobUrlRef.current = url
        setPreviewBlobUrl(url)
        setPreviewContentType(contentType)
      })
      .catch(() => {
        if (!cancelled) {
          setPreviewBlobUrl(null)
          setPreviewContentType(null)
        }
      })

    return () => {
      cancelled = true
    }
  }, [previewDocId])

  const mapPaymentMethod = (method?: string): PaymentMethod => {
    switch (method) {
      case 'bank_transfer': return PayMethod.BANK_TRANSFER
      case 'direct_debit': return PayMethod.DIRECT_DEBIT
      case 'clearing': return PayMethod.CLEARING
      case 'card': return PayMethod.CARD
      default: return PayMethod.UNKNOWN
    }
  }

  const buildInvoiceFromOcr = (data: any, supplierId: string): Partial<PurchaseInvoiceCreateInput> => ({
    supplier_id: supplierId,
    invoice_number: data.invoice_number || '',
    document_type: data.document_type === 'credit_note' ? DocType.CREDIT_NOTE : DocType.INVOICE,
    issue_date: data.issue_date || '',
    due_date: data.due_date || undefined,
    invoice_period_start: data.invoice_period_start || undefined,
    invoice_period_end: data.invoice_period_end || undefined,
    currency: data.currency || 'EUR',
    subtotal_excl_vat: data.subtotal_excl_vat || data.amount_excl_vat || '0',
    amount_excl_vat: data.subtotal_excl_vat || data.amount_excl_vat || '0',
    vat_total: data.vat_total || '0',
    total_incl_vat: data.total_incl_vat || '0',
    paid_amount: data.paid_amount || '0',
    amount_payable: data.amount_payable || data.total_incl_vat || '0',
    payment_method: mapPaymentMethod(data.payment_method),
    payment_status: (data.payment_status as PaymentStatus) || PayStatus.UNPAID,
    payment_iban: data.payment_iban,
    payment_bic: data.payment_bic,
    payment_structured_reference: data.payment_structured_reference,
    suggested_ledger_account: data.suggested_ledger_account,
    confirmed_ledger_account: data.suggested_ledger_account,
    vat_regime: data.vat_regime || 'standard',
    requires_reverse_charge: data.requires_reverse_charge || false,
    is_non_eu_supplier: data.requires_reverse_charge || false,
    needs_review: data.needs_review || false,
  })

  // Suppliers
  const { data: suppliers, isLoading: suppliersLoading } = useQuery({
    queryKey: ['suppliers', issuerId],
    queryFn: () => listSuppliers(issuerId),
    enabled: !!issuerId,
  })

  const createSupplierMutation = useMutation({
    mutationFn: (data: Partial<Supplier>) =>
      createOrUpdateSupplier(issuerId, {
        legal_name: data.legal_name || '',
        email: data.email,
        vat_number: data.vat_number,
        address_street: data.address_street,
        address_city: data.address_city,
        address_postal_code: data.address_postal_code,
        address_country_code: data.address_country_code,
        phone: data.phone,
      }),
    onSuccess: (createdSupplier) => {
      queryClient.invalidateQueries({ queryKey: ['suppliers', issuerId] })
      showToast('success', 'Leverancier opgeslagen')
      setSupplierModalOpen(false)
      setNewSupplier({ legal_name: '' })
      if (pendingOcrData) {
        setNewInvoice(buildInvoiceFromOcr(pendingOcrData, createdSupplier.id))
        setPendingOcrData(null)
        setInvoiceModalOpen(true)
      }
    },
    onError: (error: any) => {
      showToast('error', formatApiError(error, 'Fout bij opslaan leverancier'))
    },
  })

  // Purchase invoices
  const { data: purchaseInvoices, isLoading: invoicesLoading } = useQuery({
    queryKey: ['purchase-invoices', issuerId, dateFrom, dateTo, supplierFilter],
    queryFn: () =>
      listPurchaseInvoices(issuerId, {
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
        supplier_id: supplierFilter || undefined,
      }),
    enabled: !!issuerId,
  })

  const updateSupplierMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: Partial<Supplier> }) =>
      updateSupplier(issuerId, id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['suppliers', issuerId] })
      showToast('success', 'Leverancier bijgewerkt')
      setEditSupplierModalOpen(false)
    },
    onError: (error: any) => {
      showToast('error', formatApiError(error, 'Fout bij bijwerken leverancier'))
    },
  })

  const deleteSupplierMutation = useMutation({
    mutationFn: (id: string) => deleteSupplier(issuerId, id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['suppliers', issuerId] })
      showToast('success', 'Leverancier verwijderd')
    },
    onError: (error: any) => {
      showToast('error', formatApiError(error, 'Fout bij verwijderen leverancier'))
    },
  })

  // Documents for selected invoice
  const { data: documents } = useQuery({
    queryKey: ['purchase-invoice-documents', selectedInvoice?.id],
    queryFn: () => listPurchaseInvoiceDocuments(selectedInvoice!.id),
    enabled: !!selectedInvoice?.id,
  })

  const uploadDocumentMutation = useMutation({
    mutationFn: ({ invoiceId, files }: { invoiceId: string; files: File[] }) =>
      uploadPurchaseInvoiceDocuments(invoiceId, files),
    onSuccess: (results) => {
      queryClient.invalidateQueries({ queryKey: ['purchase-invoice-documents', selectedInvoice?.id] })
      showToast('success', `${results.length} document(en) geüpload`)
      setUploadFiles([])
    },
    onError: (error: any) => {
      showToast('error', formatApiError(error, 'Fout bij uploaden document'))
    },
  })

  const deleteInvoiceMutation = useMutation({
    mutationFn: (id: string) => deletePurchaseInvoice(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['purchase-invoices', issuerId] })
      showToast('success', 'Aankoopfactuur verwijderd')
      setDetailModalOpen(false)
      setDeleteConfirmOpen(false)
      setSelectedInvoice(null)
    },
    onError: (error: any) => {
      showToast('error', formatApiError(error, 'Fout bij verwijderen'))
    },
  })

  const batchImportMutation = useMutation({
    mutationFn: (files: File[]) => batchImportInvoices(issuerId, files, true),
    onSuccess: (data) => {
      setBatchJobId(data.job_id)
      setBatchJobStatus({ status: 'queued', total: data.total, processed: 0, created: 0, skipped: 0, errors: 0, results: [] })
      // Start polling every 2 seconds
      batchPollRef.current = setInterval(async () => {
        try {
          const job = await getBatchImportJob(issuerId, data.job_id)
          setBatchJobStatus(job)
          if (job.status === 'done') {
            clearInterval(batchPollRef.current!)
            batchPollRef.current = null
            setBatchResults(job)
            setBatchJobId(null)
            queryClient.invalidateQueries({ queryKey: ['purchase-invoices', issuerId] })
            queryClient.invalidateQueries({ queryKey: ['suppliers', issuerId] })
          }
        } catch {
          clearInterval(batchPollRef.current!)
          batchPollRef.current = null
        }
      }, 2000)
    },
    onError: (error: any) => {
      showToast('error', formatApiError(error, 'Fout bij batch import'))
    },
  })

  const extractInvoiceMutation = useMutation({
    mutationFn: ({ file, useAi }: { file: File; useAi: boolean }) =>
      extractInvoiceFromDocument(file, useAi),
    onSuccess: (data) => {
      setExtractedData(data.data)
      showToast('success', `Factuur data geëxtraheerd (betrouwbaarheid: ${(data.data.confidence * 100).toFixed(0)}%)`)
    },
    onError: (error: any) => {
      showToast('error', formatApiError(error, 'Fout bij extraheren factuur data'))
    },
  })

  const createInvoiceMutation = useMutation({
    mutationFn: (data: PurchaseInvoiceCreateInput) =>
      createPurchaseInvoice(issuerId, data),
    onSuccess: async (createdInvoice: any) => {
      // Auto-upload the OCR source file to the new invoice
      if (ocrFile && createdInvoice?.id) {
        try {
          await uploadPurchaseInvoiceDocuments(createdInvoice.id, [ocrFile])
        } catch {
          // Non-fatal: invoice is saved, document upload failed silently
        }
      }
      queryClient.invalidateQueries({ queryKey: ['purchase-invoices', issuerId] })
      showToast('success', 'Aankoopfactuur opgeslagen')
      setInvoiceModalOpen(false)
      setOcrModalOpen(false)
      setOcrFile(null)
      setExtractedData(null)
      setNewInvoice({ currency: 'EUR' })
    },
    onError: (error: any) => {
      const status = error?.response?.status
      if (status === 409) {
        showToast('error', '⚠️ Duplicaat: deze factuur bestaat al voor deze leverancier.')
      } else {
        showToast('error', formatApiError(error, 'Fout bij opslaan aankoopfactuur'))
      }
    },
  })

  const updateInvoiceMutation = useMutation({
    mutationFn: ({ id, data }: { id: string; data: PurchaseInvoiceUpdateInput }) =>
      updatePurchaseInvoice(id, data),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ['purchase-invoices', issuerId] })
      setSelectedInvoice(updated)
      showToast('success', 'Aankoopfactuur bijgewerkt')
    },
    onError: (error: any) => {
      showToast('error', formatApiError(error, 'Fout bij bijwerken aankoopfactuur'))
    },
  })

  const reprocessMutation = useMutation({
    mutationFn: (id: string) => reprocessPurchaseInvoice(id),
    onSuccess: (updated) => {
      queryClient.invalidateQueries({ queryKey: ['purchase-invoices', issuerId] })
      setSelectedInvoice(updated)
      initModalState(updated)
      showToast('success', 'AI heeft de factuur opnieuw verwerkt en de gegevens bijgewerkt')
    },
    onError: (error: any) => {
      const msg = error?.response?.data?.detail || 'AI-verwerking mislukt'
      showToast('error', msg)
    },
  })

  const handleCreateSupplier = () => {
    if (!newSupplier.legal_name) {
      showToast('error', 'Naam van leverancier is verplicht')
      return
    }
    createSupplierMutation.mutate(newSupplier)
  }

  const handleCreateInvoice = () => {
    if (!newInvoice.supplier_id || !newInvoice.invoice_number || !newInvoice.issue_date) {
      showToast('error', 'Leverancier, factuurnummer en datum zijn verplicht')
      return
    }
    if (!newInvoice.subtotal_excl_vat || !newInvoice.vat_total || !newInvoice.total_incl_vat) {
      showToast('error', 'Bedragen zijn verplicht')
      return
    }

    createInvoiceMutation.mutate({
      supplier_id: newInvoice.supplier_id,
      invoice_number: newInvoice.invoice_number,
      document_type: newInvoice.document_type || DocType.INVOICE,
      issue_date: newInvoice.issue_date,
      due_date: newInvoice.due_date || undefined,
      invoice_period_start: newInvoice.invoice_period_start || undefined,
      invoice_period_end: newInvoice.invoice_period_end || undefined,
      currency: newInvoice.currency || 'EUR',
      subtotal_excl_vat: newInvoice.subtotal_excl_vat || newInvoice.amount_excl_vat,
      amount_excl_vat: newInvoice.amount_excl_vat || newInvoice.subtotal_excl_vat,
      vat_total: newInvoice.vat_total,
      total_incl_vat: newInvoice.total_incl_vat,
      paid_amount: newInvoice.paid_amount || '0',
      amount_payable: newInvoice.amount_payable || newInvoice.total_incl_vat,
      payment_method: newInvoice.payment_method || PayMethod.UNKNOWN,
      payment_status: newInvoice.payment_status || PayStatus.UNPAID,
      payment_iban: newInvoice.payment_iban || undefined,
      payment_bic: newInvoice.payment_bic || undefined,
      payment_structured_reference: newInvoice.payment_structured_reference || undefined,
      suggested_ledger_account: newInvoice.suggested_ledger_account || undefined,
      confirmed_ledger_account: newInvoice.confirmed_ledger_account || undefined,
      vat_regime: (newInvoice.vat_regime as any) || undefined,
      requires_reverse_charge: newInvoice.requires_reverse_charge,
      is_non_eu_supplier: newInvoice.is_non_eu_supplier,
      needs_review: newInvoice.needs_review,
      vat_code_id: newInvoice.vat_code_id || undefined,
      source_type: 'MANUAL',
      source_ref: newInvoice.source_ref || undefined,
    })
  }

  const isLoading = suppliersLoading || invoicesLoading

  const initModalState = (inv: PurchaseInvoice) => {
    setEditInvoice({
      invoice_number: inv.invoice_number,
      issue_date: inv.issue_date ?? '',
      payment_status: inv.payment_status,
      payment_method: inv.payment_method,
      paid_amount: inv.paid_amount,
      amount_payable: inv.amount_payable,
      // Pre-fill confirmed from suggestion when not yet confirmed by user
      confirmed_ledger_account: inv.confirmed_ledger_account || inv.suggested_ledger_account || '',
      suggested_ledger_account: inv.suggested_ledger_account ?? '',
      vat_deductibility_pct: inv.vat_deductibility_pct ?? '100',
      due_date: inv.due_date ?? '',
      payment_iban: inv.payment_iban ?? '',
      payment_bic: inv.payment_bic ?? '',
      payment_structured_reference: inv.payment_structured_reference ?? '',
      vat_regime: inv.vat_regime,
      is_non_eu_supplier: inv.is_non_eu_supplier,
      requires_reverse_charge: inv.requires_reverse_charge,
      needs_review: inv.needs_review,
    })
    if (inv.vat_lines && inv.vat_lines.length > 0) {
      setVatLines(inv.vat_lines.map(vl => ({
        vat_rate: (parseFloat(vl.vat_rate) * 100).toFixed(2).replace(/\.00$/, ''),
        taxable_amount: parseFloat(vl.taxable_amount).toFixed(2),
        vat_amount: parseFloat(vl.vat_amount).toFixed(2),
      })))
    } else {
      setVatLines([{
        vat_rate: '21',
        taxable_amount: parseFloat(inv.subtotal_excl_vat || inv.amount_excl_vat || '0').toFixed(2),
        vat_amount: parseFloat(inv.vat_total || '0').toFixed(2),
      }])
    }
  }

  const openDetailModal = async (inv: PurchaseInvoice) => {
    setSelectedInvoice(inv)
    setDetailTab('details')
    setDetailModalOpen(true)
    try {
      const fresh = await getPurchaseInvoice(inv.id)
      setSelectedInvoice(fresh)
      initModalState(fresh)
    } catch {
      initModalState(inv)
    }
  }

  const addVatLine = () => {
    setVatLines(prev => [...prev, { vat_rate: '21', taxable_amount: '0.00', vat_amount: '0.00' }])
  }

  const removeVatLine = (i: number) => {
    setVatLines(prev => prev.filter((_, idx) => idx !== i))
  }

  const updateVatLine = (i: number, field: 'vat_rate' | 'taxable_amount', value: string) => {
    setVatLines(prev => {
      const updated = [...prev]
      updated[i] = { ...updated[i], [field]: value }
      const rate = parseFloat(field === 'vat_rate' ? value : updated[i].vat_rate) / 100
      const base = parseFloat(field === 'taxable_amount' ? value : updated[i].taxable_amount) || 0
      updated[i].vat_amount = (base * rate).toFixed(2)
      return updated
    })
  }

  const vatCalcExcl = vatLines.reduce((s, l) => s + (parseFloat(l.taxable_amount) || 0), 0)
  const vatCalcVat = vatLines.reduce((s, l) => s + (parseFloat(l.vat_amount) || 0), 0)
  const vatCalcIncl = vatCalcExcl + vatCalcVat

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-gray-900">Aankopen</h1>
        <div className="flex gap-3">
          {pageTab === 'leveranciers' ? (
            <Button onClick={() => setSupplierModalOpen(true)}>+ Nieuwe leverancier</Button>
          ) : (
            <>
              <Button variant="secondary" onClick={() => setSupplierModalOpen(true)}>
                Nieuwe leverancier
              </Button>
              <Button variant="secondary" onClick={() => { setBatchFiles([]); setBatchResults(null); setBatchModalOpen(true) }}>
                📦 Batch importeren
              </Button>
              <Button variant="secondary" onClick={() => setOcrModalOpen(true)}>
                📄 Factuur scannen (OCR)
              </Button>
              <Button onClick={() => setInvoiceModalOpen(true)}>Nieuwe aankoopfactuur</Button>
            </>
          )}
        </div>
      </div>

      {/* Page tabs */}
      <div className="border-b border-gray-200">
        <nav className="-mb-px flex gap-6">
          {(['facturen', 'leveranciers'] as const).map((tab) => (
            <button
              key={tab}
              onClick={() => setPageTab(tab)}
              className={`pb-3 text-sm font-medium border-b-2 transition-colors capitalize ${
                pageTab === tab
                  ? 'border-primary-500 text-primary-600'
                  : 'border-transparent text-gray-500 hover:text-gray-700 hover:border-gray-300'
              }`}
            >
              {tab === 'facturen' ? 'Aankoopfacturen' : 'Leveranciers'}
            </button>
          ))}
        </nav>
      </div>

      {pageTab === 'facturen' && (
      <>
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
              <label className="block text-sm font-medium text-gray-700 mb-1">Leverancier</label>
              <select
                value={supplierFilter}
                onChange={(e) => setSupplierFilter(e.target.value)}
                className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
              >
                <option value="">Alle leveranciers</option>
                {(suppliers || []).map((s: Supplier) => (
                  <option key={s.id} value={s.id}>{s.legal_name}</option>
                ))}
              </select>
            </div>
            {(dateFrom || dateTo || supplierFilter) && (
              <div className="flex items-end">
                <Button variant="secondary" size="sm" onClick={() => { setDateFrom(''); setDateTo(''); setSupplierFilter('') }}>
                  Filters wissen
                </Button>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Purchase invoices table */}
      <Card>
        <CardHeader>
          <CardTitle>Aankoopfacturen overzicht</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-6 space-y-2">
              {[1, 2, 3, 4, 5].map((i) => (
                <Skeleton key={i} className="h-16 w-full" />
              ))}
            </div>
          ) : !purchaseInvoices || purchaseInvoices.length === 0 ? (
            <div className="p-12 text-center text-gray-500">
              <p>Geen aankoopfacturen gevonden voor de geselecteerde periode</p>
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
                      Leverancier
                    </th>
                    <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Factuurnummer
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
                    <th className="text-right py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Te betalen
                    </th>
                    <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Status
                    </th>
                    <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      BTW Regime
                    </th>
                    <th className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Acties
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {purchaseInvoices.map((inv) => (
                    <tr key={inv.id} className="border-b border-gray-100 hover:bg-gray-50">
                      <td className="py-3 px-4 text-sm text-gray-700">
                        {formatDateNL(inv.issue_date)}
                      </td>
                      <td className="py-3 px-4 text-sm font-medium text-gray-900">
                        {inv.supplier?.legal_name || 'Onbekend'}
                      </td>
                      <td className="py-3 px-4 text-sm text-gray-700">{inv.invoice_number}</td>
                      <td className="py-3 px-4 text-sm text-right text-gray-700">
                        {formatCurrency(parseFloat(inv.subtotal_excl_vat), inv.currency || 'EUR')}
                        {inv.currency && inv.currency !== 'EUR' && inv.exchange_rate && (
                          <div className="text-xs text-gray-400">
                            ≈ {formatCurrency(parseFloat(inv.subtotal_excl_vat) * parseFloat(inv.exchange_rate))}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-4 text-sm text-right text-gray-700">
                        {formatCurrency(parseFloat(inv.vat_total), inv.currency || 'EUR')}
                        {inv.currency && inv.currency !== 'EUR' && inv.exchange_rate && parseFloat(inv.vat_total) !== 0 && (
                          <div className="text-xs text-gray-400">
                            ≈ {formatCurrency(parseFloat(inv.vat_total) * parseFloat(inv.exchange_rate))}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-4 text-sm text-right font-semibold text-gray-900">
                        {formatCurrency(parseFloat(inv.total_incl_vat), inv.currency || 'EUR')}
                        {inv.currency && inv.currency !== 'EUR' && inv.exchange_rate && (
                          <div className="text-xs text-gray-500 font-normal">
                            ≈ {formatCurrency(parseFloat(inv.total_incl_vat) * parseFloat(inv.exchange_rate))}
                          </div>
                        )}
                      </td>
                      <td className="py-3 px-4 text-sm text-right text-gray-700">
                        {formatCurrency(parseFloat(inv.amount_payable || inv.total_incl_vat), inv.currency || 'EUR')}
                      </td>
                      <td className="py-3 px-4 text-sm">
                        {inv.payment_status === PayStatus.PAID && (
                          <span className="inline-flex items-center px-2 py-1 rounded text-xs font-medium bg-green-100 text-green-800">
                            Betaald
                          </span>
                        )}
                        {inv.payment_status === PayStatus.AUTO_SETTLED && (
                          <span className="inline-flex items-center px-2 py-1 rounded text-xs font-medium bg-blue-100 text-blue-800">
                            Automatisch verrekend
                          </span>
                        )}
                        {(!inv.payment_status || inv.payment_status === PayStatus.UNPAID) && (
                          <span className="inline-flex items-center px-2 py-1 rounded text-xs font-medium bg-yellow-100 text-yellow-800">
                            Te betalen
                          </span>
                        )}
                        {inv.needs_review && (
                          <span className="inline-flex items-center px-2 py-1 rounded text-xs font-medium bg-red-100 text-red-800 ml-1">
                            ⚠️ Review nodig
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-sm">
                        {inv.vat_regime === VatReg.NON_EU_REVERSE_CHARGE && (
                          <span className="inline-flex items-center px-2 py-1 rounded text-xs font-medium bg-orange-100 text-orange-800">
                            Verlegging BTW
                          </span>
                        )}
                        {inv.vat_regime === VatReg.STANDARD && (
                          <span className="inline-flex items-center px-2 py-1 rounded text-xs font-medium bg-gray-100 text-gray-800">
                            Standaard
                          </span>
                        )}
                        {inv.vat_regime === VatReg.EXEMPT && (
                          <span className="inline-flex items-center px-2 py-1 rounded text-xs font-medium bg-purple-100 text-purple-800">
                            Vrijgesteld
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-sm">
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => {
                            openDetailModal(inv)
                          }}
                        >
                          Details
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
      </>
      )}

      {/* ── Leveranciers tab ─────────────────────────────────────────────── */}
      {pageTab === 'leveranciers' && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle>Leveranciers</CardTitle>
              <Input
                placeholder="Zoeken op naam, BTW-nr, email..."
                value={supplierSearch}
                onChange={(e) => setSupplierSearch(e.target.value)}
                className="w-64"
              />
            </div>
          </CardHeader>
          <CardContent className="p-0">
            {suppliersLoading ? (
              <div className="p-6 space-y-2">{[1,2,3].map(i => <Skeleton key={i} className="h-12 w-full" />)}</div>
            ) : !suppliers || suppliers.length === 0 ? (
              <div className="p-12 text-center text-gray-500">Geen leveranciers gevonden</div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead className="bg-gray-50 border-b border-gray-200">
                    <tr>
                      {['Naam', 'BTW-nummer', 'Email', 'Adres', 'Land', 'Acties'].map(h => (
                        <th key={h} className="text-left py-3 px-4 text-xs font-semibold text-gray-500 uppercase tracking-wider">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {(suppliers as Supplier[])
                      .filter(s =>
                        !supplierSearch ||
                        s.legal_name.toLowerCase().includes(supplierSearch.toLowerCase()) ||
                        (s.vat_number || '').toLowerCase().includes(supplierSearch.toLowerCase()) ||
                        (s.email || '').toLowerCase().includes(supplierSearch.toLowerCase())
                      )
                      .map((s: Supplier) => (
                        <tr key={s.id} className="border-b border-gray-100 hover:bg-gray-50">
                          <td className="py-3 px-4 text-sm font-medium text-gray-900">{s.legal_name}</td>
                          <td className="py-3 px-4 text-sm text-gray-600">{s.vat_number || '—'}</td>
                          <td className="py-3 px-4 text-sm text-gray-600">{s.email || '—'}</td>
                          <td className="py-3 px-4 text-sm text-gray-600">
                            {[s.address_street, s.address_postal_code, s.address_city].filter(Boolean).join(', ') || '—'}
                          </td>
                          <td className="py-3 px-4 text-sm text-gray-600">{s.address_country_code || '—'}</td>
                          <td className="py-3 px-4 text-sm">
                            <div className="flex gap-2">
                              <Button
                                variant="secondary"
                                size="sm"
                                onClick={() => {
                                  setEditingSupplier({ ...s })
                                  setEditSupplierModalOpen(true)
                                }}
                              >
                                Bewerken
                              </Button>
                              <Button
                                variant="secondary"
                                size="sm"
                                className="text-red-600 border-red-200 hover:bg-red-50"
                                onClick={() => {
                                  if (window.confirm(`Leverancier "${s.legal_name}" verwijderen?`)) {
                                    deleteSupplierMutation.mutate(s.id!)
                                  }
                                }}
                              >
                                Verwijderen
                              </Button>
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
      )}

      {/* Edit supplier modal */}
      <Modal
        isOpen={editSupplierModalOpen}
        title={`Leverancier bewerken — ${editingSupplier.legal_name || ''}`}
        onClose={() => setEditSupplierModalOpen(false)}
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <Input label="Naam *" value={editingSupplier.legal_name || ''} onChange={(e) => setEditingSupplier(p => ({ ...p, legal_name: e.target.value }))} />
            <Input label="BTW-nummer" value={editingSupplier.vat_number || ''} onChange={(e) => setEditingSupplier(p => ({ ...p, vat_number: e.target.value }))} />
            <Input label="Email" value={editingSupplier.email || ''} onChange={(e) => setEditingSupplier(p => ({ ...p, email: e.target.value }))} />
            <Input label="Telefoon" value={editingSupplier.phone || ''} onChange={(e) => setEditingSupplier(p => ({ ...p, phone: e.target.value }))} />
            <Input label="Straat" value={editingSupplier.address_street || ''} onChange={(e) => setEditingSupplier(p => ({ ...p, address_street: e.target.value }))} />
            <Input label="Stad" value={editingSupplier.address_city || ''} onChange={(e) => setEditingSupplier(p => ({ ...p, address_city: e.target.value }))} />
            <Input label="Postcode" value={editingSupplier.address_postal_code || ''} onChange={(e) => setEditingSupplier(p => ({ ...p, address_postal_code: e.target.value }))} />
            <Input label="Land (code)" value={editingSupplier.address_country_code || ''} onChange={(e) => setEditingSupplier(p => ({ ...p, address_country_code: e.target.value }))} />
          </div>
          <div className="flex justify-end gap-3 pt-2">
            <Button variant="secondary" onClick={() => setEditSupplierModalOpen(false)}>Annuleren</Button>
            <Button
              onClick={() => editingSupplier.id && updateSupplierMutation.mutate({ id: editingSupplier.id, data: editingSupplier })}
              isLoading={updateSupplierMutation.isPending}
            >
              Opslaan
            </Button>
          </div>
        </div>
      </Modal>

      {/* New supplier modal */}
      <Modal
        isOpen={supplierModalOpen}
        title="Nieuwe leverancier"
        onClose={() => setSupplierModalOpen(false)}
      >
        <div className="space-y-4">
          <Input
            label="Naam"
            value={newSupplier.legal_name || ''}
            onChange={(e) => setNewSupplier((prev) => ({ ...prev, legal_name: e.target.value }))}
          />
          <Input
            label="BTW-nummer"
            placeholder="Bijv. BE0123456789"
            value={newSupplier.vat_number || ''}
            onChange={(e) => setNewSupplier((prev) => ({ ...prev, vat_number: e.target.value }))}
          />
          <Input
            label="E-mail"
            type="email"
            value={newSupplier.email || ''}
            onChange={(e) => setNewSupplier((prev) => ({ ...prev, email: e.target.value }))}
          />
          <Input
            label="Telefoon"
            value={newSupplier.phone || ''}
            onChange={(e) => setNewSupplier((prev) => ({ ...prev, phone: e.target.value }))}
          />
          <Input
            label="Straat"
            value={newSupplier.address_street || ''}
            onChange={(e) => setNewSupplier((prev) => ({ ...prev, address_street: e.target.value }))}
          />
          <div className="grid grid-cols-3 gap-3">
            <Input
              label="Postcode"
              value={newSupplier.address_postal_code || ''}
              onChange={(e) =>
                setNewSupplier((prev) => ({ ...prev, address_postal_code: e.target.value }))
              }
            />
            <Input
              label="Gemeente"
              value={newSupplier.address_city || ''}
              onChange={(e) => setNewSupplier((prev) => ({ ...prev, address_city: e.target.value }))}
            />
            <Input
              label="Landcode"
              placeholder="BE"
              value={newSupplier.address_country_code || ''}
              onChange={(e) =>
                setNewSupplier((prev) => ({ ...prev, address_country_code: e.target.value }))
              }
            />
          </div>
          <div className="flex justify-end gap-3 mt-4">
            <Button variant="secondary" onClick={() => setSupplierModalOpen(false)}>
              Annuleren
            </Button>
            <Button onClick={handleCreateSupplier} isLoading={createSupplierMutation.isPending}>
              Opslaan
            </Button>
          </div>
        </div>
      </Modal>

      {/* New purchase invoice modal */}
      <Modal
        isOpen={invoiceModalOpen}
        title="Nieuwe aankoopfactuur"
        onClose={() => setInvoiceModalOpen(false)}
      >
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Leverancier</label>
            <select
              value={newInvoice.supplier_id || ''}
              onChange={(e) =>
                setNewInvoice((prev) => ({ ...prev, supplier_id: e.target.value }))
              }
              className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
            >
              <option value="">Kies een leverancier</option>
              {suppliers?.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.legal_name} {s.vat_number ? `(${s.vat_number})` : ''}
                </option>
              ))}
            </select>
          </div>
          <Input
            label="Factuurnummer"
            value={newInvoice.invoice_number || ''}
            onChange={(e) =>
              setNewInvoice((prev) => ({ ...prev, invoice_number: e.target.value }))
            }
          />
          <Input
            label="Datum"
            type="date"
            value={newInvoice.issue_date || ''}
            onChange={(e) =>
              setNewInvoice((prev) => ({ ...prev, issue_date: e.target.value }))
            }
          />
          <Input
            label="Vervaldatum"
            type="date"
            value={newInvoice.due_date || ''}
            onChange={(e) => setNewInvoice((prev) => ({ ...prev, due_date: e.target.value }))}
          />
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Document type</label>
              <select
                value={newInvoice.document_type || DocType.INVOICE}
                onChange={(e) =>
                  setNewInvoice((prev) => ({ ...prev, document_type: e.target.value as DocumentType }))
                }
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
              >
                <option value={DocType.INVOICE}>Factuur</option>
                <option value={DocType.CREDIT_NOTE}>Creditnota</option>
              </select>
            </div>
            <Input
              label="Valuta"
              value={newInvoice.currency || 'EUR'}
              onChange={(e) =>
                setNewInvoice((prev) => ({ ...prev, currency: e.target.value }))
              }
            />
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Input
              label="Excl. BTW"
              type="number"
              step="0.01"
              value={newInvoice.subtotal_excl_vat?.toString() || newInvoice.amount_excl_vat?.toString() || ''}
              onChange={(e) => {
                const value = e.target.value
                setNewInvoice((prev) => ({ 
                  ...prev, 
                  subtotal_excl_vat: value,
                  amount_excl_vat: value
                }))
              }}
            />
            <Input
              label="BTW"
              type="number"
              step="0.01"
              value={newInvoice.vat_total?.toString() || ''}
              onChange={(e) =>
                setNewInvoice((prev) => ({ ...prev, vat_total: e.target.value }))
              }
            />
            <Input
              label="Incl. BTW"
              type="number"
              step="0.01"
              value={newInvoice.total_incl_vat?.toString() || ''}
              onChange={(e) =>
                setNewInvoice((prev) => ({ ...prev, total_incl_vat: e.target.value }))
              }
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Input
              label="Betaald bedrag"
              type="number"
              step="0.01"
              value={newInvoice.paid_amount?.toString() || '0'}
              onChange={(e) => {
                const paid = parseFloat(e.target.value) || 0
                const total = parseFloat(newInvoice.total_incl_vat?.toString() || '0')
                setNewInvoice((prev) => ({ 
                  ...prev, 
                  paid_amount: e.target.value,
                  amount_payable: (total - paid).toString(),
                  payment_status: paid >= total ? PayStatus.AUTO_SETTLED : PayStatus.UNPAID
                }))
              }}
            />
            <Input
              label="Te betalen"
              type="number"
              step="0.01"
              value={newInvoice.amount_payable?.toString() || newInvoice.total_incl_vat?.toString() || '0'}
              readOnly
              className="bg-gray-50"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Betaalstatus</label>
              <select
                value={newInvoice.payment_status || PayStatus.UNPAID}
                onChange={(e) =>
                  setNewInvoice((prev) => ({ ...prev, payment_status: e.target.value as PaymentStatus }))
                }
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
              >
                <option value={PayStatus.UNPAID}>Te betalen</option>
                <option value={PayStatus.PAID}>Betaald</option>
                <option value={PayStatus.AUTO_SETTLED}>Automatisch verrekend</option>
              </select>
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Betaalmethode</label>
              <select
                value={newInvoice.payment_method || PayMethod.UNKNOWN}
                onChange={(e) =>
                  setNewInvoice((prev) => ({ ...prev, payment_method: e.target.value as PaymentMethod }))
                }
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
              >
                <option value={PayMethod.UNKNOWN}>Onbekend</option>
                <option value={PayMethod.BANK_TRANSFER}>Overschrijving</option>
                <option value={PayMethod.DIRECT_DEBIT}>Domiciliëring</option>
                <option value={PayMethod.CLEARING}>Clearing</option>
                <option value={PayMethod.CARD}>Kaart</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Input
              label="IBAN"
              placeholder="BE42 3632 0096 6054"
              value={newInvoice.payment_iban || ''}
              onChange={(e) =>
                setNewInvoice((prev) => ({ ...prev, payment_iban: e.target.value }))
              }
            />
            <Input
              label="BIC"
              placeholder="BBRUBEBB"
              value={newInvoice.payment_bic || ''}
              onChange={(e) =>
                setNewInvoice((prev) => ({ ...prev, payment_bic: e.target.value }))
              }
            />
          </div>
          <LedgerAccountSelect
            label="Grootboekrekening"
            value={newInvoice.confirmed_ledger_account || newInvoice.suggested_ledger_account || ''}
            onChange={(val) =>
              setNewInvoice((prev) => ({ ...prev, confirmed_ledger_account: val, suggested_ledger_account: val }))
            }
          />
          {(newInvoice.requires_reverse_charge || newInvoice.is_non_eu_supplier) && (
            <div className="p-4 bg-orange-50 border border-orange-200 rounded-lg">
              <div className="flex items-start">
                <div className="flex-shrink-0">
                  <span className="text-orange-600 text-xl">⚠️</span>
                </div>
                <div className="ml-3">
                  <h3 className="text-sm font-medium text-orange-800">BTW Verlegging vereist</h3>
                  <p className="mt-1 text-sm text-orange-700">
                    Deze factuur vereist BTW verlegging. Je moet zelf BTW aangeven via rooster 87 (inkoop) 
                    en 55+59 (verkoop) in je Belgische BTW-aangifte.
                  </p>
                </div>
              </div>
            </div>
          )}
          <div className="flex justify-end gap-3 mt-4">
            <Button variant="secondary" onClick={() => setInvoiceModalOpen(false)}>
              Annuleren
            </Button>
            <Button onClick={handleCreateInvoice} isLoading={createInvoiceMutation.isPending}>
              Opslaan
            </Button>
          </div>
        </div>
      </Modal>

      {/* Detail / Edit modal */}
      <Modal
        isOpen={detailModalOpen}
        title={`Aankoopfactuur ${selectedInvoice?.invoice_number || ''}`}
        onClose={() => {
          setDetailModalOpen(false)
          setSelectedInvoice(null)
          setUploadFiles([])
          setPreviewDocId(null)
        }}
      >
        {selectedInvoice && (
          <div className="space-y-4">
            {/* Tab header */}
            <div className="flex border-b border-gray-200">
              <button
                className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px ${detailTab === 'details' ? 'border-primary-600 text-primary-600' : 'border-transparent text-gray-500 hover:text-gray-700'}`}
                onClick={() => setDetailTab('details')}
              >
                Factuurdetails
              </button>
              <button
                className={`px-4 py-2 text-sm font-medium border-b-2 -mb-px ${detailTab === 'documents' ? 'border-primary-600 text-primary-600' : 'border-transparent text-gray-500 hover:text-gray-700'}`}
                onClick={() => setDetailTab('documents')}
              >
                Documenten
              </button>
            </div>

            {detailTab === 'details' && (
              <div className="space-y-4">
                {/* Summary */}
                <div className="grid grid-cols-2 gap-3 p-3 bg-gray-50 rounded-lg text-sm">
                  <div><span className="font-medium text-gray-600">Leverancier:</span> <span className="text-gray-900">{selectedInvoice.supplier?.legal_name || 'Onbekend'}</span></div>
                  <div className="flex items-center gap-1">
                    <span className="font-medium text-gray-600">Factuurnummer:</span>
                    <input
                      className="flex-1 border border-gray-200 rounded px-1.5 py-0.5 text-xs text-gray-900 bg-white focus:outline-none focus:ring-1 focus:ring-primary-500"
                      value={editInvoice.invoice_number ?? ''}
                      onChange={(e) => setEditInvoice(prev => ({ ...prev, invoice_number: e.target.value }))}
                    />
                  </div>
                  <div className="flex items-center gap-1">
                    <span className="font-medium text-gray-600">Datum:</span>
                    <input
                      type="date"
                      className="flex-1 border border-gray-200 rounded px-1.5 py-0.5 text-xs text-gray-900 bg-white focus:outline-none focus:ring-1 focus:ring-primary-500"
                      value={editInvoice.issue_date ?? ''}
                      onChange={(e) => setEditInvoice(prev => ({ ...prev, issue_date: e.target.value }))}
                    />
                  </div>
                  <div><span className="font-medium text-gray-600">Totaal incl. BTW:</span> <span className="font-semibold text-gray-900">{formatCurrency(vatCalcIncl)}</span></div>
                  <div><span className="font-medium text-gray-600">Excl. BTW:</span> <span className="text-gray-900">{formatCurrency(vatCalcExcl)}</span></div>
                  <div><span className="font-medium text-gray-600">BTW:</span> <span className="text-gray-900">{formatCurrency(vatCalcVat)}</span></div>
                </div>

                {/* BTW-regels */}
                <div>
                  <div className="flex justify-between items-center mb-1.5">
                    <label className="text-sm font-medium text-gray-700">BTW-regels</label>
                    <button
                      type="button"
                      onClick={addVatLine}
                      className="text-xs text-primary-600 hover:text-primary-700 font-medium"
                    >
                      + Regel toevoegen
                    </button>
                  </div>
                  <div className="border border-gray-200 rounded-lg overflow-hidden">
                    <table className="w-full text-sm">
                      <thead className="bg-gray-50">
                        <tr>
                          <th className="px-3 py-2 text-left text-xs font-medium text-gray-500 w-24">BTW %</th>
                          <th className="px-3 py-2 text-left text-xs font-medium text-gray-500">Bedrag excl. BTW</th>
                          <th className="px-3 py-2 text-left text-xs font-medium text-gray-500">BTW-bedrag</th>
                          <th className="px-3 py-2 w-8"></th>
                        </tr>
                      </thead>
                      <tbody>
                        {vatLines.map((line, i) => (
                          <tr key={i} className="border-t border-gray-100">
                            <td className="px-2 py-1">
                              <div className="flex items-center gap-0.5">
                                <input
                                  type="number"
                                  step="0.01"
                                  min="0"
                                  max="100"
                                  value={line.vat_rate}
                                  onChange={(e) => updateVatLine(i, 'vat_rate', e.target.value)}
                                  className="w-14 border border-gray-200 rounded px-1.5 py-1 text-sm focus:outline-none focus:ring-1 focus:ring-primary-500"
                                />
                                <span className="text-gray-400 text-xs">%</span>
                              </div>
                            </td>
                            <td className="px-2 py-1">
                              <input
                                type="number"
                                step="0.01"
                                value={line.taxable_amount}
                                onChange={(e) => updateVatLine(i, 'taxable_amount', e.target.value)}
                                className="w-full border border-gray-200 rounded px-1.5 py-1 text-sm focus:outline-none focus:ring-1 focus:ring-primary-500"
                              />
                            </td>
                            <td className="px-3 py-1 text-sm text-gray-600">
                              {formatCurrency(parseFloat(line.vat_amount) || 0)}
                            </td>
                            <td className="px-2 py-1 text-center">
                              <button
                                type="button"
                                onClick={() => removeVatLine(i)}
                                className="text-gray-300 hover:text-red-500 font-bold text-base leading-none"
                              >
                                ×
                              </button>
                            </td>
                          </tr>
                        ))}
                        {vatLines.length === 0 && (
                          <tr>
                            <td colSpan={4} className="px-3 py-3 text-center text-sm text-gray-400">
                              Geen BTW-regels — klik op &quot;+ Regel toevoegen&quot;
                            </td>
                          </tr>
                        )}
                      </tbody>
                      <tfoot className="bg-gray-50 border-t border-gray-200">
                        <tr>
                          <td className="px-3 py-2 text-xs font-medium text-gray-600">Totaal</td>
                          <td className="px-3 py-2 text-sm font-medium text-gray-900">{formatCurrency(vatCalcExcl)}</td>
                          <td className="px-3 py-2 text-sm font-medium text-gray-900">{formatCurrency(vatCalcVat)}</td>
                          <td></td>
                        </tr>
                        <tr className="border-t border-gray-100">
                          <td colSpan={2} className="px-3 py-2 text-xs font-medium text-gray-600">Totaal incl. BTW</td>
                          <td className="px-3 py-2 text-sm font-semibold text-gray-900">{formatCurrency(vatCalcIncl)}</td>
                          <td></td>
                        </tr>
                      </tfoot>
                    </table>
                  </div>
                </div>

                {/* Editable fields */}
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Betaalstatus</label>
                    <select
                      value={editInvoice.payment_status || PayStatus.UNPAID}
                      onChange={(e) => setEditInvoice((prev) => ({ ...prev, payment_status: e.target.value }))}
                      className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
                    >
                      <option value={PayStatus.UNPAID}>Te betalen</option>
                      <option value={PayStatus.PAID}>Betaald</option>
                      <option value={PayStatus.AUTO_SETTLED}>Automatisch verrekend</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">Betaalmethode</label>
                    <select
                      value={editInvoice.payment_method || PayMethod.UNKNOWN}
                      onChange={(e) => setEditInvoice((prev) => ({ ...prev, payment_method: e.target.value }))}
                      className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
                    >
                      <option value={PayMethod.UNKNOWN}>Onbekend</option>
                      <option value={PayMethod.BANK_TRANSFER}>Overschrijving</option>
                      <option value={PayMethod.DIRECT_DEBIT}>Domiciliëring</option>
                      <option value={PayMethod.CLEARING}>Clearing</option>
                      <option value={PayMethod.CARD}>Kaart</option>
                    </select>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <Input
                    label="Betaald bedrag"
                    type="number"
                    step="0.01"
                    value={editInvoice.paid_amount?.toString() || '0'}
                    onChange={(e) => {
                      const paid = parseFloat(e.target.value) || 0
                      const total = vatCalcIncl || parseFloat(selectedInvoice.total_incl_vat || '0')
                      setEditInvoice((prev) => ({
                        ...prev,
                        paid_amount: e.target.value,
                        amount_payable: (total - paid).toFixed(2),
                        payment_status: paid >= total ? PayStatus.AUTO_SETTLED : PayStatus.UNPAID,
                      }))
                    }}
                  />
                  <Input
                    label="Te betalen"
                    type="number"
                    step="0.01"
                    value={editInvoice.amount_payable?.toString() || vatCalcIncl.toFixed(2)}
                    readOnly
                    className="bg-gray-50"
                  />
                </div>

                <Input
                  label="Vervaldatum"
                  type="date"
                  value={editInvoice.due_date || ''}
                  onChange={(e) => setEditInvoice((prev) => ({ ...prev, due_date: e.target.value || undefined }))}
                />

                <LedgerAccountSelect
                  label="Grootboekrekening"
                  value={editInvoice.confirmed_ledger_account || ''}
                  onChange={(val) => {
                    // Old (legacy) and new (MAR) codes both kept so the rule
                    // applies regardless of the issuer's bookkeeping mode.
                    const isCarOrFuel = ['6120','6121','6122','6123','6124','6125','6150','6151','241'].includes(val)
                    const isRestaurant = ['6040','6350','6352','6371','6372','6379'].includes(val)
                    setEditInvoice((prev) => ({
                      ...prev,
                      confirmed_ledger_account: val,
                      vat_deductibility_pct: isRestaurant ? '0' : isCarOrFuel ? '50' : '100',
                    }))
                  }}
                  suggestion={editInvoice.suggested_ledger_account || undefined}
                />

                {/* BTW aftrekbaarheid */}
                <div className="space-y-1">
                  <label className="block text-sm font-medium text-gray-700">BTW aftrekbaarheid</label>
                  {['6040','6350','6352','6371','6372','6379'].includes(editInvoice.confirmed_ledger_account || '') && (
                    <div className="flex items-start gap-2 text-xs text-red-700 bg-red-50 border border-red-200 rounded px-3 py-2 mb-1">
                      <span className="mt-0.5">🚫</span>
                      <span>Belgische regel: BTW op restaurant/horeca/logies is <strong>volledig niet-aftrekbaar (0%)</strong> (art. 45 §3, 3° WBTW). De kost zelf is wel een beroepskost.</span>
                    </div>
                  )}
                  {['6120','6121','6122','6123','6124','6125','6150','6151','241'].includes(editInvoice.confirmed_ledger_account || '') && (
                    <div className="flex items-start gap-2 text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded px-3 py-2 mb-1">
                      <span className="mt-0.5">⚠️</span>
                      <span>Belgische regel: BTW op auto/brandstof is maximaal 50% aftrekbaar (art. 45 §2 WBTW). Automatisch ingesteld op 50%.</span>
                    </div>
                  )}
                  <div className="flex gap-2">
                    {[100, 85, 75, 50, 35, 0].map(pct => (
                      <button
                        key={pct}
                        type="button"
                        onClick={() => setEditInvoice((prev) => ({ ...prev, vat_deductibility_pct: String(pct) }))}
                        className={`px-3 py-1.5 rounded text-sm font-medium border transition-colors ${
                          String(editInvoice.vat_deductibility_pct ?? '100') === String(pct)
                            ? 'bg-primary-600 text-white border-primary-600'
                            : 'bg-white text-gray-700 border-gray-300 hover:border-primary-400'
                        }`}
                      >
                        {pct}%
                      </button>
                    ))}
                  </div>
                  <p className="text-xs text-gray-400">
                    Effectief aftrekbare BTW:{' '}
                    <span className="font-medium text-gray-600">
                      € {(
                        (parseFloat(String(editInvoice.vat_deductibility_pct ?? '100')) / 100) *
                        parseFloat(
                          (() => {
                            const inv = selectedInvoice
                            if (!inv) return '0'
                            if (inv.vat_lines && inv.vat_lines.length > 0)
                              return inv.vat_lines.reduce((s, l) => s + parseFloat(l.vat_amount), 0).toFixed(2)
                            return inv.vat_total || '0'
                          })()
                        )
                      ).toFixed(2)}
                    </span>
                  </p>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <Input
                    label="IBAN"
                    value={editInvoice.payment_iban || ''}
                    onChange={(e) => setEditInvoice((prev) => ({ ...prev, payment_iban: e.target.value }))}
                  />
                  <Input
                    label="BIC"
                    value={editInvoice.payment_bic || ''}
                    onChange={(e) => setEditInvoice((prev) => ({ ...prev, payment_bic: e.target.value }))}
                  />
                </div>

                <Input
                  label="Gestructureerde mededeling"
                  placeholder="+++000/0000/00000+++"
                  value={editInvoice.payment_structured_reference || ''}
                  onChange={(e) => setEditInvoice((prev) => ({ ...prev, payment_structured_reference: e.target.value }))}
                />

                <div className="flex gap-4">
                  <label className="flex items-center gap-2 text-sm text-gray-700 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={editInvoice.needs_review || false}
                      onChange={(e) => setEditInvoice((prev) => ({ ...prev, needs_review: e.target.checked }))}
                      className="rounded border-gray-300"
                    />
                    Review nodig
                  </label>
                </div>

                <div className="flex justify-between items-center pt-2 flex-wrap gap-2">
                  <Button
                    variant="secondary"
                    onClick={() => setDeleteConfirmOpen(true)}
                    className="text-red-600 border-red-300 hover:bg-red-50"
                  >
                    🗑 Verwijderen
                  </Button>
                  <div className="flex gap-2 flex-wrap justify-end">
                    <Button
                      variant="secondary"
                      title="Leest het bijgevoegde document opnieuw in via AI en vult bedragen en grootboekrekening automatisch in"
                      onClick={() => selectedInvoice && reprocessMutation.mutate(selectedInvoice.id)}
                      isLoading={reprocessMutation.isPending}
                    >
                      ✦ Herverwerk met AI
                    </Button>
                    <Button variant="secondary" onClick={() => setDetailModalOpen(false)}>
                      Annuleren
                    </Button>
                    <Button
                      onClick={() => {
                        const saveData: PurchaseInvoiceUpdateInput = {
                          ...editInvoice,
                          amount_excl_vat: vatCalcExcl.toFixed(2),
                          subtotal_excl_vat: vatCalcExcl.toFixed(2),
                          vat_total: vatCalcVat.toFixed(2),
                          total_incl_vat: vatCalcIncl.toFixed(2),
                          vat_lines: vatLines.map(l => ({
                            vat_rate: (parseFloat(l.vat_rate) / 100).toFixed(4),
                            taxable_amount: l.taxable_amount,
                            vat_amount: l.vat_amount,
                          })),
                        }
                        updateInvoiceMutation.mutate({ id: selectedInvoice.id, data: saveData })
                      }}
                      isLoading={updateInvoiceMutation.isPending}
                    >
                      Opslaan
                    </Button>
                  </div>
                </div>
              </div>
            )}

            {detailTab === 'documents' && (
              <div className="flex gap-4" style={{ minHeight: '420px' }}>
                {/* Left: upload + document list */}
                <div className="w-64 flex-shrink-0 space-y-3">
                  <div>
                    <label className="block text-sm font-medium text-gray-700 mb-1">
                      Bestanden toevoegen
                    </label>
                    <input
                      type="file"
                      accept=".pdf,.jpg,.jpeg,.png,.xml"
                      multiple
                      onChange={(e) => {
                        const files = Array.from(e.target.files || [])
                        setUploadFiles(files)
                      }}
                      className="block w-full text-sm text-gray-500 file:mr-2 file:py-1 file:px-3 file:rounded file:border-0 file:text-xs file:font-semibold file:bg-primary-50 file:text-primary-700 hover:file:bg-primary-100"
                    />
                    {uploadFiles.length > 0 && (
                      <p className="mt-1 text-xs text-gray-500">{uploadFiles.length} bestand(en) geselecteerd</p>
                    )}
                    <Button
                      size="sm"
                      onClick={() => {
                        if (uploadFiles.length > 0 && selectedInvoice) {
                          uploadDocumentMutation.mutate({ invoiceId: selectedInvoice.id, files: uploadFiles })
                        }
                      }}
                      isLoading={uploadDocumentMutation.isPending}
                      disabled={uploadFiles.length === 0}
                      className="mt-2 w-full"
                    >
                      Uploaden
                    </Button>
                  </div>

                  <div>
                    <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">Documenten</h3>
                    {documents && documents.length > 0 ? (
                      <div className="space-y-1">
                        {documents.map((doc: any) => {
                          const isSelected = previewDocId === doc.id
                          const isPdf = doc.content_type === 'application/pdf'
                          const isXml = doc.content_type === 'application/xml' || doc.filename?.endsWith('.xml')
                          const icon = isPdf ? '📄' : isXml ? '📋' : '🖼'
                          return (
                            <button
                              key={doc.id}
                              onClick={() => setPreviewDocId(isSelected ? null : doc.id)}
                              className={`w-full text-left px-2 py-1.5 rounded text-xs flex items-center gap-2 ${isSelected ? 'bg-primary-100 text-primary-800' : 'bg-gray-50 text-gray-700 hover:bg-gray-100'}`}
                            >
                              <span>{icon}</span>
                              <span className="truncate flex-1">{doc.filename}</span>
                              <span
                                role="button"
                                tabIndex={0}
                                onClick={(e) => {
                                  e.stopPropagation()
                                  fetchDocumentBlob(doc.id).then(({ blob }) => {
                                    const url = URL.createObjectURL(blob)
                                    const a = document.createElement('a')
                                    a.href = url
                                    a.download = doc.filename || 'document'
                                    a.click()
                                    URL.revokeObjectURL(url)
                                  })
                                }}
                                onKeyDown={(e) => { if (e.key === 'Enter') e.currentTarget.click() }}
                                className="text-primary-600 hover:text-primary-800 flex-shrink-0 cursor-pointer"
                                title="Downloaden"
                              >↗</span>
                            </button>
                          )
                        })}
                      </div>
                    ) : (
                      <p className="text-xs text-gray-400">Geen documenten geüpload</p>
                    )}
                  </div>
                </div>

                {/* Right: document preview */}
                <div className="flex-1 bg-gray-100 rounded-lg overflow-hidden flex items-center justify-center">
                  {previewDocId ? (() => {
                    const doc = documents?.find((d: any) => d.id === previewDocId)
                    if (!doc) return null

                    // Show loading state while blob URL is being fetched
                    if (!previewBlobUrl) {
                      return <p className="text-sm text-gray-400">Laden…</p>
                    }

                    const ct = previewContentType || doc.content_type || ''
                    const isPdf = ct.includes('application/pdf') || doc.filename?.endsWith('.pdf')
                    const isImage = ct.startsWith('image/') || doc.content_type?.startsWith('image/')
                    const isXml = ct.includes('xml') || doc.filename?.endsWith('.xml')

                    if (isPdf) {
                      return <iframe src={previewBlobUrl} className="w-full h-full border-0" style={{ minHeight: '400px' }} title={doc.filename} />
                    }
                    if (isImage) {
                      return <img src={previewBlobUrl} alt={doc.filename} className="max-w-full max-h-full object-contain p-2" />
                    }
                    if (isXml) {
                      return (
                        <div className="p-4 text-center space-y-2">
                          <p className="text-sm text-gray-600">📋 XML bestand: <strong>{doc.filename}</strong></p>
                          <a href={previewBlobUrl} download={doc.filename} className="text-sm text-primary-600 underline">
                            Downloaden
                          </a>
                        </div>
                      )
                    }
                    return (
                      <div className="p-4 text-center space-y-2">
                        <p className="text-sm text-gray-500">Geen preview beschikbaar</p>
                        <a href={previewBlobUrl} download={doc.filename} className="text-sm text-primary-600 underline">
                          Downloaden
                        </a>
                      </div>
                    )
                  })() : (
                    <p className="text-sm text-gray-400">Klik een document aan om te bekijken</p>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* Batch import modal */}
      <Modal
        isOpen={batchModalOpen}
        title="📦 Batch importeren"
        onClose={() => { setBatchModalOpen(false); setBatchFiles([]); setBatchResults(null) }}
      >
        <div className="space-y-4">
          {!batchResults ? (
            <>
              <p className="text-sm text-gray-600">
                Selecteer meerdere bestanden (PDF, JPG, PNG of Peppol XML). Het systeem analyseert elk bestand automatisch via AI, maakt leveranciers aan indien nodig, en controleert op duplicaten.
              </p>

              {/* Drop zone */}
              <div
                onDragOver={(e) => { e.preventDefault(); setBatchDragging(true) }}
                onDragLeave={() => setBatchDragging(false)}
                onDrop={(e) => {
                  e.preventDefault()
                  setBatchDragging(false)
                  const dropped = Array.from(e.dataTransfer.files)
                  setBatchFiles(prev => {
                    const names = new Set(prev.map(f => f.name))
                    return [...prev, ...dropped.filter(f => !names.has(f.name))]
                  })
                }}
                className={`border-2 border-dashed rounded-lg p-8 text-center cursor-pointer transition-colors ${batchDragging ? 'border-primary-400 bg-primary-50' : 'border-gray-300 hover:border-primary-300'}`}
                onClick={() => document.getElementById('batch-file-input')?.click()}
              >
                <p className="text-3xl mb-2">📂</p>
                <p className="text-sm font-medium text-gray-700">Sleep bestanden hierheen of klik om te selecteren</p>
                <p className="text-xs text-gray-400 mt-1">PDF, JPG, PNG, XML • Meerdere bestanden tegelijk</p>
                <input
                  id="batch-file-input"
                  type="file"
                  accept=".pdf,.jpg,.jpeg,.png,.xml"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    const selected = Array.from(e.target.files || [])
                    setBatchFiles(prev => {
                      const names = new Set(prev.map(f => f.name))
                      return [...prev, ...selected.filter(f => !names.has(f.name))]
                    })
                    e.target.value = ''
                  }}
                />
              </div>

              {/* File list */}
              {batchFiles.length > 0 && (
                <div className="max-h-48 overflow-y-auto space-y-1 border rounded-lg p-2">
                  {batchFiles.map((f, i) => (
                    <div key={i} className="flex items-center justify-between text-xs px-2 py-1 bg-gray-50 rounded">
                      <span className="truncate flex-1 text-gray-700">
                        {f.name.toLowerCase().endsWith('.xml') ? '📋' : f.type.startsWith('image') ? '🖼' : '📄'} {f.name}
                      </span>
                      <span className="text-gray-400 ml-2 flex-shrink-0">{(f.size / 1024).toFixed(0)} KB</span>
                      <button onClick={() => setBatchFiles(prev => prev.filter((_, j) => j !== i))} className="ml-2 text-red-400 hover:text-red-600 flex-shrink-0">✕</button>
                    </div>
                  ))}
                </div>
              )}

              <div className="flex justify-between items-center">
                <span className="text-sm text-gray-500">{batchFiles.length} bestand(en) geselecteerd</span>
                <div className="flex gap-3">
                  <Button variant="secondary" onClick={() => { setBatchModalOpen(false); setBatchFiles([]) }}>Annuleren</Button>
                  <Button
                    onClick={() => batchImportMutation.mutate(batchFiles)}
                    isLoading={batchImportMutation.isPending}
                    disabled={batchFiles.length === 0 || batchImportMutation.isPending || !!batchJobId}
                  >
                    {batchImportMutation.isPending ? 'Uploaden…' : batchJobId ? 'Verwerken…' : `${batchFiles.length} bestanden importeren`}
                  </Button>
                </div>
              </div>

              {(batchImportMutation.isPending || batchJobStatus?.status === 'queued' || batchJobStatus?.status === 'processing') && (
                <div className="mt-3 space-y-2">
                  <div className="flex justify-between text-xs text-gray-600">
                    <span>
                      {batchImportMutation.isPending
                        ? 'Bestanden uploaden…'
                        : `Verwerkt: ${batchJobStatus?.processed ?? 0} / ${batchJobStatus?.total ?? batchFiles.length}`}
                    </span>
                    {batchJobStatus && !batchImportMutation.isPending && (
                      <span className="text-green-600">{batchJobStatus.created} aangemaakt</span>
                    )}
                  </div>
                  <div className="w-full bg-gray-200 rounded-full h-2">
                    <div
                      className="bg-primary-600 h-2 rounded-full transition-all duration-500"
                      style={{
                        width: batchImportMutation.isPending
                          ? '5%'
                          : `${Math.max(5, Math.round(((batchJobStatus?.processed ?? 0) / (batchJobStatus?.total || 1)) * 100))}%`
                      }}
                    />
                  </div>
                  <p className="text-xs text-gray-400 text-center">
                    {batchImportMutation.isPending ? 'Uploaden…' : 'AI analyseert facturen op de server. Je kunt dit venster open laten.'}
                  </p>
                </div>
              )}
            </>
          ) : (
            /* Results */
            <div className="space-y-4">
              <div className="grid grid-cols-3 gap-3 text-center">
                <div className="bg-green-50 rounded-lg p-3">
                  <p className="text-2xl font-bold text-green-700">{batchResults.created}</p>
                  <p className="text-xs text-green-600">Aangemaakt</p>
                </div>
                <div className="bg-yellow-50 rounded-lg p-3">
                  <p className="text-2xl font-bold text-yellow-700">{batchResults.skipped}</p>
                  <p className="text-xs text-yellow-600">Overgeslagen (duplicaat)</p>
                </div>
                <div className="bg-red-50 rounded-lg p-3">
                  <p className="text-2xl font-bold text-red-700">{batchResults.errors}</p>
                  <p className="text-xs text-red-600">Mislukt</p>
                </div>
              </div>

              <div className="max-h-64 overflow-y-auto border rounded-lg divide-y">
                {batchResults.results.map((r: any, i: number) => (
                  <div key={i} className="flex items-start gap-3 px-3 py-2 text-xs">
                    <span className="flex-shrink-0 mt-0.5">
                      {r.status === 'created' ? '✅' : r.status === 'skipped' ? '⚠️' : '❌'}
                    </span>
                    <div className="flex-1 min-w-0">
                      <p className="font-medium text-gray-800 truncate">{r.filename}</p>
                      {r.status === 'created' && <p className="text-gray-500">{r.supplier} — {r.invoice_number}</p>}
                      {r.status === 'skipped' && <p className="text-yellow-600">{r.reason}</p>}
                      {r.status === 'error' && <p className="text-red-500 truncate">{r.error}</p>}
                    </div>
                  </div>
                ))}
              </div>

              <div className="flex justify-end gap-3">
                <Button variant="secondary" onClick={() => { setBatchResults(null); setBatchFiles([]) }}>
                  Opnieuw importeren
                </Button>
                <Button onClick={() => { setBatchModalOpen(false); setBatchFiles([]); setBatchResults(null) }}>
                  Sluiten
                </Button>
              </div>
            </div>
          )}
        </div>
      </Modal>

      {/* Delete confirmation modal */}
      <Modal
        isOpen={deleteConfirmOpen}
        title="Aankoopfactuur verwijderen"
        onClose={() => setDeleteConfirmOpen(false)}
      >
        <div className="space-y-4">
          <p className="text-sm text-gray-700">
            Wil je aankoopfactuur <strong>{selectedInvoice?.invoice_number}</strong> definitief verwijderen?
            Dit kan niet ongedaan worden gemaakt.
          </p>
          <div className="flex justify-end gap-3">
            <Button variant="secondary" onClick={() => setDeleteConfirmOpen(false)}>
              Annuleren
            </Button>
            <Button
              onClick={() => selectedInvoice && deleteInvoiceMutation.mutate(selectedInvoice.id)}
              isLoading={deleteInvoiceMutation.isPending}
              className="bg-red-600 hover:bg-red-700 text-white"
            >
              Definitief verwijderen
            </Button>
          </div>
        </div>
      </Modal>

      {/* OCR Extract Modal */}
      <Modal
        isOpen={ocrModalOpen}
        title="Factuur scannen (OCR)"
        onClose={() => {
          setOcrModalOpen(false)
          setOcrFile(null)
          setExtractedData(null)
        }}
      >
        <div className="space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-2">
              Upload factuur (PDF, JPG, PNG of Peppol XML)
            </label>
            <input
              type="file"
              accept=".pdf,.jpg,.jpeg,.png,.xml"
              onChange={(e) => {
                const file = e.target.files?.[0]
                if (file) {
                  setOcrFile(file)
                  setExtractedData(null)
                }
              }}
              className="block w-full text-sm text-gray-500 file:mr-4 file:py-2 file:px-4 file:rounded-md file:border-0 file:text-sm file:font-semibold file:bg-primary-50 file:text-primary-700 hover:file:bg-primary-100"
            />
            {ocrFile && (
              <p className="mt-2 text-sm text-gray-600">Geselecteerd: {ocrFile.name}</p>
            )}
            <div className="mt-4 flex gap-2">
              {ocrFile?.name.toLowerCase().endsWith('.xml') ? (
                <Button
                  onClick={() => {
                    if (ocrFile) extractInvoiceMutation.mutate({ file: ocrFile, useAi: false })
                  }}
                  isLoading={extractInvoiceMutation.isPending}
                  disabled={!ocrFile}
                >
                  📋 Peppol XML verwerken
                </Button>
              ) : (
                <>
                  <Button
                    onClick={() => {
                      if (ocrFile) extractInvoiceMutation.mutate({ file: ocrFile, useAi: true })
                    }}
                    isLoading={extractInvoiceMutation.isPending}
                    disabled={!ocrFile}
                  >
                    Extraheren met AI
                  </Button>
                  <Button
                    variant="secondary"
                    onClick={() => {
                      if (ocrFile) extractInvoiceMutation.mutate({ file: ocrFile, useAi: false })
                    }}
                    isLoading={extractInvoiceMutation.isPending}
                    disabled={!ocrFile}
                  >
                    Extraheren met OCR
                  </Button>
                </>
              )}
            </div>
          </div>

          {extractedData && (
            <div className="mt-6 p-4 bg-gray-50 rounded-lg">
              <h3 className="text-sm font-medium text-gray-700 mb-3">
                Geëxtraheerde gegevens (betrouwbaarheid: {(extractedData.confidence * 100).toFixed(0)}%)
              </h3>
              <div className="space-y-2 text-sm">
                <div>
                  <span className="font-medium">Leverancier:</span> {extractedData.supplier_name || 'Niet gevonden'}
                </div>
                <div>
                  <span className="font-medium">Factuurnummer:</span> {extractedData.invoice_number || 'Niet gevonden'}
                </div>
                <div>
                  <span className="font-medium">Datum:</span> {extractedData.issue_date || 'Niet gevonden'}
                </div>
                <div>
                  <span className="font-medium">Totaal incl. BTW:</span> {formatCurrency(parseFloat(extractedData.total_incl_vat || '0'))}
                </div>
                <div>
                  <span className="font-medium">BTW:</span> {formatCurrency(parseFloat(extractedData.vat_total || '0'))}
                </div>
                <div>
                  <span className="font-medium">Excl. BTW:</span> {formatCurrency(parseFloat(extractedData.subtotal_excl_vat || extractedData.amount_excl_vat || '0'))}
                </div>
                {extractedData.paid_amount && parseFloat(extractedData.paid_amount) > 0 && (
                  <div>
                    <span className="font-medium">Betaald:</span> {formatCurrency(parseFloat(extractedData.paid_amount))}
                  </div>
                )}
                {extractedData.payment_status && (
                  <div>
                    <span className="font-medium">Betaalstatus:</span> {
                      extractedData.payment_status === 'paid' ? 'Betaald' :
                      extractedData.payment_status === 'auto_settled' ? 'Automatisch verrekend' :
                      'Te betalen'
                    }
                  </div>
                )}
                {extractedData.supplier_country && (
                  <div>
                    <span className="font-medium">Land leverancier:</span> {extractedData.supplier_country}
                  </div>
                )}
              </div>
              <Button
                className="mt-4"
                isLoading={createSupplierMutation.isPending}
                onClick={() => {
                  // Match supplier by VAT number first, then by name
                  const existingSupplier = suppliers?.find(
                    (s) =>
                      (extractedData.supplier_vat_number && s.vat_number === extractedData.supplier_vat_number) ||
                      (extractedData.supplier_name && s.legal_name.toLowerCase() === extractedData.supplier_name.toLowerCase())
                  )

                  if (existingSupplier) {
                    // Supplier known: pre-fill form and open immediately
                    setNewInvoice(buildInvoiceFromOcr(extractedData, existingSupplier.id))
                    setOcrModalOpen(false)
                    setExtractedData(null)
                    setOcrFile(null)
                    setInvoiceModalOpen(true)
                  } else if (extractedData.supplier_name) {
                    // Supplier unknown: auto-create it, then open invoice modal via onSuccess
                    setPendingOcrData(extractedData)
                    createSupplierMutation.mutate({
                      legal_name: extractedData.supplier_name,
                      vat_number: extractedData.supplier_vat_number,
                      address_street: typeof extractedData.supplier_address === 'string'
                        ? extractedData.supplier_address
                        : extractedData.supplier_address?.street,
                      address_city: extractedData.supplier_address?.city,
                      address_postal_code: extractedData.supplier_address?.postal_code,
                      address_country_code: extractedData.supplier_country || 'BE',
                    })
                    setOcrModalOpen(false)
                    setExtractedData(null)
                    setOcrFile(null)
                  } else {
                    // No supplier name: open form without supplier pre-selected
                    setNewInvoice(buildInvoiceFromOcr(extractedData, ''))
                    setOcrModalOpen(false)
                    setExtractedData(null)
                    setOcrFile(null)
                    setInvoiceModalOpen(true)
                  }
                }}
              >
                Gebruik deze gegevens voor nieuwe factuur
              </Button>
            </div>
          )}
        </div>
      </Modal>
    </div>
  )
}
