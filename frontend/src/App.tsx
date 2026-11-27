import { useEffect } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { api } from './api'
import { useAuth, useUI } from './store'
import Login from './pages/Login'
import Topbar from './layouts/Topbar'
import Sidebar from './layouts/Sidebar'

import ReplayPage from './pages/ReplayPage'
import ReviewsPage from './pages/ReviewsPage'
import ReviewPage from './pages/ReviewPage'
import ReportPage from './pages/ReportPage'
import AuditPage from './pages/AuditPage'
import AdminPage from './pages/AdminPage'

export default function App() {
  const { token, setAuth, clear } = useAuth()
  const { toast } = useUI()

  useEffect(() => {
    if (!token) return
    api.get<any>('/auth/me').then((u) => setAuth(token, u)).catch(() => clear())
  }, [token])

  if (!token) return <Login />

  return (
    <div className="shell">
      <Topbar />
      <Sidebar />

      <main className="main">
        <div className="canvas">
          <div className="content">
            <Routes>
              {/* Three PS-1 surfaces, plus administration for privileged roles. */}
              <Route path="/" element={<ReplayPage />} />
              <Route path="/exercises" element={<Navigate to="/" replace />} />
              <Route path="/reviews" element={<ReviewsPage />} />
              <Route path="/reviews/:id" element={<ReviewPage />} />
              <Route path="/reviews/:id/report" element={<ReportPage />} />
              <Route path="/audit" element={<AuditPage />} />
              <Route path="/admin" element={<AdminPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </div>
        </div>
      </main>

      {toast && <div className="toast">{toast}</div>}
    </div>
  )
}
