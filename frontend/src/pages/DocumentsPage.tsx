import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Input } from '@/components/ui/Input'
import { Skeleton } from '@/components/ui/Skeleton'
import { formatDateNL } from '@/utils/format'
import { listDocuments, getDocumentUrl } from '@/services/documentsService'
import { DocumentKind } from '@/types'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'

const documentKindLabels: Record<DocumentKind, string> = {
  [DocumentKind.INVOICE_PDF]: 'Factuur PDF',
  [DocumentKind.PEPPOL_XML]: 'Peppol XML',
  [DocumentKind.ATTACHMENT]: 'Bijlage',
  [DocumentKind.INBOUND_XML]: 'Inkomende XML',
}

export function DocumentsPage() {
  const { user } = useAuth()
  const { selectedIssuerId } = useIssuer()
  const issuerId = selectedIssuerId || user?.issuer_id || ''
  
  const [kindFilter, setKindFilter] = useState<DocumentKind | ''>('')
  const [invoiceIdFilter, setInvoiceIdFilter] = useState('')
  const [page, setPage] = useState(1)
  const limit = 25

  const { data: documents, isLoading } = useQuery({
    queryKey: ['documents', issuerId, kindFilter, invoiceIdFilter, page],
    queryFn: () => listDocuments({
      issuer_id: issuerId || undefined,
      kind: kindFilter || undefined,
      invoice_id: invoiceIdFilter || undefined,
      page,
      limit,
    }),
    enabled: !!issuerId,
  })

  const handleDownload = (documentId: string, filename: string) => {
    const url = getDocumentUrl(documentId)
    // Use window.open with auth headers handled by axios interceptor
    // For downloads, we need to use a different approach
    const token = sessionStorage.getItem('auth_token')
    const devApiKey = sessionStorage.getItem('dev_api_key')
    
    // Create a temporary form to submit with auth
    const form = document.createElement('form')
    form.method = 'GET'
    form.action = url
    form.target = '_blank'
    
    // Add auth header via fetch instead
    fetch(url, {
      headers: {
        ...(token && token.length > 50 ? { Authorization: `Bearer ${token}` } : {}),
        ...(devApiKey ? { 'X-API-Key': devApiKey } : {}),
        ...(token && token.length <= 50 ? { 'X-API-Key': token } : {}),
      },
    })
      .then(response => response.blob())
      .then(blob => {
        const downloadUrl = window.URL.createObjectURL(blob)
        const link = document.createElement('a')
        link.href = downloadUrl
        link.download = filename
        document.body.appendChild(link)
        link.click()
        document.body.removeChild(link)
        window.URL.revokeObjectURL(downloadUrl)
      })
      .catch(error => {
        console.error('Download error:', error)
        // Fallback: open in new tab
        window.open(url, '_blank')
      })
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold text-gray-900">Documenten</h1>

      {/* Filters */}
      <Card>
        <CardHeader>
          <CardTitle>Filters</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">
                Document Type
              </label>
              <select
                value={kindFilter}
                onChange={(e) => {
                  setKindFilter(e.target.value as DocumentKind | '')
                  setPage(1)
                }}
                className="flex h-10 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
              >
                <option value="">Alle types</option>
                {Object.entries(documentKindLabels).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </div>
            <Input
              label="Factuur ID"
              placeholder="Filter op factuur ID"
              value={invoiceIdFilter}
              onChange={(e) => {
                setInvoiceIdFilter(e.target.value)
                setPage(1)
              }}
            />
          </div>
        </CardContent>
      </Card>

      {/* Documents Table */}
      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="p-6 space-y-2">
              {[1, 2, 3, 4, 5].map((i) => (
                <Skeleton key={i} className="h-16 w-full" />
              ))}
            </div>
          ) : documents?.length === 0 ? (
            <div className="p-12 text-center text-gray-500">
              <p>Geen documenten gevonden</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-gray-200 bg-gray-50">
                    <th className="text-left py-3 px-4 font-semibold text-gray-700">Bestandsnaam</th>
                    <th className="text-left py-3 px-4 font-semibold text-gray-700">Type</th>
                    <th className="text-left py-3 px-4 font-semibold text-gray-700">Content Type</th>
                    <th className="text-left py-3 px-4 font-semibold text-gray-700">Factuur ID</th>
                    <th className="text-left py-3 px-4 font-semibold text-gray-700">Aangemaakt</th>
                    <th className="text-right py-3 px-4 font-semibold text-gray-700">Acties</th>
                  </tr>
                </thead>
                <tbody>
                  {documents?.map((doc) => (
                    <tr key={doc.id} className="border-b border-gray-100 hover:bg-gray-50">
                      <td className="py-3 px-4">
                        <span className="font-medium text-gray-900">{doc.filename}</span>
                      </td>
                      <td className="py-3 px-4">
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-blue-100 text-blue-800">
                          {documentKindLabels[doc.kind] || doc.kind}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-sm text-gray-600">{doc.content_type}</td>
                      <td className="py-3 px-4">
                        {doc.invoice_id ? (
                          <Link
                            to={`/facturen/${doc.invoice_id}`}
                            className="text-blue-600 hover:text-blue-800 hover:underline"
                          >
                            {doc.invoice_id.substring(0, 8)}...
                          </Link>
                        ) : (
                          <span className="text-gray-400">-</span>
                        )}
                      </td>
                      <td className="py-3 px-4 text-sm text-gray-600">
                        {formatDateNL(doc.created_at)}
                      </td>
                      <td className="py-3 px-4 text-right">
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => handleDownload(doc.id, doc.filename)}
                        >
                          Downloaden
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

      {/* Pagination */}
      {documents && documents.length > 0 && (
        <div className="flex items-center justify-between">
          <div className="text-sm text-gray-600">
            Pagina {page} - {documents.length} documenten
          </div>
          <div className="flex gap-2">
            <Button
              variant="secondary"
              onClick={() => setPage(p => Math.max(1, p - 1))}
              disabled={page === 1}
            >
              Vorige
            </Button>
            <Button
              variant="secondary"
              onClick={() => setPage(p => p + 1)}
              disabled={documents.length < limit}
            >
              Volgende
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
