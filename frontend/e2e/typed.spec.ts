import { expect, test, type Page } from "@playwright/test";

const Q = "How many claims did Ohio members file in 2025?";
const box = (page: Page) => page.getByRole("textbox", { name: /Your question/ });
function watch(page: Page) {
  const errors: string[] = [], urls: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("request", (r) => urls.push(r.url() + (r.postData() ?? "")));
  return { errors, urls };
}

test("typed question: from Home to a price, with nothing sent and one spoken update", async ({ page }) => {
  const { errors, urls } = watch(page);
  await page.goto("/");
  await page.getByRole("link", { name: "Price your own question" }).click();
  await expect(page).toHaveURL(/\/ask#own$/);
  await expect(box(page)).toBeVisible();
  await page.evaluate(() => {
    const w = window as unknown as { said: string[]; priced: number };
    w.said = []; w.priced = 0;
    new MutationObserver(() => w.said.push(document.querySelector('.typed-said')!.textContent!))
      .observe(document.querySelector('.typed-said')!, { childList: true, characterData: true, subtree: true });
    new MutationObserver((l) => { w.priced += l.filter((m) => m.attributeName === "aria-label").length; })
      .observe(document.querySelector(".typed-readout")!, { attributes: true, attributeFilter: ["aria-label"], subtree: true });
  });
  await box(page).pressSequentially(Q, { delay: 40 });
  await expect(page.locator(".quote-table tbody tr")).toHaveCount(8);
  await expect(page.locator("tr[data-pick]")).toContainText("L2 reasoning off");
  await expect(page.locator('.typed-said')).toContainText("Priced. Best pick L2 reasoning off");
  const { said, priced } = await page.evaluate(() => {
    const w = window as unknown as { said: string[]; priced: number };
    return { said: w.said, priced: w.priced };
  });
  expect(said).toHaveLength(1);
  expect(priced).toBeLessThanOrEqual(1); // the numbers did not move on every key
  await expect(page).toHaveURL(/\/ask#own$/);
  expect(urls.filter((u) => /Ohio/i.test(u))).toEqual([]);
  expect(errors).toEqual([]);
});

test("typed question: the copied link reopens it, and the server never sees the text", async ({ browser }) => {
  const ctx = await browser.newContext({ permissions: ["clipboard-read", "clipboard-write"] });
  const page = await ctx.newPage();
  await page.goto("/ask#own");
  await box(page).fill(Q);
  await page.getByRole("button", { name: "Copy link" }).click();
  await expect(page.getByText("Link copied. It contains your question.")).toBeVisible();
  const link = await page.evaluate(() => navigator.clipboard.readText());
  expect(link).toContain("/ask#own=How%20many%20claims");
  const other = await ctx.newPage();
  const { urls } = watch(other);
  await other.goto(link);
  await expect(box(other)).toHaveValue(Q);
  await expect(other.locator(".quote-table tbody tr")).toHaveCount(8);
  expect(urls.length).toBeGreaterThan(2);
  expect(urls.filter((u) => /Ohio/i.test(u))).toEqual([]);
  // another link pasted into the same tab
  await other.evaluate(() => { location.hash = "#own=Average%20premium%20of%20active%20policies%3F"; });
  await expect(box(other)).toHaveValue("Average premium of active policies?");
  await ctx.close();
});

for (const how of ["mouse", "Enter", "Space", "tap on a phone"] as const) {
  test(`typed question: not recognized, then Price it anyway, by ${how}`, async ({ browser }) => {
    const phone = how === "tap on a phone";
    const ctx = await browser.newContext(phone ? { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true } : {});
    const page = await ctx.newPage();
    await page.goto("/ask#own");
    await box(page).fill("How many customers do we have in Georgia?"); // answerable, but the word check misses it
    await expect(page.getByRole("heading", { name: "I don't recognize this as a question about the insurance data." })).toBeVisible();
    await expect(page.locator(".quote-table")).toHaveCount(0);
    const button = page.getByRole("button", { name: "Price it anyway" });
    expect((await button.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    if (phone) await button.tap();
    else if (how === "mouse") await button.click();
    else {
      await page.getByRole("button", { name: "Copy link" }).focus();
      await page.keyboard.press("Tab"); // the next stop after the question's own controls
      await expect(button).toBeFocused();
      await page.keyboard.press(how);
    }
    await expect(page.locator(".quote-table tbody tr")).toHaveCount(8);
    await expect(page.getByText("This is a price only. It doesn't mean the data can answer the question.")).toBeVisible();
    await expect(page.getByRole("heading", { name: "How many customers do we have in Georgia?" })).toBeFocused();
    await ctx.close();
  });
}

for (const width of [390, 768, 1024, 1440]) {
  test(`typed question fits at ${width}px, even as one 300-character word`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(`/ask#own=claims%20${"x".repeat(293)}`);
    await expect(page.locator(".quote-table tbody tr")).toHaveCount(8);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    if (width < 1024) return;
    const { sw, cw } = await page.locator(".quote-scroll").evaluate((el) => ({ sw: el.scrollWidth, cw: el.clientWidth }));
    expect(sw).toBeLessThanOrEqual(cw);
  });
}

test("typed question: reduced motion shows the price with no movement", async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await page.goto("/ask#own=How%20many%20claims%20in%202025%3F");
  await expect(page.locator(".quote-table tbody tr")).toHaveCount(8);
  expect(await page.locator(".typed").evaluate((el) => el.getAnimations({ subtree: true }).filter((a) => a.playState === "running").length)).toBe(0);
  await ctx.close();
});
