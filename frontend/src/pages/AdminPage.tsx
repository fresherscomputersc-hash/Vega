import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, fmtDate, roleLabel, ROLES, type AdminUser } from '../api'
import { Badge, Card, Empty, ErrorBox, Section, Spinner } from '../components/ui'
import { useAuth, useUI } from '../store'

const CLEARANCES = ['INTERNAL', 'RESTRICTED', 'PROTECTED']

export default function AdminPage() {
  const qc = useQueryClient()
  const notify = useUI((s) => s.notify)
  const me = useAuth((s) => s.user)

  const users = useQuery({
    queryKey: ['admin-users'],
    queryFn: () => api.get<AdminUser[]>('/admin/users'),
  })

  const setRole = useMutation({
    mutationFn: ({ id, role }: { id: string; role: string }) =>
      api.patch(`/admin/users/${id}/role?role=${encodeURIComponent(role)}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin-users'] })
      notify('Role updated')
    },
    onError: (e: any) => notify(e.message),
  })

  const setClearance = useMutation({
    mutationFn: ({ id, clearance }: { id: string; clearance: string }) =>
      api.patch(`/admin/users/${id}/clearance?clearance=${encodeURIComponent(clearance)}`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['admin-users'] })
      notify('Clearance updated')
    },
    onError: (e: any) => notify(e.message),
  })

  if (users.isLoading) return <Spinner label="Loading users…" />
  if (users.error) return <ErrorBox error={users.error} />

  return (
    <Section
      title="Administration"
      sub="Who may use the product, and at what clearance. Nothing here touches exercises or findings."
      actions={<Badge tone="neutral">{users.data?.length ?? 0} accounts</Badge>}
    >
      {!users.data?.length ? (
        <Empty>No accounts in scope.</Empty>
      ) : (
        <Card bodyStyle={{ padding: 0 }}>
          <div className="tbl-wrap" style={{ border: 'none', borderRadius: 0 }}>
            <table>
              <thead>
                <tr>
                  <th>Account</th>
                  <th>Role</th>
                  <th>Clearance</th>
                  <th>Status</th>
                  <th>Last sign-in</th>
                </tr>
              </thead>
              <tbody>
                {users.data.map((u) => (
                  <tr key={u.id}>
                    <td>
                      <div style={{ color: 'var(--ink)' }}>{u.full_name}</div>
                      <div className="tiny muted">{u.email}</div>
                    </td>
                    <td>
                      <select
                        className="input"
                        style={{ width: 160, height: 26, fontSize: 11.5 }}
                        value={u.role}
                        onChange={(e) => setRole.mutate({ id: u.id, role: e.target.value })}
                        aria-label={`Role for ${u.email}`}
                      >
                        {ROLES.map((r) => (
                          <option key={r} value={r}>
                            {roleLabel(r)}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <select
                        className="input"
                        style={{ width: 130, height: 26, fontSize: 11.5 }}
                        value={u.clearance}
                        onChange={(e) => setClearance.mutate({ id: u.id, clearance: e.target.value })}
                        aria-label={`Clearance for ${u.email}`}
                      >
                        {CLEARANCES.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <Badge tone={u.is_active ? 'green' : 'red'}>
                        {u.is_active ? 'active' : 'inactive'}
                      </Badge>
                    </td>
                    <td className="tiny muted">{fmtDate(u.last_login_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <div className="tiny muted" style={{ marginTop: 12, maxWidth: '80ch', lineHeight: 1.6 }}>
        Only a platform administrator may grant <span className="mono">platform_admin</span> or{' '}
        <span className="mono">PROTECTED</span> clearance. The API enforces that even when this page
        is bypassed — you are signed in as <span className="mono">{roleLabel(me?.role ?? '')}</span>.
      </div>
    </Section>
  )
}
