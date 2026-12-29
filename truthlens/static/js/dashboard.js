"use strict";
(async () => {
  const { h, icon, api, toast, pct, date, size, tag } = TL;
  const $ = (id) => document.getElementById(id);
  const kindIcon = (i) => icon(i.kind === "news" ? "news" : i.media_type === "video" ? "video" : "image");
  const history = TL.list($("history"), "/api/analyses", (items, reload) => TL.table(["Item", "Result", "Confidence", "Date", ""], items.map((i) => h("tr", {},
    h("td", { class: "name" }, kindIcon(i), " ", h("a", { href: `/results/${i.id}` }, i.title)), h("td", {}, tag(i)),
    h("td", {}, i.confidence == null ? "None" : pct(i.confidence)), h("td", { class: "nowrap" }, date(i.created_at)),
    h("td", {}, h("button", { class: "icon-btn", "aria-label": `Delete ${i.title}`, onclick: async () => {
      if (!confirm("Delete this result and its file? This cannot be undone.")) return;
      try { await api(`/api/analyses/${i.id}`, { method: "DELETE" }); reload(); summary(); } catch (e) { toast(e.message); }
    } }, icon("trash")))))), "Nothing here yet. Check a picture, video or story and it will be listed here.");
  TL.segment($("filter"), (k) => history.set("kind", k));

  async function summary() {
    try {
      const d = await api("/api/dashboard");
      TL.totals($("totals"), [["Total checks", d.totals.all], ["Media checks", d.totals.media], ["News checks", d.totals.news]]);
      for (const [id, draw, data] of [["daily", Charts.daily, d.daily], ["verdicts", Charts.verdicts, d.verdicts]]) {
        const box = $(id); while (box.children.length > 1) box.lastChild.remove(); draw(box, data);
      }
      $("files").replaceChildren(d.files.length ? TL.table(["File", "Size", "Uploaded", "Result"], d.files.map((f) => h("tr", {},
        h("td", { class: "name" }, icon(f.type === "video" ? "video" : "image"), " ", h("a", { href: `/results/${f.id}` }, f.name)),
        h("td", { class: "nowrap" }, size(f.size)), h("td", { class: "nowrap" }, date(f.created_at)), h("td", {}, f.verdict ? tag(f) : "No result")))) : h("p", { class: "empty" }, "You have not uploaded any files."));
    } catch (e) { $("totals").replaceChildren(h("p", { class: "note error" }, e.message)); }
  }
  summary(); history.load();
})();
