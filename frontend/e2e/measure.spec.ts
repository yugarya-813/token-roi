import { test } from "@playwright/test";
import fs from "node:fs";

// Not a pass/fail gate: home-page screenshots for the report, plus one with the hover crosshair showing.
test("screenshot hover crosshair", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.waitForTimeout(900);
  await page.locator("#results").scrollIntoViewIfNeeded();
  await page.waitForTimeout(700);
  await page.locator(".bar-track").nth(5).hover();
  await page.waitForTimeout(500);
  await page.locator(".chart").screenshot({ path: "test-results/screens/hover-chart.png" });
  await page.evaluate(() => scrollTo(0, 0));
  const spark = page.locator(".spark").nth(2);
  const b = (await spark.boundingBox())!;
  await page.mouse.move(b.x + b.width * 0.66, b.y + b.height / 2);
  await page.waitForTimeout(500);
  await page.locator(".meter").screenshot({ path: "test-results/screens/hover-meter.png" });
});

for (const theme of ["dark", "light"] as const) {
  for (const [name, w, h, mobile] of [["desktop", 1440, 900, false], ["mobile", 390, 844, true]] as const) {
    test(`screenshot ${name} ${theme}`, async ({ browser }) => {
      const ctx = await browser.newContext({ viewport: { width: w, height: h }, isMobile: mobile, hasTouch: mobile, deviceScaleFactor: 1 });
      await ctx.addInitScript((t) => localStorage.setItem("token-roi-theme", t), theme);
      const page = await ctx.newPage();
      await page.goto("/");
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(900);
      // scroll through once so in-view effects settle, then back to top
      await page.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 400) { scrollTo(0, y); await new Promise((r) => setTimeout(r, 60)); } scrollTo(0, 0); });
      await page.waitForTimeout(700);
      await page.screenshot({ path: `test-results/screens/home-${name}-${theme}.png`, fullPage: true });
      await ctx.close();
    });
  }
}
