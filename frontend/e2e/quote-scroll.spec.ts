import { expect, test } from "@playwright/test";

// The quote table may scroll sideways, never up and down: not while its rows animate in, and not at rest.
const kinds = { logged: "/ask?q=Q008", typed: "/ask#own=How%20many%20claims%20did%20Ohio%20members%20file%20in%202025%3F" };

for (const width of [390, 1024, 1440]) for (const [kind, url] of Object.entries(kinds)) {
  test(`${kind} quote table never scrolls vertically at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.addInitScript(() => {
      const w = window as unknown as { frames: number; bad: string[] };
      w.frames = 0; w.bad = [];
      const look = () => {
        const el = document.querySelector(".quote-scroll");
        if (el) {
          w.frames++;
          const over = el.scrollHeight - el.clientHeight, y = getComputedStyle(el).overflowY;
          if ((over > 0 && y !== "hidden") || el.scrollTop !== 0) w.bad.push(`${over}px over, overflow-y ${y}`);
        }
        requestAnimationFrame(look);
      };
      requestAnimationFrame(look);
    });
    await page.goto(url);
    const table = page.locator(".quote-scroll");
    await expect(table.locator("tbody tr")).toHaveCount(8);
    await page.waitForTimeout(900);
    // new numbers and rows on the same page
    if (kind === "logged") await page.locator(".picker-item").nth(1).click();
    else await page.getByRole("textbox", { name: /Your question/ }).fill("What is the average premium of active auto policies by state?");
    await page.waitForTimeout(1300);
    const { frames, bad } = await page.evaluate(() => {
      const w = window as unknown as { frames: number; bad: string[] };
      return { frames: w.frames, bad: [...new Set(w.bad)] };
    });
    expect(frames).toBeGreaterThan(20);
    expect(bad).toEqual([]);
    // at rest nothing is cut off, and the wheel moves the page, not the table
    expect(await table.evaluate((el) => el.scrollHeight - el.clientHeight)).toBeLessThanOrEqual(0);
    await table.hover();
    await page.mouse.wheel(0, 200);
    await page.waitForTimeout(200);
    expect(await table.evaluate((el) => el.scrollTop)).toBe(0);
  });
}
