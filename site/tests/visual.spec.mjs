// Visual regression: one screenshot per section at each viewport, compared with tests/__screenshots__.
// Motion is reduced (playwright.config) so loops and moments rest on their finished picture; the hero's
// WebGL grounds are hidden during the shot (their CSS fallback shows) because their painting differs between GPUs.
import { test, expect } from '@playwright/test';

const HIDE_WEBGL = '[data-fx] canvas, canvas { visibility: hidden !important; }';
// Section shots scroll; the fixed nav and the phone action bar would land at different places each time.
const SECTION_STYLE = HIDE_WEBGL + ' header.nav, nav.actionbar { visibility: hidden !important; }';
// Raster screenshots and animated mocks scale a little differently between machines: mask them in these
// sections (their layout, text and frames are still compared; images are checked in landing.spec).
const MASKS = { '#how': '.mo-pc__visual img', '#fair': '.panel .stage' };
// On the phone these two sections are two screens tall and hold rescaled screenshots and mocks; CI's
// Chromium differs from a local run by about 4% of pixels there, so they get a wider tolerance.
const PHONE_TOLERANCE = { '#how': 0.06, '#fair': 0.06 };
// A section taller than the phone screen is captured partly from off-screen paint, which differs between
// machines (the fixed action bar even showed through). For these, grow the screen to the section first.
// The footer is about 1,050px tall on a phone, so it needs the same treatment.
const PHONE_FIT = new Set(['#languages', 'footer.closing']);
const SECTIONS = ['#languages', '#bank', '#how', '#fair', '#contribute', '#faq', '#developers', 'footer.closing'];

test.beforeEach(async ({ page }) => {
  await page.goto('/', { waitUntil: 'networkidle' });
  // Script fonts (the assistants' names) load only once their glyphs are laid out, which can be after
  // fonts.ready first resolves: load every face up front so each shot uses the final fonts.
  await page.evaluate(async () => {
    await Promise.all([...document.fonts].map((f) => f.load().catch(() => null)));
    await document.fonts.ready;
  });
  // load every lazy image before any shot
  await page.evaluate(async () => {
    for (const img of document.querySelectorAll('img[loading="lazy"]')) img.loading = 'eager';
    await Promise.all([...document.images].map((i) => (i.complete ? null : new Promise((r) => { i.onload = i.onerror = r; }))));
  });
});

test('hero', async ({ page }) => {
  await expect(page).toHaveScreenshot('hero.png', { style: HIDE_WEBGL });
});

for (const sel of SECTIONS) {
  test(`section ${sel}`, async ({ page, isMobile }) => {
    const el = page.locator(sel).first();
    if (isMobile && PHONE_FIT.has(sel)) {
      const height = await el.evaluate((e) => Math.ceil(e.getBoundingClientRect().height));
      await page.setViewportSize({ width: page.viewportSize().width, height: Math.max(height, 844) });
      await page.waitForTimeout(200);
    }
    await el.scrollIntoViewIfNeeded();
    await page.waitForTimeout(400);
    await expect(el).toHaveScreenshot(`${sel.replace(/[#.]/g, '').replace(/\s+/g, '-')}.png`, {
      style: SECTION_STYLE,
      mask: MASKS[sel] ? [page.locator(MASKS[sel])] : [],
      ...(isMobile && PHONE_TOLERANCE[sel] ? { maxDiffPixelRatio: PHONE_TOLERANCE[sel] } : {}),
    });
  });
}
