// The motion of the aircraft between two frames of Loom.
//
// Loom sends positions a few times a second. Drawn as they arrive, the
// aircraft jump. Here each aircraft slides from where it is drawn to its
// newest position, during the time that separated the last two frames.
// Nothing is drawn ahead of the newest frame: no position is invented beyond
// what Loom computed.

export type Fix = {
  id: string
  lon: number
  lat: number
  state: 'loaded' | 'returning'
}

type Track = { from: Fix; to: Fix }

const SHORTEST_SPAN = 40 // ms
const LONGEST_SPAN = 2000 // ms: a longer silence is a stop, not a motion

let tracks = new Map<string, Track>()
let lastSeq: number | null = null
let arrived = 0
let span = 0

const along = (track: Track, share: number): Fix => ({
  ...track.to,
  lon: track.from.lon + (track.to.lon - track.from.lon) * share,
  lat: track.from.lat + (track.to.lat - track.from.lat) * share,
})

const share = (now: number): number =>
  span <= 0 ? 1 : Math.min(1, Math.max(0, (now - arrived) / span))

// The aircraft as they are drawn at the instant `now` (ms).
export function drawn(now: number): Fix[] {
  const at = share(now)
  return Array.from(tracks.values(), (track) => along(track, at))
}

// A message of the relay. `seq` is null when there is no frame, and repeats
// when only the state of the run changed. `moving` is false when the run is
// not running: the aircraft then stand on their newest position.
export function receive(
  seq: number | null,
  aircraft: Fix[],
  now: number,
  moving: boolean,
): void {
  if (seq === null) {
    tracks = new Map()
    lastSeq = null
    span = 0
    return
  }
  if (seq === lastSeq) {
    if (!moving) {
      settle()
    }
    return
  }
  const follows = lastSeq !== null && seq > lastSeq && moving
  const at = share(now)
  const next = new Map<string, Track>()
  for (const fix of aircraft) {
    const before = follows ? tracks.get(fix.id) : undefined
    next.set(fix.id, { from: before ? along(before, at) : fix, to: fix })
  }
  span = follows
    ? Math.min(LONGEST_SPAN, Math.max(SHORTEST_SPAN, now - arrived))
    : 0
  tracks = next
  arrived = now
  lastSeq = seq
}

function settle(): void {
  for (const track of tracks.values()) {
    track.from = track.to
  }
  span = 0
}
