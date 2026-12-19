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
  await page.getByRole("radio", { name: "L0" }).click();
  await expect(ticket).toContainText("Baseline fare");
  await expect(tokens.locator(".odo")).not.toHaveAttribute("aria-label", before!);
  await page.getByRole("switch").click();
  await expect(page.getByRole("switch")).toHaveAttribute("aria-checked", "true");
  await expect(page.getByRole("heading", { name: "How a quote is made" })).toBeVisible();
  await page.getByRole("button", { name: "See the results" }).click();
  await expect(page.getByRole("heading", { name: "Measured so far" })).toBeInViewport();
  await expect(page.getByText(/Grid in progress, n = /)).toBeVisible();
  expect(errors).toEqual([]);
});

for (const [path, title] of [["/ask", "Ask"], ["/results", "Results"], ["/analysis", "Analysis"], ["/settings", "Settings"]]) {
  test(`route ${path} renders and nav reaches it`, async ({ page }) => {
    const errors = watchErrors(page);
    await page.goto("/");
    await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: title }).click();
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    await expect(page.getByText(/Not built yet/)).toBeVisible();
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
  expect(await page.locator(".particles").evaluate((c: HTMLCanvasElement) => c.width)).toBe(300); // never sized: effect off
  await ctx.close();
});
