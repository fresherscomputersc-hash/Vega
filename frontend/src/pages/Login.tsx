import { useState } from 'react'
import { api } from '../api'
import { useAuth } from '../store'
import { IcChevron, IcEye, IcEyeOff, IcLock, IcShield } from '../components/icons'

interface DemoAccount {
  email: string
  role: string
  can: string
  clearance: 'PROTECTED' | 'RESTRICTED' | 'INTERNAL'
}

const DEMO_ACCOUNTS: DemoAccount[] = [
  {
    email: 'analyst@gotham-demo.in',
    role: 'Analyst',
    can: 'Imports exercises and records findings',
    clearance: 'RESTRICTED',
  },
  {
    email: 'reviewer@gotham-demo.in',
    role: 'Reviewer',
    can: 'Decides findings, closes reviews, signs reports',
    clearance: 'RESTRICTED',
  },
  {
    email: 'admin@gotham-demo.in',
    role: 'Administrator',
    can: 'Accounts, roles and clearances',
    clearance: 'PROTECTED',
  },
  {
    email: 'disaster@gotham-demo.in',
    role: 'Second tenant',
    can: 'Proves one tenant cannot see another',
    clearance: 'INTERNAL',
  },
]

const FEATURES: { title: string; body: string; dot: string }[] = [
  {
    title: 'Recorded, not predicted',
    body: 'Replay reconstructs the stored observations at any instant. It interpolates nothing and forecasts nothing.',
    dot: 'amber',
  },
  {
    title: 'Every statement cited',
    body: 'A finding that asserts something must point at an observation row. A statement with a dead citation cannot be approved.',
    dot: 'teal',
  },
  {
    title: 'Gaps shown, not filled',
    body: 'A track that stops reporting is marked stale or absent, so an incomplete picture reads as incomplete.',
    dot: 'blue',
  },
  {
    title: 'Tamper-evident record',
    body: 'Each audit entry carries the hash of the row before it. Editing history breaks the chain.',
    dot: 'green',
  },
]

export default function Login() {
  const [email, setEmail] = useState('analyst@gotham-demo.in')
  const [password, setPassword] = useState('Gotham@2026')
  const [showPassword, setShowPassword] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [showDemo, setShowDemo] = useState(false)
  const setAuth = useAuth((s) => s.setAuth)

  async function submit(e?: React.FormEvent) {
    if (e) e.preventDefault()
    setErr(null)
    setBusy(true)
    try {
      const r = await api.post<{ access_token: string }>('/auth/login', { email, password })
      // Token must be in the store before authenticated calls; hydrate identity immediately after.
      setAuth(r.access_token, {
        id: '',
        email,
        full_name: email,
        role: '',
        organization_id: null,
        is_active: true,
      })
      const me = await api.get<any>('/auth/me')
      setAuth(r.access_token, me)
    } catch (e: any) {
      setErr(e.message ?? 'Invalid credentials. The attempt has been recorded.')
    } finally {
      setBusy(false)
    }
  }

  function handleSelectDemo(acc: DemoAccount) {
    setEmail(acc.email)
    setPassword('Gotham@2026')
    setErr(null)
  }

  return (
    <div className="login-root">
      <section className="login-left">
        <div className="login-grid" />

        <div style={{ position: 'relative', zIndex: 1 }}>
          <div className="row between" style={{ marginBottom: 34, flexWrap: 'wrap', gap: 12 }}>
            <div className="row gap8">
              <div className="brand-mark" style={{ width: 32, height: 32, fontSize: 13 }}>
                V
              </div>
              <div>
                <div className="brand-name">VEGA</div>
                <div className="brand-sub">AIRSPACE EXERCISE REVIEW</div>
              </div>
            </div>
            <div
              className="row gap6"
              style={{
                border: '1px solid var(--line)',
                borderRadius: 'var(--r-sm)',
                padding: '3px 8px',
                fontSize: 10.5,
                fontFamily: 'var(--mono)',
                color: 'var(--ink-3)',
              }}
            >
              <span className="dot green" style={{ width: 5, height: 5 }} />
              <span>AIR-GAPPED DEMO</span>
            </div>
          </div>

          <div style={{ maxWidth: 580 }}>
            <h1
              style={{
                fontSize: 30,
                fontWeight: 600,
                lineHeight: 1.28,
                letterSpacing: '-0.02em',
                color: 'var(--ink)',
              }}
            >
              What the recording contains.
              <br />
              <span style={{ color: 'var(--accent)' }}>And what it does not.</span>
            </h1>
            <p
              style={{
                color: 'var(--ink-3)',
                fontSize: 13.5,
                lineHeight: 1.7,
                marginTop: 16,
                maxWidth: 520,
              }}
            >
              Import a recorded airspace exercise, replay it second by second, record findings
              against the observations you actually inspected, and compile a reviewed report where
              every statement traces back to a stored row.
            </p>
          </div>
        </div>

        <div
          className="grid g2"
          style={{ maxWidth: 620, margin: '34px 0', position: 'relative', zIndex: 1, gap: 12 }}
        >
          {FEATURES.map((f) => (
            <div
              key={f.title}
              style={{
                border: '1px solid var(--line)',
                borderRadius: 'var(--r-md)',
                background: 'var(--surface-2)',
                padding: '14px 16px',
              }}
            >
              <div className="row gap8" style={{ marginBottom: 5 }}>
                <span className={`dot ${f.dot}`} />
                <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--ink)' }}>{f.title}</span>
              </div>
              <div style={{ fontSize: 11.5, color: 'var(--ink-3)', lineHeight: 1.55 }}>{f.body}</div>
            </div>
          ))}
        </div>

        <div
          style={{
            fontSize: 11,
            color: 'var(--ink-4)',
            borderTop: '1px solid var(--line)',
            paddingTop: 14,
            position: 'relative',
            zIndex: 1,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 8,
          }}
        >
          <span>Demonstration environment. All exercises and tracks are synthetic.</span>
          <span className="mono" style={{ fontSize: 10 }}>INTERNAL · SYNTHETIC</span>
        </div>
      </section>

      <section className="login-right">
        <form className="login-card" onSubmit={submit} aria-label="Sign in">
          <div style={{ marginBottom: 22 }}>
            <div className="row gap8" style={{ marginBottom: 6 }}>
              <IcShield size={15} style={{ color: 'var(--accent)' }} />
              <span
                style={{
                  fontSize: 10.5,
                  fontWeight: 600,
                  letterSpacing: '.1em',
                  color: 'var(--accent)',
                  textTransform: 'uppercase',
                }}
              >
                Exercise review sign-in
              </span>
            </div>
            <h2 style={{ fontSize: 21, fontWeight: 600, color: 'var(--ink)', letterSpacing: '-.01em' }}>
              Welcome to VEGA
            </h2>
            <p style={{ fontSize: 12.5, color: 'var(--ink-3)', margin: '4px 0 0 0' }}>
              Sign in to open the exercise workspace.
            </p>
          </div>

          {err && <div className="banner crit" style={{ marginBottom: 16 }}>{err}</div>}

          <div style={{ marginBottom: 14 }}>
            <label className="login-label" htmlFor="email">
              Email
            </label>
            <div className="login-input-wrap">
              <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
                <rect width="20" height="16" x="2" y="4" rx="2" />
                <path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7" />
              </svg>
              <input
                id="email"
                className="login-input"
                type="email"
                placeholder="officer@command.gov.in"
                value={email}
                autoComplete="username"
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
          </div>

          <div style={{ marginBottom: 18 }}>
            <label className="login-label" htmlFor="password">
              Password
            </label>
            <div className="login-input-wrap">
              <IcLock size={15} />
              <input
                id="password"
                className="login-input"
                type={showPassword ? 'text' : 'password'}
                placeholder="••••••••••••"
                value={password}
                autoComplete="current-password"
                onChange={(e) => setPassword(e.target.value)}
                style={{ paddingRight: 38 }}
                required
              />
              <button
                type="button"
                className="login-toggle"
                onClick={() => setShowPassword((v) => !v)}
                title={showPassword ? 'Hide password' : 'Show password'}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
              >
                {showPassword ? <IcEyeOff size={16} /> : <IcEye size={16} />}
              </button>
            </div>
          </div>

          <button className="login-btn" type="submit" disabled={busy}>
            {busy ? (
              <>
                <span className="spinner" style={{ width: 14, height: 14, borderTopColor: 'var(--accent-ink)' }} />
                <span>Signing in…</span>
              </>
            ) : (
              <span>Sign In</span>
            )}
          </button>

          <div
            style={{
              marginTop: 16,
              padding: '9px 11px',
              background: 'var(--surface-3)',
              border: '1px solid var(--line)',
              borderRadius: 'var(--r-md)',
              fontSize: 11,
              color: 'var(--ink-3)',
              lineHeight: 1.5,
              display: 'flex',
              gap: 8,
              alignItems: 'flex-start',
            }}
          >
            <IcShield size={14} style={{ color: 'var(--ink-4)', flex: '0 0 auto', marginTop: 1 }} />
            <span>Access is restricted. Authentication and every subsequent action are recorded.</span>
          </div>

          <div style={{ marginTop: 18 }}>
            <button
              type="button"
              className="login-demo-toggle"
              onClick={() => setShowDemo((v) => !v)}
              aria-expanded={showDemo}
            >
              <span className="row gap6">
                <span className="dot amber" style={{ width: 5, height: 5 }} />
                <span>View demonstration accounts</span>
              </span>
              <span style={{ display: 'flex', transform: showDemo ? 'rotate(90deg)' : 'none' }}>
                <IcChevron size={14} />
              </span>
            </button>

            {showDemo && (
              <div style={{ marginTop: 8, display: 'flex', flexDirection: 'column', gap: 6 }}>
                {DEMO_ACCOUNTS.map((acc) => (
                  <button
                    key={acc.email}
                    type="button"
                    className="login-demo-card"
                    onClick={() => handleSelectDemo(acc)}
                  >
                    <div className="row between">
                      <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--ink)' }}>{acc.role}</span>
                      <span className={acc.clearance === 'PROTECTED' ? 'badge-gold' : 'badge-steel'}>
                        {acc.clearance}
                      </span>
                    </div>
                    <div style={{ fontSize: 11, color: 'var(--ink-3)', marginTop: 2 }}>{acc.can}</div>
                    <code
                      style={{
                        fontSize: 10.5,
                        fontFamily: 'var(--mono)',
                        color: 'var(--accent)',
                        marginTop: 5,
                      }}
                    >
                      {acc.email}
                    </code>
                  </button>
                ))}
                <div className="tiny muted" style={{ marginTop: 2 }}>
                  All demo accounts use the password <span className="mono">Gotham@2026</span>.
                </div>
              </div>
            )}
          </div>
        </form>
      </section>
    </div>
  )
}
