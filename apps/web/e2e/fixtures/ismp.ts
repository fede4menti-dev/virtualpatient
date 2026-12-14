import type { Page } from "@playwright/test";

/** Every visible text node on the page, trimmed (code, kbd and hidden text left out). */
export async function visibleText(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const out: string[] = [];
    const walker = document.createTreeWalker(
      document.body,
      NodeFilter.SHOW_TEXT,
    );
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      const text = (n.textContent ?? "").trim();
      const el = n.parentElement;
      if (!text || !el || el.closest("code, kbd, script, style")) continue;
      if (
        !el.checkVisibility({ opacityProperty: true, visibilityProperty: true })
      )
        continue;
      out.push(text);
    }
    return out;
  });
}

/** ISMP error-prone abbreviations and number forms (brief §6.3). */
export const ISMP: [RegExp, string][] = [
  [/(^|[^A-Za-z])(?:µ|μ|u)g(?![A-Za-z])/, "write mcg, not µg or ug"],
  [/\d\s?(?:IU|U)(?![A-Za-z])/, "write units, not U or IU"],
  [/(^|[\s(])\.\d/, "leading zero missing (.5 instead of 0.5)"],
  [
    /\d\.\d*0\s?(?:mg|mcg|g|kg|mL|L|units)(?![A-Za-z])/,
    "trailing zero (5.0 mg)",
  ],
  [/(^|[^A-Za-z])(?:qd|qod|cc)(?![A-Za-z])/i, "qd, qod and cc are not used"],
  // A number shown on its own (its unit in the next element) must not end in a zero
  // after the point either: "6.30" next to "mcg/L" reads as 6.30 mcg/L.
  [/(^|[\s(])-?\d[\d,]*\.\d*0(?=$|[\s)%,;:])/, "trailing zero (6.30)"],
  // Exponent notation (1.23e+3) is not a clinical number form.
  [/\d(?:\.\d+)?e[+-]\d/, "exponent notation (1.23e+3)"],
];

export function ismpProblems(texts: string[]): string[] {
  return texts.flatMap((t) =>
    ISMP.filter(([re]) => re.test(t)).map(([, why]) => `${why}: "${t}"`),
  );
}
