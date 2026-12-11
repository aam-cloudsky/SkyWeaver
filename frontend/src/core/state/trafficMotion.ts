// The motion of the aircraft between the frames of Loom.
//
// Loom sends positions a few times a second, each with its simulated time.
// Drawn as they arrive, the aircraft jump; drawn from one frame to the next as
// fast as possible, they move and stop. Here the frames are kept in a short
// queue and a playhead runs through them a little behind the newest one, at
// the pace the frames themselves show. The picture is late by about two
// frames, and it is continuous. Nothing is drawn ahead of the newest frame: no
// position is invented beyond what Loom computed.

export type Fix = {
  id: string
  lon: number
  lat: number
  state: 'loaded' | 'returning'
}

type Frame = { time: number; at: number; fixes: Map<string, Fix> }

const KEPT = 8 // frames
const BEHIND = 2 // the playhead aims at this many frame periods behind the newest
const SILENCE = 3000 // ms without a frame: the pace is measured again

let frames: Frame[] = []
let lastSeq: number | null = null
let playhead = 0 // simulated seconds
let pace = 0 // simulated seconds for each real millisecond
let period = 0 // simulated seconds between the last two frames
let lastDraw = 0 // ms

function clear(): void {
  frames = []
  lastSeq = null
  playhead = 0
  pace = 0
  period = 0
  lastDraw = 0
}

// A message of the relay. `seq` is null when there is no frame, and repeats
// when only the state of the run changed. `time` is the simulated time of the
// frame, `now` the real time of its arrival (ms).
export function receive(
  seq: number | null,
  time: number,
  aircraft: Fix[],
  now: number,
): void {
  if (seq === null) {
    clear()
    return
  }
  if (seq === lastSeq) {
    return
  }
  const newest = frames[frames.length - 1]
  lastSeq = seq
  if (newest && time === newest.time) {
    // The same instant again (a new subscription, a pause): the newest
    // positions are replaced and the motion goes on.
    newest.fixes = new Map(aircraft.map((fix) => [fix.id, fix]))
    return
  }
  if (newest && time < newest.time) {
    clear() // a reset: the frames start again
    lastSeq = seq
  }
  const before = frames[frames.length - 1]
  if (before && now - before.at >= SILENCE) {
    // After a pause the run resumes: draw from the frame before the silence.
    frames = [before]
    before.at = now
    playhead = before.time
    pace = 0
  }
  if (!before) {
    playhead = time
  }
  frames.push({ time, at: now, fixes: new Map(aircraft.map((fix) => [fix.id, fix])) })
  if (frames.length > KEPT) {
    frames.shift()
  }
  // The pace over all the frames kept: one late frame changes it little.
  const oldest = frames[0]
  if (frames.length > 1 && now > oldest.at) {
    pace = (time - oldest.time) / (now - oldest.at)
    period = (time - oldest.time) / (frames.length - 1)
  }
}

function advance(now: number): void {
  const elapsed = lastDraw > 0 ? Math.max(0, now - lastDraw) : 0
  lastDraw = now
  const newest = frames[frames.length - 1]
  if (!newest || pace <= 0 || period <= 0) {
    return
  }
  // Faster when too far behind the newest frame, slower when too close: the
  // playhead never waits for a frame and never falls far behind.
  const behind = (newest.time - playhead) / period
  const correction = Math.min(2, Math.max(0.25, 1 + 0.5 * (behind - BEHIND)))
  playhead += elapsed * pace * correction
  playhead = Math.min(newest.time, Math.max(frames[0].time, playhead))
}

// The aircraft as they are drawn at the instant `now` (ms).
export function drawn(now: number): Fix[] {
  advance(now)
  if (frames.length === 0) {
    return []
  }
  let index = frames.length - 1
  while (index > 0 && frames[index - 1].time > playhead) {
    index -= 1
  }
  const to = frames[index]
  const from = index > 0 ? frames[index - 1] : to
  if (playhead >= to.time || from === to) {
    return Array.from(to.fixes.values())
  }
  const share = Math.max(0, (playhead - from.time) / (to.time - from.time))
  // An aircraft is drawn while it is in the frame behind the playhead: one
  // that took off appears with the next frame, one that landed stays until it.
  return Array.from(from.fixes.values(), (fix) => {
    const next = to.fixes.get(fix.id)
    return next
      ? {
          ...fix,
          lon: fix.lon + (next.lon - fix.lon) * share,
          lat: fix.lat + (next.lat - fix.lat) * share,
        }
      : fix
  })
}
