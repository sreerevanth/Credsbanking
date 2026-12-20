
import { test, expect } from '@playwright/test';

test('custom 404 page is displayed for an unknown URL', async ({ page }) => {
  const response = await page.goto('/missing');

  // Verify that the server returns HTTP 404.
  expect(response.status()).toBe(404);

  // Verify the page title.
  await expect(page).toHaveTitle('404 : Page Not Found');

  // Verify the main heading.
  await expect(
    page.getByRole('heading', { name: 'Oops!' })
  ).toBeVisible();

  // Verify the error message.
  await expect(
    page.getByText("We couldn't find the page you're looking for.")
  ).toBeVisible();

  // Verify the homepage navigation link.
  await expect(
    page.getByRole('link', { name: 'Go to Homepage' })
  ).toHaveAttribute('href', './index.html');

  // Verify the existing navbar's GitHub link.
  await expect(
    page.getByRole('link', { name: 'Get the code' })
  ).toHaveAttribute(
    'href',
    'https://github.com/sreerevanth/Credsbanking'
  );
});
