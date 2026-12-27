// Optional Playwright check. Serve local files under the canonical origin,
// holding the local loader and the Vercel SDK independently. No network I/O.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const playwright = createRequire(import.meta.url)(process.env.PLAYWRIGHT_PATH || 'playwright');
const root = new URL('../dist/', import.meta.url);
const origin = 'https://crown.jenny.media';
const sdk = '/_vercel/insights/script.js';
const paths = ['/', '/privacy/'];

async function check(browser, path, stalled) {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, colorScheme: 'light' });
  const gate = Promise.withResolvers();
  page.setDefaultTimeout(5000);
  try {
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.protocol !== 'https:' || url.origin !== origin) return route.abort();
      if (url.pathname === stalled) await gate.promise;
      if (url.pathname === sdk) {
        return route.fulfill({ contentType: 'application/javascript', body: 'window.sdkReady = true' });
      }
      const file = url.pathname === path ? path + 'index.html' : url.pathname;
      return route.fulfill({ path: fileURLToPath(new URL(file.slice(1), root)) });
    });
    await Promise.all([
      page.waitForRequest(origin + stalled),
      page.goto(origin + path, { waitUntil: 'domcontentloaded' }),
    ]);
    await page.locator('.header-menu').click();
    assert.equal(await page.locator('.header-menu').getAttribute('aria-expanded'), 'true');
    await page.locator('[data-appearance]').click();
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
    if (path === '/') await page.locator('#demo-play').waitFor();
    gate.resolve();
    await page.waitForFunction(() => window.sdkReady);
  } finally {
    gate.resolve();
    await page.close();
  }
}

for (const engine of process.argv.length > 2 ? process.argv.slice(2) : ['chromium', 'webkit']) {
  const browser = await playwright[engine].launch();
  try {
    for (const path of paths) {
      for (const stalled of ['/analytics.js', sdk]) await check(browser, path, stalled);
    }
    console.log(engine, paths.length, 'pages usable with either analytics request stalled');
  } finally {
    await browser.close();
  }
}
