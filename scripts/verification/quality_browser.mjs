/** Disposable synthetic demo API required. Optional playwright-core runtime stays outside app dependencies. */
import assert from 'node:assert/strict';
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE_PATH || 'playwright-core');
const base = process.env.INSTELLA_BROWSER_BASE || 'http://127.0.0.1:18281';
const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' });
const widths = [320, 375, 390, 768, 1024, 1440];
let checks = 0;
const check = (condition, label) => { assert(condition, label); checks++; };
try {
  for (const width of widths) {
    const context = await browser.newContext({ viewport: { width, height: 900 } });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('requestfailed', request => { if (request.failure()?.errorText !== 'net::ERR_ABORTED') errors.push(new URL(request.url()).pathname + ': request failed'); });
    page.on('response', response => { if (response.status() >= 400 && !response.url().includes('/ai/documents/123/chunks/456')) errors.push(new URL(response.url()).pathname + ': HTTP ' + response.status()); });
    await page.route('**/career/coach?*', route => route.fulfill({ json: {
      role: 'Synthetic role', readiness: 50, summary: 'Synthetic local advice', kind: 'template',
      learn_next: [], strengths: [], jobs_found: 0, source: 'Synthetic fixture',
    } }));
    await page.route('**/career/jobs?*', route => route.fulfill({ json: {
      role: 'Synthetic role', source: 'Synthetic fixture', total: 0, cached: false, jobs: [], market: [],
    } }));
    await page.goto(base + '/login');
    const banner = page.getByRole('region', { name: 'Cookie and storage choices' });
    await banner.waitFor();
    const legal = page.getByRole('navigation', { name: 'Legal' });
    await legal.scrollIntoViewIfNeeded();
    const legalBox = await legal.boundingBox(), bannerBox = await banner.boundingBox();
    console.log('Cookie positions',width,legalBox.y+legalBox.height,bannerBox.y); await page.evaluate(()=>window.scrollTo(0,document.body.scrollHeight)); const after = await legal.boundingBox(); check(after.y + after.height <= bannerBox.y, 'Cookie banner covers legal links at page end');
    await banner.getByRole('button', { name: 'Choose…', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Cookie preferences' });
    await dialog.waitFor();
    await dialog.getByRole('button', { name: 'Save choices' }).focus();
    await page.keyboard.press('Tab');
    check(await page.evaluate(() => document.querySelector('[role=dialog]').contains(document.activeElement)), 'Tab escaped dialog');
    await page.keyboard.press('Shift+Tab');
    check(await page.evaluate(() => document.querySelector('[role=dialog]').contains(document.activeElement)), 'Reverse Tab escaped dialog');
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    await page.getByRole('button', { name: 'Essential only', exact: true }).click();
    const initials = await page.evaluate(async () => {
      const { initials } = await import('/src/lib/format.ts');
      return ['Dr. Anitha Rao', 'Prof. Suresh Hegde', 'Ms Kavya Menon', 'Aarav Sharma', ''].map(initials);
    });
    check(JSON.stringify(initials) === JSON.stringify(['AR', 'SH', 'KM', 'AS', '?']), 'Incorrect avatar initials');
    await page.getByRole('button', { name: 'Choose who to sign in as...' }).click();
    const legalStatus = page.waitForResponse(r => r.url().includes('/auth/legal-status'));
    await page.getByRole('listbox').getByRole('button', { name: /^Student/ }).click();
    await page.waitForURL(base + '/app');
    const accept = page.getByRole('button', { name: 'Accept and continue' });
    const status = await (await legalStatus).json();
    if (status.pending.length) {
      await page.getByText('I have read and accept these documents.').click();
      await accept.click();
      await accept.waitFor({ state: 'hidden' });
    }
    await page.goto(base + '/app/career');
    await page.getByRole('tab', { name: 'Live jobs' }).waitFor();
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Career page overflows viewport');
    await page.getByRole('tab', { name: 'Campus drives' }).scrollIntoViewIfNeeded();
    const tabs = await page.getByRole('tablist').boundingBox();
    check(tabs.x >= 0 && tabs.x + tabs.width <= width, 'Career tabs exceed viewport');
    if (width < 1024) {
      await page.getByRole('button', { name: 'Open menu', exact: true }).click();
      check(await page.getByRole('button', { name: 'Open Instella Assistant', exact: true }).count() === 0, 'Assistant leaks into mobile navigation');
      await page.getByRole('button', { name: 'Close menu', exact: true }).click();
    }
    await legal.scrollIntoViewIfNeeded();
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    const footer = await legal.boundingBox();
    const launcher = await page.getByRole('button', { name: 'Open Instella Assistant', exact: true }).boundingBox();
    check(footer.y + footer.height < launcher.y || footer.x + footer.width < launcher.x, 'Launcher overlaps footer links');
    if (width === 390) {
      await page.route('**/assistant/ask', route => route.fulfill({ json: {
        answer: 'Synthetic policy [1]', kind: 'documents', took_ms: 1, links: [], sources: [{
          title: 'Synthetic Policy', document_id: 123, chunk_id: 456, index_version: 'fixture', document_version: 'fixture',
        }],
      } }));
      let revoked = false, requests = 0;
      await page.route('**/ai/documents/123/chunks/456?*', route => {
        requests++;
        return revoked ? route.fulfill({ status: 403, json: { detail: 'Access revoked' } })
          : route.fulfill({ json: { content: 'Synthetic authorized excerpt.' } });
      });
      await page.getByRole('button', { name: 'Open Instella Assistant', exact: true }).click();
      const input = page.getByRole('textbox', { name: 'Message Instella Assistant' });
      await input.fill('Show synthetic policy');
      await page.getByRole('button', { name: 'Send', exact: true }).click();
      const source = page.locator('summary').filter({ hasText: 'Synthetic Policy' });
      await source.click(); await page.getByText('Synthetic authorized excerpt.', { exact: true }).waitFor();
      await source.click(); revoked = true; await source.click();
      await page.getByText('This source is unavailable.', { exact: true }).waitFor();
      check(requests === 2, 'Citations must reauthorize every expansion');
      check(await page.getByText('Synthetic authorized excerpt.', { exact: true }).count() === 0, 'Revoked preview retained');
    }
    check(errors.length === 0, 'Unexpected console errors: ' + errors.join(', '));
    console.log(width + 'px browser regression checks passed');
    await context.close();
  }
  console.log(checks + ' assertions passed across six viewports.');
} finally { await browser.close(); }
