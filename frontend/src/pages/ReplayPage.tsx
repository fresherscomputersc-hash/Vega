import { useEffect, useMemo, useRef, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import * as maplibregl from '../maplibre'
import 'maplibre-gl/dist/maplibre-gl.css'
import {
  api,
  fmtDate,
  fmtOffset,
  CAN_WRITE,
  type Exercise,
  type ExerciseSummary,
  type ImportResult,
  type ClassificationRow,
  type ClassificationResult,
  type AnalysisResult,
  type ScenarioLibrary,
  type ScenarioPreview,
  type ScenarioMaterialised,
  type CoverageResult,
  type ResponseResult,
  type TTPMap,
  type LiveStatus,
  type LiveStart,
  type LiveBatch,
  type Replay,
  type Review,
  type Timeline,
  type TrackDetail,
  type TrackState,
} from '../api'
import { Badge, Card, Empty, ErrorBox, KPI, Section, Spinner } from '../components/ui'
import { IcDownload, IcPlus } from '../components/icons'
import { useAuth, useUI } from '../store'

// Offline style: no external tiles or glyph requests, so the demo works air-gapped.
const BASE_STYLE: maplibregl.StyleSpecification = {
  version: 8,
  name: 'VEGA Exercise Replay',
  sources: {},
  layers: [{ id: 'bg', type: 'background', paint: { 'background-color': '#010102' } }],
}

const STATE_TONE: Record<string, string> = {
  visible: 'green',
  stale: 'amber',
  not_yet_seen: 'neutral',
}
const STATE_LABEL: Record<string, string> = {
  visible: 'reporting',
  stale: 'stale',
  not_yet_seen: 'not yet seen',
}

const KINDS = ['evidence', 'conclusion', 'assumption', 'hypothesis'] as const
const ASSERTING = new Set(['evidence', 'conclusion'])

export default function ReplayPage() {
  const qc = useQueryClient()
  const notify = useUI((s) => s.notify)
  const user = useAuth((s) => s.user)
  const canWrite = CAN_WRITE(user?.role)

  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [offset, setOffset] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(4)
  const [inspected, setInspected] = useState<string | null>(null)
  const [importName, setImportName] = useState('')
  const [importCode, setImportCode] = useState('')
  const [importStale, setImportStale] = useState(30)
  const [importAdapter, setImportAdapter] = useState('generic')
  const [importFile, setImportFile] = useState<File | null>(null)

  // §8 — per-vector adapter registry.
  const adapterRegistry = useQuery({
    queryKey: ['adapters'],
    queryFn: () => api.get<{
      count: number
      adapters: { id: string; description: string; shape: string; required: string[] }[]
    }>('/adapters'),
  })
  const [importResult, setImportResult] = useState<ImportResult | null>(null)
  const [showImport, setShowImport] = useState(false)
  const [showScenarios, setShowScenarios] = useState(false)
  const [showLive, setShowLive] = useState(false)

  const exercises = useQuery({
    queryKey: ['exercises'],
    queryFn: () => api.get<Exercise[]>('/exercises'),
  })

  // Select the first exercise once the list arrives, so the screen is never blank.
  useEffect(() => {
    if (!selectedId && exercises.data?.length) setSelectedId(exercises.data[0].id)
  }, [exercises.data, selectedId])

  const detail = useQuery({
    queryKey: ['exercise', selectedId],
    queryFn: () => api.get<ExerciseSummary>(`/exercises/${selectedId}`),
    enabled: !!selectedId,
  })

  const timeline = useQuery({
    queryKey: ['exercise-timeline', selectedId],
    queryFn: () => api.get<Timeline>(`/exercises/${selectedId}/timeline`),
    enabled: !!selectedId,
  })

  const duration = timeline.data?.duration_s ?? 0
  const startMs = timeline.data?.start ? new Date(timeline.data.start).getTime() : 0

  // Reset the scrubber when the exercise changes.
  useEffect(() => {
    setOffset(0)
    setQueryOffset(0)
    setPlaying(false)
    setInspected(null)
    setSelectedObsId(null)
  }, [selectedId])

  // The scrubber moves at pointer speed; the API is polled at a fixed cadence so a drag
  // does not fire one request per pixel.
  const [queryOffset, setQueryOffset] = useState(0)
  useEffect(() => {
    const id = window.setTimeout(() => setQueryOffset(offset), 220)
    return () => window.clearTimeout(id)
  }, [offset])

  // The replay instant is derived from the offset, so the picture is a pure function of
  // (exercise, offset) — the same offset always yields the same frame.
  const atISO = useMemo(() => {
    if (!timeline.data?.start) return undefined
    return new Date(startMs + queryOffset * 1000).toISOString()
  }, [timeline.data, startMs, queryOffset])

  const replay = useQuery({
    queryKey: ['exercise-replay', selectedId, atISO],
    queryFn: () => api.get<Replay>(`/exercises/${selectedId}/replay?at=${encodeURIComponent(atISO!)}`),
    enabled: !!selectedId && !!atISO,
    // Scrubbing fires a request per position. Keeping the previous frame on screen avoids
    // flashing "0 reporting", which would state something false while loading.
    placeholderData: keepPreviousData,
  })

  const trackDetail = useQuery({
    queryKey: ['exercise-track', selectedId, inspected],
    queryFn: () => api.get<TrackDetail>(`/exercises/${selectedId}/tracks/${inspected}`),
    enabled: !!selectedId && !!inspected,
  })

  // §6.1 — automated classification is an explicit operation, never part of import.
  const classifications = useQuery({
    queryKey: ['exercise-classifications', selectedId],
    queryFn: () => api.get<ClassificationRow[]>(`/exercises/${selectedId}/classifications`),
    enabled: !!selectedId,
  })

  const analysis = useQuery({
    queryKey: ['exercise-analysis', selectedId],
    queryFn: () => api.get<AnalysisResult>(`/exercises/${selectedId}/analysis?horizon_s=300`),
    enabled: !!selectedId,
  })

  // §6.2 / §7 — scenario library and training-mode materialisation.
  const scenarios = useQuery({
    queryKey: ['scenarios'],
    queryFn: () => api.get<ScenarioLibrary>('/scenarios'),
  })
  const [scenarioArchetype, setScenarioArchetype] = useState('single_axis')
  const scenarioPreview = useQuery({
    queryKey: ['scenario-preview', scenarioArchetype],
    queryFn: () => api.post<ScenarioPreview>(`/scenarios/preview?archetype=${scenarioArchetype}&steps=8`),
    enabled: !!scenarioArchetype,
  })
  // §6.5 / §11 — coverage, engagement zones and decision-ready responses.
  const coverage = useQuery({
    queryKey: ['exercise-coverage', selectedId],
    queryFn: () => api.get<CoverageResult>(`/exercises/${selectedId}/coverage`),
    enabled: !!selectedId,
  })
  const responses = useQuery({
    queryKey: ['exercise-responses', selectedId],
    queryFn: () => api.get<ResponseResult>(`/exercises/${selectedId}/responses`),
    enabled: !!selectedId,
  })
  const ttp = useQuery({
    queryKey: ['exercise-ttp', selectedId],
    queryFn: () => api.get<TTPMap>(`/exercises/${selectedId}/ttp`),
    enabled: !!selectedId,
  })

  // §7 — push-driven live mode.
  const liveStatus = useQuery({
    queryKey: ['live-status', selectedId],
    queryFn: () => api.get<LiveStatus>(`/live/exercises/${selectedId}`),
    enabled: !!selectedId,
  })
  const [liveName, setLiveName] = useState('Live exercise')
  const [liveFile, setLiveFile] = useState<File | null>(null)
  const startLive = useMutation({
    mutationFn: async () => {
      const fd = new FormData()
      fd.append('name', liveName)
      fd.append('code', `LIVE-${Date.now().toString(36).toUpperCase()}`)
      fd.append('adapter', importAdapter)
      return api.upload<LiveStart>('/live/exercises', fd)
    },
    onSuccess: (r) => {
      notify(`Live exercise started — ${r.mode} mode`)
      qc.invalidateQueries({ queryKey: ['exercises'] })
      setSelectedId(r.exercise_id)
    },
    onError: (e: any) => notify(e.message),
  })
  const pushBatch = useMutation({
    mutationFn: async () => {
      if (!selectedId || !liveFile) throw new Error('Choose a batch file first')
      const fd = new FormData()
      fd.append('file', liveFile)
      return api.upload<LiveBatch>(`/live/exercises/${selectedId}/batch`, fd)
    },
    onSuccess: (r) => {
      notify(`Batch: ${r.rows_accepted} accepted, ${r.rows_rejected} rejected`)
      setLiveFile(null)
      qc.invalidateQueries({ queryKey: ['live-status', selectedId] })
      qc.invalidateQueries({ queryKey: ['exercise', selectedId] })
      qc.invalidateQueries({ queryKey: ['exercise-replay'] })
      qc.invalidateQueries({ queryKey: ['exercise-analysis', selectedId] })
      qc.invalidateQueries({ queryKey: ['exercise-coverage', selectedId] })
      qc.invalidateQueries({ queryKey: ['exercise-responses', selectedId] })
      qc.invalidateQueries({ queryKey: ['exercise-ttp', selectedId] })
    },
    onError: (e: any) => notify(e.message),
  })
  const stopLive = useMutation({
    mutationFn: () => api.post(`/live/exercises/${selectedId}/stop`),
    onSuccess: () => {
      notify('Live feed closed')
      qc.invalidateQueries({ queryKey: ['live-status', selectedId] })
      qc.invalidateQueries({ queryKey: ['exercises'] })
    },
    onError: (e: any) => notify(e.message),
  })

  const materialiseScenario = useMutation({
    mutationFn: () => api.post<ScenarioMaterialised>(
      `/scenarios/materialise?archetype=${scenarioArchetype}&steps=12`,
    ),
    onSuccess: (result) => {
      notify(`Created ${result.archetype} training exercise — ${result.tracks} tracks`)
      qc.invalidateQueries({ queryKey: ['exercises'] })
      setSelectedId(result.exercise_id)
    },
    onError: (e: any) => notify(e.message),
  })

  const runClassification = useMutation({
    mutationFn: () => api.post<ClassificationResult>(`/exercises/${selectedId}/classify`),
    onSuccess: (result) => {
      qc.invalidateQueries({ queryKey: ['exercise-classifications', selectedId] })
      qc.invalidateQueries({ queryKey: ['exercise-analysis', selectedId] })
      qc.invalidateQueries({ queryKey: ['audit'] })
      notify(`Classified ${result.track_count} track${result.track_count === 1 ? '' : 's'}`)
    },
    onError: (e: any) => notify(e.message),
  })

  // Playback advances the offset on a timer, not by re-requesting faster.
  useEffect(() => {
    if (!playing || duration <= 0) return
    const tick = 100
    const id = window.setInterval(() => {
      setOffset((prev) => {
        const next = prev + (tick / 1000) * speed
        if (next >= duration) {
          setPlaying(false)
          return duration
        }
        return next
      })
    }, tick)
    return () => window.clearInterval(id)
  }, [playing, duration, speed])

  // ---- map -------------------------------------------------------------
  // A callback ref, not a mount-once effect: the page renders a loading state before the
  // map container exists, so a `[]`-dependency effect would run while the ref is still
  // null and never retry. This was a blank-map bug; do not "simplify" it.
  const [mapHost, setMapHost] = useState<HTMLDivElement | null>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  const [mapReady, setMapReady] = useState(false)

  useEffect(() => {
    if (!mapHost || mapRef.current) return
    const map = new maplibregl.Map({
      container: mapHost,
      style: BASE_STYLE,
      center: [86.0, 20.1],
      zoom: 8,
      attributionControl: false,
      dragRotate: false,
    })
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
    map.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-right')
    map.on('load', () => setMapReady(true))
    mapRef.current = map
    return () => {
      map.remove()
      mapRef.current = null
      setMapReady(false)
    }
  }, [mapHost])

  // Install sources/layers once, then only update data on each frame.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !mapReady) return
    if (!map.getSource('tracks')) {
      map.addSource('tracks', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      map.addLayer({
        id: 'track-halo',
        type: 'circle',
        source: 'tracks',
        paint: {
          'circle-radius': 15,
          'circle-color': ['match', ['get', 'state'], 'stale', '#D5A13C', 'visible', '#5AA87A', '#62666D'],
          'circle-opacity': 0.13,
        },
      })
      map.addLayer({
        id: 'track-dot',
        type: 'circle',
        source: 'tracks',
        paint: {
          'circle-radius': 6,
          'circle-color': ['match', ['get', 'state'], 'stale', '#D5A13C', 'visible', '#5AA87A', '#62666D'],
          'circle-stroke-color': '#010102',
          'circle-stroke-width': 2,
          'circle-opacity': ['match', ['get', 'state'], 'not_yet_seen', 0.35, 1],
        },
      })
      map.on('click', 'track-dot', (e: any) => {
        const id = e.features?.[0]?.properties?.track_id
        if (id) setInspected(String(id))
      })
      map.on('mouseenter', 'track-dot', () => {
        map.getCanvas().style.cursor = 'pointer'
      })
      map.on('mouseleave', 'track-dot', () => {
        map.getCanvas().style.cursor = ''
      })
    }
    // §6.4 predicted track with an uncertainty cone; kept as a separate source so the
    // replay frame update never has to know about analysis.
    if (!map.getSource('coverage')) {
      map.addSource('coverage', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      map.addLayer({
        id: 'coverage-fill',
        type: 'circle',
        source: 'coverage',
        paint: { 'circle-radius': ['get', 'radius_px'], 'circle-color': '#4A7FB5', 'circle-opacity': 0.07 },
      })
      map.addLayer({
        id: 'coverage-edge',
        type: 'circle',
        source: 'coverage',
        paint: { 'circle-radius': ['get', 'radius_px'], 'circle-color': 'rgba(0,0,0,0)',
                 'circle-stroke-color': '#4A7FB5', 'circle-stroke-width': 1, 'circle-stroke-opacity': 0.35 },
      })
    }
    if (!map.getSource('prediction')) {
      map.addSource('prediction', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } })
      map.addLayer({
        id: 'prediction-line',
        type: 'line',
        source: 'prediction',
        paint: { 'line-color': '#D5A13C', 'line-width': 1, 'line-dasharray': [2, 2], 'line-opacity': 0.8 },
      })
      map.addLayer({
        id: 'prediction-cone',
        type: 'circle',
        source: 'prediction',
        paint: { 'circle-radius': ['get', 'radius_px'], 'circle-color': '#D5A13C', 'circle-opacity': 0.06 },
      })
    }
  }, [mapReady])

  // Update positions for the current frame.
  useEffect(() => {
    const map = mapRef.current
    if (!map || !mapReady || !replay.data) return
    const src = map.getSource('tracks') as maplibregl.GeoJSONSource | undefined
    if (!src) return
    const features = replay.data.tracks
      .filter((t) => t.latitude != null && t.longitude != null)
      .map((t) => ({
        type: 'Feature' as const,
        geometry: { type: 'Point' as const, coordinates: [t.longitude!, t.latitude!] },
        properties: {
          track_id: t.track_id,
          track_ref: t.track_ref,
          state: t.state,
          platform_class: t.platform_class,
        },
      }))
    src.setData({ type: 'FeatureCollection', features } as any)
  }, [replay.data, mapReady])

  // §11 coverage overlay: engagement radius per asset.
  const [showCoverage, setShowCoverage] = useState(true)
  useEffect(() => {
    const map = mapRef.current
    if (!map || !mapReady) return
    const src = map.getSource('coverage') as maplibregl.GeoJSONSource | undefined
    if (!src) return
    const features = (showCoverage ? (coverage.data?.assets ?? []) : []).map((a) => ({
      type: 'Feature' as const,
      geometry: { type: 'Point' as const, coordinates: [a.longitude, a.latitude] },
      properties: {
        ref: a.ref,
        // MapLibre circle radius is pixels; scale from metres with a soft cap.
        radius_px: Math.max(8, Math.min(180, a.engagement_radius_m / 500)),
      },
    }))
    src.setData({ type: 'FeatureCollection', features } as any)
  }, [coverage.data, showCoverage, mapReady])

  // §6.4 prediction overlay: dashed line of projected fixes + growing uncertainty circles.
  const [showPrediction, setShowPrediction] = useState(false)
  useEffect(() => {
    const map = mapRef.current
    if (!map || !mapReady) return
    const src = map.getSource('prediction') as maplibregl.GeoJSONSource | undefined
    if (!src) return
    const rows = showPrediction ? (analysis.data?.results ?? []) : []
    const lines: any[] = []
    const cones: any[] = []
    for (const row of rows) {
      if (!row.trajectory?.available || !row.trajectory.points.length) continue
      const coords: [number, number][] = [
        [row.trajectory.origin.longitude ?? 0, row.trajectory.origin.latitude ?? 0],
        ...row.trajectory.points.map((p) => [p.longitude, p.latitude] as [number, number]),
      ]
      lines.push({
        type: 'Feature', geometry: { type: 'LineString', coordinates: coords },
        properties: { track_ref: row.track_ref },
      })
      for (const p of row.trajectory.points) {
        cones.push({
          type: 'Feature', geometry: { type: 'Point', coordinates: [p.longitude, p.latitude] },
          properties: { radius_px: Math.max(2, Math.min(40, p.uncertainty_m / 2000)), t_s: p.t_s },
        })
      }
    }
    src.setData({ type: 'FeatureCollection', features: [...lines, ...cones] } as any)
  }, [analysis.data, showPrediction, mapReady])

  // Frame the exercise extent once per exercise, not on every frame (which would fight
  // the user's pan).
  const framedFor = useRef<string | null>(null)
  useEffect(() => {
    const map = mapRef.current
    if (!map || !mapReady || !replay.data || !selectedId) return
    if (framedFor.current === selectedId) return
    const coords = replay.data.tracks
      .filter((t) => t.latitude != null && t.longitude != null)
      .map((t) => [t.longitude!, t.latitude!] as [number, number])
    if (!coords.length) return
    if (!timeline.data?.tracks.length) return
    const lons = coords.map((c) => c[0])
    const lats = coords.map((c) => c[1])
    map.fitBounds(
      [
        [Math.min(...lons) - 0.15, Math.min(...lats) - 0.15],
        [Math.max(...lons) + 0.15, Math.max(...lats) + 0.15],
      ],
      { padding: { top: 40, bottom: 60, left: 60, right: 40 }, duration: 0, maxZoom: 11 },
    )
    framedFor.current = selectedId
  }, [replay.data, mapReady, selectedId, timeline.data])

  // ---- import ----------------------------------------------------------
  const importMutation = useMutation({
    mutationFn: async () => {
      if (!importFile) throw new Error('Choose a .csv or .json exercise file first')
      const fd = new FormData()
      fd.append('file', importFile)
      fd.append('name', importName || importFile.name)
      fd.append('code', importCode)
      fd.append('stale_after_s', String(importStale))
      fd.append('adapter', importAdapter)
      return api.upload<ImportResult>('/exercises', fd)
    },
    onSuccess: (r) => {
      setImportResult(r)
      notify(`Imported ${r.rows_accepted} observations across ${r.tracks} tracks`)
      qc.invalidateQueries({ queryKey: ['exercises'] })
      if (r.exercise_id) setSelectedId(r.exercise_id)
    },
    onError: (e: any) => notify(`Import failed: ${e.message}`),
  })

  // ---- finding capture -------------------------------------------------
  // A finding is written where the observation was seen. Sending the analyst to another
  // screen to write down what they just looked at is the friction that loses findings.
  const [selectedObsId, setSelectedObsId] = useState<string | null>(null)
  const [reviewId, setReviewId] = useState<string | null>(null)
  const [newReviewTitle, setNewReviewTitle] = useState('')
  const [findingTitle, setFindingTitle] = useState('')
  const [findingKind, setFindingKind] = useState<string>('evidence')
  const [findingConfidence, setFindingConfidence] = useState(0.6)
  const [findingError, setFindingError] = useState<string | null>(null)

  const reviews = useQuery({
    queryKey: ['reviews-for-exercise', selectedId],
    queryFn: () => api.get<Review[]>(`/reviews?exercise_id=${selectedId}`),
    enabled: !!selectedId && canWrite,
  })

  useEffect(() => {
    if (reviewId || !reviews.data) return
    if (reviews.data.length) setReviewId(reviews.data[0].id)
  }, [reviews.data, reviewId])

  const selected = exercises.data?.find((e) => e.id === selectedId)
  const inspectedTrack = replay.data?.tracks.find((t) => t.track_id === inspected)
  const observations = trackDetail.data?.observations ?? []

  // Default the cited fix to the latest one at or before the replay instant. That is the
  // observation the analyst is actually looking at, so it is the one a finding should cite.
  useEffect(() => {
    if (!observations.length) {
      setSelectedObsId(null)
      return
    }
    if (selectedObsId && observations.some((o) => o.id === selectedObsId)) return
    const at = replay.data?.at ? new Date(replay.data.at).getTime() : null
    let pick = observations[observations.length - 1]
    if (at != null) {
      const before = observations.filter((o) => new Date(o.observed_at).getTime() <= at)
      if (before.length) pick = before[before.length - 1]
    }
    setSelectedObsId(pick.id)
  }, [observations, replay.data?.at, selectedObsId])

  const selectedObs = observations.find((o) => o.id === selectedObsId) ?? null

  const createReview = useMutation({
    mutationFn: () =>
      api.post<Review>('/reviews', {
        title: newReviewTitle || `${selected?.code || selected?.name || 'Exercise'} review`,
        exercise_id: selectedId,
      }),
    onSuccess: (r) => {
      setReviewId(r.id)
      setNewReviewTitle('')
      qc.invalidateQueries({ queryKey: ['reviews-for-exercise', selectedId] })
      notify('Review opened for this exercise')
    },
    onError: (e: any) => setFindingError(e.message),
  })

  const addFinding = useMutation({
    mutationFn: () => {
      if (!reviewId) throw new Error('Open a review first')
      const asserting = ASSERTING.has(findingKind)
      return api.post(`/reviews/${reviewId}/findings`, {
        title: findingTitle,
        kind: findingKind,
        confidence: findingConfidence,
        evidence_refs:
          asserting && selectedObsId ? [{ kind: 'observation', id: selectedObsId }] : [],
      })
    },
    onSuccess: () => {
      setFindingTitle('')
      setFindingError(null)
      notify('Finding recorded against this review')
      qc.invalidateQueries({ queryKey: ['review', reviewId] })
      qc.invalidateQueries({ queryKey: ['reviews'] })
    },
    // The gate's message is the product explaining itself. Keep it on screen rather than
    // flashing it in a toast that disappears before it can be read.
    onError: (e: any) => setFindingError(e.message),
  })

  const downloadSummary = () => {
    if (!detail.data) return
    const blob = new Blob([JSON.stringify(detail.data, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${selected?.code || 'exercise'}-summary.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  if (exercises.isLoading) return <Spinner label="Loading exercises…" />
  if (exercises.error) return <ErrorBox error={exercises.error} />

  return (
    <Section
      title="Exercise replay"
      sub="Replay recorded observations, classify and analyse the air picture, and generate synthetic threat-manifestation scenarios for training. Prediction is an extrapolated baseline; engagement recommendations are not offered."
      actions={
        <div className="row gap6">
          <select
            className="input"
            style={{ width: 280 }}
            value={selectedId ?? ''}
            onChange={(e) => setSelectedId(e.target.value)}
            aria-label="Exercise"
          >
            {exercises.data?.map((e) => (
              <option key={e.id} value={e.id}>
                {e.code ? `${e.code} — ` : ''}
                {e.name}
              </option>
            ))}
          </select>
          {canWrite && (
            <button className="btn sm" onClick={() => setShowImport((v) => !v)}>
              {showImport ? 'Hide import' : 'Import exercise'}
            </button>
          )}
          {canWrite && (
            <button className="btn sm" onClick={() => setShowScenarios((v) => !v)}>
              {showScenarios ? 'Hide scenarios' : 'Scenarios'}
            </button>
          )}
          {canWrite && (
            <button className="btn sm" onClick={() => setShowLive((v) => !v)}>
              {showLive ? 'Hide live mode' : 'Live mode'}
            </button>
          )}
          <button className="btn sm" onClick={downloadSummary} disabled={!detail.data}>
            <IcDownload size={13} /> Summary
          </button>
        </div>
      }
    >
      {showImport && canWrite && (
        <Card title="Import an exercise file" style={{ marginBottom: 12 }}>
          <div className="grid g4">
            <div className="field">
              <span className="label">Exercise name</span>
              <input
                className="input"
                value={importName}
                onChange={(e) => setImportName(e.target.value)}
                placeholder="Coastal approach, 14 Mar"
              />
            </div>
            <div className="field">
              <span className="label">Code</span>
              <input
                className="input"
                value={importCode}
                onChange={(e) => setImportCode(e.target.value)}
                placeholder="EX-BRAVO"
              />
            </div>
            <div className="field">
              <span className="label">Stale after (seconds)</span>
              <input
                className="input"
                type="number"
                min={1}
                value={importStale}
                onChange={(e) => setImportStale(Number(e.target.value))}
              />
            </div>
            <div className="field">
              <span className="label">Source vector / adapter</span>
              <select
                className="input"
                value={importAdapter}
                onChange={(e) => setImportAdapter(e.target.value)}
                aria-label="Source vector adapter"
              >
                {(adapterRegistry.data?.adapters ?? [{ id: 'generic', description: 'Canonical position reports' }]).map((a) => (
                  <option key={a.id} value={a.id}>{a.id} — {a.description}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <span className="label">File (.csv or .json)</span>
              <input
                className="input"
                type="file"
                accept=".csv,.json"
                onChange={(e) => setImportFile(e.target.files?.[0] ?? null)}
              />
            </div>
          </div>
          <div className="row gap6" style={{ marginTop: 4 }}>
            <button
              className="btn sm primary"
              onClick={() => importMutation.mutate()}
              disabled={importMutation.isPending || !importFile}
            >
              {importMutation.isPending ? 'Importing…' : 'Import and open'}
            </button>
            <span className="tiny muted">Rows that cannot be read are reported, never silently dropped.</span>
          </div>
          {importResult && (
            <div className="stack gap4" style={{ marginTop: 12 }}>
              <div className="row gap6">
                <Badge tone="green">{importResult.rows_accepted} accepted</Badge>
                <Badge tone={importResult.rows_rejected ? 'amber' : 'neutral'}>
                  {importResult.rows_rejected} rejected
                </Badge>
                <Badge tone="neutral">{importResult.tracks} tracks</Badge>
              </div>
              {importResult.errors?.length > 0 && (
                <div className="tbl-wrap" style={{ maxHeight: 180 }}>
                  <table>
                    <thead>
                      <tr>
                        <th>Line</th>
                        <th>Reason</th>
                      </tr>
                    </thead>
                    <tbody>
                      {importResult.errors.map((e, i) => (
                        <tr key={i}>
                          <td className="mono tiny">{e.line}</td>
                          <td className="tiny">{e.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </Card>
      )}

      {showScenarios && canWrite && (
        <Card title="Threat manifestation scenarios" style={{ marginBottom: 12 }}>
          <div className="stack gap8">
            <div className="tiny muted">
              Synthetic training archetypes from the PS-1 threat spectrum. Materialising one creates
              a normal exercise through the same ingest path, so replay, classification, analysis,
              findings and review all work on it. Every generated row is labelled synthetic.
            </div>
            <div className="grid g4">
              <div className="field">
                <span className="label">Archetype</span>
                <select
                  className="input"
                  value={scenarioArchetype}
                  onChange={(e) => setScenarioArchetype(e.target.value)}
                  aria-label="Scenario archetype"
                >
                  {(scenarios.data?.scenarios ?? []).map((s) => (
                    <option key={s.archetype} value={s.archetype}>
                      {s.archetype.replace(/_/g, ' ')}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            <div className="tiny">
              {scenarios.data?.scenarios.find((s) => s.archetype === scenarioArchetype)?.description ?? '—'}
            </div>
            {scenarioPreview.data && (
              <div className="tiny muted">
                Preview: {scenarioPreview.data.track_count} tracks ·{' '}
                {scenarioPreview.data.observation_count} fixes · model {scenarioPreview.data.model}
              </div>
            )}
            <button
              className="btn sm primary"
              onClick={() => materialiseScenario.mutate()}
              disabled={materialiseScenario.isPending || !scenarioPreview.data}
            >
              {materialiseScenario.isPending ? 'Creating…' : 'Create training exercise'}
            </button>
          </div>
        </Card>
      )}

      {showLive && canWrite && (
        <Card title="Live operations mode" style={{ marginBottom: 12 }}>
          <div className="stack gap8">
            <div className="tiny muted">
              Push-driven synthetic live mode. Batches you supply are appended through the selected
              adapter and the same replay, classification, analysis, coverage and TTP engine runs on
              them. No external sensor or socket is connected — every response states that boundary.
            </div>

            {liveStatus.data?.status === 'live' ? (
              <div className="stack gap8">
                <div className="row gap6">
                  <Badge tone="green">live</Badge>
                  <Badge tone="neutral">{liveStatus.data.observation_count} fixes</Badge>
                  <Badge tone="neutral">{liveStatus.data.track_count} tracks</Badge>
                  <Badge tone="neutral">adapter {liveStatus.data.adapter}</Badge>
                </div>
                <div className="tiny muted">
                  Feed clock: {liveStatus.data.feed_clock ? fmtDate(liveStatus.data.feed_clock) : '— not started'}
                </div>
                <div className="row gap6">
                  <input
                    className="input"
                    type="file"
                    accept=".csv,.json"
                    onChange={(e) => setLiveFile(e.target.files?.[0] ?? null)}
                    aria-label="Live batch file"
                  />
                  <button
                    className="btn sm primary"
                    onClick={() => pushBatch.mutate()}
                    disabled={pushBatch.isPending || !liveFile}
                  >
                    {pushBatch.isPending ? 'Pushing…' : 'Push batch'}
                  </button>
                  <button
                    className="btn sm"
                    onClick={() => stopLive.mutate()}
                    disabled={stopLive.isPending}
                  >
                    Close feed
                  </button>
                </div>
                <div className="tiny muted">
                  Closing the feed keeps every row; the exercise stays fully replayable and analysable.
                </div>
              </div>
            ) : (
              <div className="row gap6">
                <input
                  className="input"
                  value={liveName}
                  onChange={(e) => setLiveName(e.target.value)}
                  placeholder="Live exercise name"
                  aria-label="Live exercise name"
                />
                <button
                  className="btn sm primary"
                  onClick={() => startLive.mutate()}
                  disabled={startLive.isPending || !liveName.trim()}
                >
                  {startLive.isPending ? 'Starting…' : 'Start live exercise'}
                </button>
              </div>
            )}
          </div>
        </Card>
      )}

      {!exercises.data?.length ? (
        <Empty>
          No exercises yet. Import a recorded exercise file to review it — the format is one row per
          position report with a track reference, timestamp, latitude and longitude.
        </Empty>
      ) : (
        <>
          <div className="grid g4" style={{ marginBottom: 12 }}>
            <KPI
              label="Tracks"
              value={detail.data?.track_count ?? '—'}
              meta={`${detail.data?.labelled_track_count ?? 0} with a supplied label`}
            />
            <KPI
              label="Observations"
              value={detail.data?.bounds?.observation_count ?? '—'}
              meta={`${duration ? fmtOffset(duration) : '—'} recorded`}
            />
            <KPI
              label="Longest gap"
              value={detail.data?.longest_gap_s ? `${detail.data.longest_gap_s}s` : '—'}
              meta="per track"
            />
            <KPI
              label="Stale threshold"
              value={`${selected?.stale_after_s ?? '—'}s`}
              meta="a fix older than this is shown as stale"
            />
          </div>

          <div className="grid g-2-1">
            <div className="stack gap12">
              <Card
                title="Replay"
                actions={
                  <div className="row gap6">
                    <Badge tone="neutral">{replay.data?.at ? fmtDate(replay.data.at) : '—'}</Badge>
                    {selected?.is_synthetic && <Badge tone="amber">synthetic</Badge>}
                  </div>
                }
                bodyStyle={{ padding: 0 }}
              >
                <div className="map-shell" style={{ height: 380, border: 'none', borderRadius: 0 }}>
                  <div ref={setMapHost} className="map-el" />
                  {!mapReady && (
                    <div
                      style={{
                        position: 'absolute',
                        inset: 0,
                        display: 'grid',
                        placeItems: 'center',
                        background: 'var(--canvas)',
                      }}
                    >
                      <Spinner label="Initialising replay map…" />
                    </div>
                  )}
                  <div className="map-legend">
                    <label className="row gap6 tiny" style={{ marginBottom: 6, cursor: 'pointer' }}>
                      <input
                        type="checkbox"
                        checked={showCoverage}
                        onChange={(e) => setShowCoverage(e.target.checked)}
                        aria-label="Show AD coverage"
                      />
                      AD coverage zones
                    </label>
                    <label className="row gap6 tiny" style={{ marginBottom: 6, cursor: 'pointer' }}>
                      <input
                        type="checkbox"
                        checked={showPrediction}
                        onChange={(e) => setShowPrediction(e.target.checked)}
                        aria-label="Show predicted tracks"
                      />
                      predicted tracks (± cone)
                    </label>
                    <div className="eyebrow" style={{ marginBottom: 4 }}>Track state</div>
                    <div className="legend-row">
                      <span className="legend-swatch" style={{ background: '#5AA87A' }} />
                      <span className="tiny">reporting</span>
                    </div>
                    <div className="legend-row">
                      <span className="legend-swatch" style={{ background: '#D5A13C' }} />
                      <span className="tiny">stale</span>
                    </div>
                    <div className="legend-row">
                      <span className="legend-swatch" style={{ background: '#62666D' }} />
                      <span className="tiny">not yet seen</span>
                    </div>
                  </div>
                </div>

                <div style={{ padding: '12px 14px', borderTop: '1px solid var(--line)' }}>
                  <div className="row between" style={{ marginBottom: 6 }}>
                    <div className="row gap6">
                      <button
                        className="btn sm primary"
                        onClick={() => setPlaying((v) => !v)}
                        disabled={duration <= 0}
                      >
                        {playing ? 'Pause' : 'Play'}
                      </button>
                      <button
                        className="btn sm"
                        onClick={() => {
                          setOffset(0)
                          setPlaying(false)
                        }}
                      >
                        Reset
                      </button>
                      <select
                        className="input"
                        style={{ width: 84 }}
                        value={speed}
                        onChange={(e) => setSpeed(Number(e.target.value))}
                        aria-label="Playback speed"
                      >
                        {[1, 2, 4, 8, 16].map((s) => (
                          <option key={s} value={s}>
                            {s}×
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="tiny mono muted">
                      {fmtOffset(offset)} / {fmtOffset(duration)}
                    </div>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={Math.max(1, Math.round(duration))}
                    value={Math.round(offset)}
                    onChange={(e) => {
                      setOffset(Number(e.target.value))
                      setPlaying(false)
                    }}
                    style={{ width: '100%' }}
                    aria-label="Replay position"
                  />
                  <div className="row gap6" style={{ marginTop: 8 }}>
                    <Badge tone="green">{replay.data?.counts.visible ?? 0} reporting</Badge>
                    <Badge tone="amber">{replay.data?.counts.stale ?? 0} stale</Badge>
                    <Badge tone="neutral">{replay.data?.counts.not_yet_seen ?? 0} not yet seen</Badge>
                  </div>
                </div>
              </Card>

              <Card
                title="Recording coverage"
                actions={<Badge tone="neutral">{timeline.data?.tracks.length ?? 0} tracks</Badge>}
              >
                {timeline.isLoading ? (
                  <Spinner />
                ) : !timeline.data?.duration_s ? (
                  <Empty>No observations in this exercise.</Empty>
                ) : (
                  <div className="stack gap8">
                    {timeline.data.tracks.map((t) => {
                      const d = timeline.data!.duration_s
                      return (
                        <div key={t.track_id}>
                          <div className="row between">
                            <span className="tiny mono">{t.track_ref}</span>
                            <span className="tiny muted">
                              {t.observation_count} fixes
                              {t.max_gap_s > 0 && ` · max gap ${t.max_gap_s}s`}
                            </span>
                          </div>
                          <div
                            className="coverage"
                            onClick={(e) => {
                              const box = e.currentTarget.getBoundingClientRect()
                              const ratio = (e.clientX - box.left) / box.width
                              setOffset(Math.max(0, Math.min(d, ratio * d)))
                              setPlaying(false)
                            }}
                            title="Click to jump to this instant"
                          >
                            {t.offsets_s.map((o, i) => (
                              <span
                                key={i}
                                className="coverage-tick"
                                style={{ left: `${(o / d) * 100}%` }}
                              />
                            ))}
                            <span className="coverage-head" style={{ left: `${(offset / d) * 100}%` }} />
                          </div>
                        </div>
                      )
                    })}
                    <div className="tiny muted">
                      Each tick is a recorded position report. A stretch longer than the exercise's normal
                      reporting interval is missing data, shown rather than interpolated.
                    </div>
                  </div>
                )}
              </Card>
            </div>

            <div className="stack gap12">
              <Card
                title="Tracks at this instant"
                actions={<Badge tone="neutral">{replay.data?.tracks.length ?? 0}</Badge>}
              >
                {replay.isLoading ? (
                  <Spinner />
                ) : (
                  <div className="stack gap4">
                    {replay.data?.tracks.map((t: TrackState) => (
                      <button
                        key={t.track_id}
                        className="row between"
                        onClick={() => setInspected(t.track_id)}
                        style={{
                          width: '100%',
                          padding: '7px 8px',
                          background: inspected === t.track_id ? 'var(--surface-3)' : 'transparent',
                          border: '1px solid ' + (inspected === t.track_id ? 'var(--line-2)' : 'transparent'),
                          borderRadius: 6,
                          textAlign: 'left',
                          cursor: 'pointer',
                          color: 'inherit',
                        }}
                      >
                        <span className="stack">
                          <span className="tiny mono" style={{ color: 'var(--ink)' }}>{t.track_ref}</span>
                          <span className="tiny muted">{t.label}</span>
                        </span>
                        <span className="stack" style={{ alignItems: 'flex-end', gap: 3 }}>
                          <Badge tone={STATE_TONE[t.state]}>{STATE_LABEL[t.state]}</Badge>
                          {t.age_s != null && (
                            <span className="tiny mono muted">last fix {Math.round(t.age_s)}s ago</span>
                          )}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </Card>

              <Card title="Track detail">
                {!inspected ? (
                  <Empty>Select a track to see its recorded history.</Empty>
                ) : trackDetail.isLoading ? (
                  <Spinner />
                ) : trackDetail.error ? (
                  <ErrorBox error={trackDetail.error} />
                ) : (
                  <div className="stack gap8">
                    <div className="row between">
                      <span className="mono tiny">{trackDetail.data?.track.track_ref}</span>
                      <Badge tone={inspectedTrack?.label_source === 'provided' ? 'blue' : 'neutral'}>
                        {inspectedTrack?.label_source === 'provided' ? 'label supplied' : 'no label'}
                      </Badge>
                    </div>
                    <dl className="kv">
                      <dt>Class</dt>
                      <dd>{trackDetail.data?.track.platform_class}</dd>
                      <dt>Fixes</dt>
                      <dd className="mono">{trackDetail.data?.observation_count}</dd>
                      <dt>First seen</dt>
                      <dd className="tiny">{fmtDate(observations[0]?.observed_at)}</dd>
                      <dt>Last seen</dt>
                      <dd className="tiny">{fmtDate(observations[observations.length - 1]?.observed_at)}</dd>
                    </dl>

                    {trackDetail.data?.gaps?.length ? (
                      <>
                        <div className="eyebrow">Irregular intervals</div>
                        <div className="stack gap4">
                          {trackDetail.data.gaps.slice(0, 6).map((g, i) => (
                            <div key={i} className="row between tiny">
                              <span className="mono muted">{g.gap_s}s</span>
                              <span className="muted">{fmtDate(g.from)}</span>
                            </div>
                          ))}
                        </div>
                        <div className="tiny muted">
                          Normal reporting interval is {trackDetail.data.typical_interval_s}s; longer stretches
                          are listed here.
                        </div>
                      </>
                    ) : null}

                    {inspectedTrack?.state === 'stale' && (
                      <div className="banner warn" style={{ fontSize: 11 }}>
                        The last fix for this track is older than the {selected?.stale_after_s}s threshold. The
                        position shown is where it was last recorded, not where it is now.
                      </div>
                    )}
                    {inspectedTrack?.state === 'not_yet_seen' && (
                      <div className="banner" style={{ fontSize: 11 }}>
                        This track had not reported yet at the selected instant.
                      </div>
                    )}

                    {/* ---- the fixes, so a finding can cite the one on screen ---- */}
                    <div className="hr" />
                    <div className="eyebrow">Recorded fixes</div>
                    <div
                      className="stack"
                      style={{ maxHeight: 180, overflowY: 'auto', gap: 2 }}
                    >
                      {observations.map((o) => {
                        const active = o.id === selectedObsId
                        return (
                          <button
                            key={o.id}
                            onClick={() => setSelectedObsId(o.id)}
                            className="row between"
                            style={{
                              width: '100%',
                              padding: '4px 6px',
                              background: active ? 'var(--surface-3)' : 'transparent',
                              border: '1px solid ' + (active ? 'var(--line-2)' : 'transparent'),
                              borderRadius: 5,
                              textAlign: 'left',
                              cursor: 'pointer',
                              color: 'inherit',
                            }}
                          >
                            <span className="tiny mono muted">
                              {new Date(o.observed_at).toISOString().slice(11, 19)}Z
                            </span>
                            <span className="tiny mono muted">
                              {o.latitude.toFixed(3)}, {o.longitude.toFixed(3)}
                            </span>
                          </button>
                        )
                      })}
                    </div>
                  </div>
                )}
              </Card>

              {/* ---- §6.5 / §11 coverage and decision-ready responses ---- */}
              <Card
                title="Decision-ready responses"
                actions={<Badge tone="neutral">{responses.data?.option_count ?? 0} options</Badge>}
              >
                <div className="stack gap8">
                  <div className="tiny muted">
                    Options matched to available AD assets and predicted engagement windows. Advisory
                    only — every option requires human authorisation; nothing is assigned or fired.
                  </div>
                  {responses.isLoading ? (
                    <Spinner />
                  ) : responses.error ? (
                    <ErrorBox error={responses.error} />
                  ) : !responses.data?.options.length ? (
                    <Empty>No threats to respond to.</Empty>
                  ) : (
                    <div className="stack gap8">
                      {responses.data.options.map((o) => (
                        <div key={o.track_id} className="stack gap2">
                          <div className="row between">
                            <span className="tiny mono">
                              #{o.priority} {o.track_ref}
                            </span>
                            <Badge tone={o.recommendation.status === 'respond' ? 'green' : 'amber'}>
                              {o.recommendation.status === 'respond'
                                ? `${o.recommendation.asset_ref} · ${Math.round(o.recommendation.expected_effectiveness * 100)}%`
                                : 'no coverage'}
                            </Badge>
                          </div>
                          {o.recommendation.window_s && (
                            <div className="tiny muted">
                              window {o.recommendation.window_s[0].toFixed(0)}–{o.recommendation.window_s[1].toFixed(0)}s
                            </div>
                          )}
                          <div className="tiny muted">{o.recommendation.rationale[0]}</div>
                          <div className="tiny muted">
                            {o.evidence_observation_ids.length} cited fixes · human authorisation required
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </Card>

              {/* ---- §6.3 / §6.4 analysis, risk and prediction ---- */}
              <Card
                title="Threat analysis"
                actions={<Badge tone="neutral">{analysis.data?.track_count ?? 0} ranked</Badge>}
              >
                <div className="stack gap8">
                  <div className="tiny muted">
                    Quantitative metrics, composite risk and intent hypotheses from recorded fixes.
                    Priority is risk-led. Prediction is linear extrapolation with an uncertainty cone —
                    it does not know a deliberate manoeuvre.
                  </div>
                  {analysis.isLoading ? (
                    <Spinner />
                  ) : analysis.error ? (
                    <ErrorBox error={analysis.error} />
                  ) : !analysis.data?.results.length ? (
                    <Empty>No tracks to analyse.</Empty>
                  ) : (
                    <div className="stack gap8">
                      <div className="tiny muted">
                        Reference point: {analysis.data.reference_point.latitude.toFixed(3)},{' '}
                        {analysis.data.reference_point.longitude.toFixed(3)} (
                        {analysis.data.reference_point.source}) · horizon {analysis.data.horizon_s}s ·{' '}
                        {analysis.data.results.length} tracks
                      </div>
                      {analysis.data.results.map((row) => (
                        <div key={row.track_id} className="stack gap2">
                          <div className="row between">
                            <span className="tiny mono">
                              #{row.priority} {row.track_ref}
                            </span>
                            <Badge tone={
                              row.risk.level === 'critical' || row.risk.level === 'high' ? 'red' :
                              row.risk.level === 'medium' ? 'amber' : 'neutral'
                            }>
                              {row.risk.level} · {row.risk.score}/100
                            </Badge>
                          </div>
                          <div className="tiny muted">
                            {row.predicted_class} · {row.metrics.derived_speed_mps} m/s ·{' '}
                            CPA {row.metrics.cpa_m.toFixed(0)} m in {row.metrics.time_to_cpa_s.toFixed(0)}s ·{' '}
                            {row.metrics.closing ? 'closing' : 'not closing'}
                          </div>
                          {row.intents.length > 0 && (
                            <div className="tiny muted">
                              intent: {row.intents.slice(0, 2)
                                .map((i) => `${i.intent} (${Math.round(i.weight * 100)}%)`).join(' · ')}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </Card>

              {/* ---- §13 TTP mapping and AD process compatibility ---- */}
              <Card
                title="TTP mapping"
                actions={<Badge tone="neutral">{ttp.data?.catalogue_size ?? 0} catalogue</Badge>}
              >
                <div className="stack gap8">
                  <div className="tiny muted">
                    Open exercise-grade tactics mapped from the analysed signals, with the AD process
                    phase and a human-authorised playbook. Advisory only; no automated action.
                  </div>
                  {ttp.isLoading ? (
                    <Spinner />
                  ) : ttp.error ? (
                    <ErrorBox error={ttp.error} />
                  ) : !ttp.data?.mappings.length ? (
                    <Empty>No tracks to map.</Empty>
                  ) : (
                    <div className="stack gap8">
                      {ttp.data.mappings.map((row) => (
                        <div key={row.track_id} className="stack gap2">
                          <div className="row between">
                            <span className="tiny mono">#{row.priority} {row.track_ref}</span>
                            <Badge tone={row.risk.level === 'high' || row.risk.level === 'critical' ? 'red' : 'neutral'}>
                              {row.mappings.length} TTP{row.mappings.length === 1 ? '' : 's'}
                            </Badge>
                          </div>
                          {row.mappings.length === 0 ? (
                            <div className="tiny muted">No tactic signature matched.</div>
                          ) : row.mappings.map((m) => (
                            <div key={m.id} className="stack gap2">
                              <div className="tiny">
                                <strong>{m.id} · {m.name}</strong> — {m.ad_phase}
                              </div>
                              <div className="tiny muted">Signals: {m.signals.join(', ')}</div>
                              <div className="tiny muted">
                                Playbook: {m.playbook[0]} · {m.evidence_observation_ids.length} cited fixes
                              </div>
                            </div>
                          ))}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </Card>

              {/* ---- §6.1 automated classification ---- */}
              <Card
                title="Threat classification"
                actions={
                  <Badge tone={classifications.data?.length ? 'blue' : 'neutral'}>
                    {classifications.data?.length ?? 0} assessed
                  </Badge>
                }
              >
                <div className="stack gap8">
                  <div className="tiny muted">
                    Automated assessment from recorded speed, altitude, turn rate, acceleration and climb
                    rate. Supplied labels stay supplied — inference is stored separately with evidence.
                  </div>
                  {canWrite && (
                    <button
                      className="btn sm primary"
                      onClick={() => runClassification.mutate()}
                      disabled={runClassification.isPending || !selectedId}
                    >
                      {runClassification.isPending ? 'Classifying…' : 'Classify all tracks'}
                    </button>
                  )}
                  {classifications.isLoading ? (
                    <Spinner />
                  ) : !classifications.data?.length ? (
                    <Empty>No assessments yet. Run classification to analyse this exercise.</Empty>
                  ) : (
                    <div className="stack gap4">
                      {classifications.data.map((c) => (
                        <div key={c.track_id} className="stack gap2">
                          <div className="row between">
                            <span className="tiny mono">{c.track_ref}</span>
                            <Badge tone={c.confidence >= 0.7 ? 'green' : c.confidence >= 0.4 ? 'amber' : 'neutral'}>
                              {c.predicted_class} · {Math.round(c.confidence * 100)}%
                            </Badge>
                          </div>
                          <div className="tiny muted">
                            supplied: {c.supplied_class || 'unknown'} · {c.method} ·{' '}
                            {c.evidence_observation_ids.length} cited fixes
                          </div>
                          <div className="tiny muted">
                            {c.ranking.slice(0, 3).map((r) => `${r.class} ${Math.round(r.score * 100)}%`).join(' · ')}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </Card>

              {/* ---- record a finding without leaving the recording ---- */}
              {inspected && (
                <Card
                  title="Record a finding"
                  actions={<Badge tone="neutral">{findingKind}</Badge>}
                >
                  {!canWrite ? (
                    <div className="tiny muted">Read-only: your role cannot record findings.</div>
                  ) : !reviewId ? (
                    <div className="stack gap8">
                      <div className="tiny muted">
                        This exercise has no review yet. A finding belongs to a review, so open one
                        first — it takes a title and nothing else.
                      </div>
                      <input
                        className="input"
                        value={newReviewTitle}
                        onChange={(e) => setNewReviewTitle(e.target.value)}
                        placeholder={`${selected?.code || 'Exercise'} review`}
                      />
                      <button
                        className="btn sm primary"
                        onClick={() => createReview.mutate()}
                        disabled={createReview.isPending}
                      >
                        <IcPlus size={13} /> {createReview.isPending ? 'Opening…' : 'Open review'}
                      </button>
                      {findingError && <div className="banner crit">{findingError}</div>}
                    </div>
                  ) : (
                    <div className="stack gap8">
                      <div className="row between">
                        <span className="tiny muted">
                          {reviews.data?.find((r) => r.id === reviewId)?.title ?? 'Review'}
                        </span>
                        <Link className="tiny" to={`/reviews/${reviewId}`} style={{ color: 'var(--accent)' }}>
                          Open review →
                        </Link>
                      </div>

                      <div className="field">
                        <span className="label">Statement</span>
                        <textarea
                          className="input"
                          value={findingTitle}
                          onChange={(e) => setFindingTitle(e.target.value)}
                          placeholder="What does the recording show here?"
                          rows={2}
                        />
                      </div>

                      <div className="grid g2" style={{ gap: 8 }}>
                        <div className="field" style={{ marginBottom: 0 }}>
                          <span className="label">Kind</span>
                          <select
                            className="input"
                            value={findingKind}
                            onChange={(e) => setFindingKind(e.target.value)}
                          >
                            {KINDS.map((k) => (
                              <option key={k} value={k}>
                                {k}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div className="field" style={{ marginBottom: 0 }}>
                          <span className="label">Confidence {findingConfidence.toFixed(2)}</span>
                          <input
                            type="range"
                            min={0}
                            max={1}
                            step={0.05}
                            value={findingConfidence}
                            onChange={(e) => setFindingConfidence(Number(e.target.value))}
                            style={{ width: '100%' }}
                          />
                        </div>
                      </div>

                      {/* The citation is pinned to the fix under inspection, and shown before
                          submit so the analyst can see exactly what the statement will rest on. */}
                      {ASSERTING.has(findingKind) ? (
                        selectedObs ? (
                          <div className="tiny mono muted">
                            citing {inspectedTrack?.track_ref} ·{' '}
                            {new Date(selectedObs.observed_at).toISOString().slice(11, 19)}Z ·{' '}
                            {selectedObs.latitude.toFixed(3)}, {selectedObs.longitude.toFixed(3)}
                          </div>
                        ) : (
                          <div className="banner warn" style={{ fontSize: 11 }}>
                            Select a recorded fix above. An evidence or conclusion finding must cite one.
                          </div>
                        )
                      ) : (
                        <div className="tiny muted">
                          Assumptions cite nothing and are marked as such in the report.
                        </div>
                      )}

                      <button
                        className="btn sm primary"
                        onClick={() => addFinding.mutate()}
                        disabled={
                          addFinding.isPending ||
                          !findingTitle.trim() ||
                          (ASSERTING.has(findingKind) && !selectedObsId)
                        }
                      >
                        {addFinding.isPending ? 'Recording…' : 'Record finding'}
                      </button>

                      {findingError && <div className="banner crit">{findingError}</div>}
                    </div>
                  )}
                </Card>
              )}

              {detail.data && (
                <Card title="Exercise record">
                  <dl className="kv">
                    <dt>Code</dt>
                    <dd className="mono">{detail.data.exercise.code || '—'}</dd>
                    <dt>Source file</dt>
                    <dd className="tiny">{detail.data.exercise.source_file || '—'}</dd>
                    <dt>Imported by</dt>
                    <dd className="tiny">{detail.data.exercise.created_by || '—'}</dd>
                    <dt>Window</dt>
                    <dd className="tiny">
                      {fmtDate(timeline.data?.start)} → {fmtDate(timeline.data?.end)}
                    </dd>
                  </dl>
                </Card>
              )}
            </div>
          </div>
        </>
      )}
    </Section>
  )
}
