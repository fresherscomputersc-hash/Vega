import { create } from 'zustand'
import { persist } from 'zustand/middleware'

export type User = {
  id: string; email: string; full_name: string; role: string
  organization_id: string | null; is_active: boolean
  clearance?: string; mfa_enabled?: boolean
}

type AuthState = {
  token: string | null
  user: User | null
  setAuth: (token: string, user: User) => void
  clear: () => void
}

export const useAuth = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      setAuth: (token, user) => set({ token, user }),
      clear: () => set({ token: null, user: null }),
    }),
    { name: 'vega-session' },
  ),
)

type UIState = {
  toast: string | null
  notify: (m: string) => void
}

// One mode, one surface stack. There is no drawer and no theme to switch, because
// nothing in the product opens a drawer and a night-ops instrument does not need a
// light mode half-finished beside it.
export const useUI = create<UIState>((set) => ({
  toast: null,
  notify: (m) => {
    set({ toast: m })
    setTimeout(() => set({ toast: null }), 3200)
  },
}))
