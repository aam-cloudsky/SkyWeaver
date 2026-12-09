// A browser check of the first flight: the page served by the backend, with
// the service of Loom running.
//
//   node tools/check_first_flight.mjs http://127.0.0.1:8000 [screenshot-directory]
//
// It needs Playwright (npm install playwright; npx playwright install chromium).
// It opens the page, starts a run, and checks that the clock advances, that
// aircraft are drawn, that pause stops the clock and that reset returns it to
// zero. It writes screenshots at 1440 and 390 pixels wide.

import { chromium } from 'playwright'

const base = process.argv[2] ?? 'http://127.0.0.1:8000'
const shots = process.argv[3] ?? '.'

const seconds = (text) => {
  const [h, m, s] = text.split(':').map(Number)
  return h * 3600 + m * 60 + s
}

const check = (condition, message) => {
  if (!condition) {
    throw new Error(message)
  }
  console.log('ok:', message)
}

const browser = await chromium.launch()
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))

  await page.goto(base)
  await page.getByText('Connected', { exact: true }).waitFor({ timeout: 20000 })
  await page.getByText('Loom: session ready').waitFor({ timeout: 20000 })
  check(true, 'the page is connected and Loom has a session')

  const clock = page.locator('.sim-clock b')
  check((await clock.textContent()) === '00:00:00', 'the clock starts at zero')

  const traffic = async () =>
    page.evaluate(() => {
      const app = document.querySelector('#app').__vue_app__
      const store = app.config.globalProperties.$pinia._s.get('traffic')
      return { aircraft: store.aircraft.length, mode: store.mode, time: store.time }
    })

  await page.getByRole('button', { name: '5×', exact: true }).click()
  await page.getByRole('button', { name: 'Start' }).click()
  await page.getByText('Loom: running').waitFor({ timeout: 10000 })
  await page.waitForFunction(
    () => {
      const [h, m, s] = document.querySelector('.sim-clock b').textContent.split(':').map(Number)
      return h * 3600 + m * 60 + s >= 3
    },
    null,
    { timeout: 60000 },
  )
  const running = await traffic()
  check(running.aircraft > 0, `aircraft are drawn (${running.aircraft})`)
  check(seconds(await clock.textContent()) >= 3, 'the clock advances')
  const released = Number(
    await page.locator('.state dd').nth(3).textContent(),
  )
  check(released > 0, `packages were released (${released})`)
  // At the most the machine reaches, the aircraft drawn move without stopping:
  // one aircraft is followed at every picture of the page for eight seconds.
  await page.getByRole('button', { name: 'Max' }).click()
  await page.getByText('machine limit').waitFor({ timeout: 15000 })
  await page.waitForTimeout(3000)
  const motion = await page.evaluate(
    () =>
      new Promise((resolve) => {
        const { drawn } = window.skyweaverDebug
        const first = drawn(performance.now())[0]?.id
        const samples = []
        const started = performance.now()
        const sample = (now) => {
          const fix = drawn(now).find((aircraft) => aircraft.id === first)
          if (fix) {
            samples.push([now, fix.lon, fix.lat])
          }
          if (now - started < 8000) {
            requestAnimationFrame(sample)
            return
          }
          let longest = 0
          let since = samples[0]?.[0] ?? 0
          let moved = 0
          for (let index = 1; index < samples.length; index += 1) {
            const [now, lon, lat] = samples[index]
            if (lon !== samples[index - 1][1] || lat !== samples[index - 1][2]) {
              since = now
              moved += 1
            }
            longest = Math.max(longest, now - since)
          }
          resolve({ id: first, samples: samples.length, moved, longest: Math.round(longest) })
        }
        requestAnimationFrame(sample)
      }),
  )
  check(motion.samples > 20, `an aircraft is followed (${motion.id}, ${motion.samples} pictures)`)
  check(
    motion.longest < 250,
    `it never stands still for a quarter of a second (longest ${motion.longest} ms, moved in ${motion.moved} pictures)`,
  )

  // A click on a droneport opens its window, with the counts of the run.
  const place = await page.evaluate(() => {
    const app = document.querySelector('#app').__vue_app__
    const pinia = app.config.globalProperties.$pinia._s
    const names = Object.keys(pinia.get('traffic').run.droneports ?? {})
    const layer = pinia.get('runtime').getLayer('vertiports')
    const index = Number(names[0].slice(1))
    const point = layer.geojson.features[index].geometry.coordinates
    const { map } = window.skyweaverDebug
    map.jumpTo({ center: point, zoom: 13 })
    return { name: names[0] }
  })
  await page.waitForTimeout(1500)
  const size = page.viewportSize()
  await page.mouse.click(size.width / 2, size.height / 2)
  const droneportWindow = page.locator('.droneport-window')
  await droneportWindow.waitFor({ timeout: 5000 })
  const text = await droneportWindow.textContent()
  check(
    text.includes(place.name) && text.includes('Aircraft ready') && text.includes('Packages waiting'),
    `a click on droneport ${place.name} opens its window (${text.replace(/\s+/g, ' ').trim()})`,
  )
  await page.screenshot({ path: `${shots}/first-flight-droneport.png` })

  if (process.env.FIRST_FLIGHT_WAIT) {
    await page.waitForTimeout(Number(process.env.FIRST_FLIGHT_WAIT) * 1000)
  }
  await page.screenshot({ path: `${shots}/first-flight-1440.png` })

  await page.getByRole('button', { name: 'Pause' }).click()
  await page.getByText('Loom: paused').waitFor({ timeout: 10000 })
  await page.waitForTimeout(1500)
  const paused = await clock.textContent()
  await page.waitForTimeout(1500)
  check((await clock.textContent()) === paused, 'pause stops the clock')

  await page.getByRole('button', { name: 'Reset' }).click()
  await page.getByText('Loom: session ready').waitFor({ timeout: 10000 })
  await page.waitForFunction(
    () => document.querySelector('.sim-clock b').textContent === '00:00:00',
    null,
    { timeout: 10000 },
  )
  check((await traffic()).aircraft === 0, 'reset returns the clock to zero and clears the aircraft')
  check(errors.length === 0, `no error on the page (${errors.join('; ')})`)

  const phone = await browser.newPage({ viewport: { width: 390, height: 800 } })
  await phone.goto(base)
  await phone.getByText('Connected', { exact: true }).waitFor({ timeout: 20000 })
  await phone.waitForTimeout(1500)
  await phone.screenshot({ path: `${shots}/first-flight-390.png` })
  console.log('first flight: passed')
} finally {
  await browser.close()
}
