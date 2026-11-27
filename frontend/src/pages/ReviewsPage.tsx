import { useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { api, fmtDate, type Exercise, type Review } from '../api'
import { Badge, Card, Empty, ErrorBox, Section, Spinner } from '../components/ui'

export default function ReviewsPage() {
  const nav = useNavigate()

  const reviews = useQuery({
    queryKey: ['reviews'],
    queryFn: () => api.get<Review[]>('/reviews'),
  })

  // One fetch, so the table can name the exercise rather than showing a uuid.
  const exercises = useQuery({
    queryKey: ['exercises'],
    queryFn: () => api.get<Exercise[]>('/exercises'),
  })

  const codeOf = (id: string | null | undefined) => {
    if (!id) return null
    return exercises.data?.find((e) => e.id === id)?.code || null
  }

  if (reviews.isLoading) return <Spinner label="Loading reviews…" />
  if (reviews.error) return <ErrorBox error={reviews.error} />

  return (
    <Section
      title="Reviews"
      sub="A review holds the statements made about one exercise. Statements that assert something must cite a stored row, and a report can only be compiled from the statements a reviewer has approved."
      actions={<Badge tone="neutral">{reviews.data?.length ?? 0} reviews</Badge>}
    >
      {!reviews.data?.length ? (
        <Empty>
          No reviews yet. A review is opened against an exercise —{' '}
          <Link to="/" style={{ color: 'var(--accent)' }}>
            open the replay screen
          </Link>{' '}
          and record a finding there; that opens the review for you.
        </Empty>
      ) : (
        <Card bodyStyle={{ padding: 0 }}>
          <div className="tbl-wrap" style={{ border: 'none', borderRadius: 0 }}>
            <table>
              <thead>
                <tr>
                  <th>Review</th>
                  <th>Exercise</th>
                  <th>Status</th>
                  <th>Classification</th>
                  <th>Opened by</th>
                </tr>
              </thead>
              <tbody>
                {reviews.data.map((r) => (
                  <tr
                    key={r.id}
                    onClick={() => nav(`/reviews/${r.id}`)}
                    style={{ cursor: 'pointer' }}
                  >
                    <td>
                      <div style={{ color: 'var(--ink)', fontWeight: 500 }}>{r.title}</div>
                      {r.description && (
                        <div className="tiny muted" style={{ maxWidth: '60ch' }}>
                          {r.description}
                        </div>
                      )}
                    </td>
                    <td className="mono tiny">
                      {r.exercise_id ? codeOf(r.exercise_id) ?? '—' : <span className="muted">none</span>}
                    </td>
                    <td>
                      <Badge tone={r.status} />
                    </td>
                    <td className="tiny muted">{r.classification}</td>
                    <td className="tiny muted">{r.created_by}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      <div className="tiny muted" style={{ marginTop: 12, maxWidth: '80ch', lineHeight: 1.6 }}>
        Last read {fmtDate(new Date().toISOString())}. A review's report is compiled on request, so
        the figures in it always describe the data as it stands at the moment you open it.
      </div>
    </Section>
  )
}
