// Checks the motion between two frames (frontend/src/core/state/trafficMotion.ts).
//
//   node --experimental-strip-types tools/check_traffic_motion.mjs
import assert from 'node:assert/strict'

const { drawn, receive } = await import('../frontend/src/core/state/trafficMotion.ts')

const fix = (lon, id = 'a') => ({ id, lon, lat: 0, state: 'loaded' })
const lon = (now, id = 'a') => drawn(now).find((x) => x.id === id)?.lon

receive(1, [fix(0)], 1000, true)
assert.equal(lon(1000), 0, 'a first frame is drawn where it is')
receive(2, [fix(10)], 1100, true)
assert.equal(lon(1100), 0, 'a new frame does not jump')
assert.equal(lon(1150), 5, 'halfway in time is halfway in space')
assert.equal(lon(1200), 10, 'the newest position is reached after one gap')
assert.equal(lon(5000), 10, 'nothing is drawn beyond the newest frame')

receive(3, [fix(20)], 1150, true) // an early frame: starts from where it is drawn
assert.equal(lon(1150), 5)
assert.equal(lon(1200), 20)

receive(3, [fix(20)], 1160, true) // the same frame again (state only): no effect
assert.equal(lon(1200), 20)

receive(4, [fix(30), fix(7, 'b')], 1300, true)
assert.equal(lon(1300, 'b'), 7, 'a new aircraft appears on its position')
receive(5, [fix(8, 'b')], 1400, true)
assert.equal(lon(1400), undefined, 'an aircraft that left is not drawn')

receive(6, [fix(9, 'b')], 1500, false)
assert.equal(lon(1500, 'b'), 9, 'a run that is not running does not slide')
receive(2, [fix(1, 'b')], 1600, true)
assert.equal(lon(1600, 'b'), 1, 'a frame from the past (a reset) is drawn at once')
receive(null, [], 1700, false)
assert.equal(drawn(1700).length, 0, 'no frame, no aircraft')
console.log('traffic motion: all checks passed')
