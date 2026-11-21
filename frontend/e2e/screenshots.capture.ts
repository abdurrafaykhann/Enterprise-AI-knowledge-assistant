import { expect, Page, test } from "@playwright/test";

const OUT = "../docs/screenshots";

async function signIn(page: Page, person: RegExp) {
  await page.goto("/signin");
  await page.getByRole("button", { name: person }).click();
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
}
async function ask(page: Page, q: string) {
  await page.getByLabel("Your question").fill(q);
  await page.getByLabel("Your question").press("Enter");
  await expect(page.locator(".turn.assistant .badge").last()).toBeVisible({ timeout: 30_000 });
}

test.setTimeout(200_000);
test.use({ viewport: { width: 1360, height: 860 } });

test("capture light-mode screens", async ({ browser }) => {
  const ctx = await browser.newContext({ colorScheme: "light", viewport: { width: 1360, height: 860 } });
  const page = await ctx.newPage();
  await page.goto("/signin");
  await page.screenshot({ path: `${OUT}/01-sign-in.png` });

  await signIn(page, /Chloe Diaz/);
  await page.getByRole("link", { name: "Ask", exact: true }).click();
  await page.waitForTimeout(600);
  await page.screenshot({ path: `${OUT}/02-ask-empty.png` });
  await ask(page, "What are the payment terms and late interest in the Harbor Parts agreements?");
  await page.waitForTimeout(500);
  await page.locator("button.card.cited").first().click();
  await page.getByRole("tab", { name: "Document preview" }).click();
  await expect(page.locator(".pdf-page canvas")).toBeVisible({ timeout: 30_000 });
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${OUT}/03-answer-sources-preview.png` });
  await ask(page, "What is the capital of Australia?");
  await page.waitForTimeout(400);
  await page.screenshot({ path: `${OUT}/04-not-found.png` });

  const admin = await ctx.newPage();
  await ctx.clearCookies();
  await signIn(admin, /Amira Hassan/);
  await admin.getByRole("link", { name: "Ask", exact: true }).click();
  for (const q of ["How many vacation days do I get each year?", "How soon must I file expense claims?", "What is the VP salary band?", "What is the best pizza topping?", "Where do I send a suspicious email?"]) await ask(admin, q);
  await admin.getByRole("link", { name: "Library" }).click();
  await admin.waitForTimeout(800);
  await admin.screenshot({ path: `${OUT}/05-library.png` });
  await admin.getByRole("link", { name: "Home", exact: true }).click();
  await admin.waitForTimeout(1000);
  await admin.screenshot({ path: `${OUT}/06-command-center.png`, fullPage: true });
  await admin.getByRole("link", { name: "Admin" }).click();
  await admin.waitForTimeout(1200);
  await admin.screenshot({ path: `${OUT}/07-admin-analytics.png`, fullPage: true });
  await admin.getByRole("tab", { name: "System health" }).click();
  await admin.waitForTimeout(500);
  await admin.screenshot({ path: `${OUT}/08-system-health.png` });
  await admin.getByRole("link", { name: "Agent" }).click();
  await admin.waitForTimeout(800);
  await admin.screenshot({ path: `${OUT}/09-agent.png`, fullPage: true });
  await ctx.close();
});

test("capture dark and mobile", async ({ browser }) => {
  const dark = await browser.newContext({ colorScheme: "dark", viewport: { width: 1360, height: 860 } });
  const page = await dark.newPage();
  await signIn(page, /Ben Carter/);
  await page.getByRole("link", { name: "Ask", exact: true }).click();
  await ask(page, "How many days a week can I work from home?");
  await page.locator("button.card.cited").first().click();
  await page.waitForTimeout(700);
  await page.screenshot({ path: `${OUT}/10-dark-answer.png` });
  await dark.close();

  const phone = await browser.newContext({ colorScheme: "light", viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const m = await phone.newPage();
  await m.goto("/signin");
  await m.getByRole("button", { name: /Ben Carter/ }).click();
  await m.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(m.getByRole("heading", { name: "Command center" })).toBeVisible();
  await m.goto("/ask");
  await ask(m, "How many sick days do I get per year?");
  await m.waitForTimeout(500);
  await m.screenshot({ path: `${OUT}/11-mobile.png` });
  await phone.close();
});
