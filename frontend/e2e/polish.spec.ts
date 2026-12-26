import { expect, test, type Page } from "@playwright/test";

const errorsOf = (page: Page) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  return errors;
};

// WCAG relative luminance contrast from two computed rgb() strings
function contrast(a: string, b: string) {
  const lum = (c: string) => {
    const [r, g, bl] = c.match(/[\d.]+/g)!.slice(0, 3).map(Number).map((v) => {
      const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

for (const width of [1024, 1040, 1200, 1360, 1440, 1920]) {
  test(`ask: the quote table fits without clipping at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/ask?q=Q008");
    const wrap = page.locator(".quote-wrap .table-scroll");
    await expect(wrap.locator("tbody tr")).toHaveCount(8);
    const { sw, cw } = await wrap.evaluate((el) => ({ sw: el.scrollWidth, cw: el.clientWidth }));
    expect(sw).toBeLessThanOrEqual(cw);
    // every verdict label sits inside the visible box
    const box = (await wrap.boundingBox())!;
    for (const label of await wrap.locator(".vlabel").all()) {
      const b = (await label.boundingBox())!;
      expect(b.x + b.width).toBeLessThanOrEqual(box.x + box.width + 0.5);
    }
  });
}

for (const theme of ["dark", "light"]) {
  test(`settings: the selected option meets WCAG AA contrast (${theme})`, async ({ page }) => {
    await page.addInitScript((t) => localStorage.setItem("token-roi-theme", t), theme);
    await page.goto("/settings");
    const on = page.getByRole("radio", { name: "Block it (default)" });
    await expect(on).toHaveAttribute("aria-checked", "true");
    const fg = await on.evaluate((el) => getComputedStyle(el).color);
    const bg = await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--accent").trim());
    const toRgb = (hex: string) => `rgb(${parseInt(hex.slice(1, 3), 16)}, ${parseInt(hex.slice(3, 5), 16)}, ${parseInt(hex.slice(5, 7), 16)})`;
    expect(contrast(fg, toRgb(bg))).toBeGreaterThanOrEqual(4.5);
  });
}

test("home: no stale grid-in-progress copy", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Measured", exact: true })).toBeVisible();
  await expect(page.getByText(/so far|grid fills in/)).toHaveCount(0);
});

test("results: with no run selected, opens Q008 at the router pick", async ({ page }) => {
  const errors = errorsOf(page);
  await page.goto("/results");
  await expect(page).toHaveURL(/\/results\?q=Q008&setup=L3-off$/);
  await expect(page.locator(".sql code")).toContainText(/SELECT/i);
  await expect(page.locator(".result .empty, p.empty")).toHaveCount(0);
  expect(errors).toEqual([]);
});

for (const path of ["/", "/ask?q=Q008", "/ask#own=How%20many%20claims%20in%202025%3F", "/results?q=Q008&setup=L3-off", "/analysis", "/budget", "/settings"]) {
  test(`no layout shift while ${path} loads and scrolls`, async ({ page }) => {
    const errors = errorsOf(page);
    await page.addInitScript(() => {
      (window as unknown as { __cls: number }).__cls = 0;
      new PerformanceObserver((list) => {
        for (const e of list.getEntries() as unknown as { value: number; hadRecentInput: boolean }[])
          if (!e.hadRecentInput) (window as unknown as { __cls: number }).__cls += e.value;
      }).observe({ type: "layout-shift", buffered: true });
    });
    await page.goto(path);
    await page.waitForTimeout(800);
    await page.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 500) { scrollTo(0, y); await new Promise((r) => setTimeout(r, 60)); } });
    await page.waitForTimeout(600);
    const cls = await page.evaluate(() => (window as unknown as { __cls: number }).__cls);
    expect(cls).toBeLessThan(0.02);
    expect(errors).toEqual([]);
  });
}

test("results: filtering and Show more stay smooth (no long tasks over 150 ms)", async ({ page }) => {
  await page.addInitScript(() => {
    (window as unknown as { __long: number[] }).__long = [];
    new PerformanceObserver((l) => { for (const e of l.getEntries()) (window as unknown as { __long: number[] }).__long.push(e.duration); })
      .observe({ type: "longtask", buffered: false });
  });
  await page.goto("/results?q=Q008&setup=L3-off");
  await page.locator(".runs-table tbody tr").first().waitFor();
  await page.waitForTimeout(500);
  await page.evaluate(() => { (window as unknown as { __long: number[] }).__long = []; });
  const seg = page.getByRole("radiogroup", { name: "Right or wrong" });
  await seg.getByRole("radio", { name: "Wrong" }).click();
  await page.getByRole("button", { name: /Show more/ }).click();
  await seg.getByRole("radio", { name: "All" }).click();
  await page.getByRole("button", { name: /Show more/ }).click();
  await page.getByRole("button", { name: /Show more/ }).click();
  await expect(page.locator(".runs-table tbody tr")).toHaveCount(280);
  await page.waitForTimeout(400);
  const long = await page.evaluate(() => (window as unknown as { __long: number[] }).__long);
  expect(Math.max(0, ...long)).toBeLessThan(150);
});

test("settings: a change shows the 'Ask page updated' toast, which then leaves", async ({ page }) => {
  await page.goto("/settings");
  await page.getByRole("button", { name: "Raise the value" }).click();
  await expect(page.getByText("Ask page updated")).toBeVisible();
  await expect(page.getByLabel("Value of a right answer in dollars")).toHaveValue("2.00");
  await expect(page.getByText("Ask page updated")).toHaveCount(0, { timeout: 4000 });
  await page.getByRole("button", { name: "Reset to defaults" }).click();
  await expect(page.getByLabel("Value of a right answer in dollars")).toHaveValue("1.00");
});

test("nav underline sits under the active tab and moves with it", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/ask");
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(nav.locator(".nav-underline")).toHaveCount(1);
  await expect(nav.getByRole("link", { name: "Ask" }).locator(".nav-underline")).toHaveCount(1);
  await nav.getByRole("link", { name: "Analysis" }).click();
  await expect(nav.getByRole("link", { name: "Analysis" }).locator(".nav-underline")).toHaveCount(1);
});

test("analysis: 'On this page' scrolls to a section and marks it current", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/analysis");
  const toc = page.getByRole("navigation", { name: "On this page" });
  await toc.getByRole("link", { name: "Safety" }).click();
  await expect(toc.getByRole("link", { name: "Safety" })).toHaveAttribute("aria-current", "location");
  await expect(page.getByRole("heading", { name: "Safety", exact: true })).toBeInViewport();
  await page.evaluate(() => scrollTo(0, 0));
  await expect(toc.getByRole("link", { name: "Cost vs accuracy" })).toHaveAttribute("aria-current", "location");
});

for (const path of ["/", "/ask?q=Q086", "/ask#own=How%20many%20claims%20in%202025%3F", "/results", "/analysis", "/budget", "/settings"]) {
  test(`mobile 390px: ${path} never scrolls sideways`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(path);
    await page.waitForTimeout(500);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  });
}

test("reduced motion: pages show their final state with no movement", async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: "reduce", viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await page.goto("/ask?q=Q008");
  await page.getByRole("button", { name: /Q086/ }).click();
  const anim = await page.locator(".quote-table tbody tr").first().evaluate((el) => getComputedStyle(el).animationName);
  expect(anim).toBe("none");
  // ticket is in place at once
  const t = await page.getByRole("complementary", { name: "Verdict" }).evaluate((el) => getComputedStyle(el).transform);
  expect(["none", "matrix(1, 0, 0, 1, 0, 0)"]).toContain(t);
  // analysis sections are visible without scrolling them into view
  await page.goto("/analysis");
  const op = await page.locator("#safety > *").first().evaluate((el) => getComputedStyle(el).opacity);
  expect(op).toBe("1");
  await ctx.close();
});

test("home meter: the three readouts sit level at 1280 and 1440", async ({ page }) => {
  for (const width of [1280, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await page.locator(".readout .odo").first().waitFor();
    const tops = await page.locator(".readout").evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().top)));
    expect(new Set(tops).size).toBe(1);
    const labels = await page.locator(".meter-cell > .label").evaluateAll((els) => els.map((e) => Math.round(e.getBoundingClientRect().top)));
    expect(new Set(labels).size).toBe(1);
  }
});

test("question wall: climbs to L2 once seen, keys move between tiles, a changed tile opens the comparison", async ({ page }) => {
  const errors = errorsOf(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  const lit = page.locator(".tile[data-right]");
  await expect(lit).toHaveCount(19);                       // waits at L0 until it is on screen
  await page.locator(".wall").evaluate((el) => el.scrollIntoView({ block: "center" }));
  await expect(lit).toHaveCount(97, { timeout: 6000 });
  await expect(page.locator(".wall-delta")).toContainText("since L1 reasoning off");
  // every tile is the same size
  const w = await page.locator(".tile").evaluateAll((els) => els.map((e) => e.getBoundingClientRect().width));
  expect(Math.max(...w) - Math.min(...w)).toBeLessThan(1);
  await page.locator('.tile[data-id="Q001"]').focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.locator('.tile[data-id="Q002"]')).toBeFocused();
  const x = (await page.locator('.tile[data-id="Q002"]').boundingBox())!;
  await page.keyboard.press("ArrowDown");
  const y = (await page.locator(".tile:focus").boundingBox())!;
  expect(Math.abs(y.x - x.x)).toBeLessThan(2);
  expect(y.y).toBeGreaterThan(x.y + 10);
  await page.locator('.tile[data-id="Q008"]').click();
  await expect(page).toHaveURL(/\/results\?q=Q008&setup=L2-off&vs=L1-off$/);
  await expect(page.getByRole("heading", { name: "What changed" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("budget: slider and setup update the ticket, and the link restores them", async ({ page }) => {
  const errors = errorsOf(page);
  await page.goto("/budget");
  const ticket = page.getByRole("complementary", { name: "Budget advice" });
  await expect(ticket).toContainText("saves about est. $398.17 a month");
  await page.getByRole("slider").press("End");
  await expect(page.getByLabel("Questions a month", { exact: true })).toHaveValue("10,000,000");
  await page.getByRole("radio", { name: "L1" }).click();
  await page.getByRole("switch").click();
  await expect(ticket).toContainText("Worth the extra");
  await expect(page).toHaveURL(/\/budget\?n=10000000&now=L1-off$/);
  await page.reload();
  await expect(ticket).toContainText("Worth the extra");
  await expect(page.getByLabel("Questions a month", { exact: true })).toHaveValue("10,000,000");
  expect(errors).toEqual([]);
});

test("budget: cost and right answers are on screen at 390px, even at the largest volume", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/budget?n=10000000&now=L3-on");
  const wrap = page.locator(".table-scroll");
  await expect(wrap.locator("tbody tr")).toHaveCount(8);
  const { sw, cw } = await wrap.evaluate((el) => ({ sw: el.scrollWidth, cw: el.clientWidth }));
  expect(sw).toBeLessThanOrEqual(cw);
});

test("reduced motion: the wall opens at L2 with no climb", async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page.locator(".tile[data-right]")).toHaveCount(97, { timeout: 1000 });
  await ctx.close();
});

test("each page has its own tab title; the nav fits at 768px", async ({ page }) => {
  await page.setViewportSize({ width: 768, height: 900 });
  for (const [path, title] of [["/", /^Token ROI Tracker:/], ["/ask?q=Q086", /^Ask Q086 ·/], ["/analysis", /^Analysis ·/], ["/budget", /^Budget ·/], ["/nope", /^Off the meter ·/]] as const) {
    await page.goto(path);
    await expect(page).toHaveTitle(title);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(768);
  }
});
