import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";

// WCAG 2.2 A and AA, target size included (WI-004 C6).
const wcagTags = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

/** axe finds nothing on the page as it is now. */
export async function checkWithAxe(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(wcagTags).analyze();

  // A rule that did not run cannot fail; make sure the two that matter most did.
  const rulesThatRan = [
    ...results.passes,
    ...results.violations,
    ...results.incomplete,
  ].map((rule) => rule.id);
  expect(rulesThatRan).toContain("target-size");
  expect(rulesThatRan).toContain("color-contrast");

  expect(results.violations).toEqual([]);
}

/**
 * Wait until nothing on the page is fading or zooming in, so that colours are measured as they stay.
 * An animation cancelled meanwhile rejects with AbortError but has ended all the same, so a rejection is not a failure.
 */
export async function finishAnimations(page: Page) {
  await page.evaluate(() =>
    Promise.allSettled(
      document.getAnimations().map((animation) => animation.finished),
    ),
  );
}
