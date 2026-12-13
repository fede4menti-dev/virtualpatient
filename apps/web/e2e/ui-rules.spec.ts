// Covers: REQ-082, REQ-095
/**
 * Automated checks for the UI rules in docs/DESIGN_SYSTEM.md (P = polish, U = UX). Each test
 * names the rule it enforces. Rules that are judgement (for example P1 alignment lines) are
 * reviewed by eye and listed in the design document instead.
 */
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import { NAV } from "../src/routes";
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
  const [scroll, inner] = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
  expect(scroll, "page scrolls sideways").toBeLessThanOrEqual(inner);
}

/** Every visible text run with its rendered size (SVG text scaled by its transform) and weight. */
async function smallOrThinText(page: Page) {
  return page.evaluate(() => {
    const bad: string[] = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const text = (n.textContent ?? "").trim();
      const el = n.parentElement;
      if (!text || !el) continue;
      if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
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
      if (size < 12.95 || weight < 400) bad.push(`${text.slice(0, 40)} (${size.toFixed(1)}px, ${weight})`);
    }
    return bad;
  });
}

for (const viewport of [DESKTOP, PHONE]) {
  test.describe(`at ${viewport.width}px`, () => {
    test.use({ viewport });

    for (const path of ROUTES) {
      test(`P12 nothing scrolls sideways and P13 no small or thin text: ${path}`, async ({ page }) => {
        await page.goto(path);
        await noSideways(page);
        expect(await smallOrThinText(page)).toEqual([]);
      });
    }

    test("P12 and P13 hold on a full result, chart included", async ({ page }) => {
      await simulate(page);
      await noSideways(page);
      expect(await smallOrThinText(page)).toEqual([]);
    });

    test("P5 every button and tab label stays on one line", async ({ page }) => {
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
                for (const r of range.getClientRects()) if (r.width > 0) tops.push(r.top);
              }
              const lines = tops.length === 0 ? 0 : 1 + tops.filter((t) => t - Math.min(...tops) > half).length;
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
  await page.keyboard.press("Tab");
  const ring = await page.evaluate(() => {
    const el = document.activeElement as HTMLElement;
    const cs = getComputedStyle(el);
    return { tag: el.tagName, style: cs.outlineStyle, width: parseFloat(cs.outlineWidth) };
  });
  expect(ring.tag).not.toBe("BODY");
  expect(ring.style).not.toBe("none");
  expect(ring.width).toBeGreaterThanOrEqual(2);
});

test("P15 full-height layout uses svh, and nothing uses 100vh", async ({ page }) => {
  await page.goto("/");
  const found = await page.evaluate(() => {
    const rules: string[] = [];
    for (const sheet of document.styleSheets) for (const r of sheet.cssRules) rules.push(r.cssText);
    const all = rules.join("\n");
    return { svh: /\b100svh\b|min-height:\s*100svh|\bsvh\b/.test(all), vh: /\b100vh\b/.test(all) };
  });
  expect(found.svh).toBe(true);
  expect(found.vh).toBe(false);
  const shell = await page.evaluate(() => {
    const el = document.querySelector<HTMLElement>(".min-h-svh");
    return el ? el.getBoundingClientRect().height >= window.innerHeight - 1 : false;
  });
  expect(shell).toBe(true);
});

test("P3 keyframes move only compositor properties; transitions stay in the documented set", async ({ page }) => {
  await page.goto("/");
  const problems = await page.evaluate(() => {
    const compositor = new Set(["transform", "opacity", "filter", "clip-path", "translate", "scale", "rotate", "offset"]);
    // Documented exceptions (DESIGN_SYSTEM.md, P3): short colour/shadow feedback on buttons
    // and the <details> height for U2.
    const transitions = new Set([...compositor, "background-color", "box-shadow", "block-size", "content-visibility"]);
    const bad: string[] = [];
    const visit = (rules: CSSRuleList) => {
      for (const r of rules) {
        if (r instanceof CSSKeyframesRule) {
          for (const k of r.cssRules) {
            const st = (k as CSSKeyframeRule).style;
            for (let i = 0; i < st.length; i++) {
              const prop = st[i]!;
              if (!compositor.has(prop) && !prop.startsWith("animation-timing")) bad.push(`@keyframes ${r.name}: ${prop}`);
            }
          }
        } else if (r instanceof CSSStyleRule) {
          const tp = r.style.transitionProperty;
          if (tp) for (const p of tp.split(",").map((x) => x.trim())) if (!transitions.has(p)) bad.push(`${r.selectorText}: transition ${p}`);
        }
        if ("cssRules" in r && !(r instanceof CSSKeyframesRule)) visit((r as CSSGroupingRule).cssRules);
      }
    };
    for (const sheet of document.styleSheets) visit(sheet.cssRules);
    return bad;
  });
  expect(problems).toEqual([]);
});

test("U1, U5, U6 a new result pulses, sweeps and arrives in order; reduced motion turns all of it off", async ({ browser }) => {
  for (const reducedMotion of ["no-preference", "reduce"] as const) {
    const ctx = await browser.newContext({ reducedMotion });
    const page = await ctx.newPage();
    await simulate(page);
    const names = await page.evaluate(() => document.getAnimations().map((a) => (a as CSSAnimation).animationName ?? ""));
    if (reducedMotion === "reduce") expect(names).toEqual([]);
    else {
      for (const n of ["vp-pulse", "vp-sweep", "vp-arrive"]) expect(names).toContain(n);
      // Once the motion has settled, the page passes axe as it does without motion.
      await page.evaluate(() =>
        Promise.allSettled(
          document
            .getAnimations()
            .filter((a) => a.effect?.getTiming().iterations !== Infinity)
            .map((a) => a.finished),
        ),
      );
      const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
      expect(r.violations.map((v) => v.id)).toEqual([]);
    }
    await ctx.close();
  }
});

test("U6 focus moves to the result heading so the answer is read first", async ({ page }) => {
  await simulate(page);
  await expect(page.getByRole("heading", { level: 2, name: /what to expect/ })).toBeFocused();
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

test("P8 while a new run is going the old result is dimmed as one layer and labelled as old", async ({ page }) => {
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
  await expect(stale).toContainText("Showing the previous result until the new one is ready");
  await expect(stale).toHaveAttribute("aria-busy", "true");
  await expect(stale).toHaveClass(/vp-busy/);
  // Only one result is ever presented as current.
  await expect(page.getByTestId("doctor-results")).toHaveCount(0);
  release();
  await expect(page.getByRole("alert")).toContainText("BLOCKED");
  await expect(stale).toHaveCount(0);
});

test("P14 every danger and caution notice states its urgency in words", async ({ page }) => {
  await simulate(page);
  const notices = await page.evaluate(() =>
    [...document.querySelectorAll<HTMLElement>(".vp-notice")].map((n) => ({
      urgency: n.dataset.urgency ?? "",
      before: getComputedStyle(n, "::before").content,
    })),
  );
  expect(notices.length).toBeGreaterThan(0);
  for (const n of notices) {
    expect(n.urgency.length).toBeGreaterThan(0);
    expect(n.before).toContain(n.urgency);
  }
});

test("P4 every colour on screen is a tint of the one hue, or a meaning colour", async ({ page }) => {
  for (const dark of [false, true]) {
    await page.emulateMedia({ colorScheme: dark ? "dark" : "light" });
    await simulate(page);
    const off = await page.evaluate(() => {
      const cv = document.createElement("canvas").getContext("2d", { willReadFrequently: true })!;
      const toRgb = (c: string) => {
        cv.clearRect(0, 0, 1, 1);
        cv.fillStyle = "#000";
        cv.fillStyle = c;
        cv.fillRect(0, 0, 1, 1);
        return [...cv.getImageData(0, 0, 1, 1).data];
      };
      const lin = (v: number) => ((v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
      const lch = ([r, g, b]: number[]) => {
        const [R, G, B] = [lin(r!), lin(g!), lin(b!)];
        const l = Math.cbrt(0.4122214708 * R + 0.5363325363 * G + 0.0514459929 * B);
        const m = Math.cbrt(0.2119034982 * R + 0.6806995451 * G + 0.1073969566 * B);
        const s = Math.cbrt(0.0883024619 * R + 0.2817188376 * G + 0.6299787005 * B);
        const a = 1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s;
        const bb = 0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s;
        return { C: Math.hypot(a, bb), h: ((Math.atan2(bb, a) * 180) / Math.PI + 360) % 360 };
      };
      // Allowed hues: the teal family (neutrals and signal), danger red, caution amber and the
      // highlight yellow. Near-greys below the chroma floor carry no hue.
      const ok = (h: number) => (h >= 185 && h <= 240) || (h >= 10 && h <= 45) || (h >= 55 && h <= 110);
      const bad = new Set<string>();
      for (const el of document.querySelectorAll<HTMLElement | SVGElement>("body *")) {
        if (!el.checkVisibility()) continue;
        const cs = getComputedStyle(el);
        const props: string[] = [cs.color];
        if (cs.backgroundColor !== "rgba(0, 0, 0, 0)") props.push(cs.backgroundColor);
        if (parseFloat(cs.borderTopWidth) > 0) props.push(cs.borderTopColor);
        if (el instanceof SVGElement) props.push(cs.fill, cs.stroke);
        for (const c of props) {
          if (!c || c === "none" || c.startsWith("url(")) continue;
          const rgba = toRgb(c);
          if (rgba[3] === 0) continue;
          const { C, h } = lch(rgba);
          if (C > 0.02 && !ok(h)) bad.add(`${el.tagName.toLowerCase()}.${String(el.getAttribute("class") ?? "").slice(0, 30)}: ${c}`);
        }
      }
      return [...bad];
    });
    expect(off, dark ? "dark mode" : "light mode").toEqual([]);
  }
});

test("P2 the page has a description, theme colour, icon and a link preview image", async ({ page, request }) => {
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
  const img = await page.locator('meta[property="og:image"]').getAttribute("content");
  const res = await request.get(img!);
  expect(res.status()).toBe(200);
  expect(res.headers()["content-type"]).toContain("image/png");
});

// P10 (no raw colours outside index.css) is a static check in the Python gate: vp-lint-web-colours.

test("the restyled result passes axe in light and dark", async ({ page }) => {
  for (const dark of [false, true]) {
    await page.emulateMedia({ colorScheme: dark ? "dark" : "light" });
    await simulate(page);
    const r = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
    expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
  }
});
