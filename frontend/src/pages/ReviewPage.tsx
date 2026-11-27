import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import {
  api,
  fmtDate,
  shortId,
  CAN_REVIEW,
  CAN_WRITE,
  type CitationRef,
  type ExerciseSummary,
  type Finding,
  type ReviewDetail,
} from '../api'
import { Badge, Card, Empty, ErrorBox, Section, Spinner } from '../components/ui'
import { IcCheck, IcReport } from '../components/icons'
import { useAuth, useUI } from '../store'

const ASSERTING = new Set(['evidence', 'conclusion'])
const STATUSES = ['open', 'in_review', 'closed'] as const

const kindTone = (kind: string) => (ASSERTING.has(kind) ? 'accent' : 'neutral')

export default function ReviewPage() {
  const { id = '' } = useParams()
  const qc = useQueryClient()
  const notify = useUI((s) => s.notify)
  const user = useAuth((s) => s.user)
  const canReview = CAN_REVIEW(user?.role)
  const canWrite = CAN_WRITE(user?.role)

  // The refusal from the evidence gate is the best copy in the product. It is held here
  // rather than toasted, because a message that explains why a decision was refused has
  // to stay on screen while the reviewer acts on it.
  const [gateError, setGateError] = useState<string | null>(null)

  const detail = useQuery({
    queryKey: ['review', id],
    queryFn: () => api.get<ReviewDetail>(`/reviews/${id}`),
    enabled: !!id,
  })

  const exercise = useQuery({
    queryKey: ['exercise', detail.data?.review.exercise_id],
    queryFn: () => api.get<ExerciseSummary>(`/exercises/${detail.data!.review.exercise_id}`),
    enabled: !!detail.data?.review.exercise_id,
  })

  const decide = useMutation({
    mutationFn: ({ findingId, decision }: { findingId: string; decision: string }) =>
      api.post(`/reviews/${id}/findings/${findingId}/review?decision=${decision}`),
    onSuccess: () => {
      setGateError(null)
      qc.invalidateQueries({ queryKey: ['review', id] })
    },
    onError: (e: any) => setGateError(e.message),
  })

  const setStatus = useMutation({
    mutationFn: (status: string) => api.post(`/reviews/${id}/status?status=${status}`),
    onSuccess: (_, status) => {
      setGateError(null)
      notify(`Review marked ${status.replace('_', ' ')}`)
      qc.invalidateQueries({ queryKey: ['review', id] })
      qc.invalidateQueries({ queryKey: ['reviews'] })
    },
    onError: (e: any) => setGateError(e.message),
  })

  if (detail.isLoading) return <Spinner label="Loading review…" />
  if (detail.error) return <ErrorBox error={detail.error} />

  const review = detail.data!.review
  const findings = detail.data!.findings
  const undecided = findings.filter(
    (f: Finding) => ASSERTING.has(f.kind) && f.reviewer_status !== 'approved',
  ).length

  return (
    <Section
      title={review.title}
      sub={review.description || undefined}
      actions={
        <div className="row gap6">
          <Badge tone={review.status} />
          <Badge tone="neutral">{review.classification}</Badge>
          <Link className="btn sm" to={`/reviews/${id}/report`}>
            <IcReport size={13} /> Compile report
          </Link>
        </div>
      }
    >
      <div className="grid g-2-1">
        <div className="stack gap12">
          {gateError && (
            <div className="banner warn" role="alert">
              {gateError}
            </div>
          )}

          <Card
            title="Statements"
            actions={
              <Badge tone={undecided ? 'amber' : 'green'}>
                {undecided ? `${undecided} undecided` : 'all decided'}
              </Badge>
            }
            bodyStyle={{ padding: 0 }}
          >
            {!findings.length ? (
              <Empty>
                No statements yet.{' '}
                {canWrite ? (
                  <Link to="/" style={{ color: 'var(--accent)' }}>
                    Record one from the replay screen
                  </Link>
                ) : (
                  'A writer records them from the replay screen.'
                )}
              </Empty>
            ) : (
              <div className="stack">
                {findings.map((f) => (
                  <div
                    key={f.id}
                    style={{
                      padding: '12px 14px',
                      borderBottom: '1px solid var(--line)',
                    }}
                  >
                    <div className="row between gap8" style={{ alignItems: 'flex-start' }}>
                      <div style={{ minWidth: 0 }}>
                        <div className="row gap6" style={{ flexWrap: 'wrap' }}>
                          <Badge tone={kindTone(f.kind)}>{f.kind}</Badge>
                          <span style={{ color: 'var(--ink)', fontWeight: 500 }}>{f.title}</span>
                        </div>
                        {f.description && (
                          <div className="tiny muted" style={{ marginTop: 4, maxWidth: '70ch', lineHeight: 1.55 }}>
                            {f.description}
                          </div>
                        )}
                      </div>
                      <Badge tone={f.reviewer_status} />
                    </div>

                    {/* Citations are shown as stored references. Whether they still resolve is
                        answered by the report, not by this endpoint — so this says nothing
                        about resolution. */}
                    <div className="row gap6" style={{ marginTop: 8, flexWrap: 'wrap' }}>
                      {(f.evidence_refs ?? []).length ? (
                        (f.evidence_refs as (CitationRef | string)[]).map((ref, i) => {
                          const kind = typeof ref === 'string' ? 'observation' : ref.kind
                          const rid = typeof ref === 'string' ? ref : ref.id
                          return (
                            <span key={i} className="badge neutral mono" title={rid}>
                              {kind}:{shortId(rid)}
                            </span>
                          )
                        })
                      ) : (
                        <span className="tiny muted">cites nothing</span>
                      )}
                      <span className="tiny muted" style={{ marginLeft: 'auto' }}>
                        confidence {f.confidence}
                      </span>
                    </div>

                    {f.reviewed_by && (
                      <div className="tiny muted" style={{ marginTop: 6 }}>
                        {f.reviewer_status} by {f.reviewed_by}
                        {f.reviewed_at ? ` · ${fmtDate(f.reviewed_at)}` : ''}
                      </div>
                    )}

                    {canReview && (
                      <div className="row gap6" style={{ marginTop: 8 }}>
                        {['approved', 'rejected', 'needs_revision'].map((d) => (
                          <button
                            key={d}
                            className={'btn sm' + (d === 'approved' ? ' primary' : '')}
                            disabled={decide.isPending || f.reviewer_status === d}
                            onClick={() => decide.mutate({ findingId: f.id, decision: d })}
                          >
                            {d === 'approved' && <IcCheck size={12} />}
                            {d.replace('_', ' ')}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        <div className="stack gap12">
          <Card title="Review status">
            <div className="stack gap8">
              <dl className="kv">
                <dt>Status</dt>
                <dd>
                  <Badge tone={review.status} />
                </dd>
                <dt>Opened by</dt>
                <dd className="tiny">{review.created_by || '—'}</dd>
                <dt>Opened</dt>
                <dd className="tiny">{fmtDate(review.created_at)}</dd>
                <dt>Statements</dt>
                <dd className="mono">{findings.length}</dd>
              </dl>

              {canReview ? (
                <div className="stack gap6">
                  <span className="label">Set status</span>
                  <div className="row gap6" style={{ flexWrap: 'wrap' }}>
                    {STATUSES.map((s) => (
                      <button
                        key={s}
                        className={'btn sm' + (review.status === s ? ' primary' : '')}
                        disabled={setStatus.isPending || review.status === s}
                        onClick={() => setStatus.mutate(s)}
                      >
                        {s.replace('_', ' ')}
                      </button>
                    ))}
                  </div>
                  {review.status !== 'closed' && undecided > 0 && (
                    <div className="tiny muted" style={{ lineHeight: 1.55 }}>
                      Closing is refused while an asserting statement is undecided. A report signed
                      around one would be signed around something nobody has read.
                    </div>
                  )}
                </div>
              ) : (
                <div className="tiny muted">
                  Only a reviewer or an administrator can decide statements and close a review.
                </div>
              )}
            </div>
          </Card>

          <Card title="Exercise under review">
            {!review.exercise_id ? (
              <Empty>This review is not attached to an exercise.</Empty>
            ) : exercise.isLoading ? (
              <Spinner />
            ) : !exercise.data ? (
              <div className="tiny muted">The exercise could not be read.</div>
            ) : (
              <div className="stack gap8">
                <dl className="kv">
                  <dt>Code</dt>
                  <dd className="mono">{exercise.data.exercise.code || '—'}</dd>
                  <dt>Name</dt>
                  <dd className="tiny">{exercise.data.exercise.name}</dd>
                  <dt>Window</dt>
                  <dd className="tiny">
                    {fmtDate(exercise.data.bounds.start)} → {fmtDate(exercise.data.bounds.end)}
                  </dd>
                  <dt>Observations</dt>
                  <dd className="mono">{exercise.data.bounds.observation_count}</dd>
                  <dt>Tracks</dt>
                  <dd className="mono">{exercise.data.track_count}</dd>
                </dl>
                <Link className="btn sm" to="/" style={{ width: '100%' }}>
                  Open in replay
                </Link>
              </div>
            )}
          </Card>
        </div>
      </div>
    </Section>
  )
}
