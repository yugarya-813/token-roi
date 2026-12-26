import { expect, test, type Page } from "@playwright/test";

const point = (page: Page, s: string) => page.locator(`.sc-point[data-setup="${s}"]`);

for (const width of [320, 390, 768, 1440]) {
  test(`scatter: labels don't overlap each other, a dot or the line, and stay on screen, at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/analysis");
    await page.locator(".scatter").scrollIntoViewIfNeeded();
    await expect(page.locator(".sc-label")).toHaveCount(8);
    const box = (sel: string) => page.locator(sel).evaluateAll((els) => els.map((e) => { const r = e.getBoundingClientRect(); return { l: r.left, r: r.right, t: r.top, b: r.bottom, n: e.textContent || e.parentElement!.getAttribute("data-setup")! }; }));
    // glyph boxes carry line-height slack above and below, so trim 2px before comparing
    const labels = (await box(".sc-label")).map((x) => ({ ...x, t: x.t + 2, b: x.b - 2 }));
    const dots = await box(".sc-point .sc-dot");
    const over = (a: (typeof dots)[0], b: (typeof dots)[0]) => a.l < b.r && b.l < a.r && a.t < b.b && b.t < a.b;
    const line = await page.locator(".scatter .sc-line").evaluate((e: SVGPathElement) => {
      const o = e.ownerSVGElement!.getBoundingClientRect(), n = e.getTotalLength();
      return Array.from({ length: Math.ceil(n) }, (_, i) => { const p = e.getPointAtLength(i); return { x: o.left + p.x, y: o.top + p.y }; });
    });
    const bad: string[] = [];
    labels.forEach((a, i) => {
      labels.slice(i + 1).forEach((b) => over(a, b) && bad.push(`${a.n} / ${b.n}`));
      dots.forEach((d) => over(a, d) && bad.push(`${a.n} on dot ${d.n}`));
      if (line.some((p) => p.x > a.l && p.x < a.r && p.y > a.t && p.y < a.b)) bad.push(`line through ${a.n}`);
      if (a.l < 0 || a.r > width) bad.push(`${a.n} off screen`);
    });
    expect(bad).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  });
}

test("scatter: the line draws in once; hover and keyboard both show a dot's numbers", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/analysis");
  await page.locator(".scatter").scrollIntoViewIfNeeded();
  const drawn = () => page.locator(".scatter .sc-line").evaluate((e) => e.getAttribute("stroke-dasharray") ?? getComputedStyle(e).strokeDasharray);
  await expect.poll(drawn).toMatch(/^1(px)?[ ,]/);
  await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
  await page.locator(".scatter").scrollIntoViewIfNeeded();
  expect(await drawn()).toMatch(/^1(px)?[ ,]/);
  const b = (await point(page, "L1-on").locator(".sc-dot").boundingBox())!;
  await page.mouse.move(b.x + b.width / 2 + 6, b.y + b.height / 2 + 6);
  await expect(page.locator(".sc-tip")).toContainText("L1 reasoning on");
  await page.mouse.move(2, 2);
  await expect(page.locator(".sc-tip")).toHaveCount(0);
  await point(page, "L0-off").focus();
  await expect(page.locator(".sc-tip")).toContainText("L0 reasoning off");
  await page.keyboard.press("Tab");
  await expect(point(page, "L0-on")).toBeFocused();
  await expect(page.locator(".sc-tip")).toContainText("Beaten by L1 reasoning off");
  await page.getByText("Show the same numbers as a table").click();
  await expect(page.locator(".sc-data tbody tr")).toHaveCount(8);
  await expect(page.locator("#cost .bar-track")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("scatter: tooltips stay inside a phone screen, by tap", async ({ browser }) => {
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const page = await ctx.newPage();
  await page.goto("/analysis");
  await page.locator(".scatter").scrollIntoViewIfNeeded();
  for (const s of ["L0-off", "L2-off", "L3-on", "L1-on"]) {
    await point(page, s).locator(".sc-dot").tap({ force: true });
    const t = (await page.locator(".sc-tip").boundingBox())!;
    expect(t.x).toBeGreaterThanOrEqual(0);
    expect(t.x + t.width).toBeLessThanOrEqual(390);
  }
  await ctx.close();
});

test("scatter: reduced motion shows the finished chart", async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await page.goto("/analysis");
  await expect(page.locator(".sc-point")).toHaveCount(8);
  expect(await page.locator(".sc-point").evaluateAll((els) => els.every((e) => getComputedStyle(e).opacity === "1"))).toBe(true);
  await ctx.close();
});
