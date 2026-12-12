const methods = new Map([
  ["exhaustive", "Hash accumulator"],
  ["dense", "Dense accumulator"],
  ["wand", "WAND"],
  ["block_max", "Sequential blocks"],
  ["best_first", "Best-first blocks"],
]);
const byId = (id) => document.getElementById(id);
const fmt = (value) => Number(value).toLocaleString("en-US");

function node(tag, text, className) {
  const el = document.createElement(tag);
  el.textContent = text;
  if (className) el.className = className;
  return el;
}

function compare(data, depth) {
  const rows = data.summary.filter((r) => r.k === depth);
  const baseline = Number(
    rows.find((r) => r.method === "dense").posting_scores_added,
  );
  const bars = rows.map((r) => {
    const row = node("div", "", "barrow");
    row.dataset.kind = r.method;
    const header = node("div", "", "barhead");
    header.append(
      node("span", methods.get(r.method)),
      node("span", fmt(r.posting_scores_added), "numbers"),
    );
    const track = node("div", "", "track");
    track.setAttribute("aria-hidden", "true");
    const fill = node("div", "", "fill");
    fill.style.width = (100 * Number(r.posting_scores_added)) / baseline + "%";
    track.append(fill);
    row.append(header, track);
    return row;
  });
  byId("bars").replaceChildren(...bars);
  const best = rows.find((r) => r.method === "best_first");
  const sequential = rows.find((r) => r.method === "block_max");
  byId("reading").textContent =
    "Blocks skipped · sequential " +
    fmt(sequential.blocks_skipped) +
    " / best-first " +
    fmt(best.blocks_skipped) +
    " of " +
    fmt(best.blocks_checked) +
    ".";
}

function listTimings(timing) {
  const table = byId("times");
  for (const [key, value] of Object.entries(timing.methods).sort(
    (a, b) => a[1].median_us - b[1].median_us,
  )) {
    const row = document.createElement("tr");
    row.append(
      node("td", methods.get(key)),
      node("td", value.median_us.toFixed(1) + " µs"),
      node("td", value.p95_us.toFixed(1) + " µs"),
    );
    table.append(row);
  }
  byId("host").textContent =
    "Per-query medians from 12 warm runs on " +
    (timing.cpu || timing.architecture) +
    ". Index construction and tokenization occur before timing.";
}

function browse(data) {
  let active = null;
  const filter = byId("filter");
  const list = byId("claim-list");
  function select(claim) {
    active = claim?.id;
    for (const button of list.children)
      button.setAttribute("aria-pressed", String(button.value === active));
    byId("current").textContent = claim
      ? "SCIFACT CLAIM " + claim.id
      : "QUERY EXPLORER";
    byId("claim-title").textContent = claim
      ? claim.text
      : "No matching claims.";
    byId("hits").replaceChildren(
      ...(claim?.hits ?? []).map(([doc, score, judged], i) => {
        const item = document.createElement("li");
        item.append(
          node("span", String(i + 1).padStart(2, "0"), "rank"),
          node("span", data.docs[doc]),
        );
        if (judged) {
          const check = node("span", "✓", "judged");
          check.setAttribute("aria-label", "Judged relevant");
          item.append(check);
        }
        const scoreText = node("span", (score / 1e6).toFixed(3), "score");
        scoreText.title = "Integer BM25 score: " + score;
        item.append(scoreText);
        return item;
      }),
    );
  }
  function render() {
    const text = filter.value.trim().toLowerCase();
    const found = data.claims.filter(
      (c) => c.id === text || c.text.includes(text),
    );
    byId("match-count").textContent =
      fmt(found.length) + (found.length === 1 ? " claim" : " claims");
    list.replaceChildren(
      ...found.map((claim) => {
        const button = node("button", claim.text);
        button.type = "button";
        button.value = claim.id;
        button.addEventListener("click", () => select(claim));
        return button;
      }),
    );
    select(found.find((c) => c.id === active) || found[0]);
  }
  filter.addEventListener("input", render);
  render();
}

async function start() {
  const response = await fetch("evidence.json");
  if (!response.ok) throw new Error("Data unavailable");
  const data = await response.json();
  const cutoffs = byId("cutoffs");
  const display = () =>
    compare(data, cutoffs.querySelector("input:checked").value);
  cutoffs.addEventListener("change", display);
  display();
  listTimings(data.timing);
  browse(data);
}
start().catch(() => {
  byId("bars").textContent =
    "The benchmark data could not be loaded. Reload the page or open the source tables on GitHub.";
});
