import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Skeleton } from '@/components/ui/Skeleton'
import { formatCurrency } from '@/utils/format'
import { getRevenueReport, getMonthlyRevenue, getVatReport, getResultatenbalans, exportVatListingPdf, exportDagboekPdf, exportResultatenbalansPdf, getBtwAangifte, exportIntervatXml } from '@/services/reportsService'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { useToast } from '@/components/ui/Toast'

export function ReportsPage() {
  const { user } = useAuth()
  const { selectedIssuerId } = useIssuer()
  const { showToast } = useToast()
  const issuerId = selectedIssuerId || user?.issuer_id || ''
  
  const [reportType, setReportType] = useState<'revenue' | 'monthly' | 'vat' | 'resultatenbalans' | 'exports' | 'btw-aangifte'>('revenue')
  const [btwQuarter, setBtwQuarter] = useState(Math.ceil((new Date().getMonth() + 1) / 3))
  const [btwYear, setBtwYear] = useState(new Date().getFullYear())
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [platformCode, setPlatformCode] = useState('')
  const [year, setYear] = useState(new Date().getFullYear())
  const [exportYear, setExportYear] = useState(new Date().getFullYear())

  // Revenue report query
  const { data: revenueData, isLoading: revenueLoading } = useQuery({
    queryKey: ['revenue-report', issuerId, dateFrom, dateTo, platformCode],
    queryFn: () => getRevenueReport(issuerId, {
      date_from: dateFrom || undefined,
      date_to: dateTo || undefined,
      platform_code: platformCode || undefined,
    }),
    enabled: !!issuerId && reportType === 'revenue',
  })

  // Monthly report query
  const { data: monthlyData, isLoading: monthlyLoading } = useQuery({
    queryKey: ['monthly-revenue', issuerId, year, platformCode],
    queryFn: () => getMonthlyRevenue(issuerId, {
      year,
      platform_code: platformCode || undefined,
    }),
    enabled: !!issuerId && reportType === 'monthly',
  })

  // VAT report query
  const { data: vatData, isLoading: vatLoading } = useQuery({
    queryKey: ['vat-report', issuerId, dateFrom, dateTo],
    queryFn: () =>
      getVatReport(issuerId, {
        date_from: dateFrom,
        date_to: dateTo,
      }),
    enabled: !!issuerId && reportType === 'vat' && !!dateFrom && !!dateTo,
  })

  // Resultatenbalans query
  const { data: resultatenbalansData, isLoading: resultatenbalansLoading } = useQuery({
    queryKey: ['resultatenbalans', issuerId, dateFrom, dateTo],
    queryFn: () =>
      getResultatenbalans(issuerId, {
        date_from: dateFrom,
        date_to: dateTo,
      }),
    enabled: !!issuerId && reportType === 'resultatenbalans' && !!dateFrom && !!dateTo,
  })

  const { data: btwData, isLoading: btwLoading } = useQuery({
    queryKey: ['btw-aangifte', issuerId, btwQuarter, btwYear],
    queryFn: () => getBtwAangifte(issuerId, btwQuarter, btwYear),
    enabled: !!issuerId && reportType === 'btw-aangifte',
  })

  const isLoading =
    reportType === 'revenue'
      ? revenueLoading
      : reportType === 'monthly'
        ? monthlyLoading
        : reportType === 'vat'
          ? vatLoading
          : reportType === 'btw-aangifte'
            ? btwLoading
            : resultatenbalansLoading

  const monthNames = [
    'Januari', 'Februari', 'Maart', 'April', 'Mei', 'Juni',
    'Juli', 'Augustus', 'September', 'Oktober', 'November', 'December'
  ]

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-gray-900">Rapporten</h1>

      {/* Report Type Selector */}
      <Card>
        <CardHeader>
          <CardTitle>Rapport Type</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex gap-4">
            <Button
              variant={reportType === 'revenue' ? 'primary' : 'secondary'}
              onClick={() => setReportType('revenue')}
            >
              Omzet per Platform
            </Button>
            <Button
              variant={reportType === 'monthly' ? 'primary' : 'secondary'}
              onClick={() => setReportType('monthly')}
            >
              Maandelijks Overzicht
            </Button>
            <Button
              variant={reportType === 'vat' ? 'primary' : 'secondary'}
              onClick={() => setReportType('vat')}
            >
              BTW Overzicht
            </Button>
            <Button
              variant={reportType === 'resultatenbalans' ? 'primary' : 'secondary'}
              onClick={() => setReportType('resultatenbalans')}
            >
              Resultatenbalans
            </Button>
            <Button
              variant={reportType === 'btw-aangifte' ? 'primary' : 'secondary'}
              onClick={() => setReportType('btw-aangifte')}
            >
              🇧🇪 BTW Aangifte
            </Button>
            <Button
              variant={reportType === 'exports' ? 'primary' : 'secondary'}
              onClick={() => setReportType('exports')}
            >
              Exports
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Filters */}
      <Card>
        <CardHeader>
          <CardTitle>Filters</CardTitle>
        </CardHeader>
        <CardContent>
          {reportType === 'revenue' || reportType === 'vat' || reportType === 'resultatenbalans' ? (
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
              {reportType === 'revenue' && (
                <Input
                  label="Platform code"
                  placeholder="Bijv. SAMENVEILIG"
                  value={platformCode}
                  onChange={(e) => setPlatformCode(e.target.value)}
                />
              )}
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <Input
                label="Jaar"
                type="number"
                value={year}
                onChange={(e) => setYear(parseInt(e.target.value) || new Date().getFullYear())}
                min={2020}
                max={new Date().getFullYear() + 1}
              />
              <Input
                label="Platform code"
                placeholder="Bijv. SAMENVEILIG"
                value={platformCode}
                onChange={(e) => setPlatformCode(e.target.value)}
              />
            </div>
          )}
        </CardContent>
      </Card>

      {/* Revenue Report */}
      {reportType === 'revenue' && (
        <Card>
          <CardHeader>
            <CardTitle>Omzet per Platform</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <div className="space-y-2">
                {[1, 2, 3].map((i) => (
                  <Skeleton key={i} className="h-16 w-full" />
                ))}
              </div>
            ) : revenueData?.results.length === 0 ? (
              <div className="p-12 text-center text-gray-500">
                <p>Geen data gevonden voor de geselecteerde filters</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="border-b border-gray-200">
                      <th className="text-left py-3 px-4 font-semibold text-gray-700">Platform</th>
                      <th className="text-right py-3 px-4 font-semibold text-gray-700">Aantal</th>
                      <th className="text-right py-3 px-4 font-semibold text-gray-700">Excl. BTW</th>
                      <th className="text-right py-3 px-4 font-semibold text-gray-700">BTW</th>
                      <th className="text-right py-3 px-4 font-semibold text-gray-700">Incl. BTW</th>
                    </tr>
                  </thead>
                  <tbody>
                    {revenueData?.results.map((item) => (
                      <tr key={item.platform_code} className="border-b border-gray-100 hover:bg-gray-50">
                        <td className="py-3 px-4 font-medium">{item.platform_code}</td>
                        <td className="py-3 px-4 text-right">{item.count}</td>
                        <td className="py-3 px-4 text-right">{formatCurrency(item.total_excl_vat)}</td>
                        <td className="py-3 px-4 text-right">{formatCurrency(item.vat_total)}</td>
                        <td className="py-3 px-4 text-right font-semibold">{formatCurrency(item.total_incl_vat)}</td>
                      </tr>
                    ))}
                    {revenueData && revenueData.results.length > 0 && (
                      <tr className="border-t-2 border-gray-300 bg-gray-50">
                        <td className="py-3 px-4 font-bold">Totaal</td>
                        <td className="py-3 px-4 text-right font-bold">
                          {revenueData.results.reduce((sum, item) => sum + item.count, 0)}
                        </td>
                        <td className="py-3 px-4 text-right font-bold">
                          {formatCurrency(revenueData.results.reduce((sum, item) => sum + item.total_excl_vat, 0))}
                        </td>
                        <td className="py-3 px-4 text-right font-bold">
                          {formatCurrency(revenueData.results.reduce((sum, item) => sum + item.vat_total, 0))}
                        </td>
                        <td className="py-3 px-4 text-right font-bold">
                          {formatCurrency(revenueData.results.reduce((sum, item) => sum + item.total_incl_vat, 0))}
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Monthly Report */}
      {reportType === 'monthly' && (
        <Card>
          <CardHeader>
            <CardTitle>Maandelijks Overzicht {year}</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoading ? (
              <div className="space-y-2">
                {[1, 2, 3, 4, 5, 6].map((i) => (
                  <Skeleton key={i} className="h-16 w-full" />
                ))}
              </div>
            ) : monthlyData?.results.length === 0 ? (
              <div className="p-12 text-center text-gray-500">
                <p>Geen data gevonden voor {year}</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="border-b border-gray-200">
                      <th className="text-left py-3 px-4 font-semibold text-gray-700">Maand</th>
                      <th className="text-right py-3 px-4 font-semibold text-gray-700">Aantal</th>
                      <th className="text-right py-3 px-4 font-semibold text-gray-700">Excl. BTW</th>
                      <th className="text-right py-3 px-4 font-semibold text-gray-700">BTW</th>
                      <th className="text-right py-3 px-4 font-semibold text-gray-700">Incl. BTW</th>
                    </tr>
                  </thead>
                  <tbody>
                    {monthlyData?.results
                      .sort((a, b) => a.month - b.month)
                      .map((item) => (
                        <tr key={item.month} className="border-b border-gray-100 hover:bg-gray-50">
                          <td className="py-3 px-4 font-medium">{monthNames[item.month - 1]}</td>
                          <td className="py-3 px-4 text-right">{item.count}</td>
                          <td className="py-3 px-4 text-right">{formatCurrency(item.total_excl_vat)}</td>
                          <td className="py-3 px-4 text-right">{formatCurrency(item.vat_total)}</td>
                          <td className="py-3 px-4 text-right font-semibold">{formatCurrency(item.total_incl_vat)}</td>
                        </tr>
                      ))}
                    {monthlyData && monthlyData.results.length > 0 && (
                      <tr className="border-t-2 border-gray-300 bg-gray-50">
                        <td className="py-3 px-4 font-bold">Totaal</td>
                        <td className="py-3 px-4 text-right font-bold">
                          {monthlyData.results.reduce((sum, item) => sum + item.count, 0)}
                        </td>
                        <td className="py-3 px-4 text-right font-bold">
                          {formatCurrency(monthlyData.results.reduce((sum, item) => sum + item.total_excl_vat, 0))}
                        </td>
                        <td className="py-3 px-4 text-right font-bold">
                          {formatCurrency(monthlyData.results.reduce((sum, item) => sum + item.vat_total, 0))}
                        </td>
                        <td className="py-3 px-4 text-right font-bold">
                          {formatCurrency(monthlyData.results.reduce((sum, item) => sum + item.total_incl_vat, 0))}
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* VAT Report */}
      {reportType === 'vat' && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle>BTW Overzicht</CardTitle>
              {dateFrom && dateTo && (
                <Button
                  onClick={async () => {
                    try {
                      const blob = await exportVatListingPdf(issuerId, dateFrom, dateTo)
                      const url = window.URL.createObjectURL(blob)
                      const a = document.createElement('a')
                      a.href = url
                      a.download = `BTW_aangifte_${dateFrom}_${dateTo}.pdf`
                      document.body.appendChild(a)
                      a.click()
                      window.URL.revokeObjectURL(url)
                      document.body.removeChild(a)
                      showToast('success', 'BTW listing gedownload')
                    } catch (error: any) {
                      showToast('error', error.response?.data?.detail || 'Fout bij exporteren')
                    }
                  }}
                >
                  Download PDF voor indiening
                </Button>
              )}
            </div>
          </CardHeader>
          <CardContent>
            {!dateFrom || !dateTo ? (
              <div className="p-12 text-center text-gray-500">
                <p>Selecteer een datum bereik om het BTW overzicht te bekijken</p>
              </div>
            ) : isLoading ? (
              <div className="space-y-2">
                {[1, 2, 3].map((i) => (
                  <Skeleton key={i} className="h-16 w-full" />
                ))}
              </div>
            ) : vatData?.buckets.length === 0 ? (
              <div className="p-12 text-center text-gray-500">
                <p>Geen BTW data gevonden voor de geselecteerde periode</p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead>
                    <tr className="border-b border-gray-200">
                      <th className="text-left py-3 px-4 font-semibold text-gray-700">Type</th>
                      <th className="text-left py-3 px-4 font-semibold text-gray-700">BTW Tarief</th>
                      <th className="text-left py-3 px-4 font-semibold text-gray-700">BTW Code</th>
                      <th className="text-right py-3 px-4 font-semibold text-gray-700">Basis Bedrag</th>
                      <th className="text-right py-3 px-4 font-semibold text-gray-700">BTW Bedrag</th>
                    </tr>
                  </thead>
                  <tbody>
                    {vatData?.buckets.map((bucket, idx) => (
                      <tr key={idx} className="border-b border-gray-100 hover:bg-gray-50">
                        <td className="py-3 px-4">
                          <span className={`px-2 py-1 text-xs rounded-full ${
                            bucket.kind === 'SALE' ? 'bg-green-100 text-green-800' : 'bg-blue-100 text-blue-800'
                          }`}>
                            {bucket.kind === 'SALE' ? 'Verkoop' : 'Aankoop'}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-sm text-gray-700">
                          {bucket.vat_rate ? `${(parseFloat(bucket.vat_rate) * 100).toFixed(0)}%` : '-'}
                        </td>
                        <td className="py-3 px-4 text-sm text-gray-700">{bucket.vat_code || '-'}</td>
                        <td className="py-3 px-4 text-right text-sm text-gray-700">
                          {formatCurrency(parseFloat(bucket.base_amount))}
                        </td>
                        <td className="py-3 px-4 text-right text-sm font-semibold text-gray-900">
                          {formatCurrency(parseFloat(bucket.vat_amount))}
                        </td>
                      </tr>
                    ))}
                    {vatData && vatData.buckets.length > 0 && (
                      <tr className="border-t-2 border-gray-300 bg-gray-50">
                        <td colSpan={3} className="py-3 px-4 font-bold">Totaal</td>
                        <td className="py-3 px-4 text-right font-bold">
                          {formatCurrency(
                            vatData.buckets.reduce((sum, b) => sum + parseFloat(b.base_amount), 0)
                          )}
                        </td>
                        <td className="py-3 px-4 text-right font-bold">
                          {formatCurrency(
                            vatData.buckets.reduce((sum, b) => sum + parseFloat(b.vat_amount), 0)
                          )}
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Resultatenbalans Report */}
      {reportType === 'resultatenbalans' && (
        <Card>
          <CardHeader>
            <CardTitle>Resultatenbalans</CardTitle>
          </CardHeader>
          <CardContent>
            {!dateFrom || !dateTo ? (
              <div className="p-12 text-center text-gray-500">
                <p>Selecteer een datum bereik om de resultatenbalans te bekijken</p>
              </div>
            ) : isLoading ? (
              <div className="space-y-2">
                {[1, 2, 3].map((i) => (
                  <Skeleton key={i} className="h-16 w-full" />
                ))}
              </div>
            ) : !resultatenbalansData ? (
              <div className="p-12 text-center text-gray-500">
                <p>Geen data gevonden voor de geselecteerde periode</p>
              </div>
            ) : (
              <div className="space-y-6">
                {/* Summary Cards */}
                <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
                  <Card>
                    <CardContent className="pt-6">
                      <div className="text-sm text-gray-500 mb-1">Omzet</div>
                      <div className="text-2xl font-bold text-green-600">
                        {formatCurrency(parseFloat(resultatenbalansData.omzet))}
                      </div>
                    </CardContent>
                  </Card>
                  <Card>
                    <CardContent className="pt-6">
                      <div className="text-sm text-gray-500 mb-1">Inkoop</div>
                      <div className="text-2xl font-bold text-red-600">
                        {formatCurrency(parseFloat(resultatenbalansData.inkoop))}
                      </div>
                    </CardContent>
                  </Card>
                  <Card>
                    <CardContent className="pt-6">
                      <div className="text-sm text-gray-500 mb-1">Diversen</div>
                      <div className="text-sm">
                        <div className="text-green-600">
                          +{formatCurrency(parseFloat(resultatenbalansData.diversen_inkomsten))}
                        </div>
                        <div className="text-red-600">
                          -{formatCurrency(parseFloat(resultatenbalansData.diversen_kosten))}
                        </div>
                      </div>
                    </CardContent>
                  </Card>
                  <Card>
                    <CardContent className="pt-6">
                      <div className="text-sm text-gray-500 mb-1">Winst/Verlies</div>
                      <div className={`text-2xl font-bold ${
                        parseFloat(resultatenbalansData.winst_verlies) >= 0 ? 'text-green-600' : 'text-red-600'
                      }`}>
                        {formatCurrency(parseFloat(resultatenbalansData.winst_verlies))}
                      </div>
                    </CardContent>
                  </Card>
                </div>

                {/* Detailed Breakdown */}
                <div className="overflow-x-auto">
                  <table className="w-full">
                    <thead>
                      <tr className="border-b border-gray-200">
                        <th className="text-left py-3 px-4 font-semibold text-gray-700">Categorie</th>
                        <th className="text-left py-3 px-4 font-semibold text-gray-700">Omschrijving</th>
                        <th className="text-right py-3 px-4 font-semibold text-gray-700">Bedrag</th>
                      </tr>
                    </thead>
                    <tbody>
                      {resultatenbalansData.items.map((item, idx) => (
                        <tr key={idx} className="border-b border-gray-100 hover:bg-gray-50">
                          <td className="py-3 px-4">
                            <span className="px-2 py-1 text-xs rounded-full bg-gray-100">
                              {item.category}
                            </span>
                          </td>
                          <td className="py-3 px-4 text-sm text-gray-700">{item.description}</td>
                          <td className="py-3 px-4 text-right text-sm font-semibold text-gray-900">
                            {formatCurrency(parseFloat(item.amount))}
                          </td>
                        </tr>
                      ))}
                      <tr className="border-t-2 border-gray-300 bg-gray-50">
                        <td colSpan={2} className="py-3 px-4 font-bold">Totaal Winst/Verlies</td>
                        <td className={`py-3 px-4 text-right font-bold ${
                          parseFloat(resultatenbalansData.winst_verlies) >= 0 ? 'text-green-600' : 'text-red-600'
                        }`}>
                          {formatCurrency(parseFloat(resultatenbalansData.winst_verlies))}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* BTW Aangifte Section */}
      {reportType === 'btw-aangifte' && (
        <div className="space-y-6">
          {/* Quarter/year selector */}
          <Card>
            <CardHeader><CardTitle>🇧🇪 Belgische BTW Aangifte (Kwartaal)</CardTitle></CardHeader>
            <CardContent>
              <div className="flex gap-4 items-end">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Kwartaal</label>
                  <select
                    value={btwQuarter}
                    onChange={(e) => setBtwQuarter(Number(e.target.value))}
                    className="rounded-md border border-gray-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-primary-500"
                  >
                    <option value={1}>Q1 (jan – mrt)</option>
                    <option value={2}>Q2 (apr – jun)</option>
                    <option value={3}>Q3 (jul – sep)</option>
                    <option value={4}>Q4 (okt – dec)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-1">Jaar</label>
                  <Input type="number" value={btwYear} onChange={(e) => setBtwYear(Number(e.target.value))} min={2020} max={2030} className="w-28" />
                </div>
              </div>
              <p className="mt-3 text-xs text-gray-500">
                Periode: {btwData ? `${btwData.date_from} t/m ${btwData.date_to}` : `Q${btwQuarter} ${btwYear}`}
                {' · '}Verkoopfacturen: {btwData?.sales_count ?? '—'} · Aankoopfacturen: {btwData?.purchases_count ?? '—'}
              </p>
            </CardContent>
          </Card>

          {btwLoading ? (
            <div className="space-y-2">{[1,2,3].map(i => <Skeleton key={i} className="h-12 w-full" />)}</div>
          ) : btwData ? (
            <>
              {/* Balance summary */}
              <div className={`rounded-xl p-6 text-center ${parseFloat(btwData.balance) > 0 ? 'bg-red-50 border border-red-200' : parseFloat(btwData.balance) < 0 ? 'bg-green-50 border border-green-200' : 'bg-gray-50 border border-gray-200'}`}>
                <p className="text-sm font-medium text-gray-600 mb-1">{btwData.balance_label}</p>
                <p className={`text-4xl font-bold ${parseFloat(btwData.balance) > 0 ? 'text-red-700' : parseFloat(btwData.balance) < 0 ? 'text-green-700' : 'text-gray-700'}`}>
                  {formatCurrency(Math.abs(parseFloat(btwData.balance)))}
                </p>
                <p className="text-xs text-gray-500 mt-2">
                  BTW verschuldigd (R71): {formatCurrency(parseFloat(btwData.roosters['71']))} — Aftrekbare BTW (R72): {formatCurrency(parseFloat(btwData.roosters['72']))}
                </p>
                <a href={btwData.intervat_url} target="_blank" rel="noopener noreferrer"
                  className="mt-3 inline-block text-sm text-primary-600 underline hover:text-primary-800">
                  Indienen via Intervat →
                </a>
              </div>

              {/* Roosters table */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                {/* Verkopen */}
                <Card>
                  <CardHeader><CardTitle className="text-base">Uitgaande handelingen (verkopen)</CardTitle></CardHeader>
                  <CardContent>
                    <table className="w-full text-sm">
                      <tbody>
                        {[
                          ['00', 'Vrijgestelde of 0% verkopen'],
                          ['01', 'Verkopen aan 6%'],
                          ['02', 'Verkopen aan 12%'],
                          ['03', 'Verkopen aan 21%'],
                          ['44', 'Intracommunautaire diensten B2B'],
                          ['49', 'Uitgereikte creditnota\'s aan klanten'],
                        ].map(([r, label]) => (
                          <tr key={r} className="border-b border-gray-100">
                            <td className="py-2 pr-2 font-mono font-bold text-gray-500 w-10">R{r}</td>
                            <td className="py-2 text-gray-700 flex-1">{label}</td>
                            <td className="py-2 text-right font-medium text-gray-900">{formatCurrency(parseFloat(btwData.roosters[r] ?? '0'))}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </CardContent>
                </Card>

                {/* BTW geheven */}
                <Card>
                  <CardHeader><CardTitle className="text-base">BTW geheven op verkopen</CardTitle></CardHeader>
                  <CardContent>
                    <table className="w-full text-sm">
                      <tbody>
                        {[
                          ['54', 'BTW 21% geheven', btwData.roosters['54']],
                          ['55', 'BTW 12% geheven', btwData.g55_verkopen],
                          ['56', 'BTW 6% geheven', btwData.roosters['56']],
                          ['71', 'Totaal verschuldigde BTW (R71)', btwData.roosters['71']],
                        ].map(([r, label, val]) => (
                          <tr key={`verkopen-${r}`} className={`border-b border-gray-100 ${r === '71' ? 'font-semibold bg-red-50' : ''}`}>
                            <td className="py-2 pr-2 font-mono font-bold text-gray-500 w-10">R{r}</td>
                            <td className="py-2 text-gray-700">{label}</td>
                            <td className="py-2 text-right font-medium text-gray-900">{formatCurrency(parseFloat(val ?? '0'))}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </CardContent>
                </Card>

                {/* Aankopen */}
                <Card>
                  <CardHeader><CardTitle className="text-base">Inkomende handelingen (aankopen)</CardTitle></CardHeader>
                  <CardContent>
                    <table className="w-full text-sm">
                      <tbody>
                        {[
                          ['81', 'Aankopen handelsgoederen / grondstoffen'],
                          ['82', 'Aankopen diensten & diverse goederen'],
                          ['83', 'Aankopen bedrijfsmiddelen'],
                          ['84', 'Ontvangen creditnota\'s van leveranciers'],
                        ].map(([r, label]) => (
                          <tr key={r} className="border-b border-gray-100">
                            <td className="py-2 pr-2 font-mono font-bold text-gray-500 w-10">R{r}</td>
                            <td className="py-2 text-gray-700">{label}</td>
                            <td className="py-2 text-right font-medium text-gray-900">{formatCurrency(parseFloat(btwData.roosters[r] ?? '0'))}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </CardContent>
                </Card>

                {/* Verleggingsregeling */}
                {(parseFloat(btwData.roosters['86'] ?? '0') > 0 || parseFloat(btwData.roosters['87'] ?? '0') > 0 || parseFloat(btwData.roosters['88'] ?? '0') > 0) && (
                  <Card>
                    <CardHeader><CardTitle className="text-base">Verleggingsregeling (buitenlandse diensten)</CardTitle></CardHeader>
                    <CardContent>
                      <table className="w-full text-sm">
                        <tbody>
                          {[
                            ['86', 'Intracommunautaire verwervingen van goederen (EU)', btwData.roosters['86']],
                            ['88', 'Diensten van EU-leveranciers', btwData.roosters['88']],
                            ['87', 'Diensten van niet-EU-leveranciers', btwData.roosters['87']],
                            ['55', 'BTW verschuldigd op verlegging (21%)', btwData.g55_verlegging],
                          ].map(([r, label, val]) => (
                            <tr key={`verlegging-${r}`} className={`border-b border-gray-100 ${r === '55' ? 'font-semibold' : ''}`}>
                              <td className="py-2 pr-2 font-mono font-bold text-gray-500 w-10">R{r}</td>
                              <td className="py-2 text-gray-700">{label}</td>
                              <td className="py-2 text-right font-medium text-gray-900">{formatCurrency(parseFloat(val ?? '0'))}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      <p className="text-xs text-gray-400 mt-2">De BTW op verlegging (R55) is ook opgenomen in R59 als aftrekbare BTW — netto effect is 0.</p>
                    </CardContent>
                  </Card>
                )}

                {/* Aftrekbare BTW */}
                <Card>
                  <CardHeader><CardTitle className="text-base">Aftrekbare BTW</CardTitle></CardHeader>
                  <CardContent>
                    <table className="w-full text-sm">
                      <tbody>
                        {[
                          ['59', 'Aftrekbare BTW op aankopen'],
                          ['85', 'BTW creditnota\'s leveranciers'],
                          ['64', 'BTW uitgereikte creditnota\'s aan klanten'],
                          ['72', 'Totaal aftrekbare BTW (R72)'],
                        ].map(([r, label]) => (
                          <tr key={r} className={`border-b border-gray-100 ${r === '72' ? 'font-semibold bg-green-50' : ''}`}>
                            <td className="py-2 pr-2 font-mono font-bold text-gray-500 w-10">R{r}</td>
                            <td className="py-2 text-gray-700">{label}</td>
                            <td className="py-2 text-right font-medium text-gray-900">{formatCurrency(parseFloat(btwData.roosters[r] ?? '0'))}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </CardContent>
                </Card>
              </div>

              <div className="bg-blue-50 border border-blue-200 rounded-lg p-4 text-sm text-blue-800">
                <p className="font-semibold mb-1">ℹ️ Hoe indienen?</p>
                <ol className="list-decimal list-inside space-y-1 text-xs">
                  <li>Controleer alle roosters hierboven — vergelijk met je facturen en aankoopfacturen</li>
                  <li>Download het XML-bestand hieronder en upload dit op <a href="https://intervat.minfin.fgov.be" target="_blank" rel="noopener noreferrer" className="underline font-medium">intervat.minfin.fgov.be</a> via "Aangifte via bestand"</li>
                  <li>Of log in op Intervat en vul de roosters handmatig in zoals hierboven weergegeven</li>
                  <li>Deadline: uiterlijk de 20e van de maand volgend op het kwartaal (bv. 20 april voor Q1)</li>
                </ol>
                <p className="mt-2 text-xs text-blue-600">⚠️ {btwData.note}</p>
                <Button
                  variant="primary"
                  className="mt-3"
                  onClick={async () => {
                    try {
                      const blob = await exportIntervatXml(issuerId, btwQuarter, btwYear)
                      const url = window.URL.createObjectURL(blob)
                      const a = document.createElement('a')
                      a.href = url
                      a.download = `intervat_${btwYear}_Q${btwQuarter}.xml`
                      document.body.appendChild(a)
                      a.click()
                      window.URL.revokeObjectURL(url)
                      document.body.removeChild(a)
                      showToast('success', 'Intervat XML gedownload')
                    } catch (error: any) {
                      showToast('error', error.response?.data?.detail || 'Fout bij exporteren')
                    }
                  }}
                >
                  Download Intervat XML
                </Button>
              </div>
            </>
          ) : null}
        </div>
      )}

      {/* Exports Section */}
      {reportType === 'exports' && (
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle>Dagboek Exports</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="space-y-4">
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">Jaar</label>
                  <Input
                    type="number"
                    value={exportYear}
                    onChange={(e) => setExportYear(parseInt(e.target.value) || new Date().getFullYear())}
                    min={2020}
                    max={new Date().getFullYear() + 1}
                    className="w-32"
                  />
                </div>
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <Button
                    onClick={async () => {
                      try {
                        const blob = await exportDagboekPdf(issuerId, 'aankoop', exportYear)
                        const url = window.URL.createObjectURL(blob)
                        const a = document.createElement('a')
                        a.href = url
                        a.download = `aankoopdagboek_${exportYear}.pdf`
                        document.body.appendChild(a)
                        a.click()
                        window.URL.revokeObjectURL(url)
                        document.body.removeChild(a)
                        showToast('success', 'Aankoopdagboek gedownload')
                      } catch (error: any) {
                        showToast('error', error.response?.data?.detail || 'Fout bij exporteren')
                      }
                    }}
                  >
                    Download Aankoopdagboek
                  </Button>
                  <Button
                    onClick={async () => {
                      try {
                        const blob = await exportDagboekPdf(issuerId, 'verkoop', exportYear)
                        const url = window.URL.createObjectURL(blob)
                        const a = document.createElement('a')
                        a.href = url
                        a.download = `verkoopdagboek_${exportYear}.pdf`
                        document.body.appendChild(a)
                        a.click()
                        window.URL.revokeObjectURL(url)
                        document.body.removeChild(a)
                        showToast('success', 'Verkoopdagboek gedownload')
                      } catch (error: any) {
                        showToast('error', error.response?.data?.detail || 'Fout bij exporteren')
                      }
                    }}
                  >
                    Download Verkoopdagboek
                  </Button>
                  <Button
                    onClick={async () => {
                      try {
                        const blob = await exportDagboekPdf(issuerId, 'divers', exportYear)
                        const url = window.URL.createObjectURL(blob)
                        const a = document.createElement('a')
                        a.href = url
                        a.download = `diversendagboek_${exportYear}.pdf`
                        document.body.appendChild(a)
                        a.click()
                        window.URL.revokeObjectURL(url)
                        document.body.removeChild(a)
                        showToast('success', 'Diversendagboek gedownload')
                      } catch (error: any) {
                        showToast('error', error.response?.data?.detail || 'Fout bij exporteren')
                      }
                    }}
                  >
                    Download Diversendagboek
                  </Button>
                </div>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Resultatenbalans Export</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="space-y-4">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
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
                </div>
                <Button
                  onClick={async () => {
                    if (!dateFrom || !dateTo) {
                      showToast('error', 'Selecteer een datum bereik')
                      return
                    }
                    try {
                      const blob = await exportResultatenbalansPdf(issuerId, dateFrom, dateTo)
                      const url = window.URL.createObjectURL(blob)
                      const a = document.createElement('a')
                      a.href = url
                      a.download = `resultatenbalans_${dateFrom}_${dateTo}.pdf`
                      document.body.appendChild(a)
                      a.click()
                      window.URL.revokeObjectURL(url)
                      document.body.removeChild(a)
                      showToast('success', 'Resultatenbalans gedownload')
                    } catch (error: any) {
                      showToast('error', error.response?.data?.detail || 'Fout bij exporteren')
                    }
                  }}
                  disabled={!dateFrom || !dateTo}
                >
                  Download Resultatenbalans PDF
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
