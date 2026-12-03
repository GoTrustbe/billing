import { NavLink } from 'react-router-dom'
import { useAuth } from '@/contexts/AuthContext'
import { useIssuer } from '@/contexts/IssuerContext'
import { cn } from '@/utils/cn'

const navigation = [
  { name: 'Dashboard', href: '/', icon: '📊' },
  { name: 'Facturen', href: '/facturen', icon: '📄' },
  { name: 'Klanten', href: '/klanten', icon: '👥' },
  { name: 'Aankopen', href: '/aankopen', icon: '🛒' },
  { name: 'Diversen', href: '/diversen', icon: '📋' },
  { name: 'Productcodes', href: '/productcodes', icon: '🏷️' },
  { name: 'Rapporten', href: '/rapporten', icon: '📈' },
  { name: 'Documenten', href: '/documenten', icon: '📁' },
  { name: 'Peppol', href: '/peppol', icon: '🌐' },
]

// Visible only when the active issuer runs full double-entry bookkeeping.
const accountingNavigation = [
  { name: 'Rekeningstelsel', href: '/boekhouding/rekeningen', icon: '📑' },
  { name: 'Journaalposten', href: '/boekhouding/journaalposten', icon: '📒' },
  { name: 'Grootboek', href: '/boekhouding/grootboek', icon: '📕' },
  { name: 'Proefbalans', href: '/boekhouding/proefbalans', icon: '⚖️' },
  { name: 'Boekjaarperiodes', href: '/boekhouding/boekjaar', icon: '📆' },
]

const adminNavigation = [
  { name: 'Platform Codes', href: '/platform-codes', icon: '🔑' },
  { name: 'Admin', href: '/admin', icon: '⚙️' },
]

export function Sidebar() {
  const { isAdmin } = useAuth()
  const { selectedIssuer } = useIssuer()
  const showAccounting = selectedIssuer?.bookkeeping_mode === 'DOUBLE_ENTRY'

  return (
    <div className="w-64 bg-white border-r border-gray-200 flex flex-col">
      <div className="p-6 border-b border-gray-200">
        <h1 className="text-xl font-bold text-gray-900">GoTrust Facturatie</h1>
      </div>
      <nav className="flex-1 p-4 space-y-1">
        {navigation.map((item) => (
          <NavLink
            key={item.name}
            to={item.href}
            className={({ isActive }) =>
              cn(
                'flex items-center gap-3 px-4 py-2 rounded-lg text-sm font-medium transition-colors',
                isActive
                  ? 'bg-primary-50 text-primary-700'
                  : 'text-gray-700 hover:bg-gray-100'
              )
            }
          >
            <span className="text-lg">{item.icon}</span>
            {item.name}
          </NavLink>
        ))}
        {showAccounting && (
          <div className="pt-4 mt-4 border-t border-gray-200">
            <div className="px-4 pb-2 text-xs font-semibold uppercase text-gray-400">
              Boekhouding
            </div>
            {accountingNavigation.map((item) => (
              <NavLink
                key={item.name}
                to={item.href}
                className={({ isActive }) =>
                  cn(
                    'flex items-center gap-3 px-4 py-2 rounded-lg text-sm font-medium transition-colors',
                    isActive
                      ? 'bg-primary-50 text-primary-700'
                      : 'text-gray-700 hover:bg-gray-100'
                  )
                }
              >
                <span className="text-lg">{item.icon}</span>
                {item.name}
              </NavLink>
            ))}
          </div>
        )}
        {isAdmin && (
          <>
            <div className="pt-4 mt-4 border-t border-gray-200">
              {adminNavigation.map((item) => (
                <NavLink
                  key={item.name}
                  to={item.href}
                  className={({ isActive }) =>
                    cn(
                      'flex items-center gap-3 px-4 py-2 rounded-lg text-sm font-medium transition-colors',
                      isActive
                        ? 'bg-primary-50 text-primary-700'
                        : 'text-gray-700 hover:bg-gray-100'
                    )
                  }
                >
                  <span className="text-lg">{item.icon}</span>
                  {item.name}
                </NavLink>
              ))}
            </div>
          </>
        )}
      </nav>
      <div className="p-4 border-t border-gray-200">
        <NavLink
          to="/instellingen"
          className={({ isActive }) =>
            cn(
              'flex items-center gap-3 px-4 py-2 rounded-lg text-sm font-medium transition-colors',
              isActive
                ? 'bg-primary-50 text-primary-700'
                : 'text-gray-700 hover:bg-gray-100'
            )
          }
        >
          <span className="text-lg">⚙️</span>
          Instellingen
        </NavLink>
      </div>
    </div>
  )
}


