import { test } from "@playwright/test";
import fs from "node:fs";

// Not a pass/fail gate: records particle frame times and home-page screenshots for the report.
test("particle frame time while the cursor sweeps the hero", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.waitForTimeout(800);
  const t0 = Date.now();
  let i = 0;
  while (Date.now() - t0 < 3000) {
    const x = 200 + ((i * 37) % 1000), y = 220 + ((i * 23) % 360);
    await page.mouse.move(x, y, { steps: 4 });
    i++;
  }
  const frames: number[] = await page.evaluate(() => window.__tokenParticles?.frames ?? []);
  const sorted = [...frames].sort((a, b) => a - b);
  const q = (p: number) => sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))] ?? 0;
  const out = { frames: frames.length, avg_ms: frames.reduce((a, b) => a + b, 0) / (frames.length || 1), p95_ms: q(0.95), max_ms: q(1) };
  fs.mkdirSync("test-results", { recursive: true });
  fs.writeFileSync("test-results/particles.json", JSON.stringify(out, null, 2));
  console.log("PARTICLES", JSON.stringify(out));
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
