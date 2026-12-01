// Behaviour checks for the landing page: content, links, images, layout, keyboard and accessibility.
import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { readFileSync } from 'node:fs';

const ROSTER = JSON.parse(readFileSync(new URL('../../data/assistants.json', import.meta.url), 'utf8')).assistants;
const LIVE = ROSTER.filter((a) => a.app_text).length;

const REPO = 'https://github.com/sreerevanth/Credsbanking';

// Collect console errors and failed same-origin requests for every test.
test.beforeEach(async ({ page }, testInfo) => {
  const problems = [];
  page.on('console', (m) => { if (m.type() === 'error') problems.push(`console: ${m.text()}`); });
  page.on('pageerror', (e) => problems.push(`pageerror: ${e.message}`));
  page.on('requestfailed', (r) => {
    if (new URL(r.url()).hostname === '127.0.0.1') problems.push(`requestfailed: ${r.url()} ${r.failure()?.errorText}`);
  });
  page.on('response', (r) => {
    if (r.status() >= 400 && new URL(r.url()).hostname === '127.0.0.1') problems.push(`http ${r.status()}: ${r.url()}`);
  });
  testInfo.problems = problems;
  await page.goto('/', { waitUntil: 'networkidle' });
});

test.afterEach(async ({}, testInfo) => {
  expect(testInfo.problems, 'console errors or broken requests').toEqual([]);
});

/** Scroll through the whole page so lazy images and moments load. */
async function scrollThrough(page) {
  await page.evaluate(async () => {
    for (let y = 0; y < document.body.scrollHeight; y += window.innerHeight / 2) {
      window.scrollTo(0, y);
      await new Promise((r) => setTimeout(r, 60));
    }
    window.scrollTo(0, 0);
  });
}

test('head: title, description, share tags and theme colour', async ({ page }) => {
  await expect(page).toHaveTitle('Credsbanking: loan readiness software for Indian MSMEs');
  await expect(page.locator('meta[name="description"]')).toHaveAttribute('content', /six government credit schemes/);
  await expect(page.locator('meta[property="og:image"]')).toHaveAttribute('content', 'share.jpg');
  await expect(page.locator('meta[name="theme-color"]')).toHaveAttribute('content', '#f7f4ec');
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  const share = await page.request.get('/share.jpg');
  expect(share.ok()).toBeTruthy();
});

test('hero names the category, the buyer and the main action', async ({ page }) => {
  await expect(page.locator('h1')).toHaveCount(1);
  await expect(page.locator('h1')).toHaveText('Loan readiness for Indian MSMEs');
  await expect(page.locator('.hero__lead')).toContainText('six government schemes');
  const cta = page.locator('.hero .btn--primary');
  await expect(cta).toHaveText(/Get the code/);
  await expect(cta).toHaveAttribute('href', REPO);
  await expect(cta).toBeInViewport();
});

test('headings step down one level at a time', async ({ page }) => {
  const levels = await page.locator('main h1, main h2, main h3').evaluateAll((els) => els.map((e) => Number(e.tagName[1])));
  for (let i = 1; i < levels.length; i++) expect(levels[i] - levels[i - 1]).toBeLessThanOrEqual(1);
});

test('every in-page link points at an element that exists', async ({ page }) => {
  const targets = await page.locator('a[href^="#"]').evaluateAll((as) => as.map((a) => a.getAttribute('href')));
  expect(targets.length).toBeGreaterThan(5);
  for (const href of targets) {
    expect(href, 'no bare # links').not.toBe('#');
    await expect(page.locator(href), `${href} exists`).toHaveCount(1);
  }
});

test('external links go to the Credsbanking repository', async ({ page }) => {
  const hrefs = await page.locator('a[href^="http"]').evaluateAll((as) => as.map((a) => a.href));
  expect(hrefs.length).toBeGreaterThan(5);
  for (const href of hrefs) expect(href.startsWith(REPO)).toBeTruthy();
});

test('SWoC section links each difficulty level to its issues', async ({ page }) => {
  for (const level of ['level1', 'level2', 'level3']) {
    await expect(page.locator(`#contribute a[href*="label%3A${level}"]`)).toHaveCount(1);
  }
  await expect(page.locator('#contribute h2')).toContainText('71');
});

test('every image has alt text and loads', async ({ page }) => {
  await scrollThrough(page);
  const imgs = page.locator('img');
  const count = await imgs.count();
  expect(count).toBeGreaterThan(5);
  for (let i = 0; i < count; i++) {
    const img = imgs.nth(i);
    expect(await img.getAttribute('alt'), 'alt attribute present').not.toBeNull();
    await img.scrollIntoViewIfNeeded();
    await expect.poll(() => img.evaluate((el) => el.complete && el.naturalWidth > 0), { timeout: 10_000 }).toBe(true);
  }
});

test('nothing scrolls sideways', async ({ page }) => {
  await scrollThrough(page);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test('the skip link is the first stop for the keyboard', async ({ page, isMobile }) => {
  test.skip(isMobile, 'keyboard test runs on desktop and tablet');
  await page.keyboard.press('Tab');
  const focused = page.locator(':focus');
  await expect(focused).toHaveText('Skip to content');
  await expect(focused).toHaveAttribute('href', '#top');
});

test('fonts are self-hosted and load', async ({ page }) => {
  await page.evaluate(() => document.fonts.ready);
  const loaded = await page.evaluate(() => document.fonts.check('500 16px Manrope'));
  expect(loaded).toBe(true);
  const external = await page.evaluate(() => performance.getEntriesByType('resource').map((r) => r.name).filter((n) => !n.startsWith(location.origin)));
  expect(external, 'no third-party requests').toEqual([]);
});

test('the phone menu opens and says its state', async ({ page, isMobile }) => {
  test.skip(!isMobile, 'phone only');
  const toggle = page.locator('.nav__toggle');
  await expect(toggle).toBeVisible();
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: 'Workflow' })).toBeVisible();
});

test('no serious or critical accessibility violations (axe)', async ({ page }) => {
  await scrollThrough(page);
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    // drawn product mocks are role="img" pictures; their inner text is decorative
    .exclude('[role="img"]')
    .analyze();
  const bad = results.violations.filter((v) => ['serious', 'critical'].includes(v.impact));
  expect(bad.map((v) => `${v.id}: ${v.help} (${v.nodes.length})`)).toEqual([]);
});

test('the languages section lists all 15 assistants and marks the live ones', async ({ page }) => {
  await expect(page.locator('#languages .lang')).toHaveCount(15);
  await expect(page.locator('#languages .lang--live')).toHaveCount(LIVE);
  for (const name of ['Maya', 'Asha', 'Arjo', 'Kathir', 'Zoya', 'Sameer']) {
    await expect(page.locator('#languages')).toContainText(name);
  }
  await expect(page.locator('#languages [dir="rtl"]')).toHaveCount(2);
  const issues = page.locator('#languages a.lang__state');
  await expect(issues).toHaveCount(ROSTER.length - LIVE);
  // once every language is live there are no issue links left to check
  if (ROSTER.length > LIVE) await expect(issues.first()).toHaveAttribute('href', /\/issues\/\d+$/);
});
