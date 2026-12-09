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
