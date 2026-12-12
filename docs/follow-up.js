(() => {
  const panel = document.querySelector("#follow-up");
  function comparison(data, selection) {
    const { corpus, retrieve } = selection;
    const row = data[corpus][retrieve];
    const count = row.documents.toLocaleString("en-US");
    return {
      unit: "Posting-score additions · fewer means less scoring work",
      rows: [
        ["Dense accumulator", row.dense],
        ["Sequential blocks", row.block_max],
        ["Best-first blocks", row.best_first],
        ["WAND", row.wand],
      ],
      digits: 0,
      context: `${row.queries} judged queries searched ${count} documents. All five methods returned the independent scorer’s ranking and integer scores.`,
      conclusion: `Best-first ordering saved ${(row.block_max - row.best_first).toLocaleString("en-US")} additions over sequential blocks. Their shared ranking scored ${row.ndcg.toFixed(3)} mean nDCG@${retrieve}.`,
    };
  }
  function render(data) {
    const fields = [...panel.querySelectorAll("select")];
    const selection = Object.fromEntries(
      fields.map((s) => [s.dataset.control, s.value]),
    );
    const view = comparison(data, selection);
    panel.querySelector(".case-unit").textContent = view.unit;
    panel.querySelector(".case-result").textContent = view.conclusion;
    panel.querySelector(".case-method").textContent = view.context;
    const scale = Math.max(...view.rows.map(([, x]) => x), 0.001);
    const bars = panel.querySelector(".case-bars");
    bars.replaceChildren(
      ...view.rows.map(([label, value]) => {
        const row = document.createElement("div");
        row.className = "case-row";
        const name = document.createElement("span");
        name.textContent = label;
        const track = document.createElement("span");
        track.className = "case-track";
        track.style.width = (value / scale) * 100 + "%";
        track.setAttribute("aria-hidden", "true");
        const number = document.createElement("b");
        number.textContent = value.toLocaleString("en-US", {
          minimumFractionDigits: view.digits,
          maximumFractionDigits: view.digits,
        });
        row.append(name, track, number);
        return row;
      }),
    );
  }
  fetch("corpus-comparison.json")
    .then((response) => {
      if (!response.ok) throw Error("Comparison unavailable");
      return response.json();
    })
    .then((data) => {
      render(data);
      panel.addEventListener("change", () => render(data));
    })
    .catch(() => {
      panel.querySelector(".case-unit").textContent =
        "Open the source results to read this comparison.";
    });
})();
