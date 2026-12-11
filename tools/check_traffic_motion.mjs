// Checks the motion between the frames (frontend/src/core/state/trafficMotion.ts).
//
//   node --experimental-strip-types tools/check_traffic_motion.mjs
import assert from 'node:assert/strict'

const { drawn, receive } = await import('../frontend/src/core/state/trafficMotion.ts')

const fix = (lon, id = 'a') => ({ id, lon, lat: 0, state: 'loaded' })
const lon = (now, id = 'a') => drawn(now).find((x) => x.id === id)?.lon

// Frames every 100 ms of real time, with jitter, 1 simulated second apart, an
// aircraft moving 10 units for each simulated second. The page draws every 16 ms.
let seq = 0
let simulated = 0
let now = 1000
let nextFrame = now
let jitter = [0, 30, -20, 45, -35, 10, 60, -40, 25, -10]
const seen = []
receive(null, 0, [], now)
for (let draw = 0; draw < 600; draw += 1) {
  while (now >= nextFrame) {
    seq += 1
    simulated += 1
    receive(seq, simulated, [fix(simulated * 10)], now)
    nextFrame += 100 + jitter[seq % jitter.length]
  }
  const at = lon(now)
  if (at !== undefined) {
    seen.push(at)
  }
  now += 16
}
const steady = seen.slice(100) // after the pace is measured
const steps = steady.slice(1).map((value, index) => value - steady[index])
assert.ok(steps.every((step) => step >= 0), 'the aircraft never goes back')
const stopped = steps.filter((step) => step === 0).length
assert.equal(stopped, 0, `the aircraft never stops between frames (${stopped} stops)`)
const mean = steps.reduce((a, b) => a + b, 0) / steps.length
assert.ok(Math.abs(mean - 1.6) < 0.2, `it moves at the pace of the frames (${mean})`)
assert.ok(Math.max(...steps) < mean * 2.5, `and without jumps (${Math.max(...steps)})`)
const newest = simulated * 10
const late = newest - steady[steady.length - 1]
assert.ok(late >= 0, 'nothing is drawn ahead of the newest frame')
assert.ok(late < 40, `the picture is late by a few frames at most (${late / 10} frames)`)

// A harder stream, as a run at the limit of the machine gives it: the period
// of the frames changes, a frame of the same instant arrives twice, and the
// arrivals are uneven. The aircraft still never stops and never goes back.
{
  const rough = []
  let period = 0.27
  for (let draw = 0; draw < 900; draw += 1) {
    while (now >= nextFrame) {
      seq += 1
      simulated += period
      receive(seq, simulated, [fix(simulated * 10)], now)
      if (seq % 17 === 0) {
        seq += 1
        receive(seq, simulated, [fix(simulated * 10)], now + 3) // the same instant
        period = period === 0.27 ? 0.4 : 0.27
      }
      nextFrame += (period / 2.2) * 1000 * (0.7 + 0.6 * ((seq * 7919) % 100) / 100)
    }
    rough.push(lon(now))
    now += 16
  }
  const tail = rough.slice(150)
  const moves = tail.slice(1).map((value, index) => value - tail[index])
  assert.ok(moves.every((move) => move >= 0), 'rough stream: never back')
  const stops = moves.filter((move) => move === 0).length
  assert.equal(stops, 0, `rough stream: never stopped (${stops} stops)`)
  const average = moves.reduce((a, b) => a + b, 0) / moves.length
  assert.ok(Math.max(...moves) < average * 3, `rough stream: no jump (${Math.max(...moves)} against ${average})`)
}
const newestRough = simulated * 10

// The run stops: the aircraft reaches the newest position and stands.
assert.equal(lon(now + 5000), newestRough)

// An aircraft that takes off appears with its frame; one that landed leaves.
// (After a silence the pace is measured again, from the next two frames.)
receive(seq + 1, simulated + 1, [fix(7, 'b')], now + 5100)
assert.equal(lon(now + 5100, 'b'), undefined)
assert.equal(lon(now + 5100), newestRough)
receive(seq + 2, simulated + 2, [fix(8, 'b')], now + 5200)
assert.equal(lon(now + 9000, 'b'), 8)
assert.equal(lon(now + 9000), undefined)

// A reset: the frames start again from the new one.
receive(1, 0.5, [fix(3, 'c')], now + 9100)
assert.deepEqual(drawn(now + 9100).map((x) => x.id), ['c'])
receive(null, 0, [], now + 9200)
assert.equal(drawn(now + 9200).length, 0, 'no frame, no aircraft')
console.log(
  `traffic motion: all checks passed (mean step ${mean.toFixed(2)}, largest ${Math.max(...steps).toFixed(2)}, late ${(late / 10).toFixed(1)} frames)`,
)
