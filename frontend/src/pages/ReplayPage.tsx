import { useEffect, useMemo, useRef, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import * as maplibregl from '../maplibre'
import 'maplibre-gl/dist/maplibre-gl.css'
import { api, fmtDate } from '../api'
import { Badge, Card, Empty, ErrorBox, KPI, Section, Spinner } from '../components/ui'
import { IcDownload, IcReport } from '../components/icons'
import { useUI } from '../store'

// Offline style, matching GeoPage: no external tiles or glyph requests.
const BASE_STYLE: maplibregl.StyleSpecification = {
  version: 8,
  name: 'VEGA Exercise Replay',
  sources: {},
  layers: [{ id: 'bg', type: 'background', paint: { 'background-color': '#0B1118' } }],
}

type TrackState = {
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
  heading_deg?: number | null
  sensor?: string
  confidence?: number
  observed_at: string | null
  age_s: number | null
}

type Replay = {
  at: string
  bounds: { start: string; end: string; observation_count: number }
  tracks: TrackState[]
  counts: { visible: number; stale: number; not_yet_seen: number }
}

type Timeline = {
  start: string
  end: string
  duration_s: number
  stale_after_s: number
  tracks: {
    track_id: string
    track_ref: string
    label: string
    platform_class: string
    label_source: string
    observation_count: number
    offsets_s: number[]
    max_gap_s: number
  }[]
}

type ScenarioRow = {
  id: string
  code: string
  name: string
  description: string
  status: string
  classification: string
  source_file: string
  is_synthetic: boolean
  stale_after_s: number
  created_by: string
  created_at: string
  track_count: number
}

const STATE_TONE: Record<string, string> = { visible: 'green', stale: 'amber', not_yet_seen: 'neutral' }
const STATE_LABEL: Record<string, string> = {
  visible: 'reporting',
  stale: 'stale',
  not_yet_seen: 'not yet seen',
}

const fmtOffset = (seconds: number) => {
  const s = Math.max(0, Math.round(seconds))
  const m = Math.floor(s / 60)
  return `${String(m).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}

export default function ReplayPage() {
  const qc = useQueryClient()
  const notify = useUI((s) => s.notify)

  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [offset, setOffset] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [speed, setSpeed] = useState(4)
  const [inspected, setInspected] = useState<string | null>(null)
  const [importName, setImportName] = useState('')
  const [importCode, setImportCode] = useState('')
  const [importStale, setImportStale] = useState(30)
  const [importFile, setImportFile] = useState<File | null>(null)
  const [importResult, setImportResult] = useState<any>(null)
  const [showImport, setShowImport] = useState(false)

  const scenarios = useQuery({
    queryKey: ['scenarios'],
    queryFn: () => api.get<ScenarioRow[]>('/scenarios'),
  })

  // Select the first exercise once the list arrives, so the screen is never blank.
  useEffect(() => {
    if (!selectedId && scenarios.data?.length) setSelectedId(scenarios.data[0].id)
  }, [scenarios.data, selectedId])

  const detail = useQuery({
    queryKey: ['scenario', selectedId],
    queryFn: () => api.get<any>(`/scenarios/${selectedId}`),
    enabled: !!selectedId,
  })

  const timeline = useQuery({
    queryKey: ['scenario-timeline', selectedId],
    queryFn: () => api.get<Timeline>(`/scenarios/${selectedId}/timeline`),
    enabled: !!selectedId,
  })

  const duration = timeline.data?.duration_s ?? 0
  const startMs = timeline.data ? new Date(timeline.data.start).getTime() : 0

  // Reset the scrubber when the exercise changes.
  useEffect(() => {
    setOffset(0)
    setQueryOffset(0)
    setPlaying(false)
    setInspected(null)
  }, [selectedId])

  // The scrubber moves at pointer speed; the API is polled at a fixed cadence so a
  // drag does not fire one request per pixel.
  const [queryOffset, setQueryOffset] = useState(0)
  useEffect(() => {
    const id = window.setTimeout(() => setQueryOffset(offset), 220)
    return () => window.clearTimeout(id)
  }, [offset])

  // The replay instant is derived from the offset, so the picture is a pure function
  // of (scenario, offset) — the same offset always yields the same frame.
  const atISO = useMemo(() => {
    if (!timeline.data) return undefined
    return new Date(startMs + queryOffset * 1000).toISOString()
  }, [timeline.data, startMs, queryOffset])

  const replay = useQuery({
    queryKey: ['scenario-replay', selectedId, atISO],
    queryFn: () => api.get<Replay>(`/scenarios/${selectedId}/replay?at=${encodeURIComponent(atISO!)}`),
    enabled: !!selectedId && !!atISO,
    // Scrubbing fires a request per position. Keeping the previous frame on screen
    // avoids flashing "0 reporting", which would state something false while loading.
    placeholderData: keepPreviousData,
  })

  const trackDetail = useQuery({
    queryKey: ['scenario-track', selectedId, inspected],
    queryFn: () => api.get<any>(`/scenarios/${selectedId}/tracks/${inspected}`),
    enabled: !!selectedId && !!inspected,
  })

  // Playback advances the offset on a timer, not by re-requesting faster.
  useEffect(() => {
    if (!playing || duration <= 0) return
    const tick = 100 // ms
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
  // A callback ref, not a mount-once effect: the page renders a loading state
  // before the map container exists, so a `[]`-dependency effect would run while
  // the ref is still null and never retry.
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
          'circle-color': ['match', ['get', 'state'], 'stale', '#D5A13C', 'visible', '#5AA87A', '#8298AE'],
          'circle-opacity': 0.14,
        },
      })
      map.addLayer({
        id: 'track-dot',
        type: 'circle',
        source: 'tracks',
        paint: {
          'circle-radius': 6,
          'circle-color': ['match', ['get', 'state'], 'stale', '#D5A13C', 'visible', '#5AA87A', '#8298AE'],
          'circle-stroke-color': '#0B1118',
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

  // Frame the exercise extent once per scenario, not on every frame (which would fight the user's pan).
  const framedFor = useRef<string | null>(null)
  useEffect(() => {
    const map = mapRef.current
    if (!map || !mapReady || !replay.data || !selectedId) return
    if (framedFor.current === selectedId) return
    const coords = replay.data.tracks
      .filter((t) => t.latitude != null && t.longitude != null)
      .map((t) => [t.longitude!, t.latitude!] as [number, number])
    if (!coords.length) return
    // Use the whole recording's extent, so the view does not jump as tracks appear.
    const timelineTracks = timeline.data?.tracks ?? []
    if (!timelineTracks.length) return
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
      return api.upload<any>('/scenarios', fd)
    },
    onSuccess: (r) => {
      setImportResult(r)
      notify(`Imported ${r.rows_accepted} observations across ${r.tracks} tracks`)
      qc.invalidateQueries({ queryKey: ['scenarios'] })
      if (r.scenario_id) setSelectedId(r.scenario_id)
    },
    onError: (e: any) => notify(`Import failed: ${e.message}`),
  })

  const selected = scenarios.data?.find((s) => s.id === selectedId)
  const inspectedTrack = replay.data?.tracks.find((t) => t.track_id === inspected)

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

  if (scenarios.isLoading) return <Spinner label="Loading exercises…" />
  if (scenarios.error) return <ErrorBox error={scenarios.error} />

  return (
    <Section
      title="Exercise replay"
      sub="Reconstruct what was recorded at any instant of an airspace exercise, and see where the recording is incomplete. This is after-action review of stored observations: it does not predict movement, identify intent, or recommend action."
      actions={
        <div className="row gap6">
          <select
            className="input"
            style={{ width: 300 }}
            value={selectedId ?? ''}
            onChange={(e) => setSelectedId(e.target.value)}
          >
            {scenarios.data?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.code ? `${s.code} — ` : ''}
                {s.name}
              </option>
            ))}
          </select>
          <button className="btn sm" onClick={() => setShowImport((v) => !v)}>
            {showImport ? 'Hide import' : 'Import exercise'}
          </button>
          <button className="btn sm" onClick={downloadSummary} disabled={!detail.data}>
            <IcDownload size={13} /> Summary
          </button>
        </div>
      }
    >
      {showImport && (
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
            <span className="tiny muted">
              Rows that cannot be read are reported, never silently dropped.
            </span>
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
                      {importResult.errors.map((e: any, i: number) => (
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

      {!scenarios.data?.length ? (
        <Empty>
          No exercises yet. Import a recorded exercise file to review it — the format is one row per
          position report with a track reference, timestamp, latitude and longitude.
        </Empty>
      ) : (
        <>
          <div className="grid g4" style={{ marginBottom: 12 }}>
            <KPI label="Tracks" value={detail.data?.track_count ?? '—'} meta={`${detail.data?.labelled_track_count ?? 0} with a supplied label`} />
            <KPI label="Observations" value={detail.data?.bounds?.observation_count ?? '—'} meta={`${duration ? fmtOffset(duration) : '—'} recorded`} />
            <KPI label="Longest gap" value={detail.data?.longest_gap_s ? `${detail.data.longest_gap_s}s` : '—'} meta="per track" />
            <KPI label="Stale threshold" value={`${selected?.stale_after_s ?? '—'}s`} meta="a fix older than this is shown as stale" />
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
                <div className="map-shell" style={{ height: 380, minHeight: 320, border: 'none', borderRadius: 0 }}>
                  <div ref={setMapHost} className="map-el" style={{ minHeight: 320 }} />
                  {!mapReady && (
                    <div
                      style={{
                        position: 'absolute',
                        inset: 0,
                        display: 'grid',
                        placeItems: 'center',
                        background: 'var(--bg)',
                      }}
                    >
                      <Spinner label="Initialising replay map…" />
                    </div>
                  )}
                  <div className="map-legend">
                    <div className="eyebrow" style={{ marginBottom: 5 }}>Track state</div>
                    <div className="legend-row">
                      <span className="legend-swatch" style={{ background: '#5AA87A' }} />
                      <span className="tiny">reporting</span>
                    </div>
                    <div className="legend-row">
                      <span className="legend-swatch" style={{ background: '#D5A13C' }} />
                      <span className="tiny">stale</span>
                    </div>
                    <div className="legend-row">
                      <span className="legend-swatch" style={{ background: '#8298AE' }} />
                      <span className="tiny">not yet seen</span>
                    </div>
                  </div>
                </div>

                {/* Scrubber */}
                <div style={{ padding: '12px 14px', borderTop: '1px solid var(--line)' }}>
                  <div className="row between" style={{ marginBottom: 6 }}>
                    <div className="row gap6">
                      <button className="btn sm primary" onClick={() => setPlaying((v) => !v)} disabled={duration <= 0}>
                        {playing ? 'Pause' : 'Play'}
                      </button>
                      <button className="btn sm" onClick={() => { setOffset(0); setPlaying(false) }}>Reset</button>
                      <select
                        className="input"
                        style={{ width: 88 }}
                        value={speed}
                        onChange={(e) => setSpeed(Number(e.target.value))}
                      >
                        {[1, 2, 4, 8, 16].map((s) => (
                          <option key={s} value={s}>{s}×</option>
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
                    onChange={(e) => { setOffset(Number(e.target.value)); setPlaying(false) }}
                    style={{ width: '100%', accentColor: 'var(--accent)' }}
                    aria-label="Replay position"
                  />
                  <div className="row gap6" style={{ marginTop: 8 }}>
                    <Badge tone="green">{replay.data?.counts.visible ?? 0} reporting</Badge>
                    <Badge tone="amber">{replay.data?.counts.stale ?? 0} stale</Badge>
                    <Badge tone="neutral">{replay.data?.counts.not_yet_seen ?? 0} not yet seen</Badge>
                  </div>
                </div>
              </Card>

              {/* Coverage strip: where the recording has holes */}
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
                            style={{
                              position: 'relative',
                              height: 14,
                              background: 'var(--panel-2)',
                              border: '1px solid var(--line)',
                              borderRadius: 2,
                              marginTop: 3,
                              overflow: 'hidden',
                              cursor: 'pointer',
                            }}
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
                                style={{
                                  position: 'absolute',
                                  left: `${(o / d) * 100}%`,
                                  top: 2,
                                  width: 2,
                                  height: 8,
                                  background: '#5FB3A1',
                                  opacity: 0.85,
                                }}
                              />
                            ))}
                            {/* current replay position */}
                            <span
                              style={{
                                position: 'absolute',
                                left: `${(offset / d) * 100}%`,
                                top: 0,
                                width: 1,
                                height: '100%',
                                background: 'var(--accent)',
                              }}
                            />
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
              <Card title="Tracks at this instant" actions={<Badge tone="neutral">{replay.data?.tracks.length ?? 0}</Badge>}>
                {replay.isLoading ? (
                  <Spinner />
                ) : (
                  <div className="stack gap4">
                    {replay.data?.tracks.map((t) => (
                      <button
                        key={t.track_id}
                        className="row between"
                        onClick={() => setInspected(t.track_id)}
                        style={{
                          width: '100%',
                          padding: '7px 8px',
                          background: inspected === t.track_id ? 'var(--panel-2)' : 'transparent',
                          border: '1px solid ' + (inspected === t.track_id ? 'var(--line-2)' : 'transparent'),
                          borderRadius: 3,
                          textAlign: 'left',
                          cursor: 'pointer',
                        }}
                      >
                        <span className="stack">
                          <span className="tiny mono" style={{ color: 'var(--text)' }}>{t.track_ref}</span>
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
                      <dd>{trackDetail.data?.observation_count}</dd>
                      <dt>First seen</dt>
                      <dd className="tiny">{fmtDate(trackDetail.data?.observations?.[0]?.observed_at)}</dd>
                      <dt>Last seen</dt>
                      <dd className="tiny">
                        {fmtDate(trackDetail.data?.observations?.[trackDetail.data.observations.length - 1]?.observed_at)}
                      </dd>
                    </dl>

                    {trackDetail.data?.gaps?.length > 0 && (
                      <>
                        <div className="eyebrow">Irregular intervals</div>
                        <div className="stack gap4">
                          {trackDetail.data.gaps.slice(0, 6).map((g: any, i: number) => (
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
                    )}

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
                  </div>
                )}
              </Card>

              {detail.data && (
                <Card title="Exercise record">
                  <dl className="kv">
                    <dt>Code</dt>
                    <dd className="mono">{detail.data.scenario.code || '—'}</dd>
                    <dt>Source file</dt>
                    <dd className="tiny">{detail.data.scenario.source_file || '—'}</dd>
                    <dt>Imported by</dt>
                    <dd className="tiny">{detail.data.scenario.created_by || '—'}</dd>
                    <dt>Window</dt>
                    <dd className="tiny">
                      {fmtDate(timeline.data?.start)} → {fmtDate(timeline.data?.end)}
                    </dd>
                  </dl>
                  <div className="hr" />
                  <button
                    className="btn sm"
                    style={{ width: '100%' }}
                    onClick={() =>
                      notify('Open Investigations to attach a reviewed finding citing this exercise.')
                    }
                  >
                    <IcReport size={13} /> Record a finding
                  </button>
                </Card>
              )}
            </div>
          </div>
        </>
      )}
    </Section>
  )
}
