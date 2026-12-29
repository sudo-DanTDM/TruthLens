"use strict";
const Charts = (() => {
  const { h, s, icon, pct } = TL;
  const nice = (max) => { for (const m of [4, 8, 12, 20, 40, 60, 100, 200, 400, 1000, 2000, 4000]) if (max <= m) return m; return Math.ceil(max / 1000) * 1000; };
  const day = (iso) => new Date(`${iso}T00:00`).toLocaleDateString([], { day: "numeric", month: "short" });
  const top = (x, y, w, hgt, r) => (r = Math.min(r, hgt, w / 2), `M${x} ${y + hgt}V${y + r}q0 ${-r} ${r} ${-r}h${w - 2 * r}q${r} 0 ${r} ${r}V${y + hgt}z`);

  function tooltip(chart) {
    const tip = h("div", { class: "tip", hidden: true });
    chart.append(tip);
    const hide = () => { tip.hidden = true; };
    return (node, text, x, y, w, hgt) => {
      const show = () => { tip.textContent = text; tip.style.left = `${(x / w) * 100}%`; tip.style.top = `${(y / hgt) * 100}%`; tip.hidden = false; };
      node.addEventListener("pointerenter", show); node.addEventListener("focus", show);
      node.addEventListener("pointerleave", hide); node.addEventListener("blur", hide);
    };
  }
  const tableOf = (heads, rows) => h("details", { class: "table" }, h("summary", {}, "Show as table"),
    TL.table(heads, rows.map((r) => h("tr", {}, r.map((c) => h("td", {}, c))))));

  /* Stacked columns: media and news checks per day. */
  function daily(box, data) {
    const W = 640, H = 230, L = 34, B = 26, T = 12, max = nice(Math.max(...data.map((d) => d.media + d.news)));
    const y = (v) => T + (H - T - B) * (1 - v / max), slot = (W - L) / data.length, bw = Math.min(26, slot * 0.62);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "group", "aria-label": "Checks per day" });
    for (const v of [0, max / 2, max]) svg.append(s("line", { class: "grid", x1: L, x2: W, y1: y(v), y2: y(v) }), s("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, v));
    const chart = h("div", { class: "chart" }, svg), tip = tooltip(chart);
    data.forEach((d, i) => {
      const cx = L + slot * (i + 0.5), x = cx - bw / 2, base = y(0);
      const mh = base - y(d.media), nh = base - y(d.news), gap = d.media && d.news ? 2 : 0;
      if (d.media) svg.append(d.news ? s("rect", { class: "f-media", x, y: base - mh, width: bw, height: mh }) : s("path", { class: "f-media", d: top(x, base - mh, bw, mh, 4) }));
      if (d.news) svg.append(s("path", { class: "f-news", d: top(x, base - mh - nh, bw, Math.max(1, nh - gap), 4) }));
      if (i % 3 === 1) svg.append(s("text", { x: cx, y: H - 6, "text-anchor": "middle" }, day(d.date)));
      const text = `${day(d.date)}\nMedia: ${d.media}\nNews: ${d.news}`;
      const hit = s("rect", { class: "hit", x: cx - slot / 2, y: T, width: slot, height: H - T - B, tabindex: 0, role: "img", "aria-label": text.replace(/\n/g, ", ") });
      svg.append(hit); tip(hit, text, cx, Math.max(T + 8, base - mh - nh - 6), W, H);
    });
    box.append(h("div", { class: "legend" }, h("span", {}, "Media"), h("span", { class: "news" }, "News")), chart,
      tableOf(["Day", "Media", "News"], data.map((d) => [day(d.date), d.media, d.news])));
  }

  const NAMES = { authentic: "Likely Authentic", suspicious: "Suspicious", manipulated: "Likely Manipulated / Misleading", inconclusive: "Inconclusive" };
  function verdicts(box, counts) {
    const total = Object.values(counts).reduce((a, b) => a + b, 0);
    if (!total) return box.append(h("p", {}, "No finished checks yet."));
    box.append(h("dl", { class: "bars" }, Object.entries(NAMES).map(([k, name]) => h("div", {},
      h("dt", {}, h("span", {}, h("span", { class: `v-${k}` }, icon(k)), " ", name), h("span", {}, `${counts[k]} (${pct(counts[k] / total)})`)),
      h("dd", { class: `v-${k}` }, h("i", { css: { width: `${(counts[k] / total) * 100}%` } }))))));
  }

  /* Score of the highest-scoring face in each sampled video frame. */
  function timeline(box, points, high) {
    const W = 640, H = 210, L = 40, B = 28, T = 12, end = Math.max(...points.map((p) => p.t), 1);
    const x = (t) => L + (W - L - 12) * (t / end), y = (v) => T + (H - T - B) * (1 - v);
    const svg = s("svg", { viewBox: `0 0 ${W} ${H}`, role: "group", "aria-label": "Face manipulation score over time" });
    for (const v of [0, 0.5, 1]) svg.append(s("line", { class: "grid", x1: L, x2: W, y1: y(v), y2: y(v) }), s("text", { x: L - 8, y: y(v) + 4, "text-anchor": "end" }, pct(v)));
    svg.append(s("line", { x1: L, x2: W, y1: y(high), y2: y(high), stroke: "#b91a42", "stroke-dasharray": "5 4" }), s("text", { x: W, y: y(high) - 6, "text-anchor": "end" }, `High: ${pct(high)}`));
    let path = "", pen = false;
    points.forEach((p) => { if (p.score == null) { pen = false; return; } path += `${pen ? "L" : "M"}${x(p.t)} ${y(p.score)}`; pen = true; });
    svg.append(s("path", { d: path, fill: "none", stroke: "#3d7bff", "stroke-width": 2 }));
    for (const t of [0, end / 2, end]) svg.append(s("text", { x: x(t), y: H - 6, "text-anchor": t === end ? "end" : "middle" }, `${t.toFixed(0)} s`));
    const chart = h("div", { class: "chart" }, svg), tip = tooltip(chart);
    points.filter((p) => p.score != null).forEach((p) => {
      const text = `${p.t.toFixed(1)} s\nScore: ${pct(p.score)}`;
      svg.append(s("circle", { cx: x(p.t), cy: y(p.score), r: 4.5, fill: "#3d7bff", stroke: "#fff", "stroke-width": 2 }));
      const hit = s("circle", { class: "hit", cx: x(p.t), cy: y(p.score), r: 13, tabindex: 0, role: "img", "aria-label": text.replace("\n", ", ") });
      svg.append(hit); tip(hit, text, x(p.t), y(p.score) - 10, W, H);
    });
    box.append(chart, tableOf(["Time", "Score"], points.map((p) => [`${p.t.toFixed(1)} s`, p.score == null ? "No face" : pct(p.score)])));
  }
  return { daily, verdicts, timeline };
})();
