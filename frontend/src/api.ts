import { useAuth } from './store'

const BASE = '/api/v1'

export class ApiError extends Error {
  status: number
  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = useAuth.getState().token
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) }
  if (token) headers['Authorization'] = `Bearer ${token}`
  if (init.body && !(init.body instanceof FormData)) headers['Content-Type'] = 'application/json'
  const res = await fetch(`${BASE}${path}`, { ...init, headers })
  if (res.status === 401 && token) {
    useAuth.getState().clear()
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`
    try {
      const j = await res.json()
      msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail ?? j)
    } catch { /* non-JSON error body */ }
    throw new ApiError(msg, res.status)
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

export const api = {
  get: <T,>(p: string) => request<T>(p),
  post: <T,>(p: string, body?: unknown) =>
    request<T>(p, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) }),
  patch: <T,>(p: string, body?: unknown) =>
    request<T>(p, { method: 'PATCH', body: body === undefined ? undefined : JSON.stringify(body) }),
  upload: <T,>(p: string, form: FormData) => request<T>(p, { method: 'POST', body: form }),
  /** Text response, used for the markdown report. */
  text: async (p: string): Promise<string> => {
    const token = useAuth.getState().token
    const res = await fetch(`${BASE}${p}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!res.ok) throw new ApiError(`Request failed (${res.status})`, res.status)
    return res.text()
  },
}

// ---------------------------------------------------------------- exercises

export type Exercise = {
  id: string
  code: string
  name: string
  description: string
  status: string
  classification: string
  exercise_at: string | null
  source_file: string
  is_synthetic: boolean
  stale_after_s: number
  created_by: string
  created_at: string
  track_count: number
}

export type TrackState = {
  track_id: string
  track_ref: string
  label: string
  platform_class: string
  label_source: string
  state: 'visible' | 'stale' | 'not_yet_seen'
  latitude: number | null
  longitude: number | null
  altitude_m?: number | null
  speed_mps?: number | null
  sensor?: string
  confidence?: number
  observed_at: string | null
  age_s: number | null
}

export type Replay = {
  at: string
  bounds: { start: string; end: string; observation_count: number }
  tracks: TrackState[]
  counts: { visible: number; stale: number; not_yet_seen: number }
}

export type TimelineTrack = {
  track_id: string
  track_ref: string
  label: string
  platform_class: string
  label_source: string
  observation_count: number
  offsets_s: number[]
  max_gap_s: number
}

export type Timeline = {
  start: string | null
  end: string | null
  duration_s: number
  stale_after_s: number
  typical_interval_s: number
  tracks: TimelineTrack[]
}

export type ObservationRow = {
  id: string
  observed_at: string
  latitude: number
  longitude: number
  altitude_m: number | null
  speed_mps: number | null
  heading_deg: number | null
  sensor: string
  confidence: number
}

export type TrackDetail = {
  track: {
    id: string
    track_ref: string
    label: string
    platform_class: string
    label_source: string
  }
  observations: ObservationRow[]
  gaps: { from: string; to: string; gap_s: number }[]
  typical_interval_s: number
  observation_count: number
}

export type ExerciseSummary = {
  exercise: {
    id: string
    code: string
    name: string
    status: string
    stale_after_s: number
    created_by: string
    source_file: string
    provenance: string | null
  }
  bounds: { start: string | null; end: string | null; observation_count: number }
  track_count: number
  labelled_track_count: number
  unlabelled_track_count: number
  tracks: {
    track_ref: string
    observations: number
    first_seen: string
    last_seen: string
    span_s: number
    max_gap_s: number
  }[]
  longest_gap_s: number
  mean_gap_s: number
}

export type ImportResult = {
  exercise_id: string
  rows_accepted: number
  rows_rejected: number
  tracks: number
  errors: { line: number; reason: string }[]
}

// ---------------------------------------------------------- classification (§6.1)

export type ClassificationRow = {
  track_id: string
  track_ref: string
  supplied_class: string
  predicted_class: string
  confidence: number
  margin: number
  method: string
  ranking: { class: string; score: number; features_used: string[] }[]
  features: {
    raw: Record<string, number | null>
    normalised: Record<string, number>
    observation_count: number
    observation_ids: string[]
  }
  evidence_observation_ids: string[]
  classified_by: string
  updated_at: string | null
}

export type ClassificationResult = {
  exercise_id: string
  method: string
  track_count: number
  results: {
    track_id: string
    track_ref: string
    supplied_class: string
    supplied_label_source: string
    predicted_class: string
    confidence: number
    margin: number
    ranking: { class: string; score: number; features_used: string[] }[]
    features: ClassificationRow['features']
    method: string
  }[]
}

// ------------------------------------------------------- analysis (§6.3 / §6.4)

export type AnalysisRow = {
  track_id: string
  track_ref: string
  predicted_class: string
  classification_confidence: number
  metrics: {
    available: boolean
    distance_to_reference_m: number
    cpa_m: number
    time_to_cpa_s: number
    closing: boolean
    mean_speed_mps: number | null
    derived_speed_mps: number
    observation_count: number
    evidence_observation_ids: string[]
  }
  trajectory: {
    available: boolean
    model: string
    horizon_s: number
    origin: { latitude: number; longitude: number; observed_at: string | null }
    speed_mps: number
    heading_deg: number
    turn_variability: number
    points: { t_s: number; latitude: number; longitude: number; uncertainty_m: number }[]
    evidence_observation_ids: string[]
  }
  risk: {
    available: boolean
    score: number
    level: 'critical' | 'high' | 'medium' | 'low' | 'unknown'
    components: Record<string, number>
    method: string
  }
  intents: { intent: string; weight: number; evidence: string[] }[]
  priority: number
}

export type AnalysisResult = {
  exercise_id: string
  reference_point: { latitude: number; longitude: number; source: string }
  horizon_s: number
  method: string
  track_count: number
  results: AnalysisRow[]
}

// --------------------------------------------------------------- scenarios (§6.2)

export type ScenarioInfo = {
  archetype: string
  description: string
  speed_mps: number
  altitude_m: number
  default_class: string
}

export type ScenarioLibrary = {
  count: number
  scenarios: ScenarioInfo[]
}

export type ScenarioPreview = {
  archetype: string
  description: string
  origin: { latitude: number; longitude: number }
  start: string
  steps: number
  step_s: number
  track_count: number
  observation_count: number
  is_synthetic: boolean
  rows: Record<string, string | number>[]
  model: string
}

export type ScenarioMaterialised = ImportResult & {
  archetype: string
  scenario_model: string
  expected_tracks: number
}

// ----------------------------------------------------- defence (§6.5 / §11)

export type ADAsset = {
  id: string
  ref: string
  name: string
  asset_type: string
  latitude: number
  longitude: number
  engagement_radius_m: number
  min_altitude_m: number
  max_altitude_m: number
  readiness: string
  is_synthetic: boolean
}

export type CoverageResult = {
  exercise_id: string
  asset_count: number
  assets: (ADAsset & {
    altitude_band_m: number[]
    covered_tracks: {
      track_id: string
      track_ref: string
      priority: number
      risk: number
      windows: { t_s: number; distance_m: number; latitude: number; longitude: number }[]
    }[]
  })[]
  reference_point: { latitude: number; longitude: number; source: string }
  method: string
}

export type ResponseResult = {
  exercise_id: string
  method: string
  option_count: number
  options: {
    track_id: string
    track_ref: string
    priority: number
    risk: { score: number; level: string }
    predicted_class: string
    recommendation: {
      status: 'respond' | 'no_coverage'
      asset_ref: string | null
      asset_type: string | null
      window_s: [number, number] | null
      expected_effectiveness: number
      rationale: string[]
    }
    evidence_observation_ids: string[]
    human_authorisation_required: boolean
  }[]
  boundary: string
}

// ----------------------------------------------------------- live (§7)

export type LiveStatus = {
  exercise_id: string
  status: string
  mode: string
  observation_count: number
  track_count: number
  feed_start: string | null
  feed_clock: string | null
  adapter: string
  boundary: string
}

export type LiveStart = {
  exercise_id: string
  status: string
  adapter: string
  mode: string
  boundary: string
}

export type LiveBatch = {
  exercise_id: string
  batch_rows_supplied: number
  rows_accepted: number
  rows_rejected: number
  errors: { line: number; reason: string }[]
  track_count: number
  feed_clock: string
  status: string
}

// ----------------------------------------------------------- ttp (§13)

export type TTPMap = {
  exercise_id: string
  method: string
  catalogue_size: number
  track_count: number
  mappings: {
    track_id: string
    track_ref: string
    priority: number
    predicted_class: string
    risk: { score: number; level: string }
    mappings: {
      id: string
      name: string
      tactic: string
      ad_phase: string
      signals: string[]
      playbook: string[]
      evidence_observation_ids: string[]
      human_authorisation_required: boolean
    }[]
  }[]
  boundary: string
}

// ------------------------------------------------------------------ reviews

export type CitationKind = 'observation' | 'track' | 'exercise'

export type CitationRef = { kind: CitationKind; id: string }

export type Review = {
  id: string
  organization_id: string
  exercise_id: string | null
  title: string
  description: string
  status: string
  classification: string
  created_by: string
}

export type Finding = {
  id: string
  title: string
  description: string
  kind: string
  confidence: number
  evidence_refs: (CitationRef | string)[]
  reviewer_status: string
  reviewed_by?: string
  reviewed_at?: string | null
  created_by?: string
  created_at?: string
}

export type ReviewDetail = {
  review: Review & { created_at: string }
  findings: Finding[]
}

// ------------------------------------------------------------------- report

export type Statement = {
  id: string
  title: string
  description: string
  kind: string
  confidence: number
  reviewer_status: string
  reviewed_by: string
  reviewed_at: string | null
  created_by: string
  traceable: boolean
  citations: { resolved: any[]; unresolved: any[] }
}

export type Traceability = {
  statements: number
  traceable: number
  untraceable: number
  share: number
  citations_total: number
  citations_resolved: number
  citations_unresolved: number
  complete: boolean
}

export type Report = {
  review: {
    id: string
    title: string
    description: string
    status: string
    classification: string
    created_by: string
    created_at: string | null
    exercise_id: string | null
  }
  exercise: {
    id: string
    code: string
    name: string
    source_file: string
    is_synthetic: boolean
    classification: string
    window_start: string | null
    window_end: string | null
    observation_count: number
    track_count: number
    stale_after_s: number
  } | null
  generated_at: string
  statements: Statement[]
  traceability: Traceability
  excluded: { pending: number; rejected: number; needs_revision: number }
  signoff: { reviewers: string[]; last_reviewed_at: string | null }
}

// -------------------------------------------------------------------- audit

export type AuditEvent = {
  id: string
  seq: number
  action: string
  resource: string
  detail: string
  user_id: string | null
  ip_address: string | null
  row_hash: string
  prev_hash: string
  created_at: string
}

export type ChainVerification = {
  valid: boolean
  checked: number
  broken_at?: number | null
  reason?: string | null
}

// -------------------------------------------------------------------- admin

export type AdminUser = {
  id: string
  email: string
  full_name: string
  role: string
  is_active: boolean
  organization_id: string | null
  clearance: string
  mfa_enabled: boolean
  last_login_at: string | null
}

// ------------------------------------------------------------------ helpers

export const ROLES = ['platform_admin', 'org_admin', 'analyst', 'reviewer', 'readonly', 'auditor']

export const roleLabel = (r: string) => r.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())

export const fmtDate = (s?: string | null) =>
  s ? new Date(s).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false }) : '—'

export const fmtDateShort = (s?: string | null) =>
  s
    ? new Date(s).toLocaleDateString('en-IN', {
        timeZone: 'Asia/Kolkata',
        day: '2-digit',
        month: 'short',
        year: 'numeric',
      })
    : '—'

/** Seconds as mm:ss — the replay clock. */
export const fmtOffset = (seconds: number) => {
  const s = Math.max(0, Math.round(seconds))
  const m = Math.floor(s / 60)
  return `${String(m).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

/** A citation id is a uuid; show enough to recognise it without claiming to be a name. */
export const shortId = (id: string) => (id.length > 10 ? `${id.slice(0, 8)}…` : id)

export const CAN_WRITE = (role?: string | null) =>
  !!role && ['platform_admin', 'org_admin', 'analyst', 'reviewer'].includes(role)

export const CAN_REVIEW = (role?: string | null) =>
  !!role && ['platform_admin', 'org_admin', 'reviewer'].includes(role)

export const CAN_AUDIT = (role?: string | null) =>
  !!role && ['platform_admin', 'org_admin', 'auditor'].includes(role)
