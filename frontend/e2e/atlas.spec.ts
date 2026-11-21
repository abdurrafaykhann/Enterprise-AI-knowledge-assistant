import { Browser, expect, Page, test } from "@playwright/test";

// Serial: later tests build on state created by earlier ones (uploads, sharing, approvals).
test.describe.configure({ mode: "serial" });

async function signIn(page: Page, person: RegExp) {
  await page.goto("/signin");
  await page.getByRole("button", { name: person }).click();
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
}

async function newSession(browser: Browser, person: RegExp) {
  const context = await browser.newContext();
  const page = await context.newPage();
  await signIn(page, person);
  return { context, page };
}

async function ask(page: Page, question: string) {
  await page.getByRole("link", { name: "Ask", exact: true }).click();
  await page.getByLabel("Your question").fill(question);
  await page.getByLabel("Your question").press("Enter");
}

const lastAnswer = (page: Page) => page.locator(".turn.assistant").last();

test("cinematic landing renders the 3D scene, its demos drive the page, and routes to sign-in", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/?q=low");
  await expect(page.getByRole("heading", { level: 1 })).toHaveAccessibleName(/Know what your company knows/);
  await expect(page.locator(".cs-canvas canvas")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".cs.is-live")).toBeVisible({ timeout: 30_000 }); // preloader finished
  // citation chips light up their source
  await page.locator("#ch-01").scrollIntoViewIfNeeded();
  await page.getByRole("button", { name: "Show source 6" }).click();
  await expect(page.locator(".cs-src.on")).toContainText("supplier_contract_2024.pdf");
  // switching person locks documents
  await page.locator("#ch-02").scrollIntoViewIfNeeded();
  await page.getByRole("tab", { name: /Ben/ }).click();
  await expect(page.locator(".cs-vault li.locked")).toHaveCount(3);
  await page.getByRole("tab", { name: /Amira/ }).click();
  await expect(page.locator(".cs-vault li.locked")).toHaveCount(0);
  // the agent waits at the gate for approval
  await page.locator("#ch-04").scrollIntoViewIfNeeded();
  await expect(page.locator(".cs-steps li.wait")).toBeVisible({ timeout: 15_000 });
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.getByRole("link", { name: "Try the live demo" }).first().click();
  await expect(page).toHaveURL(/\/signin$/);
  expect(errors).toEqual([]);
});

test("the previous landing design is kept as a draft at /draft", async ({ page }) => {
  await page.goto("/draft?scene=0");
  await expect(page.getByRole("heading", { level: 1 })).toHaveAccessibleName(/Ask your company anything/);
});

test("sign-in rejects a wrong password and accepts the right one", async ({ page }) => {
  await page.goto("/signin");
  await page.getByLabel("Email").fill("ben@northwind.example");
  await page.getByLabel("Password").fill("definitely-wrong");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Incorrect email or password");
  await page.getByLabel("Password").fill("demo-password");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page.getByText("Ben Carter")).toBeVisible();
});

test("employee gets a cited answer, inspects the source and the PDF preview", async ({ page }) => {
  await signIn(page, /Ben Carter/);
  await ask(page, "How many sick days do I get per year?");

  const answer = lastAnswer(page);
  await expect(answer.locator(".badge")).toContainText("Supported by documents");
  await expect(answer).toContainText("10 paid sick days");
  await answer.locator("button.cite").first().click(); // an inline [n] chip opens its source
  const explorer = page.getByRole("complementary", { name: "Source explorer" });
  await expect(explorer).toBeVisible();
  await answer.locator("button.card.cited", { hasText: "leave_policy.pdf" }).click(); // so does a card
  await expect(explorer.locator("blockquote.excerpt")).toContainText("sick days");
  await expect(explorer).toContainText("leave_policy.pdf");

  await explorer.getByRole("tab", { name: "Document preview" }).click();
  await expect(explorer.locator(".pdf-page canvas")).toBeVisible({ timeout: 30_000 });
  await expect(explorer).toContainText("Page 1 of");
  await expect(explorer.locator(".hl").first()).toBeVisible(); // cited text is highlighted

  await answer.getByRole("button", { name: "Helpful", exact: true }).click();
  await expect(answer).toContainText("Thanks for the feedback");
});

test("an answer the documents cannot support says so instead of guessing", async ({ page }) => {
  await signIn(page, /Ben Carter/);
  await ask(page, "What is the capital of Australia?");
  await expect(lastAnswer(page).locator(".badge")).toContainText("Not found in documents");
  await expect(lastAnswer(page)).toContainText("couldn't find this in the documents you have access to");
});

test("conversation history is saved, searchable and restored after a reload", async ({ page }) => {
  await signIn(page, /Ben Carter/);
  await ask(page, "How soon must I file expense claims?");
  await expect(lastAnswer(page)).toContainText("within 30 days");
  await page.getByRole("link", { name: "Ask", exact: true }).click();

  const search = page.getByLabel("Search conversations");
  await search.fill("expense claims");
  await expect(page.getByRole("navigation", { name: "Conversations" })).toContainText("expense claims");
  await search.fill("zzz-no-such-thing");
  await expect(page.getByText("No matches.")).toBeVisible();
  await search.fill("");

  await page.getByRole("navigation", { name: "Conversations" }).getByRole("button", { name: /expense claims/ }).first().click();
  await page.reload();
  await expect(page.locator(".turn.user").first()).toContainText("expense claims");
  await expect(lastAnswer(page)).toContainText("within 30 days");
  await expect(lastAnswer(page).locator("button.cite").first()).toBeVisible();
});

test("an employee cannot see, retrieve or administer restricted material", async ({ page }) => {
  await signIn(page, /Ben Carter/);
  await ask(page, "What is the liability cap with Harbor Parts?");
  await expect(lastAnswer(page).locator(".badge")).toContainText("Not found in documents");
  await ask(page, "What is the VP salary band?");
  await expect(lastAnswer(page).locator(".badge")).toContainText("Not found in documents");

  await page.getByRole("link", { name: "Library" }).click();
  const collections = page.getByLabel("Collections");
  await expect(collections.getByRole("button", { name: /Company Policies/ })).toBeVisible();
  await expect(collections.getByRole("button", { name: /^Contracts/ })).toHaveCount(0);
  await expect(page.getByText("executive_compensation.md")).toHaveCount(0);
  await expect(page.getByText("Drop files here")).toHaveCount(0); // read-only for employees

  await expect(page.getByRole("link", { name: "Admin" })).toHaveCount(0);
  await page.goto("/admin");
  await expect(page).not.toHaveURL(/\/admin/);
});

test("administrator uploads, sees processing results and failures, and deletes", async ({ page }) => {
  await signIn(page, /Amira Hassan/);
  await page.getByRole("link", { name: "Library" }).click();
  await expect(page.getByText("supplier_contract_2025.pdf")).toBeVisible();

  const good = { name: "parking_policy.txt", mimeType: "text/plain", buffer: Buffer.from("Parking policy: employees may park in lot B. Visitors must register at reception.") };
  await page.setInputFiles("input[type=file]", good);
  const row = page.locator(".row", { hasText: "parking_policy.txt" });
  await expect(row).toContainText("Searchable", { timeout: 60_000 });

  await page.setInputFiles("input[type=file]", good); // identical content
  await expect(page.getByText(/already in the library/)).toBeVisible();

  await page.setInputFiles("input[type=file]", { name: "broken.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 not a real pdf") });
  const bad = page.locator(".row", { hasText: "broken.pdf" });
  await expect(bad).toContainText("Failed", { timeout: 60_000 });
  await bad.locator("button.row-main").click();
  await expect(bad).toContainText("corrupt_file");
  await expect(page.getByText(/failed processing and is not searchable/)).toBeVisible();

  await page.setInputFiles("input[type=file]", { name: "tool.exe", mimeType: "application/octet-stream", buffer: Buffer.from("MZ binary") });
  await expect(page.getByText(/Unsupported file type/)).toBeVisible();

  page.once("dialog", (d) => d.accept());
  await bad.getByRole("button", { name: "Delete" }).click();
  await expect(page.locator(".row", { hasText: "broken.pdf" })).toHaveCount(0);
});

test("sharing a collection with an employee takes effect immediately", async ({ page, browser }) => {
  const ben = await newSession(browser, /Ben Carter/);
  await ask(ben.page, "What is the liability cap with Harbor Parts?");
  await expect(lastAnswer(ben.page).locator(".badge")).toContainText("Not found in documents");

  await signIn(page, /Amira Hassan/);
  await page.getByRole("link", { name: "Library" }).click();
  await page.getByLabel("Collections").getByRole("button", { name: /^Contracts/ }).click();
  await page.getByLabel("Collections").getByRole("button", { name: /Share/ }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel(/Ben Carter/).check();
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toHaveCount(0);

  await ask(ben.page, "What is the liability cap with Harbor Parts?");
  await expect(lastAnswer(ben.page).locator(".badge")).toContainText("Supported by documents");
  await expect(lastAnswer(ben.page)).toContainText("500,000");
  await ben.context.close();
});

test("the agent only runs enabled tools and consequential actions wait for approval", async ({ page }) => {
  await signIn(page, /Amira Hassan/);
  await page.getByRole("link", { name: "Agent" }).click();
  await expect(page.getByText("The agent is switched off")).toBeVisible();

  const admin = page.locator("fieldset.admin");
  await admin.getByLabel("Enable the agent for this organization").check();
  for (const t of ["compare_documents", "send_external"]) await admin.getByLabel(t, { exact: true }).check();
  await admin.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Give the agent a task")).toBeVisible();

  const runner = page.locator(".runner");
  await runner.getByLabel("Tool").selectOption("compare_documents");
  await runner.locator("select[multiple]").selectOption([{ label: "supplier_contract_2024.pdf" }, { label: "supplier_contract_2025.pdf" }]);
  await runner.getByRole("button", { name: "Run" }).click();
  await expect(runner.locator(".result")).toContainText("Compared 2 documents");

  await runner.getByLabel("Tool").selectOption("send_external");
  await runner.getByLabel("Subject").fill("Contract update");
  await runner.getByLabel("Body").fill("The 2025 amendment changes payment terms.");
  page.once("dialog", (d) => d.accept());
  await runner.getByRole("button", { name: "Run" }).click();
  await expect(runner.locator(".result")).toContainText("will NOT be sent until an administrator approves");

  const approvals = page.locator("section.panel", { hasText: "Approvals" });
  await expect(approvals).toContainText("Contract update");
  await expect(approvals).toContainText("pending");
  await approvals.getByRole("button", { name: "Approve" }).click();
  await expect(approvals).toContainText("Not delivered: No webhook is configured");
  await expect(page.locator(".logrow", { hasText: "send_external" })).toContainText("pending approval");
});

test("administration shows accurate analytics, people, limits, audit and health", async ({ page }) => {
  await signIn(page, /Amira Hassan/);
  await page.getByRole("link", { name: "Admin" }).click();
  await expect(page.locator(".stat", { hasText: "Questions" }).first()).toBeVisible();
  await expect(page.locator(".viz-plot svg").first()).toBeVisible();
  await page.getByRole("button", { name: "View as table" }).first().click();
  await expect(page.locator(".viz-table table").first()).toBeVisible();

  await page.getByRole("tab", { name: "People" }).click();
  await expect(page.getByText("Ben Carter")).toBeVisible();
  await expect(page.getByText("amira@northwind.example")).toBeVisible();

  await page.getByRole("tab", { name: "Audit log" }).click();
  await expect(page.locator(".auditrow", { hasText: "chat.ask" }).first()).toBeVisible();
  await expect(page.locator(".auditrow", { hasText: "action.approved" }).first()).toBeVisible();

  await page.getByRole("tab", { name: "System health" }).click();
  await expect(page.locator(".hcard", { hasText: "Row-level security" })).toContainText("enforced");
  await expect(page.locator(".hcard", { hasText: "Vector search" })).toContainText("pgvector");

  await page.getByRole("tab", { name: "Limits & retention" }).click();
  await expect(page.getByLabel(/Questions per day/)).toHaveValue("200");
});
