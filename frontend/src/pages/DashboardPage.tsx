import { useQuery } from '@tanstack/react-query'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Skeleton } from '@/components/ui/Skeleton'
import { Button } from '@/components/ui/Button'
import { Link } from 'react-router-dom'
import { listInvoices } from '@/services/invoicesService'
import { getRevenueReport } from '@/services/reportsService'
import { formatCurrency } from '@/utils/format'
import { InvoiceStatusBadge } from '@/components/ui/StatusBadge'
import { formatDateNL } from '@/utils/format'

export function DashboardPage() {
  const { user } = useAuth()
  const { selectedIssuerId } = useIssuer()
  const issuerId = selectedIssuerId || user?.issuer_id || ''

  // Fetch recent invoices - MUST be before early returns
  const { data: invoicesData, isLoading: invoicesLoading } = useQuery({
    queryKey: ['invoices', 'recent', issuerId],
    queryFn: () => listInvoices(issuerId, { limit: 10, sort: '-created_at' }),
    enabled: !!issuerId,
  })

  // Fetch revenue data - MUST be before early returns
  const { data: revenueData, isLoading: revenueLoading } = useQuery({
    queryKey: ['revenue', 'summary', issuerId],
    queryFn: () => getRevenueReport(issuerId, {
      date_from: new Date(new Date().getFullYear(), new Date().getMonth(), 1).toISOString().split('T')[0],
    }),
    enabled: !!issuerId,
  })

  // Show warning if admin hasn't selected an issuer
  if (user?.role === 'admin' && !issuerId) {
    return (
      <div className="space-y-6">
        <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-6">
          <h2 className="text-lg font-semibold text-yellow-800 mb-2">
            Selecteer een issuer
          </h2>
          <p className="text-yellow-700">
            Selecteer een issuer in de topbar om de data te bekijken.
          </p>
        </div>
      </div>
    )
  }

  const totalRevenue = revenueData?.results.reduce((sum, item) => sum + item.total_incl_vat, 0) || 0
  const invoiceCount = invoicesData?.items.length || 0
  const paidCount = invoicesData?.items.filter((inv) => inv.status === 'PAID').length || 0
  const sentCount = invoicesData?.items.filter((inv) => inv.status === 'SENT').length || 0

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-gray-900">Dashboard</h1>
        <div className="flex gap-2">
          <Link to="/facturen/nieuw">
            <Button>Nieuwe factuur</Button>
          </Link>
        </div>
      </div>

      {/* Stats Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-gray-600">Omzet deze maand</CardTitle>
          </CardHeader>
          <CardContent>
            {revenueLoading ? (
              <Skeleton className="h-8 w-24" />
            ) : (
              <div className="text-2xl font-bold">{formatCurrency(totalRevenue)}</div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-gray-600">Totaal facturen</CardTitle>
          </CardHeader>
          <CardContent>
            {invoicesLoading ? (
              <Skeleton className="h-8 w-24" />
            ) : (
              <div className="text-2xl font-bold">{invoiceCount}</div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-gray-600">Verzonden</CardTitle>
          </CardHeader>
          <CardContent>
            {invoicesLoading ? (
              <Skeleton className="h-8 w-24" />
            ) : (
              <div className="text-2xl font-bold">{sentCount}</div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-sm font-medium text-gray-600">Betaald</CardTitle>
          </CardHeader>
          <CardContent>
            {invoicesLoading ? (
              <Skeleton className="h-8 w-24" />
            ) : (
              <div className="text-2xl font-bold">{paidCount}</div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Recent Invoices */}
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <CardTitle>Recente facturen</CardTitle>
            <Link to="/facturen">
              <Button variant="ghost" size="sm">Alle facturen</Button>
            </Link>
          </div>
        </CardHeader>
        <CardContent>
          {invoicesLoading ? (
            <div className="space-y-2">
              {[1, 2, 3].map((i) => (
                <Skeleton key={i} className="h-16 w-full" />
              ))}
            </div>
          ) : invoicesData?.items.length === 0 ? (
            <div className="text-center py-8 text-gray-500">
              <p>Nog geen facturen</p>
              <Link to="/facturen/nieuw">
                <Button variant="outline" className="mt-4">Maak je eerste factuur</Button>
              </Link>
            </div>
          ) : (
            <div className="space-y-2">
              {invoicesData?.items.map((invoice) => (
                <Link
                  key={invoice.id}
                  to={`/facturen/${invoice.id}`}
                  className="block p-4 border border-gray-200 rounded-lg hover:bg-gray-50 transition-colors"
                >
                  <div className="flex items-center justify-between">
                    <div>
                      <div className="font-medium">
                        {invoice.invoice_number || `#${invoice.id.slice(0, 8)}`}
                      </div>
                      <div className="text-sm text-gray-500">
                        {invoice.customer?.legal_name || invoice.customer?.person_name || 'Onbekende klant'}
                      </div>
                    </div>
                    <div className="text-right">
                      <div className="font-medium">{formatCurrency(invoice.total_incl_vat)}</div>
                      <div className="text-sm text-gray-500">{formatDateNL(invoice.created_at)}</div>
                      <div className="mt-1">
                        <InvoiceStatusBadge status={invoice.status} />
                      </div>
                    </div>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

