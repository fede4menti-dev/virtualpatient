// Covers: REQ-082, REQ-095, REQ-098
/**
 * Automated checks for the UI rules in docs/DESIGN_SYSTEM.md. Since the UI overhaul brief
 * (2026-12-14) the brief's rules replace the older P/U rules where they differ: text at least
 * 12 px in weights 400/500/600 (§3.1), colours only from the token file (§3.3), motion of at
 * most 200 ms with no overshoot (§3.4). Each test names the rule it enforces.
 */
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { NAV } from "../src/routes";
import { ismpProblems, visibleText } from "./fixtures/ismp";
import { fill, open } from "./fixtures/doctor";

const ROUTES = ["/", ...NAV.map((n) => n.path)];
const DESKTOP = { width: 1280, height: 800 };
const PHONE = { width: 390, height: 844 };

async function simulate(page: Page) {
  await open(page);
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("doctor-results")).toBeVisible();
}

async function noSideways(page: Page) {
  const [scroll, inner] = await page.evaluate(() => [
    document.documentElement.scrollWidth,
    window.innerWidth,
  ]);
  expect(scroll, "page scrolls sideways").toBeLessThanOrEqual(inner);
}

/** Every visible text run with its rendered size (SVG text scaled by its transform) and weight. */
async function smallOrThinText(page: Page) {
  return page.evaluate(() => {
    const bad: string[] = [];
    const walker = document.createTreeWalker(
      document.body,
      NodeFilter.SHOW_TEXT,
    );
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const text = (n.textContent ?? "").trim();
      const el = n.parentElement;
      if (!text || !el) continue;
      if (
        !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })
      )
        continue;
      const r = el.getBoundingClientRect();
      if (r.width <= 1 || r.height <= 1) continue; // screen-reader-only text
      const cs = getComputedStyle(el);
      let size = parseFloat(cs.fontSize);
      if (el instanceof SVGGraphicsElement) {
        // Scale of the element's transform; rotation-safe (a rotated axis title has a = 0).
        const m = el.getScreenCTM();
        size *= m ? Math.hypot(m.a, m.b) : 1;
      }
      const weight = parseInt(cs.fontWeight, 10);
      // Brief §3.1: nothing a clinician reads below 12 px; weights 400, 500 and 600 only.
      if (size < 11.95 || ![400, 500, 600].includes(weight))
        bad.push(`${text.slice(0, 40)} (${size.toFixed(1)}px, ${weight})`);
    }
    return bad;
  });
}

for (const viewport of [DESKTOP, PHONE]) {
  test.describe(`at ${viewport.width}px`, () => {
    test.use({ viewport });

    for (const path of ROUTES) {
      test(`nothing scrolls sideways; text at least 12 px in 400/500/600 (brief §3.1): ${path}`, async ({
        page,
      }) => {
        await page.goto(path);
        await noSideways(page);
        expect(await smallOrThinText(page)).toEqual([]);
      });
    }

    test("the same holds on a full result, chart included", async ({
      page,
    }) => {
      await simulate(page);
      await noSideways(page);
      expect(await smallOrThinText(page)).toEqual([]);
    });

    test("P5 every button and tab label stays on one line", async ({
      page,
    }) => {
      for (const path of ["/", "/simulate", "/regimens", "/patients"]) {
        if (path === "/simulate") await simulate(page);
        else await page.goto(path);
        // Measure the final rendering: web fonts change text widths.
        await page.evaluate(() => document.fonts.ready);
        // Only the text is measured. An icon's box can end half a pixel away from the text's, which
        // rounding once turned into a second "line" on some machines (M-30). A real wrap moves the
        // text down by a whole line, so lines are told apart by more than half a line height.
        const wrapped = await page.evaluate(() =>
          [...document.querySelectorAll<HTMLElement>(".vp-btn, [role=tab]")]
            .filter((b) => b.checkVisibility())
            .filter((b) => {
              const half = parseFloat(getComputedStyle(b).fontSize) / 2;
              const tops: number[] = [];
              const walk = document.createTreeWalker(b, NodeFilter.SHOW_TEXT);
              for (let n = walk.nextNode(); n; n = walk.nextNode()) {
                if (!n.textContent?.trim()) continue;
                const range = document.createRange();
                range.selectNodeContents(n);
                for (const r of range.getClientRects())
                  if (r.width > 0) tops.push(r.top);
              }
              const lines =
                tops.length === 0
                  ? 0
                  : 1 + tops.filter((t) => t - Math.min(...tops) > half).length;
              return lines > 1 || b.scrollWidth > b.clientWidth + 1;
            })
            .map((b) => b.textContent?.trim()),
        );
        expect(wrapped, `wrapped buttons on ${path}`).toEqual([]);
      }
    });
  });
}

test("P11 the focus ring is visible on keyboard focus", async ({ page }) => {
  await page.goto("/");
  // Wait for the app to be on screen before pressing a key: the press otherwise lands on a
  // document with nothing focusable in it yet, and the test fails for a reason that has
  // nothing to do with focus rings.
  await expect(
    page.getByRole("link", { name: "Skip to main content" }),
  ).toBeAttached();
  await page.keyboard.press("Tab");
  const ring = await page.evaluate(() => {
    const el = document.activeElement as HTMLElement;
    const cs = getComputedStyle(el);
    return {
      tag: el.tagName,
      style: cs.outlineStyle,
      width: parseFloat(cs.outlineWidth),
    };
  });
  expect(ring.tag).not.toBe("BODY");
  expect(ring.style).not.toBe("none");
  expect(ring.width).toBeGreaterThanOrEqual(2);
});

test("P15 full-height layout uses svh, and nothing uses 100vh", async ({
  page,
}) => {
  await page.goto("/");
  const found = await page.evaluate(() => {
    const rules: string[] = [];
    for (const sheet of document.styleSheets)
      for (const r of sheet.cssRules) rules.push(r.cssText);
    const all = rules.join("\n");
    return {
      svh: /\b100svh\b|min-height:\s*100svh|\bsvh\b/.test(all),
      vh: /\b100vh\b/.test(all),
    };
  });
  expect(found.svh).toBe(true);
  expect(found.vh).toBe(false);
  const shell = await page.evaluate(() => {
    const el = document.querySelector<HTMLElement>(".min-h-svh");
    return el
      ? el.getBoundingClientRect().height >= window.innerHeight - 1
      : false;
  });
  expect(shell).toBe(true);
});

/** Durations in ms from a CSS time list such as "0.12s, 160ms". */
function ms(list: string): number[] {
  return list
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean)
    .map((x) => (x.endsWith("ms") ? parseFloat(x) : parseFloat(x) * 1000));
}

test("motion: 200 ms or less, ease-out, no overshoot, compositor-only keyframes (brief §3.4)", async ({
  page,
}) => {
  await page.goto("/");
  const rules = await page.evaluate(() => {
    const out: {
      sel: string;
      tDur: string;
      tFn: string;
      tProp: string;
      aName: string;
      aDur: string;
      aFn: string;
      aIter: string;
    }[] = [];
    const frames: { name: string; props: string[] }[] = [];
    const visit = (list: CSSRuleList) => {
      for (const r of list) {
        if (r instanceof CSSKeyframesRule) {
          const props = new Set<string>();
          for (const k of r.cssRules) {
            const st = (k as CSSKeyframeRule).style;
            for (let i = 0; i < st.length; i++) props.add(st[i]!);
          }
          frames.push({ name: r.name, props: [...props] });
          continue;
        }
        if (r instanceof CSSStyleRule) {
          const st = r.style;
          if (st.transitionDuration || st.animationName)
            out.push({
              sel: r.selectorText,
              tDur: st.transitionDuration,
              tFn: st.transitionTimingFunction,
              tProp: st.transitionProperty,
              aName: st.animationName,
              aDur: st.animationDuration,
              aFn: st.animationTimingFunction,
              aIter: st.animationIterationCount,
            });
        }
        if ("cssRules" in r) visit((r as CSSGroupingRule).cssRules);
      }
    };
    for (const sheet of document.styleSheets) visit(sheet.cssRules);
    // Custom properties resolve on the root (the token durations live there).
    const root = getComputedStyle(document.documentElement);
    const resolve = (v: string) =>
      v.replace(/var\((--[\w-]+)\)/g, (_, n: string) =>
        root.getPropertyValue(n).trim(),
      );
    return {
      rules: out.map((r) => ({
        ...r,
        tDur: resolve(r.tDur),
        tFn: resolve(r.tFn),
        aDur: resolve(r.aDur),
        aFn: resolve(r.aFn),
      })),
      frames,
    };
  });
  const problems: string[] = [];
  // The one loop allowed: the indeterminate bar of a run in progress (loading, not a state change).
  const LOOPS = new Set(["vp-indeterminate"]);
  for (const r of rules.rules) {
    for (const d of ms(r.tDur))
      if (d > 200) problems.push(`${r.sel}: transition ${d} ms`);
    if (r.aName && !LOOPS.has(r.aName)) {
      for (const d of ms(r.aDur))
        if (d > 200) problems.push(`${r.sel}: animation ${r.aName} ${d} ms`);
      if (r.aIter === "infinite")
        problems.push(`${r.sel}: endless animation ${r.aName}`);
    }
    for (const fn of [r.tFn, r.aFn]) {
      for (const m of fn.matchAll(/cubic-bezier\(([^)]+)\)/g)) {
        const [, y1, , y2] = m[1]!.split(",").map(Number);
        if (y1! < 0 || y1! > 1 || y2! < 0 || y2! > 1)
          problems.push(`${r.sel}: overshoot ${m[0]}`);
      }
      if (/\b(ease-in-out|ease-in)\b/.test(fn) && !LOOPS.has(r.aName))
        problems.push(`${r.sel}: ${fn} (use ease-out)`);
    }
  }
  const compositor = new Set([
    "transform",
    "opacity",
    "filter",
    "clip-path",
    "translate",
    "scale",
    "rotate",
  ]);
  for (const f of rules.frames)
    for (const p of f.props)
      if (!compositor.has(p) && !p.startsWith("animation-timing"))
        problems.push(`@keyframes ${f.name}: ${p}`);
  expect(problems).toEqual([]);
});

test("a new result fades in once; reduced motion turns every animation off (brief §3.4)", async ({
  browser,
}) => {
  for (const reducedMotion of ["no-preference", "reduce"] as const) {
    const ctx = await browser.newContext({ reducedMotion });
    const page = await ctx.newPage();
    await simulate(page);
    const names = await page.evaluate(() =>
      document
        .getAnimations()
        .map((a) => (a as CSSAnimation).animationName ?? ""),
    );
    if (reducedMotion === "reduce") expect(names).toEqual([]);
    else {
      expect(names).toContain("vp-arrive");
      await page.evaluate(() =>
        Promise.allSettled(
          document
            .getAnimations()
            .filter((a) => a.effect?.getTiming().iterations !== Infinity)
            .map((a) => a.finished),
        ),
      );
      const r = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        .analyze();
      expect(r.violations.map((v) => v.id)).toEqual([]);
    }
    await ctx.close();
  }
});

test("U6 focus moves to the result heading so the answer is read first", async ({
  page,
}) => {
  await simulate(page);
  await expect(
    page.getByRole("heading", { level: 2, name: /what to expect/ }),
  ).toBeFocused();
});

test("U9 a run shows movement at once and counts seconds", async ({ page }) => {
  await open(page);
  await page.unroute("**/api/v1/demo/clinician/simulate");
  let release: () => void = () => {};
  const held = new Promise<void>((r) => (release = r));
  await page.route("**/api/v1/demo/clinician/simulate", async (route) => {
    await held;
    await route.fulfill({ status: 422, json: { detail: "BLOCKED: test" } });
  });
  await fill(page);
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("run-progress")).toBeVisible({ timeout: 100 });
  await expect(page.getByTestId("run-progress")).toContainText("s so far");
  release();
});

test("P8 while a new run is going the old result is dimmed as one layer and labelled as old", async ({
  page,
}) => {
  await simulate(page);
  await page.unroute("**/api/v1/demo/clinician/simulate");
  let release: () => void = () => {};
  const held = new Promise<void>((r) => (release = r));
  await page.route("**/api/v1/demo/clinician/simulate", async (route) => {
    await held;
    await route.fulfill({ status: 422, json: { detail: "BLOCKED: test" } });
  });
  await page.getByLabel("Dose (mg)").fill("2");
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  const stale = page.getByTestId("doctor-results-stale");
  await expect(stale).toContainText(
    "Showing the previous result until the new one is ready",
  );
  await expect(stale).toHaveAttribute("aria-busy", "true");
  await expect(stale).toHaveClass(/vp-busy/);
  // Only one result is ever presented as current.
  await expect(page.getByTestId("doctor-results")).toHaveCount(0);
  release();
  await expect(page.getByRole("alert")).toContainText("BLOCKED");
  await expect(stale).toHaveCount(0);
});

test("P14 every danger and caution notice states its urgency in words", async ({
  page,
}) => {
  await simulate(page);
  const notices = await page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>(".vp-notice")].map((n) => ({
      urgency: n.dataset.urgency ?? "",
      before: getComputedStyle(n, "::before").content,
      // SeverityAlert writes its word ("Critical", "Warning", "Info") as the first text instead.
      severity: n.dataset.severity ?? "",
      text: (n.textContent ?? "").trim(),
    })),
  );
  expect(notices.length).toBeGreaterThan(0);
  const WORD: Record<string, string> = {
    critical: "Critical:",
    warning: "Warning:",
    info: "Info:",
  };
  for (const n of notices) {
    if (n.severity) {
      expect(n.text.startsWith(WORD[n.severity]!)).toBe(true);
      continue;
    }
    expect(n.urgency.length).toBeGreaterThan(0);
    expect(n.before).toContain(n.urgency);
  }
});

/**
 * Every hex colour in the loaded style sheets. Only design/tokens.css may contain literal colours
 * (enforced by `vp-lint-web-tokens`), so this is the token palette, both themes included.
 */
async function tokenColours(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const text: string[] = [];
    const visit = (list: CSSRuleList) => {
      for (const r of list) {
        text.push(r.cssText);
        if ("cssRules" in r) visit((r as CSSGroupingRule).cssRules);
      }
    };
    for (const sheet of document.styleSheets) visit(sheet.cssRules);
    // Browsers serialise colours in cssText as rgb(); read both forms.
    const all = text.join("\n");
    // The minifier may shorten #ffffff to #fff.
    const hex = [...all.matchAll(/#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b/g)].map(
      (m) =>
        (
          "#" +
          (m[1]!.length === 3 ? [...m[1]!].map((c) => c + c).join("") : m[1]!)
        ).toLowerCase(),
    );
    const rgb = [...all.matchAll(/rgba?\((\d+),\s*(\d+),\s*(\d+)/g)].map(
      (m) =>
        "#" +
        [m[1], m[2], m[3]]
          .map((v) => Number(v).toString(16).padStart(2, "0"))
          .join(""),
    );
    return [...new Set([...hex, ...rgb])];
  });
}

test("every colour on screen comes from the token file, in light and dark (brief §3.3)", async ({
  page,
}) => {
  for (const dark of [false, true]) {
    await page.emulateMedia({ colorScheme: dark ? "dark" : "light" });
    await simulate(page);
    const allowed = await tokenColours(page);
    expect(
      allowed.length,
      "token colours found in the style sheets",
    ).toBeGreaterThan(40);
    const off = await page.evaluate((allowedHex) => {
      const cv = document
        .createElement("canvas")
        .getContext("2d", { willReadFrequently: true })!;
      const rgba = (c: string) => {
        cv.clearRect(0, 0, 1, 1);
        cv.fillStyle = "#000";
        cv.fillStyle = c;
        cv.fillRect(0, 0, 1, 1);
        return [...cv.getImageData(0, 0, 1, 1).data];
      };
      const tokens = allowedHex.map((h) =>
        [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)),
      );
      const near = ([r, g, b]: number[]) =>
        tokens.some(
          (t) =>
            Math.abs(t[0]! - r!) <= 2 &&
            Math.abs(t[1]! - g!) <= 2 &&
            Math.abs(t[2]! - b!) <= 2,
        );
      const bad = new Set<string>();
      for (const el of document.querySelectorAll<HTMLElement | SVGElement>(
        "body *",
      )) {
        if (!el.checkVisibility()) continue;
        const cs = getComputedStyle(el);
        const props: string[] = [];
        if (
          el.childNodes.length &&
          [...el.childNodes].some(
            (n) => n.nodeType === 3 && n.textContent!.trim(),
          )
        )
          props.push(cs.color);
        if (cs.backgroundColor !== "rgba(0, 0, 0, 0)")
          props.push(cs.backgroundColor);
        if (parseFloat(cs.borderTopWidth) > 0 && cs.borderTopStyle !== "none")
          props.push(cs.borderTopColor);
        // SVG paint that is drawn: not inside clip paths or defs, and no fill on a line.
        if (
          el instanceof SVGGeometryElement &&
          !el.closest("clipPath, defs, mask")
        ) {
          if (cs.fill !== "none" && !(el instanceof SVGLineElement))
            props.push(cs.fill);
          if (cs.stroke !== "none") props.push(cs.stroke);
        }
        for (const c of props) {
          if (!c || c.startsWith("url(")) continue;
          const v = rgba(c);
          if (v[3] === 0) continue;
          if (!near(v))
            bad.add(
              `${el.tagName.toLowerCase()}.${String(el.getAttribute("class") ?? "").slice(0, 30)}: ${c}`,
            );
        }
      }
      return [...bad];
    }, allowed);
    expect(off, dark ? "dark mode" : "light mode").toEqual([]);
  }
});

test("P2 the page has a description, theme colour, icon and a link preview image", async ({
  page,
  request,
}) => {
  await page.goto("/");
  for (const sel of [
    'meta[name="description"]',
    'meta[name="theme-color"]',
    'meta[property="og:title"]',
    'meta[property="og:description"]',
    'meta[property="og:image"]',
    'link[rel="icon"]',
    'link[rel="apple-touch-icon"]',
  ])
    await expect(page.locator(sel).first(), sel).toHaveCount(1);
  const img = await page
    .locator('meta[property="og:image"]')
    .getAttribute("content");
  const res = await request.get(img!);
  expect(res.status()).toBe(200);
  expect(res.headers()["content-type"]).toContain("image/png");
});

// No literal colours, sizes, spacing or radii in components: static checks `vp-lint-web-tokens` and `vp-tokens --check` (brief §3).

test("the restyled result passes axe in light and dark", async ({ page }) => {
  for (const dark of [false, true]) {
    await page.emulateMedia({ colorScheme: dark ? "dark" : "light" });
    await simulate(page);
    const r = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
      .analyze();
    expect(
      r.violations.map(
        (v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`,
      ),
    ).toEqual([]);
  }
});

/** Every visible text run, SVG text included (axis labels, readouts). */
test("ISMP: results and what-if text use mcg and units, with leading and no trailing zeros (brief §6.3)", async ({
  page,
}) => {
  await simulate(page);
  // Show a chart readout too, so its text is checked.
  await page.getByTestId("band-chart").first().focus();
  await page.keyboard.press("ArrowRight");
  expect(ismpProblems(await visibleText(page))).toEqual([]);
  await page.getByRole("button", { name: /Keep as scenario A/ }).click();
  await page.getByLabel("Dose (mg)").fill("2");
  await page.getByRole("button", { name: "Simulate", exact: true }).click();
  await expect(page.getByTestId("compare")).toBeVisible();
  expect(ismpProblems(await visibleText(page))).toEqual([]);
});

test("ISMP patterns catch the forms they ban and pass the correct ones", () => {
  // Every banned form is caught (one form can break more than one rule).
  for (const bad of [
    "12 µg/L",
    "3 ug",
    "100 IU",
    "5 U",
    "dose .5 mg",
    "5.0 mg",
    "2.50 mcg/L",
    "1 cc",
    "give qd",
    "6.30",
    "(0.50)",
    "1.23e+3",
  ]) {
    expect(ismpProblems([bad]), bad).not.toEqual([]);
  }
  expect(
    ismpProblems([
      "12 mcg/L",
      "100 units",
      "0.5 mg",
      "5 mg",
      "2.5 mcg/L",
      "Patient/example .gender",
      "UGT1A1",
      "CYP3A4",
      "6.3",
      "1,230",
      "0.0064",
      "10%",
      "20 h",
    ]),
  ).toEqual([]);
});

test("one content measure on every screen, and one heading size", async ({
  page,
}) => {
  // Covers: REQ-082
  // A docked context panel used to take 324 px from the body column on one screen in eight,
  // so the measure changed as the reader moved between them (F-081, F-082). Heading sizes
  // differed by screen as well (F-080).
  await page.setViewportSize({ width: 1440, height: 900 });
  const widths = new Set<number>();
  const sizes = new Set<number>();
  for (const route of ROUTES) {
    await page.goto(route);
    await expect(page.locator("main")).toBeVisible();
    const seen = await page.evaluate(() => {
      const inner = document.querySelector("main")?.firstElementChild;
      return {
        width: Math.round(inner?.getBoundingClientRect().width ?? 0),
        h2: [...document.querySelectorAll("h2")].map((h) =>
          Math.round(parseFloat(getComputedStyle(h).fontSize)),
        ),
      };
    });
    widths.add(seen.width);
    seen.h2.forEach((s) => sizes.add(s));
  }
  expect([...widths]).toEqual([1152]);
  expect([...sizes]).toEqual([23]);
});

test("every select is the app's own box, not the platform control", async ({
  page,
}) => {
  // Covers: REQ-082
  // Raw selects sat beside .vp-input text boxes with another border, another height and the
  // OS arrow (F-086).
  await page.goto("/evidence");
  // The filter row is drawn before any record arrives, so this needs no evidence service.
  await expect(page.getByLabel("Status")).toBeVisible();
  const boxes = await page.evaluate(() =>
    [...document.querySelectorAll("select")].map((s) => ({
      styled: s.classList.contains("vp-input"),
      appearance: getComputedStyle(s).appearance,
      width: Math.round(s.getBoundingClientRect().width),
      height: Math.round(s.getBoundingClientRect().height),
    })),
  );
  expect(boxes.length).toBeGreaterThan(2);
  for (const b of boxes) {
    expect(b.styled).toBe(true);
    expect(b.appearance).toBe("none");
  }
  // The filter row shares one width and one height.
  expect(new Set(boxes.map((b) => b.width)).size).toBe(1);
  expect(new Set(boxes.map((b) => b.height)).size).toBe(1);
});

/** One made-up evidence record, so Evidence renders its table and its column headers. */
async function mockRecords(page: Page): Promise<void> {
  await page.route("**/api/v1/evidence/record-types", (r) =>
    r.fulfill({
      json: { types: [{ entity_type: "reference_interval", count: 1 }] },
    }),
  );
  await page.route("**/api/v1/evidence/records**", (r) =>
    r.fulfill({
      json: {
        items: [
          {
            id: "draft:x:albumin_serum.reference_adult_high",
            store: "draft",
            name: "reference_adult_high",
            entity_type: "reference_interval",
            entity_ref: "albumin_serum",
            value_kind: "point",
            value: "51.4",
            unit: "g/L",
            dimension: "[mass] / [length] ** 3",
            ci_low: null,
            ci_high: null,
            ci_level: null,
            population: { age_group: "adult under 70 years" },
            status: "unverified",
            dosing_critical: false,
            source: {
              kind: "doi",
              identifier: "10.0/made-up",
              title: "A made-up source",
              year: 2026,
              url: null,
            },
            source_locator: "Table 1",
          },
        ],
        total: 1,
        truncated: false,
      },
    }),
  );
}

/** Everything a pointer must hit that is under 24px, on the page as it stands. */
async function targetsUnder24(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const out: string[] = [];
    const sel =
      'a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])';
    for (const el of Array.from(document.querySelectorAll(sel))) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      // A skip link is 1px until it is focused, which is the whole point of it.
      if ((el.textContent ?? "").trim().startsWith("Skip to")) continue;
      // A column resize handle is 8px because it sits on the line between two headers; a
      // 24px one would cover the sort button beside it. WCAG 2.2 AA 2.5.8 allows that
      // under Essential, and 2.5.7 is met because the handle also works with the arrow
      // keys, which the test below checks rather than assumes.
      if ((el.getAttribute("aria-label") ?? "").startsWith("Resize ")) continue;
      // What a finger actually hits: a wrapping label extends a radio's or a box's
      // target, and so does an overlay the control owns, which is how a table's sort
      // button covers its header cell without changing a single measurement.
      const hit = (el.closest("label") ?? el) as HTMLElement;
      const hr = hit.getBoundingClientRect();
      let w = Math.max(r.width, hr.width);
      let h = Math.max(r.height, hr.height);
      for (const child of Array.from(el.querySelectorAll("*"))) {
        if (getComputedStyle(child).position !== "absolute") continue;
        const cr = child.getBoundingClientRect();
        w = Math.max(w, cr.width);
        h = Math.max(h, cr.height);
      }
      if (Math.min(w, h) < 24) {
        const name = (el.getAttribute("aria-label") ?? hit.textContent ?? "")
          .trim()
          .slice(0, 30);
        out.push(
          `${location.pathname} ${el.tagName.toLowerCase()} "${name}" ${Math.round(w)}x${Math.round(h)}`,
        );
      }
    }
    return out;
  });
}

test("every target a pointer must hit is at least 24px, on every screen", async ({
  page,
}) => {
  // WCAG 2.2 AA 2.5.8 and the UI brief both put the floor at 24px. Breadcrumb links were
  // 18 and 20px high (F-204), which a measuring pass found and no eye would.
  const tooSmall: string[] = [];
  for (const route of ROUTES) {
    await page.goto(route);
    tooSmall.push(...(await targetsUnder24(page)));
  }
  expect(tooSmall, "targets under 24px").toEqual([]);
});

test("and on the screens whose targets only exist once their data arrives", async ({
  page,
}) => {
  // The test above runs with no API, so it measures empty screens. Evidence's column
  // headers and Validation's footnote markers only exist once rows do, and both were
  // under 24px while that test passed. These two are measured with their data in place.
  await mockRecords(page);
  await page.route("**/api/v1/demo/clinician/drugs", (r) =>
    r.fulfill({
      json: [
        {
          id: "midazolam",
          name: "Midazolam",
          routes: ["iv_bolus"],
          blocked_routes: { oral: "Made-up reason, for the test." },
        },
      ],
    }),
  );
  await page.route("**/api/v1/demo/poppk/drugs", (r) =>
    r.fulfill({
      json: {
        drugs: [
          {
            drug_id: "vancomycin",
            name: "Vancomycin",
            routes: ["iv_infusion"],
            blocked_routes: { oral: "Made-up reason, for the test." },
          },
        ],
      },
    }),
  );

  const tooSmall: string[] = [];
  for (const route of ["/evidence", "/validate"]) {
    await page.goto(route);
    await expect(page.locator("table").first()).toBeVisible();
    tooSmall.push(...(await targetsUnder24(page)));
  }
  expect(tooSmall, "targets under 24px once the data is there").toEqual([]);
});

test("a click anywhere in a column header sorts it, not only on the words", async ({
  page,
}) => {
  // The sort target is an overlay covering the header cell, so that it clears 24px
  // without changing the column widths (F-204). This checks the overlay really takes the
  // click: the corner of the cell is well outside the text.
  await mockRecords(page);
  await page.goto("/evidence");
  const header = page.getByRole("columnheader", { name: /Parameter/ }).first();
  await expect(header).toHaveAttribute("aria-sort", "none");
  const box = (await header.boundingBox()) ?? {
    x: 0,
    y: 0,
    width: 0,
    height: 0,
  };
  await page.mouse.click(box.x + 4, box.y + 3);
  await expect(header).toHaveAttribute("aria-sort", "ascending");
});

test("a column resize handle is narrow, so it works with the keyboard instead", async ({
  page,
}) => {
  // The measuring tests exempt these handles on WCAG 2.2 AA 2.5.8's Essential ground. The
  // exemption only holds while 2.5.7 is met, so this checks the arrow keys really resize.
  await mockRecords(page);
  await page.goto("/evidence");
  await expect(page.locator("table").first()).toBeVisible();
  const handle = page.getByRole("separator", { name: /^Resize / }).first();
  const before = Number(await handle.getAttribute("aria-valuenow"));
  await handle.focus();
  await page.keyboard.press("ArrowRight");
  const after = Number(await handle.getAttribute("aria-valuenow"));
  expect(after).toBeGreaterThan(before);
  await page.keyboard.press("ArrowLeft");
  expect(Number(await handle.getAttribute("aria-valuenow"))).toBe(before);
});
