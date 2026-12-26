import { expect, test, type Page } from "@playwright/test";

function watchErrors(page: Page) {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}

test("home: hero, verdict card, sections, no console errors", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveAccessibleName("Read the fare before the query runs.");
  await expect(page.getByText(/total payout on auto claims for Texas members/)).toBeVisible();
  const ticket = page.getByRole("complementary", { name: "Verdict" });
  await expect(ticket).toContainText("Worth it");
  const tokens = page.locator(".readout").first();
  const before = await tokens.getAttribute("aria-label").catch(() => null) ?? await tokens.locator(".odo").getAttribute("aria-label");
  await page.getByRole("radiogroup", { name: "Context level", exact: true }).getByRole("radio", { name: "L0" }).click();
  await expect(ticket).toContainText("Baseline fare");
  await expect(tokens.locator(".odo")).not.toHaveAttribute("aria-label", before!);
  await page.locator(".meter").getByRole("switch").click();
  await expect(page.locator(".meter").getByRole("switch")).toHaveAttribute("aria-checked", "true");
  await expect(page.getByRole("heading", { name: "How a quote is made" })).toBeVisible();
  await page.getByRole("button", { name: "See the results" }).click();
  await expect(page.getByRole("heading", { name: "Measured", exact: true })).toBeInViewport();
  await expect(page.getByText(/Grid complete, n = 800 runs/)).toBeVisible();
  await expect(page.getByText(/questions written after the grid, never used in training/)).toBeVisible();
  expect(errors).toEqual([]);
});

for (const [path, title] of [["/ask", "Ask"], ["/results", "Results"], ["/analysis", "Analysis"], ["/budget", "Budget"], ["/settings", "Settings"]]) {
  test(`route ${path} renders and nav reaches it`, async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/");
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: title }).click();
    await expect(page).toHaveURL(new RegExp(`${path}(\\?.*)?$`)); // /results opens its default run
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    await expect(page.getByText(/Not built yet/)).toHaveCount(0);
    await page.goto(path); // direct load works too
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    expect(errors).toEqual([]);
  });
}

test("theme toggle switches and persists", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Switch to light theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});

test("mobile menu opens from its button and navigates", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Menu" }).click();
  const menu = page.locator("#mobile-menu");
  await expect(menu).toBeVisible();
  await menu.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Settings" })).toBeVisible();
  await expect(menu).toHaveCount(0);
});

test("reduced motion: headline and numbers show final state", async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page.locator(".hero h1 span[style*='absolute']")).toHaveCount(0);
  // trend lines are drawn in full at once, with no draw-in
  await expect(page.locator(".spark-line").first()).toBeVisible();
  await ctx.close();
});

test("cursor particles are gone", async ({ page }) => {
  await page.goto("/");
  await page.mouse.move(300, 300);
  await page.mouse.move(700, 400, { steps: 8 });
  await expect(page.locator("canvas")).toHaveCount(0);
});

test("results chart: crosshair tooltip glides between bars, follows keyboard focus", async ({ page }) => {
  const errors = watchErrors(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.locator("#results").scrollIntoViewIfNeeded();
  const tip = page.locator(".chart-tip");
  const tracks = page.locator(".bar-track");
  await expect(tracks).toHaveCount(8);
  await tracks.nth(0).hover();
  await expect(tip).toHaveCSS("opacity", "1");
  await expect(tip).toContainText(/^L0 · reasoning off · \d+% right · n = \d+ · est\. \$[\d.]+ \/ 100 q$/);
  await expect(page.locator(".chart-guide")).toHaveCSS("opacity", "1");
  await tracks.nth(5).hover();
  await expect(tip).toContainText(/^L2 · reasoning on/);
  await page.mouse.move(5, 5);
  await expect(tip).toHaveCSS("opacity", "0");
  await tracks.nth(2).focus();
  await expect(tip).toContainText(/^L1 · reasoning off/);
  await expect(tip).toHaveCSS("opacity", "1");
  expect(errors).toEqual([]);
});

test("hero trend lines: hover tooltip per level, dot moves with the tariff", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  const spark = page.locator(".spark").first();
  await expect(spark).toHaveAttribute("aria-label", /^Tokens by context level: L0 [\d,]+, L1 [\d,]+, L2 [\d,]+, L3 [\d,]+$/);
  const box = (await spark.boundingBox())!;
  await page.mouse.move(box.x + 2, box.y + box.height / 2);
  const tip = spark.locator(".spark-tip");
  await expect(tip).toHaveCSS("opacity", "1");
  await expect(tip).toContainText(/^L0 · [\d,]+$/);
  await page.mouse.move(box.x + box.width - 2, box.y + box.height / 2, { steps: 6 });
  await expect(tip).toContainText(/^L3 · /);
  const dot = spark.locator(".spark-dot");
  const at = async () => (await dot.boundingBox())!.x;
  await page.waitForTimeout(600);
  const l2 = await at();
  await page.getByRole("radiogroup", { name: "Context level", exact: true }).getByRole("radio", { name: "L0" }).click();
  await page.waitForTimeout(600);
  expect(await at()).toBeLessThan(l2 - 20);
});

test("ask: Q086's pick can't be scan-checked; blocked by default, runs when Settings allow it", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/ask?q=Q086");
  await expect(page.getByText(/^Picked L3 reasoning off/)).toBeVisible();
  await expect(page.getByText(/Not run: the scan of this query could not be checked/)).toBeVisible();
  await page.getByRole("link", { name: "Change" }).click();
  await page.getByRole("radio", { name: "Run it anyway" }).click();
  await page.goto("/ask?q=Q086");
  await expect(page.getByText(/Ran without a scan check/)).toBeVisible();
  expect(errors).toEqual([]);
});

test("ask: a higher value changes the pick; the result link opens the run", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/settings");
  for (let i = 0; i < 3; i++) await page.getByRole("button", { name: "Raise the value" }).click(); // $1 -> $10
  await expect(page.getByLabel("Value of a right answer in dollars")).toHaveValue("10.00");
  await page.reload();                                       // settings survive a reload
  await expect(page.getByLabel("Value of a right answer in dollars")).toHaveValue("10.00");
  await page.goto("/ask?q=Q086");
  await expect(page.getByText(/^Picked L3 reasoning on/)).toBeVisible();
  await page.goto("/ask?q=Q008");
  await page.getByRole("link", { name: "See the SQL and actual vs predicted" }).click();
  await expect(page).toHaveURL(/\/results\?q=Q008&setup=L3-off$/);
  await expect(page.locator(".sql code")).toContainText(/SELECT/i);
  await expect(page.getByText("Actual vs predicted")).toBeVisible();
  await page.reload();                                       // deep link survives a refresh
  await expect(page.locator(".sql code")).toContainText(/SELECT/i);
  expect(errors).toEqual([]);
});

test("analysis: router, scan limit and safety sections", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/analysis");
  for (const h of ["Cost vs accuracy", "By difficulty", "Pre-flight: predicted vs actual", "Router", "Scan limit", "Safety"])
    await expect(page.getByRole("heading", { level: 2, name: h, exact: true })).toBeVisible();
  await expect(page.getByText("correlated subquery")).toBeVisible();
  await expect(page.locator(".stat b .odo").first()).toHaveAttribute("aria-label", "0");
  expect(errors).toEqual([]);
});
