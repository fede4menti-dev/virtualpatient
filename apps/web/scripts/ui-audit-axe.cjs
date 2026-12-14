// UI audit: axe (WCAG 2.2 AA + best practice) on every route and the main result states, live API.
// Run from apps/web with the demo API and dev server running: node scripts/ui-audit-axe.cjs
const { chromium } = require('playwright');
const { AxeBuilder } = require('@axe-core/playwright');
const BASE = 'http://127.0.0.1:5173';
const res = [];
async function check(p, name, mode) {
  const r = await new AxeBuilder({ page: p }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice']).analyze();
  res.push({ name, mode, violations: r.violations.map((v) => ({ id: v.id, impact: v.impact, n: v.nodes.length, help: v.help, target: v.nodes.slice(0, 2).map((x) => x.target.join(' ')) })) });
}
(async () => {
  const b = await chromium.launch();
  for (const mode of ['light', 'dark']) {
    const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: mode, reducedMotion: 'reduce' });
    const p = await ctx.newPage();
    for (const r of ['/', '/patients', '/regimens', '/simulate', '/compare', '/evidence', '/validate', '/reports', '/admin', '/nope']) {
      await p.goto(BASE + r); await p.waitForLoadState('networkidle'); await p.waitForTimeout(500); await check(p, r, mode);
    }
    for (const tab of ['Interactions (expert)', 'Whole body (expert)', 'Simple model']) {
      await p.goto(BASE + '/simulate'); await p.getByRole('tab', { name: tab }).click(); await p.waitForTimeout(400); await check(p, '/simulate#' + tab, mode);
    }
    await p.goto(BASE + '/simulate');
    await p.getByRole('radio', { name: 'Female', exact: true }).check();
    await p.getByLabel('Age (30 to 100) (years)').fill('45'); await p.getByLabel('Serum creatinine (µmol/L)').fill('70');
    await p.getByLabel('Drug', { exact: true }).selectOption('midazolam'); await p.getByRole('radio', { name: 'Intravenous bolus' }).check();
    await p.getByLabel('Dose (mg)').fill('2'); await p.getByRole('checkbox', { name: 'None of these apply' }).check();
    await p.getByRole('button', { name: 'Simulate' }).click(); await p.waitForTimeout(9000); await check(p, 'doctor result', mode);
    await p.goto(BASE + '/simulate'); await p.getByText('Import from a patient file').click();
    await p.getByRole('button', { name: 'Load made-up example file' }).click(); await p.getByLabel('Flag values older than (days)').fill('365');
    await p.getByRole('button', { name: 'Read file' }).click(); await p.waitForTimeout(2000); await check(p, 'import review', mode);
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(res, null, 1));
})().catch((e) => { console.error('FAILED', e.message); console.log(JSON.stringify(res)); process.exit(1); });
