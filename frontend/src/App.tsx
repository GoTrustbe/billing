import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom'
import { ToastProvider } from './components/ui/Toast'
import { AuthProvider, ProtectedRoute } from './contexts/AuthContext'
import { IssuerProvider } from './contexts/IssuerContext'
import { Layout } from './components/layout/Layout'
import { LoginPage } from './pages/LoginPage'
import { DashboardPage } from './pages/DashboardPage'
import { InvoicesPage } from './pages/InvoicesPage'
import { InvoiceDetailPage } from './pages/InvoiceDetailPage'
import { CreateInvoicePage } from './pages/CreateInvoicePage'
import { CustomersPage } from './pages/CustomersPage'
import { CustomerDetailPage } from './pages/CustomerDetailPage'
import { ReportsPage } from './pages/ReportsPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { AdminPage } from './pages/AdminPage'
import { SettingsPage } from './pages/SettingsPage'
import { ProductsPage } from './pages/ProductsPage'
import { PlatformCodesPage } from './pages/PlatformCodesPage'
import { PurchaseInvoicesPage } from './pages/PurchaseInvoicesPage'
import { DiversTransactionsPage } from './pages/DiversTransactionsPage'
import { RekeningstelselPage } from './pages/RekeningstelselPage'
import { JournaalpostenPage } from './pages/JournaalpostenPage'
import { GrootboekPage } from './pages/GrootboekPage'
import { ProefbalansPage } from './pages/ProefbalansPage'
import { BoekjaarPage } from './pages/BoekjaarPage'

function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <AuthProvider>
          <IssuerProvider>
            <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <Layout />
                </ProtectedRoute>
              }
            >
              <Route index element={<DashboardPage />} />
              <Route path="facturen" element={<InvoicesPage />} />
              <Route path="facturen/nieuw" element={<CreateInvoicePage />} />
              <Route path="facturen/:id" element={<InvoiceDetailPage />} />
              <Route path="klanten" element={<CustomersPage />} />
              <Route path="klanten/:id" element={<CustomerDetailPage />} />
              <Route path="aankopen" element={<PurchaseInvoicesPage />} />
              <Route path="diversen" element={<DiversTransactionsPage />} />
              <Route path="boekhouding/rekeningen" element={<RekeningstelselPage />} />
              <Route path="boekhouding/journaalposten" element={<JournaalpostenPage />} />
              <Route path="boekhouding/grootboek" element={<GrootboekPage />} />
              <Route path="boekhouding/proefbalans" element={<ProefbalansPage />} />
              <Route path="boekhouding/boekjaar" element={<BoekjaarPage />} />
              <Route path="productcodes" element={<ProductsPage />} />
              <Route path="platform-codes" element={<PlatformCodesPage />} />
              <Route path="rapporten" element={<ReportsPage />} />
              <Route path="documenten" element={<DocumentsPage />} />
              <Route path="admin" element={<AdminPage />} />
              <Route path="instellingen" element={<SettingsPage />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          </IssuerProvider>
        </AuthProvider>
      </ToastProvider>
    </BrowserRouter>
  )
}

export default App

