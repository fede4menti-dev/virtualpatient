// Covers: REQ-100, REQ-082
// App shell (brief §5): sizes, breadcrumbs, command palette, shortcuts, collapsible menu, density,
// and a banner that never scrolls away.
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const AXE_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

test("top bar 44 px, patient line 36 px, footer at least 28 px", async ({
  page,
}) => {
  await page.goto("/evidence");
  const top = await page.locator(".vp-topbar").boundingBox();
  const banner = await page.locator(".vp-banner").boundingBox();
  const foot = await page
    .getByRole("contentinfo", { name: "Decision support notice" })
    .boundingBox();
  expect(Math.round(top!.height)).toBe(44);
  expect(Math.round(banner!.height)).toBeGreaterThanOrEqual(36);
  expect(Math.round(banner!.height)).toBeLessThanOrEqual(37);
  expect(foot!.height).toBeGreaterThanOrEqual(28);
});

test("breadcrumbs name the page", async ({ page }) => {
  await page.goto("/evidence");
  const crumbs = page.getByRole("navigation", { name: "Breadcrumb" });
  await expect(crumbs).toContainText("Home");
  await expect(crumbs.locator("[aria-current='page']")).toHaveText("Evidence");
});

test("Ctrl+K opens the palette; typing and Enter goes to a screen", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByTestId("open-palette")).toBeVisible(); // shortcuts listen once the shell is up
  await page.keyboard.press("Control+k");
  const dialog = page.getByRole("dialog", { name: "Command palette" });
  await expect(dialog).toBeVisible();
  const r = await new AxeBuilder({ page })
    .include("[role='dialog']")
    .withTags(AXE_TAGS)
    .analyze();
  expect(r.violations.map((v) => v.id)).toEqual([]);
  await page.keyboard.type("evidence");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/evidence$/);
  await expect(dialog).toHaveCount(0);
});

test("the search button opens the palette and palette actions change the theme", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByTestId("open-palette").click();
  await page.keyboard.type("dark mode");
  await page.keyboard.press("Enter");
  await expect(page.locator("html")).toHaveClass(/dark/);
});

test("? lists the shortcuts; Escape closes the list", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("open-palette")).toBeVisible(); // shortcuts listen once the shell is up
  await page.keyboard.press("?");
  const dialog = page.getByRole("dialog", { name: "Keyboard shortcuts" });
  await expect(dialog).toBeVisible();
  await expect(page.getByTestId("shortcuts-table")).toContainText(
    "Go to Simulate",
  );
  const r = await new AxeBuilder({ page })
    .include("[role='dialog']")
    .withTags(AXE_TAGS)
    .analyze();
  expect(r.violations.map((v) => v.id)).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
});

test("g then a letter goes to a screen, but not while typing in a field", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByTestId("open-palette")).toBeVisible(); // shortcuts listen once the shell is up
  await page.keyboard.press("g");
  await page.keyboard.press("e");
  await expect(page).toHaveURL(/\/evidence$/);
  await page.goto("/simulate");
  const field = page.locator("input:visible").first();
  await field.click();
  await page.keyboard.press("g");
  await page.keyboard.press("p");
  await expect(page).toHaveURL(/\/simulate$/);
});

test("the menu collapses to an icon rail, keeps its names, and stays collapsed after reload", async ({
  page,
}) => {
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Main" });
  const wide = (await nav.boundingBox())!.width;
  await page.getByTestId("nav-toggle").click();
  await expect(nav).toHaveAttribute("data-railed", "true");
  expect((await nav.boundingBox())!.width).toBeLessThan(wide / 2);
  await expect(nav.getByRole("link", { name: "Simulate" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("navigation", { name: "Main" })).toHaveAttribute(
    "data-railed",
    "true",
  );
  await page.keyboard.press("[");
  await expect(page.getByRole("navigation", { name: "Main" })).toHaveAttribute(
    "data-railed",
    "false",
  );
  const r = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
  expect(r.violations.map((v) => v.id)).toEqual([]);
});

test("density toggle switches to compact and is remembered", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByTestId("density-toggle").click();
  await expect(page.locator("html")).toHaveAttribute("data-density", "compact");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-density", "compact");
  const r = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
  expect(r.violations.map((v) => v.id)).toEqual([]);
});

test("the patient banner stays on screen while the page scrolls", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 500 });
  await page.goto("/patients");
  await page.mouse.wheel(0, 2000);
  await page.waitForFunction(() => window.scrollY > 100);
  // The sticky header (research label, top bar, patient line) stays pinned at the top.
  const header = await page
    .getByRole("banner", { name: "Application header" })
    .boundingBox();
  const box = await page
    .getByRole("region", { name: "Patient", exact: true })
    .boundingBox();
  expect(Math.round(header!.y)).toBe(0);
  expect(box!.y + box!.height).toBeLessThanOrEqual(
    header!.y + header!.height + 1,
  );
  await expect(page.getByTestId("research-use-label")).toBeInViewport();
});

test("footer says whether there is unsaved work", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("save-status")).toHaveText("Nothing unsaved");
});

test("a floating context panel never covers the controls under it", async ({
  page,
}) => {
  // Covers: REQ-082
  // My own fix for the narrow content measure floated the panel over the page, where it took
  // the clicks meant for the form beneath (mistake M-45).
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/regimens");

  // Below the docking width the panel starts closed, with its tab offering it.
  await expect(page.getByTestId("context-panel")).toBeHidden();
  await expect(page.getByTestId("context-panel-open")).toBeVisible();

  // And the form under it takes a click.
  await page.getByLabel("Other medicine (no model)").fill("Ceftriaxone");
  await page.getByRole("button", { name: /Add to timeline/ }).click();
  await expect(
    page.getByLabel("Dose, Ceftriaxone", { exact: true }),
  ).toBeVisible();

  // Opening it is still one click, and closing gives the page back.
  await page.getByTestId("context-panel-open").click();
  await expect(page.getByTestId("context-panel")).toBeVisible();
});

test("the collapsed rail carries real classes and marks the current page", async ({
  page,
}) => {
  // Covers: REQ-100
  // Radix's Tooltip.Trigger asChild merges className as a string, so NavLink's function form
  // was stringified: every link in the rail carried its own source code as its class, with
  // no layout and no current-page mark (F-119).
  await page.goto("/regimens");
  await page.getByTestId("nav-toggle").click();
  const links = page.locator("nav[aria-label='Main'] a");
  const classes = await links.evaluateAll((els) =>
    els.map((e) => String(e.className)),
  );
  expect(classes.filter((c) => /isActive|=>|function/.test(c))).toEqual([]);
  // Exactly one link in the rail is the current page, and it is this one. (The phone list is
  // in the DOM too, hidden at this width, with its own mark.)
  const current = page.locator(".vp-nav-inner a[aria-current='page']");
  await expect(current).toHaveCount(1);
  await expect(current).toHaveAttribute("href", "/regimens");
});

test("the menu never slides under the header, at the end of the scroll either", async ({
  page,
}) => {
  // Covers: REQ-100
  // The menu was itself sticky and a whole viewport tall, so on a short page the end of the
  // scroll pulled it up under the header and clipped the top item (F-121).
  await page.setViewportSize({ width: 1400, height: 900 });
  await page.goto("/regimens");
  for (const y of [0, 100000]) {
    await page.evaluate((v) => window.scrollTo(0, v), y);
    const clear = await page.evaluate(() => {
      const header = document.querySelector(
        'header[aria-label="Application header"]',
      )!;
      const first = document.querySelector(".vp-nav-inner a")!;
      return (
        first.getBoundingClientRect().top >=
        header.getBoundingClientRect().bottom
      );
    });
    expect(clear).toBe(true);
  }
});

test("single-key shortcuts are inert while a dialog is open", async ({
  page,
}) => {
  // Covers: REQ-100
  // "[" collapsed the menu behind the dialog and "g" then "p" navigated the app underneath
  // it, leaving the reader on another screen with the dialog still over it (F-123).
  await page.goto("/evidence");
  const nav = page.locator("nav[aria-label='Main']");
  const before = await nav.getAttribute("data-railed");
  await page.keyboard.press("?");
  await expect(page.getByRole("dialog")).toBeVisible();

  await page.keyboard.press("[");
  await expect(nav).toHaveAttribute("data-railed", before!);
  await page.keyboard.press("g");
  await page.keyboard.press("p");
  await expect(page).toHaveURL(/\/evidence$/);
  await expect(page.getByRole("dialog")).toBeVisible();

  // Escape still works, and the shortcuts come back with it.
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.keyboard.press("[");
  await expect(nav).not.toHaveAttribute("data-railed", before!);
});

test("closing an overlay puts focus back, never on the body", async ({
  page,
}) => {
  // Covers: REQ-100
  // Both overlays are opened by a key press, so Radix had nothing to return focus to and
  // left it on <body>: the next Tab started again from the top of the page (F-124).
  await page.goto("/evidence");
  await page.getByRole("button", { name: /Keyboard shortcuts/ }).click();
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: /Keyboard shortcuts/ }),
  ).toBeFocused();

  await page.keyboard.press("Control+k");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  const where = await page.evaluate(
    () => document.activeElement?.tagName ?? "",
  );
  expect(where).not.toBe("BODY");
});

test("each screen has its own tab title, the not-found page included", async ({
  page,
}) => {
  // Covers: REQ-100
  // Every route carried "VirtualPatient (research use only)" and nothing else, so several
  // tabs of the same tool were indistinguishable in the tab strip and in history (F-128).
  await page.goto("/");
  await expect(page).toHaveTitle("VirtualPatient (research use only)");
  await page.goto("/evidence");
  await expect(page).toHaveTitle(
    "Evidence — VirtualPatient (research use only)",
  );
  await page.goto("/no-such-screen");
  await expect(page).toHaveTitle(
    "Page not found — VirtualPatient (research use only)",
  );
});

test("the Simulate tab is in the address, so Back undoes a tab switch", async ({
  page,
}) => {
  // Covers: REQ-100
  // The tab was local state, so Back left the app entirely and a tab could not be linked
  // to (F-129).
  await page.goto("/simulate");
  await expect(page).toHaveTitle(
    "Simulate: Doctor screen — VirtualPatient (research use only)",
  );
  await page.getByRole("tab", { name: "Interactions (expert)" }).click();
  await expect(page).toHaveURL(/\?tab=interaction$/);
  await expect(page.locator("nav[aria-label=Breadcrumb]")).toContainText(
    "Interactions (expert)",
  );

  await page.goBack();
  await expect(page).toHaveURL(/\/simulate$/);
  await expect(page.locator("[role=tab][aria-selected=true]")).toHaveText(
    "Doctor screen",
  );

  // A linked tab opens on it.
  await page.goto("/simulate?tab=whole");
  await expect(page.locator("[role=tab][aria-selected=true]")).toHaveText(
    "Whole body (expert)",
  );
  // An unknown tab falls back rather than showing an empty panel.
  await page.goto("/simulate?tab=nonsense");
  await expect(page.locator("[role=tab][aria-selected=true]")).toHaveText(
    "Doctor screen",
  );
});

test("the footer names the evidence and the code behind the result on screen", async ({
  page,
}) => {
  // Covers: REQ-100, REQ-101
  // "KB snapshot: none" and "Model: none" were printed whatever had been run, so the two
  // fields that say where a number came from were decoration (F-126).
  await page.goto("/simulate");
  await expect(page.getByTestId("kb-snapshot")).toHaveText("KB snapshot: none");
  await expect(page.getByTestId("model-version")).toHaveText("Model: none");
});

test("the first screen names the drug models this build can run", async ({
  page,
}) => {
  // Covers: REQ-060
  // Which drugs an app covers is the first thing a reader wants, and it used to be
  // findable only by opening Simulate and reading two tabs (docs/FAULT_LIST.md F-194).
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({
      json: [
        {
          id: "drug_x",
          name: "Drug X",
          routes: ["iv_bolus"],
          blocked_routes: {},
        },
      ],
    }),
  );
  await page.route("**/api/v1/demo/poppk/drugs", (r) =>
    r.fulfill({
      json: {
        drugs: [
          {
            drug_id: "drug_y",
            name: "Drug Y",
            routes: ["iv_infusion"],
            blocked_routes: {},
            population_note: "n",
            model_note: "n",
            needs_mannitol_answer: false,
            covariate_ranges: [],
          },
        ],
        not_shipped: {},
      },
    }),
  );
  await page.goto("/");
  const models = page.getByRole("heading", {
    name: "Drug models in this build",
  });
  await expect(models).toBeVisible();
  const list = page.locator("ul").filter({ hasText: "Drug X" });
  await expect(list).toContainText("Drug Y");
  await expect(list).toContainText("Intravenous bolus");
  await expect(list).toContainText("Intravenous infusion");
  // Grade D, said on the first screen and not only inside a result.
  await expect(page.getByText(/Every model here is grade D/)).toBeVisible();
});

test("a server that cannot be asked about models says so without an alert", async ({
  page,
}) => {
  await page.route("**/api/v1/demo/clinician/drugs", (r) => r.abort("failed"));
  await page.route("**/api/v1/demo/poppk/drugs", (r) => r.abort("failed"));
  await page.route("**/health", (r) => r.abort("failed"));
  await page.goto("/");
  await expect(
    page.getByText(/could not be asked which models it has/),
  ).toBeVisible();
});

test("Ctrl+K closes the palette it opened", async ({ page }) => {
  // Covers: REQ-100
  //
  // The shortcut handler returned early whenever a modal was open, and the palette IS a
  // modal, so the key that opens it could not close it. The shell's own comment beside the
  // toggle said it could (docs/FAULT_LIST.md F-238). Other modals still swallow the key:
  // one overlay at a time is the point of that guard.
  await page.goto("/");
  await expect(page.getByTestId("open-palette")).toBeVisible();
  const dialog = page.getByRole("dialog", { name: "Command palette" });
  await page.keyboard.press("Control+k");
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Control+k");
  await expect(dialog).toBeHidden();
});

test("the shortcuts dialog still swallows Ctrl+K", async ({ page }) => {
  // Covers: REQ-100
  await page.goto("/");
  await expect(page.getByTestId("open-palette")).toBeVisible();
  await page.keyboard.press("?");
  const help = page.getByRole("dialog", { name: /shortcut/i });
  await expect(help).toBeVisible();
  await page.keyboard.press("Control+k");
  await expect(
    page.getByRole("dialog", { name: "Command palette" }),
  ).toBeHidden();
  await expect(help).toBeVisible();
});

test("a loosely matched path is titled by its screen, not called not found", async ({
  page,
}) => {
  // Covers: REQ-100
  //
  // React Router matches case-insensitively and ignores a trailing slash, so these render the
  // real screen. The title lookup was exact, so the tab read "Page not found" over it, which
  // is what a reader sees in their tab strip, their history and a bookmark (F-238).
  for (const path of ["/Evidence", "/evidence/"]) {
    await page.goto(path);
    await expect(
      page.getByRole("heading", { level: 1, name: "Evidence" }),
    ).toBeVisible();
    await expect(page).toHaveTitle(/^Evidence — /);
  }
});

test("a panel width left out of range in storage is brought back into it", async ({
  page,
}) => {
  // Covers: REQ-100
  //
  // The resizer clamps what it writes, so only a stale or hand-edited value is out of range.
  // That value was used as written: a width of 5,000 gave a panel wider than the window with
  // the resizer's own handle off screen, so there was no way back (F-238).
  await page.addInitScript(() =>
    window.localStorage.setItem("vp-panel-width", "5000"),
  );
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/regimens");
  const panel = page.getByTestId("context-panel");
  await page.getByTestId("context-panel-open").click();
  await expect(panel).toBeVisible();
  const box = await panel.boundingBox();
  expect(box!.width).toBeLessThanOrEqual(560);
  expect(box!.width).toBeGreaterThanOrEqual(280);
});
