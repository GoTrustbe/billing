import { useParams, Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getCustomer } from '@/services/customersService'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/Card'
import { Button } from '@/components/ui/Button'
import { Skeleton } from '@/components/ui/Skeleton'
import { formatDateNL } from '@/utils/format'

export function CustomerDetailPage() {
  const { id } = useParams<{ id: string }>()

  const { data: customer, isLoading } = useQuery({
    queryKey: ['customer', id],
    queryFn: () => getCustomer(id!),
    enabled: !!id,
  })

  if (isLoading) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-96 w-full" />
      </div>
    )
  }

  if (!customer) {
    return (
      <div className="text-center py-12">
        <p className="text-gray-500">Klant niet gevonden</p>
        <Link to="/klanten">
          <Button variant="outline" className="mt-4">Terug naar klanten</Button>
        </Link>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-bold text-gray-900">
          {customer.legal_name || customer.person_name || 'Klant'}
        </h1>
        <Link to="/klanten">
          <Button variant="outline">Terug</Button>
        </Link>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle>Klantgegevens</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <div>
              <div className="text-sm text-gray-500">Type</div>
              <div className="font-medium">{customer.type}</div>
            </div>
            {customer.email && (
              <div>
                <div className="text-sm text-gray-500">Email</div>
                <div>{customer.email}</div>
              </div>
            )}
            {customer.phone && (
              <div>
                <div className="text-sm text-gray-500">Telefoon</div>
                <div>{customer.phone}</div>
              </div>
            )}
            {customer.address_street && (
              <div>
                <div className="text-sm text-gray-500">Adres</div>
                <div>
                  {customer.address_street}
                  <br />
                  {customer.address_postal_code} {customer.address_city}
                  <br />
                  {customer.address_country_code}
                </div>
              </div>
            )}
            {customer.vat_number && (
              <div>
                <div className="text-sm text-gray-500">BTW-nummer</div>
                <div>{customer.vat_number}</div>
              </div>
            )}
            {customer.peppol_participant_id && (
              <div>
                <div className="text-sm text-gray-500">Peppol Participant ID</div>
                <div>{customer.peppol_participant_id}</div>
              </div>
            )}
            <div>
              <div className="text-sm text-gray-500">Aangemaakt</div>
              <div>{formatDateNL(customer.created_at)}</div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}



