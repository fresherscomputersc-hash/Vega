import { useState } from 'react'
import { api, roleLabel } from '../api'
import { useAuth } from '../store'
import { IcLogout } from '../components/icons'
import { Badge } from '../components/ui'

const TENANT: Record<string, string> = {
  'VEGA-DEMO': 'Northern Command',
  'VEGA-COASTAL': 'Eastern Command',
}

export default function Topbar() {
  const { user, clear } = useAuth()
  const [menuOpen, setMenuOpen] = useState(false)

  return (
    <header className="topbar">
      <div className="brand">
        <div className="brand-mark">V</div>
        <div>
          <div className="brand-name">VEGA</div>
          <div className="brand-sub">AIRSPACE EXERCISE REVIEW</div>
        </div>
      </div>

      <div className="row gap8" style={{ marginLeft: 'auto' }}>
        {/* Static context, not a control. The previous version rendered a select with one
            option and a no-op onChange, which claimed a capability the product lacks. */}
        <span className="tiny muted">
          {TENANT[user?.organization_id ?? ''] ??
            (user?.role === 'platform_admin' ? 'Platform scope' : 'Scoped tenant')}
        </span>
        <Badge tone="neutral">INTERNAL</Badge>

        <div style={{ position: 'relative' }}>
          <button
            className="btn ghost"
            onClick={() => setMenuOpen((o) => !o)}
            style={{ padding: '4px 9px' }}
          >
            <span className="dot green" />
            <span style={{ fontSize: 12, fontWeight: 500 }}>
              {user?.full_name?.split(' ')[0] ?? 'User'}
            </span>
            <span className="tiny muted">{roleLabel(user?.role ?? '')}</span>
          </button>

          {menuOpen && (
            <div
              style={{
                position: 'absolute',
                right: 0,
                top: 34,
                width: 250,
                background: 'var(--surface-2)',
                border: '1px solid var(--line)',
                borderRadius: 'var(--r-md)',
                zIndex: 80,
              }}
            >
              <div style={{ padding: '10px 12px', borderBottom: '1px solid var(--line)' }}>
                <div style={{ fontSize: 12, fontWeight: 600 }}>{user?.full_name}</div>
                <div className="tiny muted">{user?.email}</div>
                <div className="tiny muted" style={{ marginTop: 4 }}>
                  Role: <Badge tone="neutral">{roleLabel(user?.role ?? '')}</Badge>
                </div>
              </div>
              <button
                className="row gap8"
                style={{
                  width: '100%',
                  padding: '9px 12px',
                  background: 'transparent',
                  border: 'none',
                  color: 'var(--ink)',
                  cursor: 'pointer',
                  fontSize: 12,
                }}
                onClick={() => {
                  api.post('/auth/logout').catch(() => {})
                  clear()
                }}
              >
                <IcLogout size={14} /> Sign out
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  )
}
