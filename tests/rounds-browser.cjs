const A = require("node:assert/strict"),
  fs = require("node:fs"),
  path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("../product/node_modules/playwright");
const root = path.resolve(__dirname, "..");
const read = (name) =>
  JSON.parse(fs.readFileSync(path.join(root, "results", name), "utf8"));
const entry =
  process.argv[2] || pathToFileURL(path.join(root, "docs", "rounds.html")).href;
(async () => {
  const browser = await chromium.launch({
    channel: process.env.BROWSER_CHANNEL || "chrome",
  });
  try {
    for (const width of [320, 390, 768, 1280]) {
      const page = await browser.newPage({
        viewport: { width, height: 900 },
        offline: entry.startsWith("file:"),
      });
      const errors = [];
      page.on("pageerror", (error) => errors.push(error.message));
      page.on("console", (m) => {
        if (m.type() === "error" && !m.text().includes("favicon"))
          errors.push(m.text());
      });
      await page.goto(entry, { waitUntil: "networkidle" });
      const icon = await page.locator('link[rel="icon"]').getAttribute("href");
      A.match(icon, /^data:image\/svg\+xml,/);
      const iconLoaded = await page.evaluate(async (uri) => {
        const image = new Image();
        image.src = uri;
        await image.decode();
        return image.naturalWidth > 0;
      }, icon);
      A.equal(iconLoaded, true);
      const verdict = await compare(page);
      A.deepEqual(errors, []);
      console.log(JSON.stringify({ width, ...verdict, errors }));
      await page.close();
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
async function compare(page) {
  const papers = [1, 2, 3, 4].map((i) => read("rounds/release-" + i + ".json"));
  const results = read("rounds/results.json");
  const summary = await page.evaluate(
    ([records, sources]) => {
      const byId = (id) => document.getElementById(id);
      const check = (x, msg) => {
        if (!x) throw Error(msg);
      };
      const change = (id, v) => {
        byId(id).value = v;
        byId(id).dispatchEvent(new Event("change", { bubbles: true }));
      };
      let topics = 0,
        slots = 0,
        budgets = 0;
      const checkFit = () =>
        check(document.documentElement.scrollWidth <= innerWidth, "width");
      const close = (text, want) =>
        Math.abs(parseFloat(text.replace("−", "-")) - want) < 0.000501;
      for (const r of records) {
        change("strategy", r.strategy);
        byId("rounds").children[r.release - 1].click();
        check(byId("topic").options.length === r.n, "topic count");
        for (const budget of [10, 25, 50, 100]) {
          change("budget", budget);
          const candidates = r.queues.filter((q) => q.percent === budget);
          const bars = document.querySelectorAll("#queue .qrow");
          check(bars.length === 3, "queues");
          candidates.forEach((q, j) => {
            const printed = bars[j].lastChild.textContent
              .match(/[\d.]+/g)
              .map(Number);
            check(
              Math.abs(printed[0] - q.actual_width * 100) < 0.0501 &&
                Math.abs(printed[1] - q.width * 100) < 0.0501,
              "queue width",
            );
          });
          budgets++;
          checkFit();
        }
        for (const row of r.topics) {
          change("topic", row.topic);
          const data = sources[r.release - 1].topics[row.topic - 1];
          const doc =
            r.strategy === "first" && data.first ? data.first : data.top;
          const widgets = byId("ranks").querySelectorAll("button");
          check(widgets.length === 20, "slot count");
          const labels = byId("plot").querySelectorAll(
            ".plotrow:not(.axis) strong",
          );
          check(
            close(labels[0].textContent, row.early[2]) &&
              close(labels[1].textContent, row.late[2]),
            "score",
          );
          check(
            byId("headline").textContent.includes("winner changed") ===
              row.flip,
            "flip",
          );
          doc.flat().forEach(([uid, _, a, b], i) => {
            const button = widgets[i];
            check(
              button.children[0].textContent === String(a ?? "–") &&
                button.children[1].textContent === String(b ?? "–"),
              "grade",
            );
            button.click();
            check(
              byId("detail").textContent.includes(uid) &&
                button.getAttribute("aria-pressed") === "true",
              "selection",
            );
            slots++;
          });
          checkFit();
          topics++;
        }
      }
      return { topics, slots, budgets };
    },
    [results, papers],
  );
  A.deepEqual(summary, { topics: 300, slots: 6000, budgets: 32 });
  const next = page.locator("#next");
  const seen = new Set();
  for (let i = 0; i < 6; i++) {
    await next.click();
    seen.add(await page.locator("#topic").inputValue());
  }
  A.equal(seen.size, 6);
  await page.locator('[data-slot="0"]').focus();
  await page.keyboard.press("ArrowDown");
  A.equal(
    await page.locator('[data-slot="10"]').getAttribute("aria-pressed"),
    "true",
  );
  return { ...summary, reversals: 6, keyboard: true };
}
