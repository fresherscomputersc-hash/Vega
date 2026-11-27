import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { api, fmtDate, type Report, type Statement } from '../api'
import { Badge, Empty, ErrorBox, Section, Spinner } from '../components/ui'
import { IcDownload, IcPrint } from '../components/icons'

function ObservationCitations({ statement }: { statement: Statement }) {
  const resolved = statement.citations.resolved ?? []
  const unresolved = statement.citations.unresolved ?? []

  return (
    <>
      {resolved.length > 0 && (
        <div className="tbl-wrap">
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>Cites</th>
                <th>Reference</th>
                <th>Observed at</th>
                <th>Position</th>
                <th className="num">Alt</th>
                <th className="num">Speed</th>
                <th>Sensor</th>
              </tr>
            </thead>
            <tbody>
              {resolved.map((row: any, i: number) => (
                <tr key={i}>
                  <td className="mono tiny muted">{i + 1}</td>
                  <td className="tiny">{row.kind ?? '—'}</td>
                  <td className="mono tiny">{row.track_ref ?? '—'}</td>
                  <td className="tiny mono">
                    {row.observed_at ? new Date(row.observed_at).toISOString().replace('T', ' ').slice(0, 19) : '—'}
                  </td>
                  <td className="tiny mono">
                    {row.latitude != null ? `${Number(row.latitude).toFixed(3)}, ${Number(row.longitude).toFixed(3)}` : '—'}
                  </td>
                  <td className="num tiny">{row.altitude_m ?? '—'}</td>
                  <td className="num tiny">{row.speed_mps ?? '—'}</td>
                  <td className="tiny muted">{row.sensor ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* A citation that stops resolving is the failure this product exists to surface. It is
          printed under the statement that made it, never quietly dropped. */}
      {unresolved.length > 0 && (
        <div className="report-unresolved">
          <div style={{ fontWeight: 600, marginBottom: 4 }}>
            {unresolved.length} citation{unresolved.length === 1 ? '' : 's'} no longer resolve
          </div>
          {unresolved.map((row: any, i: number) => (
            <div key={i}>
              <code>
                {row.ref?.kind ?? '?'}:{row.ref?.id ?? '?'}
              </code>{' '}
              — {row.reason ?? 'no reason given'}
            </div>
          ))}
        </div>
      )}
    </>
  )
}

export default function ReportPage() {
  const { id = '' } = useParams()

  const report = useQuery({
    queryKey: ['report', id],
    queryFn: () => api.get<Report>(`/reviews/${id}/report`),
    enabled: !!id,
  })

  // The .md route needs the bearer token, so it is fetched and handed to a blob rather than
  // linked directly — a plain href would 401.
  const download = async () => {
    const text = await api.text(`/reviews/${id}/report.md`)
    const blob = new Blob([text], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${report.data?.exercise?.code || 'review'}-report.md`
    a.click()
    URL.revokeObjectURL(url)
  }

  if (report.isLoading) return <Spinner label="Compiling report…" />
  if (report.error) return <ErrorBox error={report.error} />

  const r = report.data!
  const t = r.traceability
  const excludedTotal = r.excluded.pending + r.excluded.rejected + r.excluded.needs_revision

  return (
    <Section
      title="Report"
      sub="Every statement below was approved by a reviewer, and every citation is resolved against the stored rows at the moment this page was read."
      actions={
        <div className="row gap6 no-print">
          <Link className="btn sm" to={`/reviews/${id}`}>
            Back to review
          </Link>
          <button className="btn sm" onClick={download}>
            <IcDownload size={13} /> .md
          </button>
          <button className="btn sm primary" onClick={() => window.print()}>
            <IcPrint size={13} /> Print / PDF
          </button>
        </div>
      }
    >
      <div className="report-doc">
        <h1>{r.review.title}</h1>
        <div className="report-meta">
          <b>Classification:</b> {r.review.classification} &nbsp;·&nbsp; <b>Status:</b> {r.review.status}
          <br />
          <b>Opened by:</b> {r.review.created_by || '—'}
          {r.review.created_at ? ` on ${fmtDate(r.review.created_at)}` : ''}
          <br />
          <b>Report generated:</b> {fmtDate(r.generated_at)}
        </div>

        {r.review.description && <p>{r.review.description}</p>}

        {r.exercise && (
          <>
            <h2>Exercise under review</h2>
            <dl className="kv">
              <dt>Code</dt>
              <dd className="mono">{r.exercise.code || '—'}</dd>
              <dt>Name</dt>
              <dd>{r.exercise.name}</dd>
              <dt>Source file</dt>
              <dd className="mono tiny">{r.exercise.source_file || '—'}</dd>
              <dt>Recorded window</dt>
              <dd className="tiny">
                {fmtDate(r.exercise.window_start)} → {fmtDate(r.exercise.window_end)}
              </dd>
              <dt>Observations</dt>
              <dd className="mono">{r.exercise.observation_count}</dd>
              <dt>Tracks</dt>
              <dd className="mono">{r.exercise.track_count}</dd>
              {r.exercise.is_synthetic && (
                <>
                  <dt>Data</dt>
                  <dd>Synthetic exercise recording</dd>
                </>
              )}
            </dl>
          </>
        )}

        <h2>Traceability</h2>
        <div className="report-trace">
          Traceability: <b>{t.traceable}</b> of <b>{t.statements}</b> statements resolve to stored
          rows (<b>{Math.round(t.share * 100)}%</b>).
          <br />
          Citations: <b>{t.citations_resolved}</b> of <b>{t.citations_total}</b> resolve;{' '}
          <b>{t.citations_unresolved}</b> do not.
        </div>
        {t.complete ? (
          <p>Every statement in this report is traceable to a stored row.</p>
        ) : (
          <div className="banner crit">
            {t.untraceable} statement{t.untraceable === 1 ? ' is' : 's are'} not traceable. They are
            marked below. This report is not complete.
          </div>
        )}
        {excludedTotal > 0 && (
          <p className="tiny muted">
            {excludedTotal} finding{excludedTotal === 1 ? '' : 's'} in this review are not in the
            report body:{' '}
            {[
              r.excluded.pending ? `${r.excluded.pending} pending` : null,
              r.excluded.rejected ? `${r.excluded.rejected} rejected` : null,
              r.excluded.needs_revision ? `${r.excluded.needs_revision} needing revision` : null,
            ]
              .filter(Boolean)
              .join(', ')}
            .
          </p>
        )}

        <h2>Statements</h2>
        {!r.statements.length ? (
          <Empty>No approved statements. This review has nothing to report yet.</Empty>
        ) : (
          r.statements.map((s, i) => (
            <div key={s.id} className="report-statement">
              <h3>
                {i + 1}. {s.title}
                {!s.traceable && <span className="report-flag">not traceable</span>}
              </h3>
              <div className="report-meta">
                <b>Kind:</b> {s.kind} &nbsp;·&nbsp; <b>Confidence:</b> {s.confidence} &nbsp;·&nbsp;{' '}
                <b>Status:</b> {s.reviewer_status}
                <br />
                <b>Reviewed by:</b> {s.reviewed_by || '—'}
                {s.reviewed_at ? ` on ${fmtDate(s.reviewed_at)}` : ''}
              </div>
              {s.description && <p>{s.description}</p>}
              <ObservationCitations statement={s} />
            </div>
          ))
        )}

        <h2>Sign-off</h2>
        {r.signoff.reviewers.length ? (
          <p>
            Reviewed by: {r.signoff.reviewers.join(', ')}
            {r.signoff.last_reviewed_at && (
              <>
                <br />
                <span className="tiny muted">
                  Last decision recorded: {fmtDate(r.signoff.last_reviewed_at)}
                </span>
              </>
            )}
          </p>
        ) : (
          <p className="muted">No reviewer decision has been recorded against any statement.</p>
        )}

        <p className="tiny muted" style={{ marginTop: 24, lineHeight: 1.7 }}>
          Replay in VEGA reconstructs recorded observations at a chosen instant. This report
          describes what the recording contains; it makes no claim about intent and offers no
          engagement recommendation.
        </p>
      </div>

      <div className="row gap6 no-print" style={{ marginTop: 12, justifyContent: 'center' }}>
        <Badge tone={t.complete ? 'green' : 'red'}>
          {t.complete ? 'fully traceable' : `${t.untraceable} untraceable`}
        </Badge>
        <span className="tiny muted">Traceability is computed at read time, never stored.</span>
      </div>
    </Section>
  )
}
