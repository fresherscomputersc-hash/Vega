import { useMemo, useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { api, fmtDate, CAN_AUDIT, type AuditEvent, type ChainVerification } from '../api'
import { Badge, Card, Empty, ErrorBox, Section, Spinner } from '../components/ui'
import { IcCheck } from '../components/icons'
import { useAuth } from '../store'

export default function AuditPage() {
  const user = useAuth((s) => s.user)
  const allowed = CAN_AUDIT(user?.role)
  const [action, setAction] = useState('')

  const events = useQuery({
    queryKey: ['audit', action],
    queryFn: () => api.get<AuditEvent[]>(`/audit?limit=200${action ? `&action=${encodeURIComponent(action)}` : ''}`),
    enabled: allowed,
  })

  const verify = useMutation({
    mutationFn: () => api.get<ChainVerification>('/audit/verify'),
  })

  // Build the filter from what is actually in the log rather than a hardcoded list that
  // will drift away from the routers.
  const actions = useMemo(() => {
    const set = new Set((events.data ?? []).map((e) => e.action))
    return [...set].sort()
  }, [events.data])

  if (!allowed) {
    return (
      <Section title="Audit" sub="The hash-chained record of who did what.">
        <Empty>
          Your role cannot read the audit log. It is available to administrators and auditors.
        </Empty>
      </Section>
    )
  }

  return (
    <Section
      title="Audit"
      sub="Every action that changes a record is appended here with the hash of the row before it. Editing history breaks the chain, which is what makes a signed report worth something."
      actions={
        <div className="row gap6">
          <select
            className="input"
            style={{ width: 220 }}
            value={action}
            onChange={(e) => setAction(e.target.value)}
            aria-label="Filter by action"
          >
            <option value="">All actions</option>
            {actions.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </select>
          <button className="btn sm primary" onClick={() => verify.mutate()} disabled={verify.isPending}>
            <IcCheck size={13} /> {verify.isPending ? 'Verifying…' : 'Verify chain'}
          </button>
        </div>
      }
    >
      {verify.data && (
        <div
          className={verify.data.valid ? 'banner' : 'banner crit'}
          style={{ marginBottom: 12 }}
          role="status"
        >
          {verify.data.valid ? (
            <>All {verify.data.checked} events verify against the chain.</>
          ) : (
            <>
              The chain is broken at event {verify.data.broken_at ?? 'unknown'}.
              {verify.data.reason ? ` ${verify.data.reason}` : ''}
            </>
          )}
        </div>
      )}
      {verify.error && <ErrorBox error={verify.error} />}

      {events.isLoading ? (
        <Spinner label="Reading the log…" />
      ) : events.error ? (
        <ErrorBox error={events.error} />
      ) : !events.data?.length ? (
        <Empty>No events recorded for this filter.</Empty>
      ) : (
        <Card bodyStyle={{ padding: 0 }}>
          <div className="tbl-wrap" style={{ border: 'none', borderRadius: 0 }}>
            <table>
              <thead>
                <tr>
                  <th className="num" style={{ width: 60 }}>Seq</th>
                  <th style={{ width: 150 }}>Recorded</th>
                  <th>Action</th>
                  <th>Resource</th>
                  <th>Detail</th>
                  <th>User</th>
                  <th style={{ width: 110 }}>Hash</th>
                </tr>
              </thead>
              <tbody>
                {events.data.map((e) => (
                  <tr key={e.id}>
                    <td className="num tiny muted">{e.seq}</td>
                    <td className="tiny muted">{fmtDate(e.created_at)}</td>
                    <td>
                      <span className="mono tiny" style={{ color: 'var(--ink-2)' }}>{e.action}</span>
                    </td>
                    <td className="mono tiny" title={e.resource}>
                      {e.resource ? `${e.resource.slice(0, 8)}…` : '—'}
                    </td>
                    <td className="tiny" style={{ maxWidth: '38ch' }}>{e.detail || '—'}</td>
                    <td className="tiny muted" title={e.user_id ?? ''}>
                      {e.user_id ? `${e.user_id.slice(0, 8)}…` : 'system'}
                    </td>
                    <td className="mono tiny muted" title={e.row_hash}>
                      {e.row_hash?.slice(0, 10)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <div className="row gap6" style={{ marginTop: 10 }}>
        <Badge tone="neutral">{events.data?.length ?? 0} events</Badge>
        <span className="tiny muted">Showing the most recent 200. Verification recomputes the whole chain.</span>
      </div>
    </Section>
  )
}
