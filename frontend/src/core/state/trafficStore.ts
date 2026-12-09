import { defineStore } from 'pinia'

import { API_BASE, WS_BASE } from '@/core/services/endpoints'
import { receive } from '@/core/state/trafficMotion'

// The traffic of the service of Loom, relayed by the backend on /ws/traffic:
// the latest frame of the aircraft and the state of the run.

export type LoomStatus = 'off' | 'unreachable' | 'refused' | 'ready'

export type Aircraft = {
  id: string
  lon: number
  lat: number
  state: 'loaded' | 'returning'
}

export type Packages = {
  released: number
  waiting: number
  in_flight: number
  delivered: number
  lost: number
}

// A droneport in the run: aircraft parked with no package assigned, aircraft
// based there and not lost, packages waiting for a flight from it.
export type DroneportCount = {
  ready: number
  fleet: number
  waiting: number
}

export type RunState = {
  mode?: 'idle' | 'running' | 'paused' | 'closed'
  time?: number
  rate_asked?: number
  rate_reached?: number
  packages?: Packages
  aircraft?: { active: number; lost: string[] }
  collisions?: number
  droneports?: Record<string, DroneportCount>
}

type TrafficMessage = {
  type: 'traffic'
  loom: LoomStatus
  detail: string
  session: string
  corridors: number
  seq: number | null
  time: number
  aircraft: Aircraft[]
  run: RunState
}

// The paces of a run. Real time: one simulated second for each real second.
// The last one asks for more than any machine reaches, so the run goes as fast
// as this machine simulates it; the panel shows the rate reached.
export const MAX_RATE = 1000

export const PACES = [
  { label: 'Real time', rate: 1 },
  { label: '2×', rate: 2 },
  { label: '5×', rate: 5 },
  { label: '10×', rate: 10 },
  { label: 'Max', rate: MAX_RATE },
]

let socket: WebSocket | null = null

export const useTrafficStore = defineStore('traffic', {
  state: () => ({
    connected: false,
    loom: 'off' as LoomStatus,
    detail: '',
    session: '',
    corridors: 0,
    time: 0,
    aircraft: [] as Aircraft[],
    run: {} as RunState,
    rate: 1,
    selected: null as string | null,
    selectedDroneport: null as { name: string; lon: number; lat: number } | null,
    busy: false,
    error: '',
  }),

  getters: {
    mode: (state): string => state.run.mode ?? 'idle',

    // What the badge says.
    badge: (state): { text: string; tone: string } => {
      if (state.loom === 'off') {
        return { text: 'Loom: off', tone: 'off' }
      }
      if (state.loom === 'unreachable') {
        return { text: 'Loom: not reachable', tone: 'bad' }
      }
      if (state.loom === 'refused') {
        return { text: 'Loom: network refused', tone: 'bad' }
      }
      const mode = state.run.mode ?? 'idle'
      if (mode === 'running') {
        return { text: 'Loom: running', tone: 'run' }
      }
      if (mode === 'paused') {
        return { text: 'Loom: paused', tone: 'pause' }
      }
      return { text: 'Loom: session ready', tone: 'ready' }
    },

    selectedAircraft: (state): Aircraft | undefined =>
      state.aircraft.find((aircraft) => aircraft.id === state.selected),
  },

  actions: {
    connect() {
      if (socket) {
        return
      }
      const open = () => {
        socket = new WebSocket(`${WS_BASE}/ws/traffic`)
        socket.onopen = () => {
          this.connected = true
        }
        socket.onmessage = (event) => {
          this.apply(JSON.parse(event.data) as TrafficMessage)
        }
        socket.onclose = () => {
          this.connected = false
          socket = null
          setTimeout(open, 2000)
        }
        socket.onerror = () => {
          this.connected = false
        }
      }
      open()
    },

    apply(message: TrafficMessage) {
      this.loom = message.loom
      this.detail = message.detail
      this.session = message.session
      this.corridors = message.corridors
      this.time = message.run?.time ?? message.time ?? 0
      if (message.seq !== null) {
        this.time = Math.max(message.time, this.time)
      }
      this.aircraft = message.aircraft
      this.run = message.run ?? {}
      // A page opened on a run that is running shows the pace of that run.
      if (!this.busy && this.run.mode === 'running' && this.run.rate_asked) {
        this.rate = this.run.rate_asked
      }
      receive(message.seq, message.time, message.aircraft, performance.now())
      if (this.run.mode === 'idle') {
        this.time = 0
      }
    },

    async command(kind: 'start' | 'pause' | 'reset') {
      this.busy = true
      this.error = ''
      try {
        const response = await fetch(`${API_BASE}/simulation/${kind}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: kind === 'start' ? JSON.stringify({ rate: this.rate }) : undefined,
        })
        const answer = await response.json()
        if (!response.ok) {
          this.error =
            typeof answer.detail === 'string' ? answer.detail : 'The command failed'
          return
        }
        this.run = answer.run ?? {}
        if (kind === 'reset') {
          this.selected = null
          this.selectedDroneport = null
        }
      } catch {
        this.error = 'The backend did not answer'
      } finally {
        this.busy = false
      }
    },

    async setRate(rate: number) {
      const running = this.run.mode === 'running'
      this.rate = rate
      // A running run takes the new rate at once: pause, then start again.
      if (running) {
        await this.command('pause')
        this.rate = rate
        await this.command('start')
      }
    },
  },
})
