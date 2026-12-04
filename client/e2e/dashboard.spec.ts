import { expect, test } from '@playwright/test'
import { mkdir } from 'node:fs/promises'

test('reviewer submits, inspects and cancels a scheduled job, and controls polling', async ({
  page,
}) => {
  const errors: string[] = []
  page.on('pageerror', (error) => errors.push(error.message))
  await page.goto('/')
  await expect(page.getByText('Health stream · SSE')).toBeVisible()
  await page.getByLabel('Polling interval').selectOption('0')
  await page.getByRole('button', { name: 'New job', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  await dialog.getByLabel('Payload').fill(
    JSON.stringify({
      to: 'reviewer@example.com',
      subject: 'Browser integration journey',
      body: 'Hello',
    }),
  )
  const schedule = new Date(Date.now() + 3_600_000)
  const localSchedule = new Date(schedule.getTime() - schedule.getTimezoneOffset() * 60_000)
    .toISOString()
    .slice(0, 16)
  await dialog.getByLabel('Schedule', { exact: false }).fill(localSchedule)
  const submitted = page.waitForResponse(
    (response) => response.url().endsWith('/api/jobs') && response.request().method() === 'POST',
  )
  await dialog.getByRole('button', { name: 'Submit job', exact: true }).click()
  const response = await submitted
  expect(response.status()).toBe(201)
  const job = await response.json()
  await expect(dialog).toHaveCount(0)
  const row = page.getByRole('row').filter({ hasText: job.id.slice(0, 8) })
  await expect(row).toContainText('scheduled')
  await row.getByRole('button', { name: 'Inspect', exact: false }).click()
  await expect(page.getByRole('dialog')).toContainText('Browser integration journey')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await row.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(row).toContainText('cancelled')
  await expect(row.getByRole('button', { name: 'Cancel', exact: true })).toHaveCount(0)
  await page.getByLabel('Polling interval').selectOption('2')
  const poll = page.waitForRequest(
    (request) => request.url().includes('/api/jobs?') && request.method() === 'GET',
  )
  await poll
  await expect(page.getByText('Auto-refresh every 2s')).toBeVisible()
  expect(errors).toEqual([])
})

test('reviewer sends a mixed workload and can use the dashboard on a narrow screen', async ({
  page,
}) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'New job', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: 'Test workload', exact: true }).click()
  await expect(dialog).toContainText('Watch the queue fill and workers process the backlog.')
  await dialog.getByLabel('Email jobs').fill('1')
  await dialog.getByLabel('Report jobs').fill('1')
  await dialog.getByLabel('Batch jobs').fill('1')
  const sent = page.waitForResponse((response) => response.url().endsWith('/api/workloads'))
  await dialog.getByRole('button', { name: 'Send burst', exact: true }).click()
  const response = await sent
  expect(response.status()).toBe(201)
  const result = await response.json()
  expect(result.total).toBe(3)
  await expect(page.getByRole('status').filter({ hasText: '3 jobs accepted' })).toBeVisible()
  for (const id of result.job_ids)
    await expect(page.getByRole('row').filter({ hasText: id.slice(0, 8) })).toBeVisible()
  await expect(page.getByText('Health stream · SSE')).toBeVisible()
  await mkdir('../output/playwright', { recursive: true })
  await page.setViewportSize({ width: 1440, height: 1100 })
  await page.screenshot({ path: '../output/playwright/queuekit-desktop.png', fullPage: true })
  await page.setViewportSize({ width: 375, height: 812 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  )
  await page.getByRole('button', { name: 'New job', exact: true }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.screenshot({ path: '../output/playwright/queuekit-mobile.png', fullPage: true })
  await page.keyboard.press('Escape')
})
