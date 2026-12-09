<template>
  <div id="map"></div>
</template>

<script setup lang="ts">
import { MapboxOverlay } from '@deck.gl/mapbox'
import {
  ScatterplotLayer,
  PolygonLayer,
  IconLayer,
  PathLayer,
  TextLayer,
} from '@deck.gl/layers'
import { circle as turfCircle } from '@turf/turf'

import {
  onMounted,
  watch,
} from 'vue'
import maplibregl from 'maplibre-gl'

import 'maplibre-gl/dist/maplibre-gl.css'
import { useOperationalStore } from '@/core/state/operationalStore'
import { useRuntimeStore } from '@/core/state/runtimeStore'
import { useTrafficStore } from '@/core/state/trafficStore'
import type { Aircraft } from '@/core/state/trafficStore'
import { drawn } from '@/core/state/trafficMotion'
import { API_BASE } from '@/core/services/endpoints'

const operationalStore =
  useOperationalStore()

const trafficStore =
  useTrafficStore()

const runtimeStore =
  useRuntimeStore()

const OPERATIONAL_RANGE_KM = 10
const HELIPORT_RANGE_NM = 2
const NAUTICAL_MILE_TO_KM = 1.852
const OPERATIONAL_RANGE_STEPS = 64

type InfrastructureType =
  | 'droneport'
  | 'heliport'

// The icons decided on 2026-11-21. Places: an aircraft on a pad. Aircraft in
// flight: a quadcopter seen from above, full when it carries a package and
// hollow when it returns empty.
const droneportIcon =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='128' height='128' viewBox='0 0 48 48'%3E%3Ccircle cx='24' cy='24' r='22' fill='%238b5cf6'/%3E%3Ccircle cx='24' cy='24' r='16' fill='none' stroke='%23ffffff' stroke-width='2.5'/%3E%3Cpath d='M19 19l10 10M29 19L19 29' stroke='%23ffffff' stroke-width='2.5' stroke-linecap='round'/%3E%3Cg fill='%23ffffff'%3E%3Ccircle cx='18' cy='18' r='3.2'/%3E%3Ccircle cx='30' cy='18' r='3.2'/%3E%3Ccircle cx='18' cy='30' r='3.2'/%3E%3Ccircle cx='30' cy='30' r='3.2'/%3E%3C/g%3E%3C/svg%3E"

const heliportIcon =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='128' height='128' viewBox='0 0 48 48'%3E%3Ccircle cx='24' cy='24' r='22' fill='%23dc2626'/%3E%3Ccircle cx='24' cy='24' r='16' fill='none' stroke='%23ffffff' stroke-width='2.5'/%3E%3Cpath d='M14.5 16.5l19 9.5M33.5 16.5l-19 9.5' stroke='%23ffffff' stroke-width='2.2' stroke-linecap='round'/%3E%3Cellipse cx='24' cy='21.2' rx='3.8' ry='5.6' fill='%23ffffff'/%3E%3Cpath d='M24 26.5v7.5M21.2 34h5.6' stroke='%23ffffff' stroke-width='2.2' stroke-linecap='round'/%3E%3C/svg%3E"

const AIRCRAFT_ICON = {
  loaded:
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='128' height='128' viewBox='0 0 48 48'%3E%3Cpath d='M13 13l22 22M35 13L13 35' stroke='%2308111f' stroke-width='8' stroke-linecap='round'/%3E%3Cg fill='%2308111f' stroke='%2308111f' stroke-width='6'%3E%3Ccircle cx='13' cy='13' r='7'/%3E%3Ccircle cx='35' cy='13' r='7'/%3E%3Ccircle cx='13' cy='35' r='7'/%3E%3Ccircle cx='35' cy='35' r='7'/%3E%3C/g%3E%3Cpath d='M13 13l22 22M35 13L13 35' stroke='%23fde68a' stroke-width='4' stroke-linecap='round'/%3E%3Cg fill='%23fde68a' stroke='%23fde68a' stroke-width='3'%3E%3Ccircle cx='13' cy='13' r='7'/%3E%3Ccircle cx='35' cy='13' r='7'/%3E%3Ccircle cx='13' cy='35' r='7'/%3E%3Ccircle cx='35' cy='35' r='7'/%3E%3C/g%3E%3Crect x='18.5' y='18.5' width='11' height='11' rx='3' fill='%23fde68a'/%3E%3C/svg%3E",
  returning:
    "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='128' height='128' viewBox='0 0 48 48'%3E%3Cpath d='M13 13l22 22M35 13L13 35' stroke='%2308111f' stroke-width='8' stroke-linecap='round'/%3E%3Cg fill='%2308111f' stroke='%2308111f' stroke-width='6'%3E%3Ccircle cx='13' cy='13' r='7'/%3E%3Ccircle cx='35' cy='13' r='7'/%3E%3Ccircle cx='13' cy='35' r='7'/%3E%3Ccircle cx='35' cy='35' r='7'/%3E%3C/g%3E%3Cpath d='M13 13l22 22M35 13L13 35' stroke='%2393c5fd' stroke-width='4' stroke-linecap='round'/%3E%3Cg fill='%2308111f' stroke='%2393c5fd' stroke-width='3'%3E%3Ccircle cx='13' cy='13' r='7'/%3E%3Ccircle cx='35' cy='13' r='7'/%3E%3Ccircle cx='13' cy='35' r='7'/%3E%3Ccircle cx='35' cy='35' r='7'/%3E%3C/g%3E%3Crect x='18.5' y='18.5' width='11' height='11' rx='3' fill='%2393c5fd'/%3E%3C/svg%3E",
}

const INFRASTRUCTURE_STYLE = {
  droneport: {
    operationalRadiusKm:
      OPERATIONAL_RANGE_KM,

    fillColor:
      [139, 92, 246, 14],

    lineColor:
      [168, 85, 247, 110],

    pulseFillColor:
      [168, 85, 247],

    pulseLineColor:
      [216, 180, 255],

    icon:
      droneportIcon,
  },

  heliport: {
    operationalRadiusKm:
      HELIPORT_RANGE_NM * NAUTICAL_MILE_TO_KM,

    fillColor:
      [220, 38, 38, 18],

    lineColor:
      [239, 68, 68, 180],

    pulseFillColor:
      [220, 38, 38],

    pulseLineColor:
      [254, 202, 202],

    icon:
      heliportIcon,
  },
} as const

type InfrastructurePoint = {
  position: [number, number]
  type: InfrastructureType
  // The name Loom knows a droneport by: its place in the list of the scene.
  name: string
}

type DroneportLabel = {
  position: [number, number]
  text: string
}

type LayerVisibilityState = {
  droneports: boolean
  heliports: boolean
  routes: boolean
  corridors: boolean
  aircraft: boolean
}

type StraightCorridor = {
  path: [number, number][]
  crossesRestricted: boolean
}

const selectedInfrastructure = {
  position: null as [number, number] | null,
  type: null as InfrastructureType | null,
}

// The straight corridors, which Loom flies, are shown at first; the routes
// over the hexagons stay available in the layer panel.
const layerVisibility: LayerVisibilityState = {
  droneports: true,
  heliports: true,
  routes: false,
  corridors: true,
  aircraft: true,
}

const pulseAnimation = {
  phase: 0,
  lastTimestamp: 0,
}

const corridorAnimation = {
  phase: 0,
}
  const getStraightCorridorData = (): StraightCorridor[] => {
  const layer =
    runtimeStore.getLayer('corridors')

  if (!layer?.geojson?.features) {
    return []
  }

  return layer.geojson.features
    .filter((feature: any) => feature.geometry?.type === 'LineString')
    .map((feature: any) => ({
      path: (feature.geometry as GeoJSON.LineString)
        .coordinates as [number, number][],
      crossesRestricted: Boolean(feature.properties?.crosses_restricted),
    }))
}

  const getCorridorLayerData = () => {
  const layer =
    runtimeStore.getLayer('routes')

  //console.log(
  //  '[SkyWeaver] raw routes layer:',
  //  layer
  //)

  if (!layer?.geojson?.features) {
    //console.log(
     // '[SkyWeaver] routes layer missing or without features'
    //)
    return []
  }

  const lineFeatures = layer.geojson.features.filter((feature: any) => {
    return feature.geometry?.type === 'LineString'
  })

  //console.log(
   // '[SkyWeaver] route line features count:',
   // lineFeatures.length
  

  if (lineFeatures.length > 0) {
    console.log(
      '[SkyWeaver] first route feature:',
      lineFeatures[0]
    )

    console.log(
      '[SkyWeaver] first route coordinates sample:',
      (lineFeatures[0].geometry as GeoJSON.LineString).coordinates.slice(0, 5)
    )
  }

  return lineFeatures.map((feature: any) => ({
    path: (feature.geometry as GeoJSON.LineString).coordinates,
  }))
}

onMounted(() => {

  const map = new maplibregl.Map({
    container: 'map',

    style:
      'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json',

    center: [-43.1729, -22.9068],
    zoom: 9.8,

    pitch: 0,
    bearing: 0,

    pitchWithRotate: false,
    dragRotate: true,
    touchPitch: false,

    attributionControl: false,
    maxPitch: 0,
  })

  map.on('style.load', () => {
    ;(map as any).setProjection({
      type: 'mercator',
    })
  })

  map.addControl(
    new maplibregl.NavigationControl({
      visualizePitch: false,
      showCompass: false,
    }),
    'bottom-right'
  )

  const readPointLayer = (
    layerId: string,
    type: InfrastructurePoint['type'],
  ): InfrastructurePoint[] => {
    const layer =
      runtimeStore.getLayer(layerId)

    if (!layer?.geojson?.features) {
      return []
    }

    return layer.geojson.features
      .filter((feature: any) => {
        return feature.geometry?.type === 'Point'
      })
      .map((feature: any, index: number) => ({
        position: feature.geometry.coordinates as [number, number],
        type,
        name: type === 'droneport' ? `D${index}` : `H${index}`,
      }))
  }

  const getInfrastructureLayerData = (): InfrastructurePoint[] => {
    const droneports =
      layerVisibility.droneports
        ? readPointLayer('vertiports', 'droneport')
        : []

    const heliports =
      layerVisibility.heliports
        ? readPointLayer('heliports', 'heliport')
        : []

    return [
      ...droneports,
      ...heliports,
    ]
  }

  const buildOperationalRangeFeatures = () => {
    return getInfrastructureLayerData()
      .map((point) => {
        const radiusKm =
          INFRASTRUCTURE_STYLE[
            point.type
          ].operationalRadiusKm

        const polygon = turfCircle(
          point.position,
          radiusKm,
          {
            steps: OPERATIONAL_RANGE_STEPS,
            units: 'kilometers',
          }
        )

        return {
          polygon:
            polygon.geometry.coordinates[0],

          type: point.type,

          radiusKm,
        }
      })
  }

  const buildLayers = () => {
    const shouldRenderOperationalRanges = true

    const infrastructurePoints =
      getInfrastructureLayerData()

    // A backend without straight corridors still shows its routes.
    const straightCorridors =
      layerVisibility.corridors
        ? getStraightCorridorData()
        : []

    const showRoutes =
      layerVisibility.routes ||
      runtimeStore.getLayer('corridors') === undefined

    const corridorPaths =
      showRoutes
        ? getCorridorLayerData()
        : []

    const aircraft: Aircraft[] =
      layerVisibility.aircraft
        ? drawn(performance.now())
        : []

    const counts =
      trafficStore.run.droneports ?? {}

    const droneportLabels: DroneportLabel[] =
      infrastructurePoints
        .filter((point) => point.type === 'droneport' && counts[point.name])
        .map((point) => {
          const count = counts[point.name]
          return {
            position: point.position,
            text: `${count.ready}/${count.fleet} · ${count.waiting}`,
          }
        })

    const operationalRangePolygons =
      buildOperationalRangeFeatures()

    const pulseData =
      selectedInfrastructure.position &&
      selectedInfrastructure.type
        ? [{
            position:
              selectedInfrastructure.position,

            type:
              selectedInfrastructure.type,
          }]
        : []

    return [
      new PathLayer<any>({
        id: 'corridor-background',

        data: corridorPaths,

        getPath: (d: any) => d.path,

        getColor: [34, 211, 238, 42],

        widthUnits: 'pixels',

        getWidth: 10,

        rounded: true,
        capRounded: true,
        jointRounded: true,

        opacity: 0.18,

        pickable: false,
      }),

      new PathLayer<any>({
        id: 'corridor-flow',

        data: corridorPaths,

        getPath: (d: any) => {
          const path = d.path

          if (!Array.isArray(path) || path.length < 2) {
            return path
          }

          const animationOffset =
            corridorAnimation.phase % path.length

          return [
            ...path.slice(animationOffset),
            ...path.slice(0, animationOffset),
          ]
        },

        getColor: [103, 232, 249, 220],

        widthUnits: 'pixels',

        getWidth: 3.2,

        rounded: true,
        capRounded: true,
        jointRounded: true,

        opacity: 0.95,

        pickable: false,

        updateTriggers: {
          getPath: corridorAnimation.phase,
        },
      }),
      new PathLayer<StraightCorridor>({
        id: 'straight-corridors',

        data: straightCorridors,

        getPath: (d) => d.path,

        // Amber: the segment passes over a restricted cell.
        getColor: (d) =>
          d.crossesRestricted
            ? [251, 191, 36, 230]
            : [103, 232, 249, 230],

        widthUnits: 'pixels',

        getWidth: 2.5,

        capRounded: true,

        pickable: false,
      }),

      ...(shouldRenderOperationalRanges
        ? [
            new PolygonLayer<any>({
              id: 'droneports-range',

              data: operationalRangePolygons,

              getPolygon: (d: any) => d.polygon,

              filled: true,

              stroked: true,

              getFillColor: (d: {
                type: InfrastructureType
              }) => {
                return INFRASTRUCTURE_STYLE[
                  d.type
                ].fillColor
              },

              getLineColor: (d: {
                type: InfrastructureType
              }) => {
                return INFRASTRUCTURE_STYLE[
                  d.type
                ].lineColor
              },

              getLineWidth: 2,

              lineWidthUnits: 'pixels',

              opacity: 0.10,

              pickable: false,
            }),
          ]
        : []),

      new IconLayer<any>({
        id: 'vertiport-icons',

        data: infrastructurePoints,

        pickable: true,

        onClick: (info: any) => {
          if (!info.object) {
            return
          }

          selectedInfrastructure.position =
            info.object.position

          selectedInfrastructure.type =
            info.object.type

          // The inspector shows the droneport that was clicked.
          trafficStore.selected = null
          trafficStore.selectedDroneport =
            info.object.type === 'droneport'
              ? {
                  name: info.object.name,
                  lon: info.object.position[0],
                  lat: info.object.position[1],
                }
              : null

          pulseAnimation.phase = 0

          overlay.setProps({
            layers: buildLayers(),
          })
        },

        getPosition: (d: InfrastructurePoint) => d.position,

        getIcon: (d: InfrastructurePoint) => ({
          url:
            INFRASTRUCTURE_STYLE[
              d.type
            ].icon,

          width: 128,
          height: 128,
          anchorY: 64,
        }),

        getSize: () => 42,

        sizeUnits: 'pixels',

        sizeMinPixels: 34,
      }),

      new ScatterplotLayer<any>({
        id: 'vertiport-pulse',

        data: pulseData,

        getPosition: (d: any) => d.position,

        radiusUnits: 'meters',

        stroked: true,

        filled: true,

        lineWidthUnits: 'pixels',

        getLineWidth: 2,

        lineWidthMinPixels: 1,

        getRadius: (d: {
          type: InfrastructureType
        }) => {
          const phase = pulseAnimation.phase % 220

          const operationalRadiusMeters =
            INFRASTRUCTURE_STYLE[
              d.type
            ].operationalRadiusKm * 1000

          const minRadius = 400

          const maxRadius =
            operationalRadiusMeters * 0.995

          const normalized = phase / 220

          return (
            minRadius +
            normalized * (maxRadius - minRadius)
          )
        },

        getFillColor: (d: {
          type: InfrastructureType
        }) => {
          const phase = pulseAnimation.phase % 220

          const normalized = phase / 220

          const alpha = Math.max(0, 52 * (1 - normalized))

          const baseColor =
            INFRASTRUCTURE_STYLE[
              d.type
            ].pulseFillColor

          return [
            baseColor[0],
            baseColor[1],
            baseColor[2],
            alpha,
          ]
        },

        getLineColor: (d: {
          type: InfrastructureType
        }) => {
          const phase = pulseAnimation.phase % 220

          const normalized = phase / 220

          const alpha = Math.max(0, 255 * (1 - normalized))

          const baseColor =
            INFRASTRUCTURE_STYLE[
              d.type
            ].pulseLineColor

          return [
            baseColor[0],
            baseColor[1],
            baseColor[2],
            alpha,
          ]
        },

        opacity: 1,
        radiusMinPixels: 12,
        radiusMaxPixels: 900,

        updateTriggers: {
          getRadius: pulseAnimation.phase,
          getFillColor: pulseAnimation.phase,
          getLineColor: pulseAnimation.phase,
        },
        pickable: false,
      }),

      new IconLayer<Aircraft>({
        id: 'aircraft',

        data: aircraft,

        getPosition: (d) => [d.lon, d.lat],

        getIcon: (d) => ({
          id: d.state,
          url: AIRCRAFT_ICON[d.state],
          width: 128,
          height: 128,
        }),

        sizeUnits: 'pixels',

        getSize: (d) =>
          d.id === trafficStore.selected ? 34 : 24,

        pickable: true,

        onClick: (info: any) => {
          trafficStore.selected =
            info.object ? info.object.id : null
          trafficStore.selectedDroneport = null
        },

        updateTriggers: {
          getSize: trafficStore.selected,
        },
      }),

      // Over each droneport of the run: aircraft ready / aircraft based
      // there, then the packages waiting.
      new TextLayer<DroneportLabel>({
        id: 'droneport-counts',

        data: droneportLabels,

        getPosition: (d) => d.position,

        getText: (d) => d.text,

        getSize: 13,

        sizeUnits: 'pixels',

        getColor: [243, 247, 251, 255],

        getPixelOffset: [0, -34],

        fontFamily: 'Inter, system-ui, sans-serif',

        fontWeight: 600,

        characterSet: 'auto',

        background: true,

        getBackgroundColor: [8, 17, 31, 215],

        backgroundPadding: [6, 3],

        getBorderColor: [168, 85, 247, 200],

        getBorderWidth: 1,

        pickable: false,
      }),

      new ScatterplotLayer({
        id: 'droneports',

        data: infrastructurePoints,

        getPosition: (d: InfrastructurePoint) => d.position,

        getRadius: 8,

        radiusUnits: 'meters',

        getFillColor: [192, 132, 252, 0],

        stroked: false,

        opacity: 1,

        // Not pickable: it lies over the icons, has no handler, and took the
        // click that opens the window of a droneport.
        pickable: false,
      }),
    ]
  }

  const overlay = new MapboxOverlay({
    interleaved: true,
    layers: buildLayers(),
  })

  const animatePulse = (timestamp = 0) => {

    if (!pulseAnimation.lastTimestamp) {
      pulseAnimation.lastTimestamp = timestamp
    }

    const delta =
      timestamp - pulseAnimation.lastTimestamp

    if (delta > 10) {
      pulseAnimation.phase += 2
      //corridorAnimation.phase += 0.02

      pulseAnimation.lastTimestamp = timestamp

      overlay.setProps({
        layers: buildLayers(),
      })

      map.triggerRepaint()
    }

    requestAnimationFrame(animatePulse)
  }

  animatePulse()

  map.addControl(overlay)

  const canvas = map.getCanvas()

  // The view that holds every droneport, clear of the side panel.
  const fitNetwork = (duration: number): boolean => {
    const points =
      readPointLayer('vertiports', 'droneport')

    if (points.length < 2) {
      return false
    }

    const bounds = new maplibregl.LngLatBounds()

    points.forEach((point) => bounds.extend(point.position))

    const wide = window.innerWidth > 760

    map.fitBounds(bounds, {
      padding: {
        left: wide ? 420 : 40,
        right: wide ? 120 : 40,
        top: 120,
        bottom: wide ? 100 : 420,
      },
      duration,
    })

    return true
  }

  let fitted = false

  window.addEventListener(
    'skyweaver-focus-domain',
    () => {

      if (fitNetwork(1600)) {
        return
      }

      map.easeTo({
        center: [-43.1729, -22.9068],
        zoom: 9.8,

        pitch: 0,
        bearing: 0,

        duration: 2200,

        easing: (t) => t * (2 - t),
      })
    }
  )

  window.addEventListener(
    'skyweaver-layer-visibility-change',
    ((event: any) => {

      const detail = event.detail

      if (!detail) {
        return
      }

      if (typeof detail.droneports === 'boolean') {
        layerVisibility.droneports =
          detail.droneports
      }

      if (typeof detail.heliports === 'boolean') {
        layerVisibility.heliports =
          detail.heliports
      }

      for (const key of ['routes', 'corridors', 'aircraft'] as const) {
        if (typeof detail[key] === 'boolean') {
          layerVisibility[key] = detail[key]
        }
      }

      overlay.setProps({
        layers: buildLayers(),
      })

      map.triggerRepaint()
    }) as EventListener
  )

  watch(
  () => runtimeStore.scene,
  (scene) => {
    console.log(
      '[SkyWeaver] scene layers:',
      scene.layers.map((layer) => ({
        id: layer.id,
        geometry_type: layer.geometry_type,
        features:
          layer.geojson?.features?.length ?? 0,
      }))
    )

    const routesLayer =
      scene.layers.find((layer) => layer.id === 'routes')

    console.log(
      '[SkyWeaver] routes layer from store:',
      routesLayer
    )

    overlay.setProps({
      layers: buildLayers(),
    })

    map.triggerRepaint()

    // The first scene sets the view on the network.
    if (!fitted) {
      fitted = fitNetwork(0)
    }
  },
  {
    deep: true,
  }
)

  // For the checks of the page (tools/check_first_flight.mjs): the map and
  // the aircraft as drawn.
  ;(window as any).skyweaverDebug = { map, drawn, overlay }

  // The window of a droneport: opened by a click on its icon, anchored to it
  // on the map, and kept up to date with the counts of the run.
  const droneportWindow = new maplibregl.Popup({
    className: 'droneport-window',
    closeButton: true,
    closeOnClick: false,
    offset: 30,
    maxWidth: '280px',
  })

  droneportWindow.on('close', () => {
    trafficStore.selectedDroneport = null
  })

  const row = (label: string, value: string | number) =>
    `<div class="dw-row"><span>${label}</span><b>${value}</b></div>`

  watch(
    () => [trafficStore.selectedDroneport, trafficStore.run.droneports] as const,
    ([selected, counts]) => {
      if (!selected) {
        if (droneportWindow.isOpen()) {
          droneportWindow.remove()
        }
        return
      }
      const count = counts?.[selected.name]
      const body = count
        ? row('Aircraft ready', `${count.ready} of ${count.fleet}`) +
          row('Away or assigned', count.fleet - count.ready) +
          row('Packages waiting', count.waiting)
        : '<p class="dw-note">Not in the network of the run: no corridor reaches it.</p>'
      droneportWindow
        .setLngLat([selected.lon, selected.lat])
        .setHTML(
          `<div class="dw-kicker">Droneport</div>` +
            `<div class="dw-title">${selected.name}</div>` +
            body +
            `<div class="dw-position">${selected.lat.toFixed(5)}, ${selected.lon.toFixed(5)}</div>`,
        )
      if (!droneportWindow.isOpen()) {
        droneportWindow.addTo(map)
      }
    },
    { deep: true },
  )

  map.on('click', async (event) => {

    if (operationalStore.activeTool === 'droneport') {

      const response = await fetch(
        `${API_BASE}/intent/add-vertiport`,
        {
          method: 'POST',

          headers: {
            'Content-Type': 'application/json',
          },

          body: JSON.stringify({
            latitude: event.lngLat.lat,
            longitude: event.lngLat.lng,
          }),
        }
      )

      await response.json()

      if (!response.ok) {
        console.error(
          '[SkyWeaver] Failed to create vertiport'
        )

        return
      }

      operationalStore.activeTool = null

      canvas.style.cursor = ''
    }
  })

  map.on('mousemove', (event) => {

    const lat = event.lngLat.lat
    const lng = event.lngLat.lng

   window.dispatchEvent(
  new CustomEvent(
    'skyweaver-mouse-position',
    {
      detail: {
        lat,
        lng,
      },
    }
  )
)
  })
})
</script>

<style scoped>

#map {
  position: absolute;

  inset: 0;
}

:deep(.skyweaver-layer-hidden) {
  opacity: 0.35;
}

:deep(.droneport-window .maplibregl-popup-content) {
  min-width: 210px;
  padding: 14px 16px 12px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-lg);
  background: var(--bg-strong);
  backdrop-filter: var(--blur-panel);
  box-shadow: var(--shadow-panel);
  color: var(--text-primary);
  font: inherit;
}

:deep(.droneport-window .maplibregl-popup-tip) {
  border-top-color: var(--bg-strong);
  border-bottom-color: var(--bg-strong);
}

:deep(.droneport-window .maplibregl-popup-close-button) {
  right: 6px;
  top: 4px;
  color: var(--text-secondary);
  font-size: 18px;
}

:deep(.droneport-window .dw-kicker) {
  font-size: 10.5px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: #c4b5fd;
}

:deep(.droneport-window .dw-title) {
  margin: 2px 0 10px;
  font-size: 18px;
  font-weight: 600;
}

:deep(.droneport-window .dw-row) {
  display: flex;
  justify-content: space-between;
  gap: 18px;
  padding: 5px 0;
  border-top: 1px solid var(--border-soft);
  font-size: 13px;
  color: var(--text-secondary);
}

:deep(.droneport-window .dw-row b) {
  color: var(--text-primary);
  font-variant-numeric: tabular-nums;
}

:deep(.droneport-window .dw-note) {
  margin: 0;
  font-size: 12.5px;
  color: var(--text-secondary);
}

:deep(.droneport-window .dw-position) {
  margin-top: 8px;
  font-size: 11.5px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}
</style>