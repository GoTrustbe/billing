// Enums
export enum InvoiceStatus {
  DRAFT = 'DRAFT',
  ISSUED = 'ISSUED',
  SENT = 'SENT',
  PAID = 'PAID',
  CANCELLED = 'CANCELLED',
}

export enum InvoiceType {
  INVOICE = 'INVOICE',
  CREDIT_NOTE = 'CREDIT_NOTE',
}

export enum CustomerType {
  B2B = 'B2B',
  B2C = 'B2C',
}

export enum PeppolStatus {
  NOT_SENT = 'NOT_SENT',
  SENT = 'SENT',
  DELIVERED = 'DELIVERED',
  FAILED = 'FAILED',
}

export enum TransmissionStatus {
  QUEUED = 'QUEUED',
  SENT = 'SENT',
  DELIVERED = 'DELIVERED',
  FAILED = 'FAILED',
  RECEIVED = 'RECEIVED',
  PROCESSED = 'PROCESSED',
}

export enum TransmissionDirection {
  OUTBOUND = 'OUTBOUND',
  INBOUND = 'INBOUND',
}

export enum DocumentKind {
  INVOICE_PDF = 'INVOICE_PDF',
  PEPPOL_XML = 'PEPPOL_XML',
  ATTACHMENT = 'ATTACHMENT',
  INBOUND_XML = 'INBOUND_XML',
}

export enum InvoiceSourceType {
  PLATFORM_API = 'PLATFORM_API',
  MANUAL_ADMIN = 'MANUAL_ADMIN',
  PEPPOL_INBOUND = 'PEPPOL_INBOUND',
}

export enum VatDirection {
  SALE = 'SALE',
  PURCHASE = 'PURCHASE',
  BOTH = 'BOTH',
}

export enum PurchaseInvoiceStatus {
  DRAFT = 'DRAFT',
  BOOKED = 'BOOKED',
  LOCKED = 'LOCKED',
}

export enum DiversTransactionType {
  EXPENSE = 'EXPENSE',
  INCOME = 'INCOME',
  CORRECTION = 'CORRECTION',
  TRANSFER = 'TRANSFER',
  OTHER = 'OTHER',
}

export enum DiversTransactionStatus {
  DRAFT = 'DRAFT',
  BOOKED = 'BOOKED',
  LOCKED = 'LOCKED',
}

// API Response Types
export interface SessionResponse {
  token: string
  role: 'admin' | 'client'
  issuer_id?: string
  scopes?: string[]
  expires_at: string
}

export interface User {
  role: 'admin' | 'client'
  issuer_id?: string
  scopes?: string[]
}

export type BookkeepingMode = 'SIMPLE' | 'DOUBLE_ENTRY'

export interface Issuer {
  id: string
  legal_name: string
  trade_name?: string
  address_street: string
  address_city: string
  address_postal_code: string
  address_country_code: string
  vat_number?: string
  bank_iban?: string
  bank_bic?: string
  bank_name?: string
  invoice_prefix: string
  invoice_sequence_scope: 'YEARLY' | 'GLOBAL'
  peppol_participant_id?: string
  peppol_endpoint_id?: string
  maventa_company_uuid?: string
  maventa_configured?: boolean
  bookkeeping_mode: BookkeepingMode
  created_at: string
  updated_at: string
}

// ── Double-entry bookkeeping ──────────────────────────────────────────────

export type JournalType = 'SALES' | 'PURCHASE' | 'FINANCIAL' | 'MISC' | 'OPENING'

export interface AccountingPeriod {
  id: string
  issuer_id: string
  name: string
  start_date: string
  end_date: string
  fiscal_year: number
  closed_at: string | null
  closed_by: string | null
  created_at: string
}

export interface LedgerAccount {
  id: string
  issuer_id: string
  account_code: string
  account_name: string
  account_class: number
  parent_code?: string | null
  balance_side: 'D' | 'C'
  is_active: boolean
  vat_rate_default?: string | null
  description?: string | null
}

export interface Journal {
  id: string
  issuer_id: string
  code: string
  name: string
  type: JournalType
  is_active: boolean
}

export interface JournalEntry {
  id: string
  issuer_id: string
  journal_id: string
  journal_code: string
  period_id: string
  entry_date: string
  entry_number: number
  description?: string | null
  source_type?: string | null
  source_id?: string | null
  total_debit: string
  total_credit: string
  posted_at?: string | null
}

export interface JournalLine {
  id: string
  line_no: number
  account_id: string
  account_code: string
  account_name: string
  debit: string
  credit: string
  description?: string | null
  currency: string
  exchange_rate: string
}

export interface JournalEntryDetail extends JournalEntry {
  lines: JournalLine[]
}

export interface GeneralLedgerLine {
  entry_id: string
  entry_number: number
  journal_code: string
  entry_date: string
  description?: string | null
  line_description?: string | null
  debit: string
  credit: string
  balance: string
}

export interface GeneralLedger {
  issuer_id: string
  period_id: string
  account_code: string
  account_name: string
  account_class: number
  balance_side: 'D' | 'C'
  opening_balance: string
  total_debit: string
  total_credit: string
  closing_balance: string
  lines: GeneralLedgerLine[]
}

export interface TrialBalanceRow {
  account_code: string
  account_name: string
  account_class: number
  balance_side: 'D' | 'C'
  total_debit: string
  total_credit: string
  balance: string
}

export interface TrialBalance {
  issuer_id: string
  period_id: string
  period_name: string
  rows: TrialBalanceRow[]
  total_debit: string
  total_credit: string
}

export interface Customer {
  id: string
  issuer_id: string
  external_id?: string
  type: CustomerType
  legal_name?: string
  person_name?: string
  email?: string
  phone?: string
  address_street?: string
  address_city?: string
  address_postal_code?: string
  address_country_code?: string
  vat_number?: string
  vat_verified_status?: string
  peppol_participant_id?: string
  created_at: string
  updated_at: string
}

export interface InvoiceLine {
  id: string
  invoice_id: string
  line_no: number
  description: string
  quantity: string
  unit_price_excl_vat: string
  vat_rate: string
  vat_amount: string
  line_total_excl_vat: string
  line_total_incl_vat: string
  product_code: string
  metadata_json?: Record<string, unknown>
}

export interface Invoice {
  id: string
  issuer_id: string
  customer_id: string
  type: InvoiceType
  status: InvoiceStatus
  invoice_number?: string
  platform_invoice_number?: string
  issue_date?: string
  due_date?: string
  payment_terms_days?: number  // 0=immediate, 15, 30, 60
  currency: string
  platform_code: string
  channel: string
  cost_center?: string
  campaign_code?: string
  source_type: InvoiceSourceType
  source_ref?: string
  payment_provider?: string
  stripe_payment_intent_id?: string
  stripe_charge_id?: string
  stripe_invoice_id?: string
  subtotal_excl_vat: string
  vat_total: string
  total_incl_vat: string
  notes?: string
  pdf_storage_path?: string
  peppol_status: PeppolStatus
  peppol_message_id?: string
  created_at: string
  updated_at: string
  issued_at?: string
  sent_at?: string
  paid_at?: string
  credit_note_for?: string
  customer?: Customer
  lines?: InvoiceLine[]
  issuer?: Issuer
}

export interface APIClient {
  id: string
  issuer_id: string
  name: string
  platform_code: string
  is_enabled: boolean
  allowed_scopes?: string[]
  created_at: string
}

export interface Product {
  id: string
  issuer_id: string
  product_code: string
  description: string
  unit_price_excl_vat: string
  vat_rate: string
  currency: string
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface Document {
  id: string
  issuer_id: string
  invoice_id?: string
  kind: DocumentKind
  filename: string
  content_type: string
  storage_path: string
  checksum?: string
  created_at: string
}

export interface PeppolTransmission {
  id: string
  issuer_id: string
  invoice_id?: string
  direction: TransmissionDirection
  status: TransmissionStatus
  maventa_message_id?: string
  endpoint?: string
  request_payload_ref?: string
  response_payload_ref?: string
  error_code?: string
  error_message?: string
  created_at: string
  updated_at: string
}

export interface RevenueReportItem {
  platform_code: string
  count: number
  total_excl_vat: number
  vat_total: number
  total_incl_vat: number
}

export interface RevenueReport {
  issuer_id: string
  date_from?: string
  date_to?: string
  platform_code?: string
  source_type?: InvoiceSourceType
  results: RevenueReportItem[]
}

export interface MonthlyRevenueItem {
  month: number
  count: number
  total_excl_vat: number
  vat_total: number
  total_incl_vat: number
}

export interface MonthlyRevenueReport {
  issuer_id: string
  year: number
  platform_code?: string
  results: MonthlyRevenueItem[]
}

// Form Types
export interface InvoiceCreate {
  customer_id: string
  platform_code: string
  channel: string
  issue_date?: string
  due_date?: string
  cost_center?: string
  campaign_code?: string
  notes?: string
  lines: InvoiceLineCreate[]
}

export interface InvoiceLineCreate {
  description: string
  product_code: string
  quantity: number
  unit_price_excl_vat: number
  vat_rate: number
  metadata_json?: Record<string, unknown>
}

export interface CustomerCreate {
  external_id?: string
  type: CustomerType
  legal_name?: string
  person_name?: string
  email?: string
  phone?: string
  address_street?: string
  address_city?: string
  address_postal_code?: string
  address_country_code?: string
  vat_number?: string
  peppol_participant_id?: string
}

// Filter Types
export interface InvoiceFilters {
  status?: InvoiceStatus
  type?: InvoiceType
  date_from?: string
  date_to?: string
  platform_code?: string
  customer_id?: string
  source_type?: InvoiceSourceType
  search?: string
  page?: number
  limit?: number
  sort?: string
}

export interface CustomerFilters {
  type?: CustomerType
  country_code?: string
  search?: string
  page?: number
  limit?: number
}

export interface Supplier {
  id: string
  issuer_id: string
  legal_name: string
  email?: string
  phone?: string
  address_street?: string
  address_city?: string
  address_postal_code?: string
  address_country_code?: string
  vat_number?: string
  created_at: string
  updated_at: string
}

export enum DocumentType {
  INVOICE = 'invoice',
  CREDIT_NOTE = 'credit_note',
}

export enum PaymentMethod {
  BANK_TRANSFER = 'bank_transfer',
  DIRECT_DEBIT = 'direct_debit',
  CLEARING = 'clearing',
  CARD = 'card',
  UNKNOWN = 'unknown',
}

export enum PaymentStatus {
  UNPAID = 'unpaid',
  PAID = 'paid',
  AUTO_SETTLED = 'auto_settled',
}

export enum VatRegime {
  STANDARD = 'standard',
  REVERSE_CHARGE = 'reverse_charge',
  EXEMPT = 'exempt',
  NON_EU_REVERSE_CHARGE = 'non_eu_reverse_charge',
}

export interface PurchaseInvoiceVatLine {
  id: string
  purchase_invoice_id: string
  vat_rate: string
  taxable_amount: string
  vat_amount: string
  created_at: string
}

export interface PurchaseInvoice {
  id: string
  issuer_id: string
  supplier_id: string
  invoice_number: string
  document_type?: DocumentType
  issue_date: string
  due_date?: string
  booking_date?: string
  invoice_period_start?: string
  invoice_period_end?: string
  currency: string
  exchange_rate?: string  // ECB rate to multiply original-currency amounts to get EUR
  exchange_rate_source?: string
  subtotal_excl_vat: string
  amount_excl_vat?: string
  vat_total: string
  total_incl_vat: string
  paid_amount?: string
  amount_payable?: string
  payment_method?: PaymentMethod
  payment_status?: PaymentStatus
  payment_iban?: string
  payment_bic?: string
  payment_structured_reference?: string
  suggested_ledger_account?: string
  confirmed_ledger_account?: string
  vat_deductibility_pct?: string
  vat_regime?: VatRegime
  is_non_eu_supplier?: boolean
  requires_reverse_charge?: boolean
  needs_review?: boolean
  vat_code_id?: string
  source_type: string
  source_ref?: string
  status: PurchaseInvoiceStatus
  created_at: string
  updated_at: string
  supplier?: Supplier
  vat_lines?: PurchaseInvoiceVatLine[]
}

export interface VatCode {
  id: string
  issuer_id?: string
  code: string
  description: string
  direction: VatDirection
  rate?: string
  vat_return_box_output?: string
  vat_return_box_input?: string
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface DiversTransaction {
  id: string
  issuer_id: string
  transaction_type: DiversTransactionType
  status: DiversTransactionStatus
  transaction_date: string
  description: string
  reference_number?: string
  amount_excl_vat: string
  vat_amount: string
  amount_incl_vat: string
  currency: string
  vat_code_id?: string
  category?: string
  account_code?: string
  notes?: string
  source_type?: string
  source_ref?: string
  created_at: string
  updated_at: string
}

export interface VatBucket {
  kind: 'SALE' | 'PURCHASE'
  vat_rate?: string
  vat_code?: string
  description?: string
  base_amount: string
  vat_amount: string
}

export interface VatReport {
  issuer_id: string
  date_from: string
  date_to: string
  buckets: VatBucket[]
}

export interface ResultatenbalansItem {
  category: string
  description: string
  amount: string
}

export interface Resultatenbalans {
  issuer_id: string
  date_from: string
  date_to: string
  omzet: string
  diversen_inkomsten: string
  inkoop: string
  diversen_kosten: string
  totale_opbrengsten: string
  totale_kosten: string
  winst_verlies: string
  items: ResultatenbalansItem[]
}

