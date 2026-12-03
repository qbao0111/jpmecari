import { expect, test, type APIRequestContext } from '@playwright/test';

const URL_DIGICAME =
  'https://jp.mercari.com/search?keyword=%E3%83%87%E3%82%B8%E3%82%AB%E3%83%A1&status=on_sale&sort=created_time&order=desc';

async function reset(request: APIRequestContext) {
  await request.post('/api/monitor/stop');
  for (const w of await (await request.get('/api/watches')).json()) await request.delete(`/api/watches/${w.id}`);
  await request.post('/api/providers/fixture/resume');
  await request.put('/api/settings', { data: { request_budget_per_hour: 3600 } });
}

test.describe.serial('dashboard', () => {
  test('quick-add from URL, then new deals appear live without reload', async ({ page, request }) => {
    await reset(request);
    await page.goto('/');
    await expect(page.getByTestId('overall-state')).toHaveAttribute('data-state', 'paused');

    await page.locator('#qa-url').fill(URL_DIGICAME);
    await page.getByTestId('qa-currency').selectOption('JPY');
    await page.locator('#qa-min').fill('1000');
    await page.locator('#qa-max').fill('15000');
    await page.getByTestId('quick-add-submit').click();
    await expect(page.getByRole('status')).toContainText('baseline');
    await expect(page.getByTestId('mode-fixture')).toBeVisible();
    await expect(page.getByTestId('fixture-warning')).toBeVisible();
    // Fixture is synthetic: the app must NOT claim autonomous Mercari monitoring.
    await expect(page.getByTestId('acquisition-banner')).toHaveAttribute('data-autonomous', 'no');
    await expect(page.getByTestId('acquisition-banner')).toContainText('dữ liệu mẫu');
    await expect(page.getByTestId('overall-state')).toHaveAttribute('data-state', 'running');

    // Speed the fixture up (provider minimum is 5 s) so the test sees a second scan quickly.
    const [w] = await (await request.get('/api/watches')).json();
    expect(w.price_currency).toBe('JPY');
    expect([w.min_price, w.max_price]).toEqual([1000, 15000]);
    await request.put(`/api/watches/${w.id}`, { data: { ...w, requested_interval_s: 5 } });

    // No page.reload(): rows must arrive over SSE.
    await expect(page.getByTestId('listing-row').first()).toBeVisible({ timeout: 40_000 });
    await expect(page.getByTestId('unread-count')).toBeVisible();
    const before = await page.getByTestId('listing-row').count();
    await page.getByTestId('mark-reviewed').first().click();
    await expect(page.locator('[data-testid="listing-row"][data-unread="1"]')).toHaveCount(before - 1);

    await page.getByTestId('feed-all').click();
    await expect(page.getByTestId('listing-row').first()).toContainText('FIXTURE');
  });

  test('create and edit a watch from the Watchlist page', async ({ page, request }) => {
    await reset(request);
    await page.goto('/#/watchlists');
    await page.getByTestId('new-watch').click();
    await page.locator('#wf-name').fill('IXY test');
    await page.locator('#wf-kw').fill('IXY');
    await page.locator('#wf-cur').selectOption('VND');
    await page.locator('#wf-min').fill('500000');
    await page.locator('#wf-max').fill('2000000');
    await page.locator('#wf-inc').fill('IXY\nデジカメ');
    await page.getByTestId('save-watch').click();
    await expect(page.getByTestId('watch-row')).toHaveCount(1);
    await expect(page.getByTestId('watch-row')).toContainText('IXY test');
    await expect(page.getByTestId('watch-row')).toContainText('₫');

    await page.getByTestId('edit-watch').click();
    await page.locator('#wf-name').fill('IXY edited');
    await page.getByTestId('save-watch').click();
    await expect(page.getByTestId('watch-row')).toContainText('IXY edited');
    const [w] = await (await request.get('/api/watches')).json();
    expect(w.name).toBe('IXY edited');
    expect(w.include_keywords).toEqual(['IXY', 'デジカメ']);
    expect(w.price_currency).toBe('VND');
  });

  test('blocked live provider is clearly identified', async ({ page, request }) => {
    await reset(request);
    await request.post('/api/watches', { data: { name: 'live', provider: 'mercari', query: { keyword: 'IXY' } } });
    await request.post('/api/monitor/start');
    await page.goto('/');
    await expect(page.getByTestId('mode-blocked')).toBeVisible();
    await expect(page.getByTestId('blocked-warning')).toBeVisible();
    await expect(page.getByTestId('overall-state')).toHaveAttribute('data-state', 'blocked');
    await page.goto('/#/health');
    await expect(page.getByTestId('provider-mercari')).toContainText('blocked');
  });

  test('test alert reaches the dashboard', async ({ page, request }) => {
    await reset(request);
    await page.goto('/#/settings');
    await expect(page.getByTestId('sse-dot')).toHaveAttribute('title', /connected/);
    const n = await page.evaluate(async () => (await (await fetch('/api/alerts/test', { method: 'POST' })).json()).delivered_to_dashboards);
    expect(n).toBeGreaterThanOrEqual(1);
    // Telegram section: off by default, cannot be enabled without token + chat ID (no real Telegram call).
    await expect(page.getByTestId('telegram-settings')).toBeVisible();
    await expect(page.getByTestId('tg-active')).toHaveText('đang tắt');
    await page.getByTestId('tg-enabled').click();
    await expect(page.getByRole('status').filter({ hasText: 'Cần bot token' })).toBeVisible();
    await expect(page.getByTestId('tg-enabled')).not.toBeChecked();
  });
});
