import { expect, test } from '@playwright/test';

test('public MCP demo exposes call inputs, sources and saved results', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('combobox', { name: 'Running city' }).selectOption('barcelona');
  await page.getByRole('button', { name: 'MCP tools', exact: true }).click();
  await expect(page.getByRole('heading', { name: 'A run in Barcelona' })).toBeVisible();
  const pubmed = page.locator('.mcp-server').filter({ has: page.getByRole('heading', { name: 'PubMed' }) });
  await pubmed.getByText('Connection details').click();
  await expect(pubmed.getByText('https://pubmed.mcp.claude.com/mcp')).toBeVisible();
  await page.getByRole('button', { name: 'Try all three' }).click();
  await expect(page.getByRole('heading', { name: 'Daylight in Barcelona' })).toBeVisible();
  await expect(page.getByText(/Estimated ascent ·/)).toBeVisible();
  await expect(page.getByRole('link', { name: 'Sunrise-Sunset.org' })).toHaveAttribute(
    'href',
    'https://sunrise-sunset.org/',
  );
  await page.getByRole('button', { name: /Tools used/ }).click();
  const calls = page.locator('.mcp-call');
  await expect(calls).toHaveCount(5);
  const sun = calls.filter({ hasText: 'get_sun_times' });
  await expect(sun).toContainText('Remote MCP · Sunrise-Sunset.org · Streamable HTTP');
  await sun.getByText('Call details').click();
  await expect(sun).toContainText('41.3874');
  await expect(calls.filter({ hasText: 'elevation_get_profile' })).toHaveCount(2);
  await expect(calls.filter({ hasText: 'search_articles' })).toBeVisible();
  await expect(calls.filter({ hasText: 'get_article_metadata' })).toBeVisible();
  await page
    .getByRole('button', { name: /\d+ · PubMed/ })
    .first()
    .click();
  await expect(page.getByRole('dialog')).toContainText('PMID 34651125');
  await expect(page.getByRole('link', { name: 'Open original source' })).toHaveAttribute(
    'href',
    'https://pubmed.ncbi.nlm.nih.gov/34651125/',
  );
  await page.getByRole('button', { name: 'Close', exact: true }).click();
  await page.reload();
  await page.locator('.history button').first().click();
  await expect(page.getByRole('heading', { name: 'Daylight in Barcelona' })).toBeVisible();
  await page.getByRole('button', { name: /Tools used/ }).click();
  await expect(calls.filter({ hasText: 'get_article_metadata' })).toBeVisible();
  await page.getByRole('combobox', { name: 'Running city' }).selectOption('madrid');
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole('button', { name: 'Open navigation' }).click();
  await page.getByRole('button', { name: 'MCP tools', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Check daylight' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
});

test('coach, citations, replay approval and retained conversation', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'What are we training for?' })).toBeVisible();
  await page.getByRole('button', { name: /Build a training plan/ }).click();
  await expect(page.getByRole('heading', { name: 'This week’s training' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toHaveCount(0);
  await page.getByRole('button', { name: /Tools used/ }).click();
  await expect(page.getByText('Search running research', { exact: true })).toBeVisible();
  await page
    .getByRole('button', { name: /\d · Research/ })
    .first()
    .click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Open original source' })).toBeVisible();
  await page.getByRole('button', { name: 'Close', exact: true }).click();
  await page.getByRole('button', { name: 'Try the recorded heat scenario' }).click();
  await expect(page.getByText('Recorded Madrid heat · July 2024')).toBeVisible();
  await page.getByRole('button', { name: 'Apply change' }).click();
  await expect(page.getByText('Applied to training calendar')).toBeVisible();
  await page.reload();
  await page.locator('.history button').first().click();
  await expect(page.getByText('Applied to training calendar')).toBeVisible();
  const exported = await page.request.get('/api/calendar.ics');
  expect(await exported.text()).toContain('BEGIN:VEVENT');
  expect(errors).toEqual([]);
});

test('cancel a streaming response and reopen its tool history', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('textbox', { name: 'Prompt' }).fill('Analyze my pace. Interrupt this response.');
  await page.getByRole('button', { name: 'Send', exact: true }).click();
  await expect(page.locator('.prose')).toContainText('running');
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  await expect(page.getByText('Response stopped', { exact: true })).toBeVisible();
  await page.reload();
  await page.locator('.history button').first().click();
  await expect(page.getByText('Response stopped', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: /Tools used/ })).toBeVisible();
});

test('mobile navigation, measured routes, import and profile isolation', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto('/');
  await page.getByRole('button', { name: 'Open navigation' }).click();
  await page.getByRole('button', { name: 'Routes', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Map of Retiro perimeter' })).toBeVisible();
  await expect(page.getByText('8.2 km', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Open navigation' }).click();
  await page.getByRole('button', { name: 'Activities', exact: true }).click();
  const choose = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Import runs' }).click();
  await (
    await choose
  ).setFiles({
    name: 'training.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from('date,distance_km,duration_min\n2026-07-14,6,36\n'),
  });
  await expect(page.getByText('Your imported running history.')).toBeVisible();
  await expect(page.getByRole('cell', { name: '6.00 km' })).toBeVisible();
  const width = await page.evaluate(() => document.documentElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(375);
});

test('switch cities, reopen the saved choice and see the matching route maps', async ({ page }) => {
  await page.goto('/');
  const city = page.getByRole('combobox', { name: 'Running city' });
  await city.selectOption('valencia');
  await expect(page.getByText('Find a running circuit in Valencia', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Routes', exact: true }).click();
  await page.getByRole('button', { name: 'Turia Gardens bridge run' }).click();
  await expect(page.getByRole('region', { name: 'Map of Turia Gardens bridge run' })).toBeVisible();
  await page.reload();
  await expect(city).toHaveValue('valencia');
  await page.setViewportSize({ width: 375, height: 812 });
  await city.selectOption('barcelona');
  await expect(city).toHaveValue('barcelona');
  await page.getByRole('button', { name: 'Find a route', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Map of Ciutadella garden circuit' })).toBeVisible();
  await page.getByRole('button', { name: 'Bogatell to Diagonal Mar' }).click();
  await expect(page.getByRole('region', { name: 'Map of Bogatell to Diagonal Mar' })).toBeVisible();
  await page.getByRole('button', { name: /Tools used/ }).click();
  await expect(page.getByText('Find routes in Barcelona', { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.request.put('/api/profile/demo/city', { data: { city: 'madrid' } });
});
