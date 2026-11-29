// Measure test.html in Playwright's WebKit or in Chromium, and screenshot it.
//
//   NODE_PATH=.../node_modules node engines/webkit-measure/check.mjs webkit|chromium [shot.png]
//
// Needs playwright-core; CHROMIUM=path picks a Chrome build (Chrome for Testing),
// WEBKIT=path another WebKit build than Playwright's own.
// Exits 1 if a line is laid out at another width than HarfBuzz gives it.
import { createRequire } from "module";
import { dirname, join } from "path";
import { fileURLToPath, pathToFileURL } from "url";

const require = createRequire(import.meta.url);
const [kind, shot] = process.argv.slice(2);
const exe = { webkit: process.env.WEBKIT, chromium: process.env.CHROMIUM }[kind];
const browser = await require("playwright-core")[kind].launch({ executablePath: exe });
const page = await browser.newPage({ viewport: { width: 820, height: 800 } });
await page.goto(pathToFileURL(join(dirname(fileURLToPath(import.meta.url)), "test.html")).href);
await page.evaluate(() => document.fonts.ready);
const rows = await page.evaluate(() => measure());
if (shot) await page.screenshot({ path: shot, fullPage: true });
console.log(`${kind} ${browser.version()}`);
for (const r of rows)
  console.log(`${r.ok ? "ok  " : "FAIL"} ${r.mode.padEnd(8)} ${r.text.padEnd(6)} width ${r.width}, expected ${r.expected}`);
await browser.close();
process.exit(rows.every((r) => r.ok) ? 0 : 1);
