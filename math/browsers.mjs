// Screenshots for math/browsers.py: node math/browsers.mjs OUT chromium|firefox|webkit
//
// For each page browsers.py wrote, a full-page screenshot showing the text, and
// one showing HarfBuzz's outlines, and the width the browser lays each line out
// at (widths.KIND.json). Then the demo page's text box twice: with lines typed
// key by key, and with the same lines set at once (Chrome has kept stale
// shaping while typing before; the demos work around it).
// Chromium and WebKit run through playwright-core (CHROMIUM=path; WebKit is
// Playwright's own build, or WEBKIT=path), Firefox through puppeteer-core over
// WebDriver BiDi (FIREFOX=path), as extension/test_extension.mjs does.
// SLICE=4000 shoots Chromium's pages wider than that in slices, each saved as
// NAME.chromium.CLS.sliceN.png with NAME.chromium.CLS.slices.json, which
// browsers.py compare stitches: the window is SLICE wide and the page moves
// under it. Chrome 158 can't capture Fontlex Math's widest pages (28,000 px)
// at once, and in a viewport that wide it draws some lines out of place.
import { createRequire } from "module";
import { readFileSync, rmSync, writeFileSync } from "fs";
import { join } from "path";
import { pathToFileURL } from "url";

const require = createRequire(import.meta.url);
const [out, kind] = process.argv.slice(2);
const index = JSON.parse(readFileSync(join(out, "index.json"), "utf8"));

async function launch() {
  if (kind === "firefox") {
    const browser = await require("puppeteer-core").launch({ browser: "firefox", executablePath: process.env.FIREFOX });
    return { close: () => browser.close(), version: () => browser.version(),
             async page(width, height) { const p = await browser.newPage(); await p.setViewport({ width, height }); return p; } };
  }
  const engine = require("playwright-core")[kind === "webkit" ? "webkit" : "chromium"];
  const browser = await engine.launch({ executablePath: kind === "webkit" ? process.env.WEBKIT : process.env.CHROMIUM });
  return { close: () => browser.close(), version: () => browser.version(), page: (width, height) => browser.newPage({ viewport: { width, height } }) };
}

const settle = (p) => p.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
const SLICE = kind === "chromium" ? Number(process.env.SLICE || 0) : 0;
const browser = await launch();
const widths = [];
for (const pg of index.pages) {
  const width = Math.ceil(Math.max(...pg.rows.map((r) => r.width)) * index.px / 1000) + 80;
  const sliced = SLICE > 0 && width > SLICE;
  const p = await browser.page(sliced ? SLICE : width, 400);
  await p.goto(pathToFileURL(pg.page).href);
  await p.evaluate(() => document.fonts.ready);
  await p.evaluate(() => align());
  await settle(p);
  widths.push(await p.evaluate(() => [...document.querySelectorAll(".t")].map((t) => t.getBoundingClientRect().width)));
  for (const cls of ["text", "ref"]) {
    await p.evaluate((c) => { document.body.className = c; }, cls);
    await settle(p);
    const path = pg.page.replace(".html", `.${kind}.${cls}.png`);
    rmSync(path, { force: true });
    rmSync(path.replace(".png", ".slices.json"), { force: true });
    if (!sliced) {
      await p.screenshot({ path, fullPage: true });
      continue;
    }
    const height = await p.evaluate(() => document.documentElement.scrollHeight);
    const slices = [];
    for (let x = 0; x < width; x += SLICE) {
      await p.evaluate((dx) => { document.body.style.transform = `translateX(${-dx}px)`; }, x);
      await settle(p);
      const name = path.replace(".png", `.slice${slices.length}.png`);
      await p.screenshot({ path: name, fullPage: true, clip: { x: 0, y: 0, width: Math.min(SLICE, width - x), height } });
      slices.push(name);
    }
    await p.evaluate(() => { document.body.style.transform = ""; });
    writeFileSync(path.replace(".png", ".slices.json"), JSON.stringify({ width, height, slices }));
  }
  await p.close();
}
writeFileSync(join(out, `widths.${kind}.json`), JSON.stringify(widths));
for (const mode of ["typed", "fresh", "kerning"]) {
  const p = await browser.page(1000, 1400);
  await p.goto(pathToFileURL(index.demo).href);
  await p.evaluate(() => document.fonts.ready);
  await p.evaluate(() => { const c = document.getElementById("code"); c.value = ""; c.style.caretColor = "transparent"; });
  await p.focus("#code");
  if (mode === "typed") {
    for (const [i, line] of index.typed.entries()) {
      await p.keyboard.type(line, { delay: 5 });
      if (i < index.typed.length - 1) await p.keyboard.press("Enter");
    }
  } else {
    // set at once; "kerning" also leaves font-kerning where the demo's workaround leaves it after
    // an odd number of keys (it flips the setting on every input to make Chrome shape the box again)
    await p.evaluate(([text, kerning]) => { const c = document.getElementById("code"); c.value = text;
      if (kerning) c.style.fontKerning = "normal"; }, [index.typed.join("\n"), mode === "kerning"]);
  }
  await new Promise((r) => setTimeout(r, 300));
  await settle(p);
  await (await p.$("#code")).screenshot({ path: join(out, `type.${kind}.${mode}.png`) });
  await p.close();
}
const version = await browser.version();
writeFileSync(join(out, `version.${kind}.txt`), version);    // for browsers.py compare --summary
console.log(`${kind}: ${version}: ${index.pages.length} pages and the typing check shot in ${out}`);
await browser.close();
