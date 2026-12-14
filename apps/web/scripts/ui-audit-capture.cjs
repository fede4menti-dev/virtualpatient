// UI audit (docs/UI_AUDIT.md): screenshots of every route and state at 5 sizes, light and dark.
// Needs the demo API (uv run vp-api-demo) and the dev server on 5173. Run from apps/web:
//   node scripts/ui-audit-capture.cjs <output-dir>
// The patients (healthy adult, pregnant 22 weeks, elderly CKD with an interacting medicine, child)
// are typed into the doctor screen below; resumable (skips states already captured).
const { chromium } = require('playwright');
const fs = require('fs');
const has = (n, mode) => fs.existsSync(`${process.argv[2]}/${n}__1024x768__${mode}.jpg`);
const OUT = process.argv[2];
const BASE = 'http://127.0.0.1:5173';
const VPS = [[1280, 800], [1440, 900], [1920, 1080], [2560, 1440], [1024, 768]];
const MODES = ['light', 'dark'];
const log = [];
async function shots(p, name, mode) {
  for (const [w, h] of VPS) {
    await p.setViewportSize({ width: w, height: h });
    await p.waitForTimeout(250);
    await p.screenshot({ path: `${OUT}/${name}__${w}x${h}__${mode}.jpg`, fullPage: true, type: 'jpeg', quality: 70 });
  }
  await p.setViewportSize({ width: 1440, height: 900 });
}
async function measure(p, name, mode) {
  const m = await p.evaluate(() => {
    const out = { overflowX: document.documentElement.scrollWidth > window.innerWidth + 1, small: 0, height: document.documentElement.scrollHeight };
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const seen = new Set();
    while (w.nextNode()) {
      const el = w.currentNode.parentElement; if (!el || seen.has(el) || !w.currentNode.textContent.trim()) continue;
      seen.add(el); const r = el.getBoundingClientRect(); if (!r.width) continue;
      if (parseFloat(getComputedStyle(el).fontSize) < 12) out.small++;
    }
    return out;
  });
  log.push({ name, mode, ...m });
}
async function doctorFill(p, o = {}) {
  await p.getByRole('radio', { name: o.male ? 'Male' : 'Female', exact: true }).check();
  await p.getByLabel('Age (30 to 100) (years)').fill(o.age ?? '45');
  await p.getByLabel('Serum creatinine (µmol/L)').fill(o.creat ?? '70');
  await p.getByLabel('Drug', { exact: true }).selectOption('midazolam');
  await p.getByRole('radio', { name: 'Intravenous bolus' }).check();
  await p.getByLabel('Dose (mg)').fill('2');
  if (o.tick) await p.getByRole('checkbox', { name: o.tick }).check();
  else await p.getByRole('checkbox', { name: 'None of these apply' }).check();
}
(async () => {
  const b = await chromium.launch();
  for (const mode of MODES) {
    const ctx = await b.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: mode, deviceScaleFactor: 1 });
    const p = await ctx.newPage();
    p.on('pageerror', (e) => log.push({ name: 'pageerror', mode, msg: e.message }));
    // 1. every route, empty state
    const routes = [['home', '/'], ['patients', '/patients'], ['regimens', '/regimens'], ['simulate-doctor', '/simulate'], ['compare', '/compare'], ['evidence', '/evidence'], ['validate', '/validate'], ['reports', '/reports'], ['admin', '/admin'], ['not-found', '/nope']];
    for (const [n, r] of routes) { if (has(`01-empty-${n}`, mode)) continue; await p.goto(BASE + r); await p.waitForLoadState('networkidle'); await p.waitForTimeout(600); await measure(p, n, mode); await shots(p, `01-empty-${n}`, mode); }
    for (const tab of ['Interactions (expert)', 'Whole body (expert)', 'Simple model']) {
      const n = tab.split(' ')[0].toLowerCase(); if (has(`01-empty-simulate-${n}`, mode)) continue;
      await p.goto(BASE + '/simulate'); await p.getByRole('tab', { name: tab }).click(); await p.waitForTimeout(400); await measure(p, 'simulate-' + n, mode); await shots(p, `01-empty-simulate-${n}`, mode);
    }
    // 2. doctor scenarios
    const scen = [['healthy-adult', {}], ['pregnant-22w', { tick: 'Pregnant' }], ['elderly-ckd-interacting', { age: '82', creat: '250', male: true, tick: /interacts with the drug/ }], ['child-8y', { age: '8' }]];
    for (const [n, o] of scen) { if (has(`02-doctor-${n}`, mode)) continue;
      await p.goto(BASE + '/simulate'); await doctorFill(p, o);
      await p.getByRole('button', { name: 'Simulate' }).click();
      if (n === 'healthy-adult') { await p.waitForTimeout(700); await p.screenshot({ path: `${OUT}/02-doctor-loading__1440x900__${mode}.jpg`, fullPage: true, type: 'jpeg', quality: 70 }); }
      await p.waitForTimeout(n === 'healthy-adult' ? 9000 : 2500); await p.waitForLoadState('networkidle');
      await measure(p, 'doctor-' + n, mode); await shots(p, `02-doctor-${n}`, mode);
    }
    // API down
    if (!has('03-error-evidence-api-down', mode)) {
    await p.route('**/api/**', (r) => r.abort());
    await p.goto(BASE + '/simulate'); await p.waitForTimeout(1500);
    await shots(p, '03-error-doctor-api-down-on-load', mode);
    await p.unroute('**/api/**');
    await p.goto(BASE + '/simulate'); await doctorFill(p);
    await p.route('**/api/**', (r) => r.abort());
    await p.getByRole('button', { name: 'Simulate' }).click(); await p.waitForTimeout(1500);
    await shots(p, '03-error-doctor-api-down-on-run', mode);
    await p.goto(BASE + '/evidence'); await p.waitForTimeout(1500); await shots(p, '03-error-evidence-api-down', mode);
    await p.unroute('**/api/**'); }
    // 3. import with conflicts
    await p.goto(BASE + '/simulate');
    await p.getByText('Import from a patient file').click();
    await p.getByRole('button', { name: 'Load made-up example file' }).click();
    await p.getByLabel('Flag values older than (days)').fill('365');
    await p.getByRole('button', { name: 'Read file' }).click(); await p.waitForTimeout(2000);
    await measure(p, 'import-conflicts', mode); await shots(p, '04-import-conflicts', mode);
    // 4. regimens example
    await p.goto(BASE + '/regimens'); await p.getByRole('button', { name: 'Fill in made-up example' }).first().click(); await p.waitForTimeout(300);
    await shots(p, '05-regimens-example-filled', mode);
    // 5. whole body + simple model
    await p.goto(BASE + '/simulate'); await p.getByRole('tab', { name: 'Simple model' }).click();
    await p.getByRole('button', { name: 'Fill in made-up example' }).click(); await p.getByRole('button', { name: 'Run simulation' }).click(); await p.waitForTimeout(8000);
    await shots(p, '06-simple-model-result', mode);
    await p.goto(BASE + '/simulate'); await p.getByRole('tab', { name: 'Whole body (expert)' }).click();
    await p.getByRole('button', { name: 'Fill in made-up example' }).click(); await p.getByRole('button', { name: 'Run whole-body simulation' }).click();
    await p.getByTestId('pbpk-results').waitFor({ timeout: 120000 }).catch(() => {}); await p.waitForTimeout(1500);
    await shots(p, '07-wholebody-result', mode);
    // 6. interactions with long names, 4 medicines (the maximum)
    await p.goto(BASE + '/simulate'); await p.getByRole('tab', { name: 'Interactions (expert)' }).click();
    await p.getByTestId('interaction-example').click();
    const long = 'Made-up inhibitor with a very long brand and generic name for overflow testing (extended release)';
    await p.getByRole('group', { name: 'Other medicine 1' }).getByLabel('Name').fill(long.slice(0, 80));
    await shots(p, '08-interactions-filled-long-name', mode);
    t0 = Date.now(); await p.getByRole('button', { name: 'Run interaction' }).click();
    await p.waitForTimeout(1500); await p.screenshot({ path: `${OUT}/08-interactions-loading__1440x900__${mode}.jpg`, fullPage: false, type: 'jpeg', quality: 70 });
    await p.getByTestId('interaction-matrix').waitFor({ timeout: 300000 }); await p.waitForTimeout(1500);
    log.push({ name: 'interaction-run-seconds', mode, s: (Date.now() - t0) / 1000 });
    await measure(p, 'interactions-result', mode); await shots(p, '08-interactions-result', mode);
    await ctx.close();
  }
  await b.close();
  console.log(JSON.stringify(log, null, 1));
})().catch((e) => { console.error('FAILED', e.message); console.log(JSON.stringify(log)); process.exit(1); });
var t0;
