/**
 * Single place where MapLibre is configured.
 *
 * MapLibre resolves its worker relative to the bundle, which does not survive Vite's
 * build hashing: the built app requested `/assets/maplibre-gl-worker.mjs` and got a 404,
 * so no map features rendered. Importing the worker with `?url` makes Vite emit it as a
 * hashed asset and hand back the correct URL.
 *
 * Import MapLibre from here, not from 'maplibre-gl' directly, so the worker URL is
 * always set before the first map is constructed.
 */
import * as maplibregl from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'

maplibregl.setWorkerUrl(workerUrl)

export * from 'maplibre-gl'
export default maplibregl
