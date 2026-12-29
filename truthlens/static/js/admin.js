"use strict";
(() => {
  const { h, icon, api, toast, pct, date, tag } = TL;
  const $ = (id) => document.getElementById(id);
  const act = (text, fn, cls = "plain") => h("button", { class: `btn small ${cls}`, onclick: fn }, text);
  const run = async (path, options, done, message) => { try { await api(path, options); toast(message); done(); overview(); } catch (e) { toast(e.message); } };

  async function overview() {
    try {
      const d = await api("/api/admin/overview"), t = d.totals;
      TL.totals($("totals"), [["Users", t.users], ["Blocked users", t.blocked], ["Media checks", t.media], ["News checks", t.news], ["Failed or unavailable", t.failed], ["Open reports", t.reports]]);
      for (const [id, draw, data] of [["daily", Charts.daily, d.daily], ["verdicts", Charts.verdicts, d.verdicts]]) {
        const box = $(id); while (box.children.length > 1) box.lastChild.remove(); draw(box, data);
      }
      $("services").replaceChildren(...d.services.map((s) => h("li", {}, s.name, h("span", { class: `tag v-${s.ok ? "authentic" : "manipulated"}` }, icon(s.ok ? "authentic" : "manipulated"), s.ok ? "Ready" : "Not set up"))));
    } catch (e) { $("totals").replaceChildren(h("p", { class: "note error" }, e.message)); }
  }

  const reports = TL.list($("reports"), "/api/admin/reports", (items, reload) => TL.table(["Reported item", "Reason", "By", "Status", ""], items.map((r) => {
    const close = (action, text) => () => run(`/api/admin/reports/${r.id}`, { method: "PATCH", json: { action } }, () => { reload(); history.load(); }, text);
    return h("tr", {}, h("td", { class: "name" }, h("a", { href: `/results/${r.analysis.id}` }, r.analysis.title)), h("td", { class: "name" }, r.reason, r.note && h("div", {}, r.note)),
      h("td", {}, r.user), h("td", {}, r.status[0].toUpperCase() + r.status.slice(1)),
      h("td", {}, r.status === "open" && h("div", { class: "row" }, act("Resolve", close("resolved", "Report resolved.")), act("Dismiss", close("dismissed", "Report dismissed.")),
        act("Remove content", () => confirm("Delete this result and its file for its owner too? This cannot be undone.") && close("remove", "Content removed.")(), "danger"))));
  })), "No reports to review.");

  const users = TL.list($("users"), "/api/admin/users", (items, reload) => TL.table(["User", "Checks", "Joined", "Status", ""], items.map((u) => {
    const patch = (json, text) => () => run(`/api/admin/users/${u.id}`, { method: "PATCH", json }, reload, text);
    return h("tr", {}, h("td", { class: "name" }, h("strong", {}, u.name), h("div", {}, u.email)), h("td", {}, u.analyses), h("td", { class: "nowrap" }, date(u.created_at)),
      h("td", {}, u.active ? (u.admin ? "Administrator" : "Active") : "Blocked"),
      h("td", {}, u.you ? "You" : h("div", { class: "row" },
        u.active ? act("Block", patch({ active: false }, "User blocked.")) : act("Unblock", patch({ active: true }, "User unblocked.")),
        u.admin ? act("Remove admin", patch({ admin: false }, "Admin rights removed.")) : act("Make admin", () => confirm(`Give ${u.email} full admin rights?`) && patch({ admin: true }, "Admin rights given.")()),
        act("Delete", () => confirm(`Delete ${u.email} and all their data? This cannot be undone.`) && run(`/api/admin/users/${u.id}`, { method: "DELETE" }, () => { reload(); history.load(); reports.load(); }, "User deleted."), "danger"))));
  })), "No users match.");

  const history = TL.list($("history"), "/api/admin/analyses", (items) => TL.table(["Item", "User", "Result", "Confidence", "Date"], items.map((i) => h("tr", {},
    h("td", { class: "name" }, icon(i.kind === "news" ? "news" : i.media_type === "video" ? "video" : "image"), " ", h("a", { href: `/results/${i.id}` }, i.title)), h("td", {}, i.user), h("td", {}, tag(i)),
    h("td", {}, i.confidence == null ? "None" : pct(i.confidence)), h("td", { class: "nowrap" }, date(i.created_at))))), "No checks yet.");

  TL.segment($("report-filter"), (k) => reports.set("status", k));
  TL.segment($("filter"), (k) => history.set("kind", k));
  let timer;
  $("user-search").addEventListener("input", (e) => { clearTimeout(timer); timer = setTimeout(() => users.set("q", e.target.value), 250); });
  overview(); reports.set("status", "open"); users.load(); history.load();
})();
